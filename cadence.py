#!/usr/bin/env python3
"""Human cadence: paced, non-robotic HTTP for authorized testing.

The point is to move like a careful human, not a fuzzer: spaced requests with jitter, a low
concurrency ceiling, back-off when the target pushes back (429/403/WAF), a coherent session and
a sober user-agent. It is gentle on production and it feeds the purple loop (every request is
logged with a timestamp so the blue side can measure what it saw).

It runs ONLY when the egress is protected (netguard) and is meant to run inside the sandbox,
where the network namespace already routes everything through the Whonix gateway, so no SOCKS
is needed here. It touches logs only by *writing its own* request log for correlation; it never
reads, edits or wipes a target's logs.

    python3 cadence.py get  <url> [--roe roe.json] [--log reqs.jsonl]
    python3 cadence.py batch <urls.txt> [--roe roe.json] [--log reqs.jsonl]

Config comes from the active roe's optional "cadence" block (see roe.example.json). Defaults are
deliberately slow.
"""
import json, os, random, sys, time, threading, urllib.request, urllib.error, http.cookiejar
from datetime import datetime, timezone, timedelta

try:
    import netguard
except Exception:
    netguard = None

DEFAULTS = {
    "min_interval": 2.0,        # seconds between requests, per worker (floor)
    "max_interval": 9.0,        # ceiling; actual gap is drawn in [min,max] with jitter
    "think_pause_chance": 0.12, # now and then a human stops to read
    "think_pause": [8.0, 25.0],
    "concurrency": 2,           # never a burst
    "backoff_base": 15.0,       # first wait after a push-back (429/403/WAF)
    "backoff_max": 300.0,
    "respect_retry_after": True,
    "rotate_ua": "session",     # session | never  (never per-request: that is not human)
    "timeout": 30,
    "window": {"enforce": False, "hours": [[0, 6]], "weekends": True, "tz_offset": -3},
    "user_agents": [
        "Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:128.0) Gecko/20100101 Firefox/128.0",
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10.15; rv:128.0) Gecko/20100101 Firefox/128.0",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    ],
}

WAF_STATUS = {403, 406, 429, 503}
WAF_MARKERS = ("attention required", "access denied", "request blocked",
               "cloudflare", "akamai", "incapsula", "please verify you are a human", "captcha")


def _load_cadence(roe_path):
    cfg = dict(DEFAULTS)
    path = roe_path
    if not path:
        cand = os.path.expanduser("~/.claude/rt/active-roe.json")
        path = cand if os.path.exists(cand) else None
    if path and os.path.exists(path):
        try:
            roe = json.load(open(path))
            for k, v in (roe.get("cadence") or {}).items():
                cfg[k] = v
        except Exception as e:
            print("[cadence] could not read roe cadence (%s); using defaults" % e, file=sys.stderr)
    return cfg


def _guard():
    """Fail closed: refuse unless the egress is confirmed protected."""
    if netguard is None:
        print("[cadence] netguard not importable; refusing (run inside the sandbox)", file=sys.stderr)
        return False
    ok, mode, reason = netguard.status()
    print("[cadence] egress: %s" % reason, file=sys.stderr)
    return ok


def _in_window(w):
    if not w.get("enforce"):
        return True
    off = w.get("tz_offset", -3)
    now = datetime.now(timezone(timedelta(hours=off)))
    if w.get("weekends") and now.weekday() >= 5:
        return True
    for lo, hi in w.get("hours", []):
        if lo <= now.hour < hi:
            return True
    return False


