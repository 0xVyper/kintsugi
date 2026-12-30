<p align="center">
  <img src="docs/banner.svg" alt="A brushed ink circle, cracked and mended with gold" width="100%">
</p>

<h1 align="center">kintsugi</h1>

<p align="center">
  <em>Mending with gold, so the repair shows.<br>Find the crack, prove it, record the fix.</em>
</p>

<p align="center">
  <a href="https://deepwiki.com/0xVyper/kintsugi"><img src="https://deepwiki.com/badge.svg" alt="Ask DeepWiki"></a>
</p>

<p align="center"><sub>Formerly <code>artex-console</code>.</sub></p>

<img src="docs/goat.jpg" align="right" width="300" alt="An embroidered black goat balancing on a skull">

A local dashboard to record and follow security work (pentest, code review, incident response, threat intel) done by an
AI assistant or by scripts. Two sides, kept apart by the task `kind`:

- **Offense** (pentest, purple): tasks, commands, evidence, findings with **CVSS 4.0** (computed server-side from the
  vector), exploration graph, credentials, retests and report.
- **Defense** (incident, intel): incident timeline (NIST SP 800-61 phases, swimlane chart), attack chain graph over
  ATT&CK tactics, detections on the none → telemetry → detection → prevention ladder, response times per attack wave
  (time to detect / contain / eradicate, activity after containment), NIST impact classification, IOCs with TLP and
  shelf life, threat clusters (Diamond model, Admiralty score), and exports to CSV, STIX 2.1 and ATT&CK Navigator.

The server validates what is written (the **contract**, in `CONTRACT.md`):
- a `verified` finding needs a linked command or evidence;
- graph edges never cross tasks;
- a credential never stores its value;
- JWTs, PEM keys, `AKIA...` and `sk-...` are refused in any field;
- a detection outcome (`none`/`telemetry`/`detection`/`prevention`) needs the data source and query that were checked;
- IOCs are refanged and validated (hash length, IPv4), timeline timestamps must be UTC.

That keeps the record auditable and the report 1:1 with what was proven.

