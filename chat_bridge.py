#!/usr/bin/env python3
"""Host-side bridge between the artex-console chat view and Claude Code.

The console (in its container) only stores chat records. This process, run by the operator on the host,
polls for pending prompts, hands each one to `claude -p` and writes the answer back. Nothing listens on a
port here. The prompt goes in on stdin, never on the command line.

    python3 ~/artex-console/chat_bridge.py            # foreground, Ctrl+C stops it

Environment:
    CONSOLE_URL            default http://127.0.0.1:8899
    CHAT_CWD               working directory for Claude Code, default the home directory
    CHAT_PERMISSION_MODE   passed as --permission-mode when set; unset = your own Claude Code settings
    CHAT_TIMEOUT           seconds per prompt, default 1800

Nothing runs unless netguard.py confirms Whonix or Mullvad; a run in progress is ended if that is lost.
"""
import json, os, re, subprocess, sys, threading, time, urllib.error, urllib.request, uuid

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))  # the service runs python -I
import netguard

BASE = os.environ.get("CONSOLE_URL", "http://127.0.0.1:8899").rstrip("/")
CWD = os.environ.get("CHAT_CWD", os.path.expanduser("~"))
TIMEOUT = int(os.environ.get("CHAT_TIMEOUT", "1800"))
STATE = os.path.join(os.environ.get("XDG_STATE_HOME", os.path.expanduser("~/.local/state")), "artex-console")
SESSIONS = os.path.join(STATE, "chat_sessions.json")
MODELS = {"haiku", "sonnet", "opus"}
SYSTEM = ("This prompt was typed by the operator in the chat view of their local artex-console "
          "(http://127.0.0.1:8899). Answer in concise Markdown; the view renders paragraphs, lists and code only. "
          "When the work is pentest or incident work, record it in the console as its CONTRACT.md says.")
REDACT = [re.compile(r"eyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"),
          re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
          re.compile(r"\bAKIA[0-9A-Z]{16}\b"), re.compile(r"\bsk-[A-Za-z0-9_-]{20,}")]


def api(method, path, body=None):
    data = json.dumps(body, ensure_ascii=False).encode() if body is not None else None
    r = urllib.request.Request(BASE + path, data=data, method=method, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=15) as resp:
        return json.loads(resp.read())


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def redact(text):
    for rx in REDACT:
        text = rx.sub("[redacted secret]", text)
    return text


def save(rid, doc):
    """Store an assistant record; the console refuses anything that looks like a secret, so redact and retry."""
    try:
        api("POST", "/api/chat/" + rid, doc)
    except urllib.error.HTTPError as e:
        if e.code != 422:
            raise
        clean = dict(doc, text=redact(doc.get("text", "")), steps=[{"tool": s.get("tool", "")} for s in doc.get("steps", [])],
                     now=[{"tool": s.get("tool", ""), "since": s.get("since", "")} for s in doc.get("now", [])],
                     agents=[dict({k: a.get(k) for k in ("id", "type", "status", "started", "ended") if a.get(k)},
                                  description="", steps=[{"tool": s.get("tool", "")} for s in a.get("steps", [])])
                             for a in doc.get("agents", [])])
        try:
            api("POST", "/api/chat/" + rid, clean)
        except urllib.error.HTTPError as e2:
            api("POST", "/api/chat/" + rid, dict(clean, text="", status="error",
                error="the console refused this answer: %s" % e2.read().decode("utf-8", "replace")[:300]))


def load_sessions():
    try:
        with open(SESSIONS) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def step_summary(name, inp):
    if not isinstance(inp, dict):
        return ""
    for k in ("description", "command", "file_path", "pattern", "query", "url", "prompt", "skill"):
        if inp.get(k):
            return redact(str(inp[k]).replace("\n", " "))[:160]
    return ""


AGENT_DIR = os.path.expanduser("~/.claude/agents")
NAME_RX = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_:-]{0,63}$")


