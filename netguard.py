#!/usr/bin/env python3
"""Fail-closed egress guard: kintsugi only works behind Whonix or Mullvad.

    python3 netguard.py                 # print the state; exit 0 only when protected
    python3 netguard.py run -- CMD...   # run CMD only when protected

The lock is on unless the operator sets KINTSUGI_OPSEC=off (./kintsugi opsec off).

Accepted while it is on:
  gateway  KINTSUGI_GATEWAY=whonix (the compose stack) AND the Tor check confirms the exit of direct traffic
  whonix   this process runs inside a Whonix Workstation AND the Tor check confirms the exit
  mullvad  Mullvad lockdown mode (kill switch) is on AND the exit check confirms a Mullvad server
The Tor check is check.torproject.org. Only when it gives no answer, an onion service with a valid TLS
certificate is tried: nothing but Tor can reach one. An answer of "not Tor" is final.
Anything else, including checks that all fail or time out, counts as unprotected.
"""
import json, os, subprocess, sys, urllib.request

WHONIX_MARKER = "/usr/share/anon-ws-base-files/workstation"


DIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # never judge the exit through a proxy


TOR_CHECK = "https://check.torproject.org/api/ip"
ONION = "https://duckduckgogg42xjoc72x3sjasowoarfbgcmvfimaftt6twagswzczad.onion/robots.txt"


def _json(url, timeout=20):
    with DIRECT.open(url, timeout=timeout) as r:
        return json.loads(r.read())


def _is_tor():
    """True/False as the Tor check says; with no answer, True only if an onion service answers. Raises if neither does."""
    try:
        return _json(TOR_CHECK, 10).get("IsTor") is True
    except Exception as first:  # one stuck exit circuit is not a lost gateway
        try:
            with DIRECT.open(ONION, timeout=12) as r:
                r.read(1)
            return True
        except Exception:
            raise first


def _lockdown_on():
    out = subprocess.run(["mullvad", "lockdown-mode", "get"], capture_output=True, text=True, timeout=10)
    return out.returncode == 0 and out.stdout.strip().lower().endswith(": on")


def status():
    """(ok, mode, reason). Never raises."""
    if os.environ.get("KINTSUGI_OPSEC", "on").strip().lower() == "off":
        return True, "off", "opsec lock disabled by the operator: traffic leaves from the real address"
    try:
        if os.environ.get("KINTSUGI_GATEWAY") == "whonix":
            if _is_tor():
                return True, "gateway", "exit is Tor through the Whonix gateway"
            return False, "", "the Tor check did not confirm the exit of the Whonix gateway"
        if os.path.exists(WHONIX_MARKER):
            if _is_tor():
                return True, "whonix", "inside a Whonix Workstation, exit is Tor"
            return False, "", "inside Whonix but the Tor check did not confirm the exit"
        try:
            locked = _lockdown_on()
        except FileNotFoundError:
            return False, "", "not inside a Whonix Workstation and Mullvad is not installed"
        if not locked:
            return False, "", "Mullvad lockdown mode is off (mullvad lockdown-mode set on)"
        if _json("https://am.i.mullvad.net/json").get("mullvad_exit_ip") is True:
            return True, "mullvad", "lockdown mode on, exit is a Mullvad server"
        return False, "", "the exit address is not a Mullvad server"
    except Exception as e:  # any failure means unprotected
        return False, "", "could not verify the exit: %s" % type(e).__name__


def main(argv):
    ok, mode, reason = status()
    print("[netguard] %s: %s" % (mode or "BLOCKED", reason), file=sys.stderr)
    if ok and argv[:1] == ["run"]:
        cmd = argv[2:] if argv[1:2] == ["--"] else argv[1:]
        os.execvp(cmd[0], cmd)
    return 0 if ok else 3


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
