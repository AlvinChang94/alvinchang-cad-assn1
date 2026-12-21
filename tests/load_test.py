"""Simple load test for the public catalogue endpoint and the site.

    python tests/load_test.py --campus sit --workers 25 --seconds 60

Each worker loops over realistic catalogue requests (all items, one category,
a search) for the given time. Reports throughput, latency percentiles and errors.
"""
import argparse
import collections
import random
import statistics
import threading
import time

import requests

from helpers import outputs, stamp

PATHS = ["/equipment", "/equipment?category=Cameras", "/equipment?category=Laptops", "/equipment?q=kit",
         "/equipment?category=Event%20gear", "/equipment?q=camera"]


def percentile(values, p):
    return values[min(len(values) - 1, int(len(values) * p))]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--campus", required=True)
    ap.add_argument("--workers", type=int, default=25)
    ap.add_argument("--seconds", type=int, default=60)
    args = ap.parse_args()
    out = outputs(args.campus)
    api, site = out["ApiUrl"], out["SiteUrl"]
    lat, codes = collections.defaultdict(list), collections.Counter()
    lock = threading.Lock()
    stop = time.time() + args.seconds

    def worker():
        s = requests.Session()
        while time.time() < stop:
            target = random.choice(["api"] * 4 + ["site"])
            url = api + random.choice(PATHS) if target == "api" else site + random.choice(["/", "/catalogue.html", "/css/styles.css"])
            t0 = time.perf_counter()
            try:
                code = s.get(url, timeout=15).status_code
            except requests.RequestException:
                code = 0
            ms = (time.perf_counter() - t0) * 1000
            with lock:
                lat[target].append(ms)
                codes[code] += 1

    print(f"### {stamp()}  Load test: {args.workers} concurrent users for {args.seconds}s")
    print(f"API {api}\nSite {site}")
    threads = [threading.Thread(target=worker) for _ in range(args.workers)]
    t0 = time.time()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    elapsed = time.time() - t0
    total = sum(codes.values())
    errors = sum(v for k, v in codes.items() if k == 0 or k >= 500)
    print(f"\nRequests: {total} in {elapsed:.0f}s = {total / elapsed:.1f} req/s   status codes: {dict(codes)}")
    print(f"Error rate (5xx or network): {errors / total * 100:.2f}%")
    for target, values in lat.items():
        v = sorted(values)
        print(f"{target:4}  n={len(v):5}  p50={statistics.median(v):6.0f} ms  p95={percentile(v, .95):6.0f} ms  "
              f"p99={percentile(v, .99):6.0f} ms  max={v[-1]:6.0f} ms")
    print("(latency measured from Singapore to us-east-1, so ~200 ms of each figure is network round trip)")


if __name__ == "__main__":
    main()