class HumanClient:
    def __init__(self, cfg, logfile=None):
        self.cfg = cfg
        self.logfile = logfile
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self.ua = random.choice(cfg["user_agents"])
        self.sem = threading.BoundedSemaphore(max(1, int(cfg["concurrency"])))
        self._lock = threading.Lock()
        self._next_ok = 0.0          # global soft floor so workers do not sync up
        self._slow = 1.0             # adaptive multiplier, grows when the target pushes back
        self._backoff = float(cfg["backoff_base"])

    def _sleep_gap(self):
        c = self.cfg
        gap = random.uniform(c["min_interval"], c["max_interval"]) * self._slow
        if random.random() < c["think_pause_chance"]:
            gap += random.uniform(*c["think_pause"])
        with self._lock:
            now = time.monotonic()
            start = max(now, self._next_ok)
            self._next_ok = start + gap
            wait = start - now
        if wait > 0:
            time.sleep(wait)

    def _pushed_back(self, status, body):
        if status in WAF_STATUS:
            return True
        low = (body or "")[:2000].lower()
        return any(m in low for m in WAF_MARKERS)

    def _log(self, rec):
        if not self.logfile:
            return
        rec["ts"] = datetime.now(timezone.utc).isoformat()
        with self._lock, open(self.logfile, "a") as f:
            f.write(json.dumps(rec) + "\n")

    def get(self, url, method="GET"):
        self._sleep_gap()
        with self.sem:
            req = urllib.request.Request(url, method=method, headers={
                "User-Agent": self.ua,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
                "Connection": "keep-alive",
            })
            t0 = time.monotonic()
            try:
                r = self.opener.open(req, timeout=self.cfg["timeout"])
                status, body = r.status, r.read(4096).decode("latin-1", "replace")
            except urllib.error.HTTPError as e:
                status, body = e.code, (e.read(2000).decode("latin-1", "replace") if e.fp else "")
                retry_after = e.headers.get("Retry-After") if e.headers else None
            except Exception as e:
                self._log({"url": url, "method": method, "error": type(e).__name__})
                print("  %-5s %s  ERR %s" % (method, url, type(e).__name__))
                return None
            else:
                retry_after = r.headers.get("Retry-After")
            dt = time.monotonic() - t0
            self._log({"url": url, "method": method, "status": status, "ua": self.ua, "ms": int(dt * 1000)})
            print("  %-5s %s  %s  (%dms)" % (method, url, status, dt * 1000))
            if self._pushed_back(status, body):
                wait = self._backoff
                if self.cfg["respect_retry_after"] and retry_after:
                    try:
                        wait = max(wait, float(retry_after))
                    except ValueError:
                        pass
                print("  ! push-back (%s): backing off %.0fs and slowing down" % (status, wait), file=sys.stderr)
                time.sleep(min(wait, self.cfg["backoff_max"]))
                self._backoff = min(self._backoff * 2, self.cfg["backoff_max"])
                self._slow = min(self._slow * 1.5, 8.0)   # stay slower for the rest of the run
            return status


def _run(urls, roe_path, logfile):
    cfg = _load_cadence(roe_path)
    if not _guard():
        return 3
    if not _in_window(cfg["window"]):
        print("[cadence] outside the active-testing window; refusing active requests "
              "(window enforce=true). Passive work only, or widen the window in the roe.", file=sys.stderr)
        return 4
    client = HumanClient(cfg, logfile)
    print("[cadence] %d url(s), concurrency %d, gap %.1f-%.1fs, ua=%s"
          % (len(urls), cfg["concurrency"], cfg["min_interval"], cfg["max_interval"], client.ua[:40]), file=sys.stderr)
    import concurrent.futures as cf
    with cf.ThreadPoolExecutor(max_workers=int(cfg["concurrency"])) as ex:
        list(ex.map(client.get, urls))
    return 0


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__); return 0
    cmd = argv[0]
    roe_path = logfile = None
    rest = []
    it = iter(argv[1:])
    for a in it:
        if a == "--roe":
            roe_path = next(it, None)
        elif a == "--log":
            logfile = next(it, None)
        else:
            rest.append(a)
    if cmd == "get" and rest:
        return _run([rest[0]], roe_path, logfile)
    if cmd == "batch" and rest:
        urls = [l.strip() for l in open(rest[0]) if l.strip() and not l.startswith("#")]
        return _run(urls, roe_path, logfile)
    print(__doc__, file=sys.stderr); return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
