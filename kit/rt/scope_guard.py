#!/usr/bin/env python3
"""PreToolUse hook for Bash: keep network tooling inside the active rules of engagement.

Inert unless ~/.claude/rt/active-roe.json exists (see rt-scope). With an engagement active:
  - an offensive tool aimed at a host outside in_scope, or inside out_of_scope  -> denied
  - curl/wget-style clients aimed at a host outside in_scope                    -> asks the operator
  - an offensive tool whose targets cannot be read from the command line        -> asks the operator
  - after end_date                                                              -> offensive tools denied
This reads command lines only. It does not see what a script does once it runs, so it is a guard rail
against mistakes, not a network boundary. Idea adapted from Decepticon's RoE policy compiler (Apache-2.0).
"""
import datetime, ipaddress, json, os, re, shlex, sys

ROE = os.path.expanduser("~/.claude/rt/active-roe.json")
OFFENSIVE = {"nmap", "masscan", "naabu", "rustscan", "ffuf", "gobuster", "feroxbuster", "dirsearch", "dirb", "nikto",
             "nuclei", "sqlmap", "wpscan", "hydra", "medusa", "ncrack", "httpx", "katana", "subfinder", "amass", "bbot",
             "dalfox", "wfuzz", "commix", "msfconsole", "msfvenom", "netexec", "nxc", "crackmapexec", "evil-winrm",
             "certipy", "certipy-ad", "bloodhound-python", "kerbrute", "responder", "smbclient", "smbmap", "rpcclient",
             "enum4linux", "enum4linux-ng", "testssl.sh", "sslscan", "whatweb", "nc", "ncat", "netcat", "socat",
             "telnet", "ldapsearch", "xfreerdp", "sliver-client", "chisel", "ligolo-proxy", "arjun", "gau",
             "waybackurls", "dnsx", "shuffledns", "puredns", "tlsx", "interactsh-client", "zap.sh", "zaproxy"}
GENERIC = {"curl", "wget", "http", "https", "xh", "aria2c"}
WRAPPERS = {"sudo", "doas", "time", "nice", "ionice", "nohup", "stdbuf", "proxychains", "proxychains4", "torsocks",
            "env", "command", "exec", "timeout", "setsid", "unbuffer"}
LISTFLAGS = {"-iL", "-l", "-L", "-list", "--list", "-m", "-r", "--targets", "-targets", "-tf", "-w"}
FILE_EXT = {"txt", "json", "py", "sh", "md", "html", "htm", "js", "css", "xml", "yml", "yaml", "log", "csv", "php", "go",
            "rs", "c", "h", "rb", "pl", "lst", "out", "png", "jpg", "pdf", "zip", "gz", "tar", "conf", "ini", "toml",
            "pem", "key", "crt", "db", "sql", "nse", "xsd", "dtd", "kml", "bak", "tmp", "pcap", "exe", "dll", "so"}
HOST_RX = re.compile(r"^(?=.{1,253}$)([a-z0-9_]([a-z0-9_-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}$", re.I)
URL_RX = re.compile(r"^[a-z][a-z0-9+.-]*://(?:[^/@\s]*@)?(\[[0-9a-f:]+\]|[^/:?#\s]+)", re.I)


def out(decision, reason):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": decision,
                                              "permissionDecisionReason": "[rt-scope] " + reason}}))
    sys.exit(0)


def targets(tokens):
    found, opaque = [], False
    for i, t in enumerate(tokens):
        if t in LISTFLAGS and t != "-w" and i + 1 < len(tokens):
            opaque = True
        if t.startswith("-") and "=" in t:
            t = t.split("=", 1)[1]
        if t.startswith("-") or not t:
            continue
        m = URL_RX.match(t)
        if m:
            pm = re.match(r":(\d{1,5})", t[m.end():])
            found.append((m.group(1).strip("[]").lower(), pm.group(1) if pm else None)); continue
        head = t.split("/", 1)[0]
        cand, port = head.rsplit(":", 1) if head.count(":") == 1 else (head, None)
        port = port if port and port.isdigit() else None
        try:
            ipaddress.ip_network(t if "/" in t and head.count(".") == 3 else cand, strict=False)
            found.append((t if "/" in t and head.count(".") == 3 else cand, port)); continue
        except ValueError:
            pass
        if "@" in cand:
            cand = cand.split("@", 1)[1]
        if HOST_RX.match(cand) and cand.rsplit(".", 1)[1].lower() not in FILE_EXT and not os.path.exists(os.path.expanduser(t)):
            found.append((cand.lower(), port))
    return found, opaque


