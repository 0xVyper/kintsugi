#!/usr/bin/env python3
"""rtkb: a technique notebook for pentest and red-team work, and a way out of tunnel vision.

It keeps methods, lessons and dead ends that transfer between engagements. It refuses anything that looks
like a client's data. SQLite with full-text search, standard library only.

  rtkb add <technique|lesson|deadend|checklist> "title" "body" [--tags a,b] [--source "..."]
  rtkb find <terms>            search cards
  rtkb show <id>
  rtkb tried "what I tried" "what happened"      log an attempt on the current problem
  rtkb tunnel ["what I am stuck on"]             what keeps repeating, lenses not yet used, related cards
  rtkb clear                   start a new problem (empties the attempt log)
  rtkb export                  all cards as JSON lines

Blocked terms (employer, client, product names) go one per line in blocklist.txt next to the database.
"""
import json, os, re, sqlite3, sys, time

HOME = os.environ.get("RTKB_HOME", os.path.expanduser("~/.claude/rt/kb"))
KINDS = ("technique", "lesson", "deadend", "checklist")
SAFE_HOST = re.compile(r"(^|\.)(example|test|invalid|localhost)(\.[a-z]+)?$|^(target|attacker|evil|victim)\.(com|tld)$", re.I)
PUBLIC_REF = re.compile(r"(^|\.)(github\.com|owasp\.org|mitre\.org|portswigger\.net|nist\.gov|hacktricks\.\w+|microsoft\.com|ietf\.org|python\.org|kernel\.org|apache\.org)$", re.I)
LENSES = [  # (name, words that show it was used, question)
    ("identity", r"role|user|token|session|cookie|auth|idor|tenant", "Who am I to the target? Try another role, another tenant, no identity, a stale one."),
    ("state", r"order|race|twice|replay|expired|delete|cache|sequence|concurren", "What changes if steps run out of order, twice, concurrently, or after revocation?"),
    ("parser", r"encod|unicode|case|json|xml|multipart|header|content-type|path|normal|parser", "Which two components read the same input differently?"),
    ("second-path", r"mobile|legacy|v1|old|export|import|webhook|job|cron|admin|api|graphql|soap", "What other route reaches the same function: old version, export, job, webhook, another protocol?"),
    ("input-source", r"filename|metadata|email|dns|referer|user-agent|import|upload|log", "Which input did I not think of as input: file names, metadata, headers, imported data, logs?"),
    ("trust-boundary", r"internal|proxy|ssrf|queue|database|sync|service|third", "What does one side trust because it came from inside?"),
    ("config", r"config|env|default|debug|version|flag|feature", "What depends on configuration or version that I assumed?"),
    ("source", r"source|code|grep|sink|commit|diff|patch|changelog", "Did I read the code or the diff, or am I guessing from outside?"),
    ("assumption", r"assum|verify|control|baseline|negative", "Which fact am I treating as true without a control? Test that one first."),
]
SECRETS = [r"eyJ[\w-]{8,}\.eyJ[\w-]{8,}\.[\w-]{8,}", r"-----BEGIN [A-Z ]*PRIVATE KEY", r"\bAKIA[0-9A-Z]{16}\b", r"\bsk-[\w-]{20,}", r"\bgh[pousr]_[A-Za-z0-9]{30,}", r"(?i)\b(password|senha|passwd|secret|token|api[_-]?key)\s*[:=]\s*[^\s<>{}$]{6,}"]


def db():
    os.makedirs(HOME, mode=0o700, exist_ok=True)
    c = sqlite3.connect(os.path.join(HOME, "rtkb.db"))
    c.execute("CREATE TABLE IF NOT EXISTS card(id INTEGER PRIMARY KEY, kind TEXT, title TEXT UNIQUE, body TEXT, tags TEXT, source TEXT, ts TEXT)")
    c.execute("CREATE VIRTUAL TABLE IF NOT EXISTS card_fts USING fts5(title, body, tags, content='card', content_rowid='id')")
    c.execute("CREATE TABLE IF NOT EXISTS tried(id INTEGER PRIMARY KEY, what TEXT, result TEXT, ts TEXT)")
    return c


