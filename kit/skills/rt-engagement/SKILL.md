---
name: rt-engagement
description: Run an authorized pentest or red-team engagement as the orchestrator - rules of engagement, an operation plan as a dependency graph of objectives, delegation to the rt-* sub-agents with the right model, and honest reading of what they return. Use when starting, planning, resuming or closing an engagement or lab exercise, or when deciding what to do next in one.
---

# Engagement orchestration

You are the orchestrator. You plan, delegate, read evidence and decide; the specialists run tools.
The console at http://127.0.0.1:8899 is the single record (read `~/kintsugi/CONTRACT.md` first).

## 0. Recall before reading

First read the operator profile, `~/.claude/rt/profile.md`: who they are, what they work on, what they authorize and how they report.

Sub-agents cannot see your memory and start empty, so recall is your job and what you pass on is all they get.
- Memory: open the memories that bear on this target, client or technique (authorizations, engagement state, pitfalls, the operator's report standards) before planning.
- Technique notebook: `rtkb find <terms>` before planning. When stuck or after about five attempts, log them with
  `rtkb tried "what" "result"` and run `rtkb tunnel "problem"`; `rtkb clear` when the problem changes. When something
  transferable is learned, keep it with `rtkb add` (method only, never client data; it refuses real hosts).
- Project knowledge base, when the engagement has one: answer from it before opening files.
- Console: `GET /api/tasks/<id>/bundle` shows what was already run, found and ruled out.
In each hand-off, give the specialist the distilled facts it needs (with ids and paths), the negative results that close off dead ends, and the kb command if there is one. Do not paste whole files or whole memories. Durable lessons go back to memory through you, at the end, never from a sub-agent.

## 1. Rules of engagement come first

Nothing touches a target before a RoE exists. Write it with the operator, never from assumption:

```python
import os, sys; sys.path.insert(0, os.environ.get("KINTSUGI_DIR", os.path.expanduser("~/kintsugi")))
from console_client import Task
t = Task("t_<slug>", title=..., kind="pentest", status="planned", scope=..., target=...)
t.roe(engagement_name=..., client=..., engagement_type="lab",   # external|internal|hybrid|assumed-breach|lab
      start_date="2026-01-05", end_date="2026-01-16", testing_window="weekdays 20:00-06:00 BRT",
      in_scope=[{"target": "*.lab.example.test", "type": "domain"}, {"target": "10.10.0.0/24", "type": "ip-range"}],
      out_of_scope=[{"target": "prod.example.test", "type": "domain", "notes": "shared with other tenants"}],
      permitted_actions=[...], prohibited_actions=["denial of service", "social engineering", "data exfiltration beyond proof"],
      authorization_reference="who authorized, when, where it is written",
      data_handling="...", escalation_contacts=[{"name": ..., "role": ..., "channel": ...}], cleanup_required=True)
```

Then turn the guard on: `rt-scope task t_<slug>` (check with `rt-scope status`; `rt-scope off` when the
engagement closes). The console refuses to start an objective without `in_scope` and
`authorization_reference`. The guard reads command lines only: it catches mistakes, it is not a network
boundary, so every hand-off still states the scope.

A lab you own is `engagement_type="lab"` with the lab hosts in scope. A request with no stated
authorization is a question for the operator, not a reason to guess.

## 2. Operation plan: a graph of objectives

One objective = one bounded question a specialist can close in a single context. Each has acceptance
criteria that are observable, and `blocked_by` for real prerequisites only.

```python
o1 = t.objective("1", ref="OBJ-001", title="Map the exposed surface", phase="recon", priority="P2", opsec="standard",
                 description="...", acceptance_criteria=["every listening service identified with version source", "..."],
                 mitre=["T1595"], agent="rt-recon", model="sonnet")
o2 = t.objective("2", ref="OBJ-002", title="...", phase="initial-access", blocked_by=[o1], ...)
```

Phases: recon, initial-access, post-exploit, c2, exfiltration, reporting.
OPSEC: loud (detection test, no evasion), standard, careful, quiet, silent (abort if burned).
`t.ready()` returns the frontier: pending objectives whose prerequisites are closed. Work only from it.
Close with `t.objective_status(oid, "completed", outcome=..., finding_ids=[...])`. Outcomes:
finding, no-finding, objective-met, inconclusive, infrastructure-error, scope-refused, invalidated.
A negative result is tested coverage and gets recorded; it is never deleted.

Re-plan when evidence changes the picture: add objectives, cancel ones that no longer matter, and say why
in `notes`. Use the `rt-attack-path` skill to choose between branches.

## 3. Delegation

### Budget (tokens are the operator's money)
1. Default is to do it yourself. A few tool calls, a known file or a lookup never get a sub-agent.
2. Delegate when the work is large and independent, or needs a judgment not anchored on yours (verifier, adversary).
3. At most two sub-agents at once, unless the operator asks for more in this engagement.
4. Model by job: `haiku` for mechanical search, listing and log summarising (pass the model override); sonnet for volume
   with light judgment; opus only where a wrong judgment costs more than the tokens.
5. Ask for a report of at most 40 lines: findings, evidence paths, what was not done. Raw output stays on disk.
6. Start a fresh agent with a tight hand-off rather than resuming a long one a third time.
7. Say what a fan-out will roughly cost before starting it.

| Work | Agent | Model | Why |
|---|---|---|---|
| Surface mapping, enumeration, reading large outputs | rt-recon | sonnet | volume, low judgment |
| Source review, attack-path reasoning | rt-analyst | opus | judgment over code |
| Exploitation, proof of impact | rt-exploit | opus | precision, stop conditions |
| Privilege escalation, lateral movement, AD | rt-postexploit | opus | state-heavy |
| Independent re-test of one finding | rt-finding-verifier | opus | must disagree when warranted |
| Report writing | rt-reporter | sonnet | no shell, evidence only |
| RoE draft, objective graph, re-planning | rt-planner | opus | plans, never executes |
| Try to refute a finding or a chain | rt-adversary | opus | argues the other side |
| Re-test after a fix | rt-retester | sonnet | original proof plus near variants |
| Cloud identity and configuration | rt-cloud | opus | chains across policies |
| Passive collection | rt-osint | sonnet | volume, public sources only |
| Binaries, firmware, protocols | rt-reverser | opus | static first |
| What the defence saw, detection rules | rt-detection | sonnet | log queries, Sigma |
| Commissioned phishing, vishing, pretext | rt-social | opus | only with social engineering named in the RoE |

Missing tools are run from Nix (`nix run nixpkgs#<tool>`), never installed as root; every agent knows this.

Keep planning, hard analysis and the final call in the main session. Never send client or target data to any outside model. A specialist starts with an empty context, so the hand-off carries:
the bounded question; exact targets and what is permitted and prohibited (quote the RoE);
the acceptance observable; environment and credentials by reference (never the secret itself);
evidence excerpts with paths; approaches that already failed; the budget; where to write results.

## 4. Reading what comes back

A sub-agent's return is testimony, not proof. Before closing an objective, look for the actual observable
and check it belongs to the claimed target, identity and run. Keep these apart: empty output, environment
fault, exhausted budget, refuted hypothesis, real negative result. Repeating the same failed mechanism adds
no confidence. Every finding goes through `rt-finding-verifier` and the `rt-finding-gate` skill before it is
reported or submitted anywhere.

## 5. Second opinion (optional, off by default)

A planner outside this session may only ever see a generic scenario: replace hosts, routes, names and
identifiers with placeholders (`app.example.test`, "a PHP app with upload and an admin panel") before asking,
and treat its answer as suggestions to check against the real evidence.

## Closing

1. Objectives all closed or cancelled; findings verified and gated; report recorded.
2. Cleanup, checked by you and not taken on a sub-agent's word: read each agent's `Cleanup` block, then look yourself: leftover processes you or they started (`pgrep -af`), listeners (`ss -ltnp`), containers and VMs, scratch directories, clones, downloaded tools, tunnels, and anything left on targets. Remove what the engagement created; keep evidence, reports and notes.
3. Target-side artefacts listed in the report with removal status; credentials marked for revocation in the console.
4. Tell the operator what Nix pulled in for the engagement so they can decide on garbage collection; do not collect it yourself.
5. `t.done()` clean, then `rt-scope off`.