It started as a companion to [ARTEX](https://github.com/BaaRai/ARTEX) (an independent project, AGPL-3.0), hence the name
and the look, but it runs on its own with its own Postgres.

## Quick start (Docker)

```bash
./kintsugi setup        # Whonix image (signature checked), secrets, build, start, Claude login
./kintsugi status
./kintsugi opsec off    # local lab: no Tor. `opsec on` restores the lock
```

Needs Docker with Compose, KVM (`/dev/kvm`), `gpg` and `curl`, about 6 GB of disk and 1 GB of RAM for the gateway.
The agent image has single-user `nix` and the technique library. `./kintsugi skills [dir]` copies your own Claude Code
skills (default `~/.claude/skills`) into `host-skills/`, which stays out of git and is mounted read-only. The same way,
you can mount your own `~/.claude/agents` and `~/.claude/rt` (the kit: scope guard, `rtkb`, library) read-only so the
sandboxed agent runs with your real kit instead of the bundled stubs.

**Scope.** `cp roe.example.json roe.json` and fill it (engagement name, authorization reference, in-scope targets,
dates). The agent loads `roe.json` at start and the scope guard activates with it; left with placeholders, the guard
stays inert. `roe.json` is in `.gitignore` — the real scope, with your targets, never leaves the machine.

With the lock on, the agent container shares the network of a Whonix Gateway VM: all of its traffic leaves through Tor,
except the Claude API, which goes through a proxy that reaches Anthropic's hosts and nothing else. Tor carries TCP only,
so ping, SYN scans and UDP do not work, and many bug bounty programs forbid Tor. `WebFetch` is refused while locked.

## Commands

| Command | What it does |
|---|---|
| `./kintsugi setup` | Whonix image (signature checked), secrets, build, start, Claude login |
| `./kintsugi up` / `down` | start / stop the stack |
| `./kintsugi login` | Claude login inside the agent container |
| `./kintsugi status` / `logs` | containers and egress state / follow the logs |
| `./kintsugi skills [dir]` | copy your Claude Code skills into `host-skills/` |
| `./kintsugi opsec on` | lock on: the agent only works behind the Whonix gateway |
| `./kintsugi opsec off` | lock off for a local lab; asks you to type `off`, traffic leaves from your real address |
| `python3 netguard.py` | print the egress state; exit 0 only when protected |
| `python3 netguard.py run -- CMD` | run `CMD` only when protected |
| `rt-scope file roe.json` / `task <id>` | load the rules of engagement into the scope guard |
| `rt-scope status` / `off` | show / unload the active scope |
| `rtkb find\|add\|show\|tried\|tunnel\|clear\|export` | technique notebook |

## Run
```bash
cp .env.example .env        # change PGPASSWORD
docker compose up -d --build
# open http://127.0.0.1:8899
```
Without Docker: Python 3.9+, `pip install psycopg2-binary cvss`, `PGHOST PGPORT PGUSER PGPASSWORD PGDATABASE` pointing at a
Postgres, and `python3 app.py`. The `console` schema is created on first start. To reuse the Postgres of an ARTEX install,
just point the `PG*` variables at it.

## Record
Use `console_client.py` (class `Task`), which namespaces ids and raises with the server's messages:
```bash
CONSOLE_URL=http://127.0.0.1:8899 python3 examples/register_example.py
```
The example records a full round against a fictional target (task → command → evidence → finding → graph → credential →
report → activity) and ends with the lint. Order and fields are in `CONTRACT.md`.
`examples/register_incident_example.py` does the same for the defense side (timeline, detections, IOCs, cluster).

API: `GET /api/state` · `/api/rev` · `/api/lint` · `/api/tasks/<id>/bundle` · `/api/tasks/<id>/report.md` ·
`/api/export/iocs.csv` · `/api/export/iocs.stix.json` · `/api/export/navigator.json` ·
`POST /api/<collection>/<id>` (replace) · `PATCH` (merge) · `DELETE /api/tasks/<id>?cascade=1`.

## Skill catalog (optional)
Create `skills.seed.json` (kept out of git) with `[{"id","name","group","path","desc"}]` to fill the skills tab on first
start, or write them later with `POST /api/skills/<id>`.

## kb-memoria integration
[kb-memoria](https://github.com/0xVyper/kb-memoria) imports findings from the console (`kb import-console`) and syncs the
verification status (`kb sync`).

## Security
- **No login:** the API has no authentication and is meant for local use. `docker-compose` publishes the port on `127.0.0.1` only. Do not expose it on a network.
- **CSRF:** writes coming from another site are refused (`Origin`/`Sec-Fetch-Site` headers), so a page open in the browser cannot write or delete data. Local scripts, which send no `Origin`, can still write.
- **Data:** the database lives in the `console-db` volume. `.env` and backups are in `.gitignore`.
- **CDNs:** the UI loads React, React Flow and fonts from public CDNs (cdnjs, jsdelivr, Google Fonts). For fully offline use, download those files and change the URLs in `index.html`.

## License
MIT, see `LICENSE`.

## Operation plan

Each task can carry rules of engagement (`roe`) and an operation plan: objectives grouped by kill-chain phase, with
priority, OPSEC level, acceptance criteria and dependencies. The server enforces the order: no objective starts without
a RoE that has scope and an authorization reference, none starts before its prerequisites are closed, and none closes
without an outcome. The schema follows Decepticon's RoE and OPPLAN (Apache-2.0). See `CONTRACT.md`.

## Chat with your agent

The **Operator** view is a chat. The page only stores messages; `chat_bridge.py`, which you run on the host, hands each
pending prompt to Claude Code (`claude -p`) and writes the answer back, with the tool trail and one card per sub-agent
the session starts. You can message a specific sub-agent from its card, or bind a new chat to one of your own agents
(`~/.claude/agents/*.md`).

    python3 chat_bridge.py                      # foreground
    cp examples/artex-chat-bridge.service ~/.config/systemd/user/ && systemctl --user enable --now artex-chat-bridge

The bridge runs Claude Code with your own settings and permissions, on your machine. Because a queued prompt becomes an
agent action, the server refuses writes from other origins and requests with an unknown `Host` (`CONSOLE_HOSTS`), and
the port must stay published on 127.0.0.1 only. Do not expose this console to a network.

## Protected exit (required)

kintsugi only works behind Whonix or Mullvad. `netguard.py` checks it. The lock is on by default and only the operator
turns it off, by hand (`./kintsugi opsec off`, for local labs):

- **whonix**: the bridge runs inside a Whonix Workstation and the Tor check confirms the exit. If check.torproject.org gives no answer,
  an onion service (DuckDuckGo's) is tried instead, since only Tor can reach one; an answer of "not Tor" is final;
- **mullvad**: lockdown mode is on (`mullvad lockdown-mode set on`) and the exit is a Mullvad server.

Without one of these the chat bridge refuses every prompt and ends a run that loses protection. Start anything else that talks to a target through
`python3 netguard.py run -- <command>`.

Limits: the check is periodic, so the real leak protection is Mullvad lockdown mode or Whonix itself. It does not
cover commands you start by hand outside `netguard.py`.

## Human cadence (`cadence.py`)

Paced, non-robotic HTTP for authorized testing: spaced requests with jitter, a low concurrency
ceiling, back-off when the target pushes back (429/403/WAF markers), a coherent cookie session and
a sober user-agent chosen per session (not per request — that is not human). It is gentle on
production and feeds the purple loop: with `--log` it writes one JSONL line per request (timestamp,
status, latency) so the blue side can correlate what it saw.

    python3 cadence.py get  <url>        [--roe roe.json] [--log reqs.jsonl]
    python3 cadence.py batch <urls.txt>  [--roe roe.json] [--log reqs.jsonl]

It reads the active roe's optional `cadence` block (intervals, concurrency, back-off, user-agent
pool, and a testing `window`). With `window.enforce` on, it refuses active requests outside the
authorized hours/weekends — active production work stays in its window. It is fail-closed: it runs
only when `netguard` confirms the egress is protected, and is meant to run inside the sandbox, where
the namespace already routes through the Whonix gateway. It only ever *writes its own* request log;
it never reads, edits or wipes a target's logs.

## Red-team kit for Claude Code (`kit/`)

Fourteen `rt-*` sub-agents, three skills (engagement orchestration, a seven-question finding gate, attack paths as
causal chains), a scope guard hook tied to the rules of engagement, and `rtkb`, a technique notebook with a
`tunnel` command for when you keep trying the same thing.

    git clone https://github.com/0xVyper/kintsugi ~/kintsugi && ~/kintsugi/kit/install.sh --bridge

Then fill in `~/.claude/rt/profile.md` (who you are and what you work on) and start. For authorized work only. The
scope guard reads command lines and catches mistakes; it is not a network boundary. See `kit/rt/NOTICE.md` for
credits.