def refuse(text):
    """Why this text must not be kept, or None."""
    if any(re.search(rx, text) for rx in SECRETS):
        return "looks like a secret"
    for h in re.findall(r"https?://([^/\s\"'`:)\]>]+)", text):
        h = h.strip(".").lower()
        if h.startswith("<") or re.match(r"^(127\.|0\.0\.0\.0|169\.254\.169\.254)", h):
            continue
        if not (SAFE_HOST.search(h) or PUBLIC_REF.search(h)):
            return "names a real host (%s): write it as app.example.test" % h
    for ip in re.findall(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", text):
        if not re.match(r"^(127\.|0\.|10\.0\.0\.|192\.0\.2\.|198\.51\.100\.|203\.0\.113\.|169\.254\.169\.254)", ip):
            return "names an IP address (%s): use a documentation range such as 192.0.2.10" % ip
    try:
        for term in open(os.path.join(HOME, "blocklist.txt"), encoding="utf-8"):
            term = term.strip()
            if term and not term.startswith("#") and re.search(r"(?i)(?<![a-z])%s(?![a-z])" % re.escape(term), text):
                return "contains a blocked term from blocklist.txt"
    except OSError:
        pass
    return None


def terms(q):
    words = [w for w in re.findall(r"[\w-]{3,}", q.lower())][:12]
    return " OR ".join('"%s"' % w for w in words)


def search(c, q, n=6):
    t = terms(q)
    if not t:
        return []
    return c.execute("SELECT card.id, kind, card.title, card.body FROM card_fts JOIN card ON card.id=card_fts.rowid "
                     "WHERE card_fts MATCH ? ORDER BY bm25(card_fts, 4, 1, 3) LIMIT ?", (t, n)).fetchall()


def add(c, kind, title, body, tags="", source=""):
    if kind not in KINDS:
        sys.exit("kind must be one of %s" % ", ".join(KINDS))
    why = refuse(" ".join([title, body, tags, source]))
    if why:
        sys.exit("not saved: %s" % why)
    if c.execute("SELECT 1 FROM card WHERE title=?", (title,)).fetchone():
        print("exists: %s" % title); return
    cur = c.execute("INSERT INTO card(kind,title,body,tags,source,ts) VALUES(?,?,?,?,?,?)",
                    (kind, title, body, tags, source, time.strftime("%Y-%m-%d")))
    c.execute("INSERT INTO card_fts(rowid,title,body,tags) VALUES(?,?,?,?)", (cur.lastrowid, title, body, tags))
    print("saved #%d" % cur.lastrowid)


def tunnel(c, problem):
    rows = c.execute("SELECT what, result FROM tried ORDER BY id").fetchall()
    text = " ".join([problem] + [w + " " + r for w, r in rows]).lower()
    print("## Attempts on this problem: %d" % len(rows))
    for w, r in rows[-12:]:
        print("- %s -> %s" % (w[:90], r[:90]))
    words = [w for w, _ in rows for w in set(re.findall(r"[a-z]{4,}", w.lower()))]
    rep = sorted({w for w in words if words.count(w) >= 3}, key=lambda w: -words.count(w))[:5]
    if rep:
        print("\n## Repeating (possible tunnel): %s" % ", ".join("%s x%d" % (w, words.count(w)) for w in rep))
    unused = [l for l in LENSES if not re.search(l[1], text)]
    print("\n## Lenses not touched yet")
    for name, _, q in (unused or LENSES)[:5]:
        print("- %s: %s" % (name, q))
    hits = search(c, text, 5)
    if hits:
        print("\n## Related cards")
        for i, kind, title, _ in hits:
            print("- #%d [%s] %s" % (i, kind, title))
    print("\n## Before the next attempt\n- State the hypothesis in one sentence and the observation that would refute it.\n"
          "- Three attempts on one mechanism with no new information: park it and take another lens or another objective.")


def main(a):
    if not a:
        sys.exit(__doc__)
    cmd, rest = a[0], a[1:]
    c = db()
    opt = {}
    for k in ("--tags", "--source"):
        if k in rest:
            i = rest.index(k); opt[k[2:]] = rest[i + 1]; del rest[i:i + 2]
    if cmd == "add" and len(rest) == 3:
        add(c, rest[0], rest[1], rest[2], **opt)
    elif cmd == "find" and rest:
        for i, kind, title, body in search(c, " ".join(rest), 8):
            print("#%d [%s] %s\n    %s" % (i, kind, title, body[:160].replace("\n", " ")))
    elif cmd == "show" and rest:
        r = c.execute("SELECT kind,title,body,tags,source,ts FROM card WHERE id=?", (rest[0].lstrip("#"),)).fetchone()
        print("[%s] %s\n\n%s\n\ntags: %s | source: %s | %s" % r if r else "no such card")
    elif cmd == "tried" and len(rest) == 2:
        why = refuse(" ".join(rest))
        if why:
            sys.exit("not saved: %s" % why)
        c.execute("INSERT INTO tried(what,result,ts) VALUES(?,?,?)", (rest[0], rest[1], time.strftime("%F %T")))
        n = c.execute("SELECT count(*) FROM tried").fetchone()[0]
        print("logged (%d)%s" % (n, "; run `rtkb tunnel` if this is not moving" if n % 5 == 0 else ""))
    elif cmd == "tunnel":
        tunnel(c, " ".join(rest))
    elif cmd == "clear":
        c.execute("DELETE FROM tried"); print("attempt log empty")
    elif cmd == "export":
        for r in c.execute("SELECT kind,title,body,tags,source FROM card ORDER BY id"):
            print(json.dumps(dict(zip(("kind", "title", "body", "tags", "source"), r)), ensure_ascii=False))
    elif cmd == "import" and rest:
        for line in open(rest[0], encoding="utf-8"):
            if line.strip():
                d = json.loads(line); add(c, d["kind"], d["title"], d["body"], d.get("tags", ""), d.get("source", ""))
    else:
        sys.exit(__doc__)
    c.commit()


if __name__ == "__main__":
    main(sys.argv[1:])
