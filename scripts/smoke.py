"""Post-deployment smoke tests for one campus. Exit code 0 = healthy.

    python scripts/smoke.py --campus sit [--expect-version 1.1.0+abc123]
"""
import argparse
import sys
import time

import requests

from campus import outputs, stream_triggers


def smoke(campus: str, expect_version: str | None = None) -> bool:
    out = outputs(campus)
    site, api = out["SiteUrl"], out["ApiUrl"]
    checks = []

    def check(name, fn):
        for attempt in range(3):  # allow a few seconds for a fresh deployment to propagate
            try:
                ok, detail = fn()
            except requests.RequestException as exc:
                ok, detail = False, exc.__class__.__name__
            if ok or attempt == 2:
                break
            time.sleep(5)
        checks.append(ok)
        print(f"  {'PASS' if ok else 'FAIL'}  {name}  -> {detail}")

    def site_home():
        r = requests.get(site + "/index.html", timeout=15)
        return r.status_code == 200 and "Equipment Loans" in r.text, r.status_code

    def site_config():
        cfg = requests.get(site + "/config.json", timeout=15).json()
        ok = cfg.get("campusId") == campus and cfg.get("apiUrl") == api
        if expect_version:
            ok = ok and cfg.get("version") == expect_version
        return ok, f"campus={cfg.get('campusId')} version={cfg.get('version')}"

    def https_redirect():
        r = requests.get(site.replace("https://", "http://"), allow_redirects=False, timeout=15)
        return r.status_code in (301, 302) and r.headers.get("Location", "").startswith("https://"), r.status_code

    def security_headers():
        h = requests.get(site + "/index.html", timeout=15).headers
        need = ["strict-transport-security", "content-security-policy", "x-content-type-options", "x-frame-options"]
        missing = [x for x in need if x not in {k.lower() for k in h}]
        return not missing, "all present" if not missing else f"missing {missing}"

    def catalogue():
        r = requests.get(api + "/equipment", timeout=15)
        return r.status_code == 200 and r.json()["count"] > 0, f"{r.status_code}, {r.json().get('count')} items"

    def staff_needs_auth():
        r = requests.post(api + "/equipment", json={}, timeout=15)
        return r.status_code == 401, r.status_code

    def sign_in_page():
        r = requests.get(f"{out['CognitoDomain']}/oauth2/authorize", allow_redirects=False, timeout=15, params={
            "response_type": "code", "client_id": out["UserPoolClientId"], "redirect_uri": f"{site}/callback.html",
            "scope": "openid email profile", "code_challenge_method": "S256",
            "code_challenge": "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"})
        return r.status_code == 302 and "/login" in r.headers.get("Location", ""), r.status_code

    def triggers_enabled():
        states = {m["FunctionArn"].split(":")[-1]: m["State"] for m in stream_triggers(campus)}
        ok = bool(states) and all(s in ("Enabled", "Enabling", "Updating") for s in states.values())
        return ok, ", ".join(f"{k}={v}" for k, v in sorted(states.items())) or "none found"

    print(f"Smoke tests for campus {campus}: {site}")
    check("website home page loads", site_home)
    check("config.json points at this campus's API", site_config)
    check("HTTP redirects to HTTPS", https_redirect)
    check("security headers present", security_headers)
    check("live catalogue API returns items", catalogue)
    check("staff endpoint refuses anonymous calls", staff_needs_auth)
    check("hosted sign-in page accepts the callback URL", sign_in_page)
    check("stream triggers (audit trail, new-item alerts) are enabled", triggers_enabled)
    print(f"  {sum(checks)}/{len(checks)} smoke checks passed")
    return all(checks)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--campus", required=True)
    ap.add_argument("--expect-version")
    a = ap.parse_args()
    sys.exit(0 if smoke(a.campus, a.expect_version) else 1)