def publish_agents():
    """List the operator's own sub-agents in the console catalogue so the chat can offer them."""
    try:
        files = sorted(f for f in os.listdir(AGENT_DIR) if f.endswith(".md"))
    except OSError:
        return
    for f in files:
        name, desc = f[:-3], ""
        try:
            head = open(os.path.join(AGENT_DIR, f), encoding="utf-8").read(4000)
            m = re.search(r"^description:\s*(.+)$", head, re.M)
            desc = m.group(1).strip()[:300] if m else ""
        except OSError:
            pass
        if NAME_RX.match(name):
            try:
                api("POST", "/api/skills/sk_agent_" + re.sub(r"[^a-z0-9]", "_", name.lower()),
                    {"name": name, "group": "Agent", "path": "~/.claude/agents/" + f, "desc": desc})
            except (urllib.error.URLError, OSError):
                pass


def orphaned():
    """The gateway container was replaced and this one still holds its old, empty network namespace."""
    if os.environ.get("KINTSUGI_GATEWAY") != "whonix":
        return False
    with open("/proc/net/dev") as f:
        return "eth0" not in [line.split(":")[0].strip() for line in f]


def handle(msg):
    mid, session = msg["_id"], msg["session"]
    aid = "a_" + mid
    safe, _, why = netguard.status()
    if not safe:  # refuse before claude is even started
        save(aid, {"session": session, "role": "assistant", "text": "", "status": "error", "ts": now(), "reply_to": mid,
                   "error": "blocked: kintsugi only runs behind Whonix or Mullvad (%s)" % why})
        api("PATCH", "/api/chat/" + mid, {"status": "error"})
        return
    api("PATCH", "/api/chat/" + mid, {"status": "running"})
    sessions = load_sessions()
    cmd = ["claude", "-p", "--output-format", "stream-json", "--verbose", "--include-partial-messages", "--append-system-prompt",
           SYSTEM + (" This conversation is attached to console task %s." % msg["task_id"] if msg.get("task_id") else "")]
    if session in sessions:
        cmd += ["--resume", sessions[session]["id"]]
        model = sessions[session].get("model", ""); agent = sessions[session].get("agent", "")
    else:
        sid = str(uuid.uuid4()); model = msg.get("model", "") if msg.get("model") in MODELS else ""
        agent = str(msg.get("agent") or "")
        if agent and not (NAME_RX.match(agent) and os.path.isfile(os.path.join(AGENT_DIR, agent + ".md"))):
            raise ValueError("unknown agent %r" % agent[:40])
        cmd += ["--session-id", sid]
        sessions[session] = {"id": sid, "model": model, "agent": agent, "started": now()}
        os.makedirs(STATE, mode=0o700, exist_ok=True)
        with open(SESSIONS, "w") as f:
            json.dump(sessions, f, indent=1)
    if model:
        cmd += ["--model", model]
    if agent:
        cmd += ["--agent", agent]
    prompt = msg["text"]
    to = msg.get("to_agent")
    if isinstance(to, dict) and to.get("id"):
        prompt = ("The operator is addressing one sub-agent you started earlier in this conversation: %s (type %s, id %s). "
                  "Continue that same agent with SendMessage, pass it the message below unchanged, wait for its answer and "
                  "relay the answer. If that agent can no longer be continued, say so instead of answering for it.\n\n%s"
                  % (str(to.get("description", ""))[:120], str(to.get("type", ""))[:60], str(to.get("id"))[:80], prompt))
    if os.environ.get("CHAT_PERMISSION_MODE"):
        cmd += ["--permission-mode", os.environ["CHAT_PERMISSION_MODE"]]

    doc = {"session": session, "role": "assistant", "text": "", "status": "streaming", "ts": now(),
           "reply_to": mid, "steps": [], "now": [], "model": model, "agents": []}
    if agent:
        doc["agent"] = agent
    agents = {}  # tool_use id -> card

    def card(tid):
        return agents.get(tid)
    if msg.get("task_id"):
        doc["task_id"] = msg["task_id"]
    save(aid, doc)
    proc = subprocess.Popen(cmd, cwd=CWD, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, encoding="utf-8", errors="replace")
    killer = threading.Timer(TIMEOUT, proc.kill); killer.start()
    cancelled = threading.Event()
    exposed = []

    def watch_exit():  # protection lost mid-run: kill at once
        misses = 0  # one failed check is often just a slow circuit; the firewall or kill switch holds meanwhile
        while proc.poll() is None:
            safe, _, why = netguard.status()
            misses = 0 if safe else misses + 1
            if misses >= 3 and proc.poll() is None:
                exposed.append(why); proc.kill()
                return
            time.sleep(15 if safe else 3)
    threading.Thread(target=watch_exit, daemon=True).start()

    def watch_cancel():  # the operator pressed stop: end this run, keep what was written so far
        while proc.poll() is None:
            try:
                if any(r["_id"] == mid and r["cancel"] for r in api("GET", "/api/chat/active")):
                    cancelled.set(); proc.terminate()
                    time.sleep(3)
                    if proc.poll() is None:
                        proc.kill()
                    return
            except (urllib.error.URLError, OSError, ValueError):
                pass
            time.sleep(1)
    threading.Thread(target=watch_cancel, daemon=True).start()
    err_tail = []
    threading.Thread(target=lambda: err_tail.extend(proc.stderr.read()[-600:].splitlines()), daemon=True).start()
    proc.stdin.write(prompt); proc.stdin.close()
    texts, final, failed, last = [], None, False, 0.0
    partial = ""  # the text block being written, not complete yet
    running = {}  # tool_use id -> what is running right now
    lock, finished = threading.RLock(), threading.Event()

    def flush():
        nonlocal last
        doc["text"] = "\n\n".join(texts + [partial] if partial.strip() else texts); doc["now"] = list(running.values())
        save(aid, doc); last = time.time()

    def heartbeat():  # a long tool or a long thought sends no event: keep the record fresh so it does not look dead
        while not finished.wait(2):
            with lock:
                if not finished.is_set() and time.time() - last > 10:
                    try:
                        flush()
                    except (urllib.error.URLError, OSError, ValueError):
                        pass
    threading.Thread(target=heartbeat, daemon=True).start()

    def on_event(ev):
            nonlocal final, failed, last, partial
            parent = ev.get("parent_tool_use_id")
            if ev.get("type") == "stream_event" and not parent:
                part = ev.get("event") or {}
                if part.get("type") in ("message_start", "content_block_start"):
                    partial = ""
                elif part.get("type") == "content_block_delta" and (part.get("delta") or {}).get("type") == "text_delta":
                    partial += part["delta"].get("text", "")
            if ev.get("type") == "assistant" and not parent:
                for b in ev.get("message", {}).get("content", []):
                    if b.get("type") == "text" and b.get("text", "").strip():
                        texts.append(b["text"]); partial = ""
                    elif b.get("type") == "tool_use":
                        doc["steps"].append({"tool": b.get("name", ""), "summary": step_summary(b.get("name"), b.get("input"))})
                        doc["steps"] = doc["steps"][-200:]
                        running[b.get("id")] = dict(doc["steps"][-1], since=now()); last = 0.0  # show it as it starts
                        if b.get("name") in ("Agent", "Task") and isinstance(b.get("input"), dict) and len(agents) < 40:
                            i = b["input"]
                            agents[b["id"]] = {"id": b["id"], "type": str(i.get("subagent_type") or "general-purpose")[:60],
                                               "description": redact(str(i.get("description") or ""))[:160], "status": "running",
                                               "steps": [], "started": now()}
                            doc["agents"] = list(agents.values())
                            last = 0.0  # show the new card now, not at the next tick
            elif ev.get("type") == "assistant" and card(parent):
                c = card(parent)
                for b in ev.get("message", {}).get("content", []):
                    if b.get("type") == "text" and b.get("text", "").strip():
                        c["text"] = redact(b["text"])[-4000:]
                    elif b.get("type") == "tool_use":
                        c["steps"].append({"tool": b.get("name", ""), "summary": step_summary(b.get("name"), b.get("input"))})
                        c["steps"] = c["steps"][-80:]
                        c["now"] = ("%s %s" % (c["steps"][-1]["tool"], c["steps"][-1]["summary"])).strip()[:160]; last = 0.0
            elif ev.get("type") == "user" and not parent:
                content = ev.get("message", {}).get("content")
                for b in content if isinstance(content, list) else []:
                    if isinstance(b, dict) and b.get("type") == "tool_result" and running.pop(b.get("tool_use_id"), None):
                        last = 0.0
            elif ev.get("type") == "system" and card(ev.get("tool_use_id")):
                c = card(ev["tool_use_id"]); sub = ev.get("subtype")
                if sub == "task_started" and ev.get("task_id"):
                    c["id"] = str(ev["task_id"])  # the id SendMessage understands; last = 0.0
                elif sub == "task_progress" and ev.get("description"):
                    c["now"] = redact(str(ev["description"]))[:160]
                elif sub == "task_notification":
                    c["status"] = "done" if ev.get("status") == "completed" else "failed"
                    c["result"] = redact(str(ev.get("summary") or ""))[:6000]; c["ended"] = now(); c.pop("now", None); last = 0.0
            elif ev.get("type") == "result":
                final = ev.get("result"); failed = bool(ev.get("is_error"))
            if time.time() - last > 1.0:
                flush()

    try:
        for line in proc.stdout:
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            with lock:
                on_event(ev)
        proc.wait()
    finally:
        killer.cancel()
        with lock:  # no heartbeat may land after the final record
            finished.set()
        doc["now"] = []
    for c in agents.values():
        if c["status"] == "running":
            c["status"] = "done" if proc.returncode == 0 else "failed"; c.pop("now", None)
    if cancelled.is_set():
        doc["text"] = "\n\n".join(texts); doc["status"] = "cancelled"; doc["agents"] = list(agents.values())
        save(aid, doc); api("PATCH", "/api/chat/" + mid, {"status": "cancelled"})
        return
    doc["text"] = final if isinstance(final, str) and final.strip() else "\n\n".join(texts)
    ok = proc.returncode == 0 and not failed
    doc["status"] = "done" if ok else "error"
    if exposed:
        ok, doc["status"] = False, "error"
    if not ok:
        doc["error"] = "blocked: protection lost during the run (%s)" % exposed[0] if exposed else ("stopped after %ds" % TIMEOUT if proc.returncode in (-9, 137) else
                        redact(" ".join(err_tail) or str(final or ""))[:400] or "claude exited with code %s" % proc.returncode)
    save(aid, doc)
    api("PATCH", "/api/chat/" + mid, {"status": "done" if ok else "error"})


