#!/usr/bin/env python3
"""Portfolio uptime check — 7 sites x (homepage + one deep page) = 14 URLs.

Used by:
  * A1: the GitHub Actions workflow in JustinRhiner/free-for-life
        (.github/workflows/uptime-check.yml) — exit code 1 fails the run.
  * A3: the on-box portfolio HTTP watchdog cron — reads the VERDICT line.

Stdlib only. Prints one RESULT line per URL, then one VERDICT line.
Exit code: 0 when every URL returns HTTP 200, 1 otherwise.

Optional flags:
  --state-file PATH   JSON file tracking per-URL consecutive failures
                      (drives the new=/third=/recovered= fields on VERDICT).
  --log-file PATH     Append a timestamped run block to this file.
  --urls-file PATH    Override the URL list (one URL per line, # comments).
  --timeout SECONDS   Per-request timeout (default 30).
"""

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

URLS = [
    "https://www.pollenatlas.com/",
    "https://www.pollenatlas.com/city-rankings",
    "https://www.boatdealsdirect.com/",
    "https://www.boatdealsdirect.com/boats",
    "https://www.lumberlookup.com/",
    "https://www.lumberlookup.com/providers/state/texas",
    "https://www.mycardiscount.com/",
    "https://www.mycardiscount.com/dealers/texas/abilene",
    "https://www.canvastiger.com/",
    "https://www.canvastiger.com/shop",
    "https://www.rvfrontier.com/",
    "https://www.rvfrontier.com/rvs",
    "https://www.mycruisediscount.com/",
    "https://www.mycruisediscount.com/ship-tracker",
]

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")


def check(url, timeout):
    """Return (status:int|None, ms:int, detail:str).

    The HTTP status is the verdict. The body is drained best-effort only:
    some egress paths truncate chunked bodies mid-stream, which must not
    turn a live 200 into a false failure. A request that produces no HTTP
    status at all (DNS/TLS/connect/timeout) is retried once before it is
    counted as a failure.
    """
    start = time.monotonic()
    last_detail = ""
    for attempt in range(2):
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                status = resp.status
                try:
                    while resp.read(65536):
                        pass
                except Exception:
                    pass  # truncated body: status already received
                ms = int((time.monotonic() - start) * 1000)
                return status, ms, ""
        except urllib.error.HTTPError as e:
            ms = int((time.monotonic() - start) * 1000)
            return e.code, ms, f"HTTP {e.code}"
        except Exception as e:  # DNS, TLS, timeout, connection reset...
            last_detail = f"{type(e).__name__}: {e}"
            if attempt == 0:
                time.sleep(2)
                continue
            ms = int((time.monotonic() - start) * 1000)
            return None, ms, last_detail


def load_state(path):
    if not path:
        return {}
    try:
        with open(path) as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--state-file")
    ap.add_argument("--log-file")
    ap.add_argument("--urls-file")
    ap.add_argument("--timeout", type=int, default=30)
    args = ap.parse_args()

    urls = URLS
    if args.urls_file:
        with open(args.urls_file) as f:
            urls = [ln.strip() for ln in f
                    if ln.strip() and not ln.strip().startswith("#")]

    state = load_state(args.state_file)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    lines = [f"UPTIME CHECK {now} urls={len(urls)}"]
    failing, new_fail, third, recovered = [], [], [], []

    for url in urls:
        status, ms, detail = check(url, args.timeout)
        ok = (status == 200)
        prev = state.get(url, {})
        prev_count = int(prev.get("consecutive_failures", 0))
        if ok:
            lines.append(f"RESULT OK   200 {ms}ms {url}")
            if prev_count > 0:
                recovered.append(url)
            state[url] = {"consecutive_failures": 0, "down_since": None,
                          "last_status": 200, "last_checked": now}
        else:
            count = prev_count + 1
            shown = status if status is not None else "ERR"
            lines.append(f"RESULT FAIL {shown} {ms}ms {url} {detail}".rstrip())
            failing.append(url)
            if prev_count == 0:
                new_fail.append(url)
            if count == 3:
                third.append(url)
            state[url] = {
                "consecutive_failures": count,
                "down_since": prev.get("down_since") or now,
                "last_status": status,
                "last_checked": now,
            }

    if failing:
        verdict = (f"VERDICT FAILING failures={len(failing)}"
                   f" new={','.join(new_fail) or '-'}"
                   f" third={','.join(third) or '-'}"
                   f" recovered={','.join(recovered) or '-'}")
    else:
        verdict = (f"VERDICT ALL_OK failures=0"
                   f" recovered={','.join(recovered) or '-'}")
    lines.append(verdict)

    out = "\n".join(lines)
    print(out)

    if args.log_file:
        with open(args.log_file, "a") as f:
            f.write(out + "\n\n")
    if args.state_file:
        with open(args.state_file, "w") as f:
            json.dump(state, f, indent=2, sort_keys=True)

    return 1 if failing else 0


if __name__ == "__main__":
    sys.exit(main())