def entry(e):
    """-> (host or network, port or None) for one scope entry."""
    tgt = str(e.get("target", "") if isinstance(e, dict) else e).strip().lower()
    port = None
    m = URL_RX.match(tgt)
    if m:
        pm = re.match(r":(\d{1,5})", tgt[m.end():])
        return m.group(1).strip("[]"), pm.group(1) if pm else None
    if re.match(r"^[0-9a-f.:]+/\d+$", tgt):
        return tgt, None
    tgt = tgt.split("/", 1)[0]
    if tgt.count(":") == 1 and tgt.rsplit(":", 1)[1].isdigit():
        tgt, port = tgt.rsplit(":", 1)
    return tgt, port


def match(host, port, entries, strict_port):
    """strict_port (out_of_scope): an entry naming a port matches only that port."""
    for e in entries:
        tgt, eport = entry(e)
        if not tgt or (eport and (port != eport if strict_port else port not in (None, eport))):
            continue
        try:
            net = ipaddress.ip_network(tgt, strict=False)
            try:
                if ipaddress.ip_network(host, strict=False).subnet_of(net):
                    return True
            except (ValueError, TypeError):
                pass
            continue
        except ValueError:
            pass
        if tgt.startswith("*."):
            if host.endswith(tgt[1:]):
                return True
        elif host == tgt:
            return True
    return False


def local(host):
    if host in ("localhost", "host.docker.internal") or host.endswith(".localhost"):
        return True
    try:
        return ipaddress.ip_network(host, strict=False).is_loopback
    except ValueError:
        return False


def main():
    if not os.path.exists(ROE):
        return
    try:
        ev = json.load(sys.stdin)
        cmd = ev.get("tool_input", {}).get("command", "") if ev.get("tool_name") == "Bash" else ""
    except ValueError:
        return
    if not cmd:
        return
    try:
        roe = json.load(open(ROE))
    except (OSError, ValueError) as e:
        out("ask", "active-roe.json is unreadable (%s); run rt-scope status" % e)
    name = roe.get("engagement_name", "?")
    expired = False
    if roe.get("end_date"):
        try:
            expired = datetime.date.fromisoformat(str(roe["end_date"])[:10]) < datetime.date.today()
        except ValueError:
            pass
    deny, ask = [], []
    for seg in re.split(r"\|\||&&|[|;&\n]|\$\(|`", cmd):
        try:
            toks = shlex.split(seg, comments=True)
        except ValueError:
            toks = seg.split()
        while toks and (toks[0] in WRAPPERS or re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", toks[0]) or re.match(r"^\d+[smh]?$", toks[0]) or (toks[0].startswith("-") and len(toks) > 1)):
            toks = toks[1:]
        if not toks:
            continue
        tool = os.path.basename(toks[0])
        off = tool in OFFENSIVE or tool.startswith("impacket-") or re.match(r"^(GetNPUsers|GetUserSPNs|secretsdump|psexec|wmiexec|smbexec|ntlmrelayx)(\.py)?$", tool)
        if not off and tool not in GENERIC:
            continue
        hosts, opaque = targets(toks[1:])
        if off and expired:
            deny.append("%s: engagement '%s' ended on %s" % (tool, name, roe.get("end_date")))
            continue
        for h, port in hosts:
            shown = h + (":" + port if port else "")
            if match(h, port, roe.get("out_of_scope", []), True):
                deny.append("%s -> %s is out_of_scope in '%s'" % (tool, shown, name))
                continue
            if local(h):
                continue
            if not match(h, port, roe.get("in_scope", []), False):
                (deny if off else ask).append("%s -> %s is not in_scope for '%s'" % (tool, shown, name))
        if off and (opaque or not hosts):
            ask.append("%s: targets come from a file or could not be read; confirm they are in scope for '%s'" % (tool, name))
    if deny:
        out("deny", "; ".join(deny) + ". Change the RoE in the console and run rt-scope again if the scope really changed.")
    if ask:
        out("ask", "; ".join(ask))


if __name__ == "__main__":
    main()