def main():
    print("[bridge] %s -> claude -p (cwd %s); Ctrl+C to stop" % (BASE, CWD), flush=True)
    down = False; published = False
    print("[bridge] egress: %s" % netguard.status()[2], flush=True)
    while True:
        if orphaned():  # exit so the restart policy joins the new gateway
            print("[bridge] gateway replaced, restarting", flush=True); sys.exit(1)
        try:
            pending = api("GET", "/api/chat/pending")
            if down:
                print("[bridge] console is back", flush=True); down = False
            if not published:
                publish_agents(); published = True
                for r in api("GET", "/api/chat/active"):  # nothing can be in flight when the bridge starts
                    if r["status"] in ("running", "streaming"):
                        api("PATCH", "/api/chat/" + r["_id"], {"status": "error", "error": "interrupted: the bridge restarted"})
            for r in api("GET", "/api/chat/active"):
                if r["status"] == "pending" and r["cancel"]:
                    api("PATCH", "/api/chat/" + r["_id"], {"status": "cancelled"})
        except (urllib.error.URLError, OSError, ValueError) as e:
            if not down:
                print("[bridge] console unreachable: %s" % e, flush=True); down = True
            time.sleep(5); continue
        for msg in pending:
            print("[bridge] %s %s (%d chars)" % (now(), msg["_id"], len(msg.get("text", ""))), flush=True)
            try:
                handle(msg)
            except Exception as e:  # one bad prompt must not stop the bridge
                print("[bridge] failed: %r" % e, flush=True)
                try:
                    api("PATCH", "/api/chat/" + msg["_id"], {"status": "error"})
                    save("a_" + msg["_id"], {"session": msg["session"], "role": "assistant", "text": "", "status": "error",
                                             "ts": now(), "reply_to": msg["_id"], "error": "bridge: %s" % str(e)[:300]})
                except Exception:
                    pass
        time.sleep(2)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(0)
