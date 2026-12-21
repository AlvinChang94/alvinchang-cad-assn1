// Sign-in with the Cognito hosted UI using the OAuth 2.0 authorisation-code flow
// with PKCE. No client secret exists in the browser; tokens are kept in
// sessionStorage, so they disappear when the tab is closed.
import { getConfig } from "./app.js";

const TOKENS = "cels.tokens";
const PKCE = "cels.pkce";

function b64url(bytes) {
  return btoa(String.fromCharCode(...new Uint8Array(bytes))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function randomString(n = 48) {
  return b64url(crypto.getRandomValues(new Uint8Array(n)));
}

function decodeJwt(token) {
  const part = token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/");
  return JSON.parse(decodeURIComponent(escape(atob(part))));
}

function readTokens() {
  try { return JSON.parse(sessionStorage.getItem(TOKENS)); } catch { return null; }
}

function saveTokens(data, previous = {}) {
  const t = {
    idToken: data.id_token,
    refreshToken: data.refresh_token || previous.refreshToken,
    expiresAt: Date.now() + (data.expires_in - 60) * 1000,
  };
  sessionStorage.setItem(TOKENS, JSON.stringify(t));
  return t;
}

async function tokenRequest(cfg, params) {
  const res = await fetch(`${cfg.cognitoDomain}/oauth2/token`, {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({ client_id: cfg.cognitoClientId, ...params }),
  });
  if (!res.ok) throw new Error("Sign-in failed. Please try again.");
  return res.json();
}

export async function signIn(returnTo = location.pathname + location.search) {
  const cfg = await getConfig();
  const verifier = randomString(48);
  const challenge = b64url(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(verifier)));
  const state = randomString(16);
  sessionStorage.setItem(PKCE, JSON.stringify({ verifier, state, returnTo }));
  const q = new URLSearchParams({
    response_type: "code", client_id: cfg.cognitoClientId, redirect_uri: `${cfg.siteUrl}/callback.html`,
    scope: "openid email profile", code_challenge_method: "S256", code_challenge: challenge, state,
  });
  location.assign(`${cfg.cognitoDomain}/oauth2/authorize?${q}`);
}

export async function handleCallback() {
  const cfg = await getConfig();
  const params = new URLSearchParams(location.search);
  const saved = JSON.parse(sessionStorage.getItem(PKCE) || "{}");
  sessionStorage.removeItem(PKCE);
  if (!params.get("code") || params.get("state") !== saved.state) {
    throw new Error("The sign-in response was not valid. Please sign in again.");
  }
  const data = await tokenRequest(cfg, {
    grant_type: "authorization_code", code: params.get("code"),
    redirect_uri: `${cfg.siteUrl}/callback.html`, code_verifier: saved.verifier,
  });
  saveTokens(data);
  // Only allow same-site relative return paths (prevents open redirects).
  const back = saved.returnTo && saved.returnTo.startsWith("/") && !saved.returnTo.startsWith("//") ? saved.returnTo : "/catalogue.html";
  location.replace(back);
}

export async function getIdToken() {
  let t = readTokens();
  if (!t) return null;
  if (Date.now() > t.expiresAt) {
    if (!t.refreshToken) { sessionStorage.removeItem(TOKENS); return null; }
    try {
      const cfg = await getConfig();
      t = saveTokens(await tokenRequest(cfg, { grant_type: "refresh_token", refresh_token: t.refreshToken }), t);
    } catch {
      sessionStorage.removeItem(TOKENS);
      return null;
    }
  }
  return t.idToken;
}

export function currentUser() {
  const t = readTokens();
  if (!t) return null;
  const c = decodeJwt(t.idToken);
  const groups = c["cognito:groups"] || [];
  return { sub: c.sub, email: c.email, name: c.name || c.email, groups, isStaff: groups.includes("staff") };
}

export async function signOut() {
  const cfg = await getConfig();
  sessionStorage.removeItem(TOKENS);
  const q = new URLSearchParams({ client_id: cfg.cognitoClientId, logout_uri: `${cfg.siteUrl}/index.html` });
  location.assign(`${cfg.cognitoDomain}/logout?${q}`);
}

// Adds My loans / Staff / Sign in links to the main navigation.
async function renderNav() {
  const cfg = await getConfig();
  const ul = document.querySelector(".site-nav ul");
  if (!cfg.cognitoDomain || !ul) return;
  const user = currentUser();
  const here = location.pathname.split("/").pop();
  const link = (href, text) =>
    `<li><a href="${href}"${here === href ? ' aria-current="page"' : ""}>${text}</a></li>`;
  let html = "";
  if (user) {
    html += link("my-loans.html", "My loans") + link("preferences.html", "Alerts");
    if (user.isStaff) html += link("staff.html", "Staff");
    html += `<li><span class="user-chip">${user.isStaff ? "Staff" : "Student"}: ${user.email.replace(/[<>&"]/g, "")}</span></li>`;
    html += `<li><button class="btn btn-outline btn-sm" type="button" id="sign-out">Sign out</button></li>`;
  } else {
    html += `<li><button class="btn btn-primary btn-sm" type="button" id="sign-in">Sign in</button></li>`;
  }
  ul.insertAdjacentHTML("beforeend", html);
  document.getElementById("sign-in")?.addEventListener("click", () => signIn());
  document.getElementById("sign-out")?.addEventListener("click", () => signOut());
}

renderNav();
