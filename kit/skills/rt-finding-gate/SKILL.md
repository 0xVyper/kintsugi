---
name: rt-finding-gate
description: Seven-question assessment of a finding before it is reported or submitted - scope, real impact, whether the proof shows that impact, program severity floor, standalone reproducibility, duplicate likelihood, and title. Use before writing or sending any vulnerability report, bug bounty or VDP submission, advisory, or CVE request, and when a triager pushed back.
---

# Finding gate: seven questions, four separate verdicts

Answer each question with its evidence or policy source and what is still unknown. The answers feed four
verdicts that stay separate. A "no" on eligibility or novelty never erases technical evidence, and a strong
title never substitutes for proof.

1. **Is the asset in scope?** Check the RoE or the program brief: in-scope list, explicit exclusions,
   third-party hosting. Out of scope means no further testing; record what exists and stop.
2. **Is there real-world impact?** Name what an attacker gets, concretely: reads victim X's data, acts as
   X, runs code, reaches an internal network. "Non-default configuration" or "the docs recommend otherwise"
   is an observation, not a vulnerability.
3. **Does the proof demonstrate that impact, not just the vector?**
   - Access control: attacker session reads or changes another identity's data. A 200 is not proof.
   - XSS: attacker script runs in a victim browser context. Reflection in source is not proof.
   - Injection: data or behaviour only reachable through the flaw. A 500 on a quote is not proof.
   - SSRF: a response or effect from something only the server can reach. An outbound fetch or a timing
     difference alone is not proof.
   - Auth bypass: the bypass exposes something sensitive. Reaching a public resource by another route is
     not proof.
   If the proof stops short, the claim shrinks to what was shown. Do not escalate testing to inflate it.
4. **Is it above the program's floor?** Compare with the program's out-of-scope and informational lists and
   cite them. Test environments holding only public data usually rate informational.
5. **Can a stranger reproduce it from the report alone?** Prerequisites, exact requests, expected and
   actual result, a negative control, timestamps, versions. Every claim marked "reproduced" was run by us.
6. **Is it likely a duplicate?** Compare by mechanism, component and impact against prior reports, the
   changelog, public issues and PRs, and hacktivity. On a crowded public program, an easy bug in public code
   is probably already filed; unknown history is "unknown", not "novel".
7. **Does the title state the supported impact in one line?** Class, target, impact. No invented impact.

## Verdicts

| Verdict | Values |
|---|---|
| Technical validity | supported, refuted, unresolved (with the positive and control evidence) |
| Scope and eligibility | eligible, ineligible, unknown (policy source) |
| Novelty | likely new, variant of X, likely duplicate, unknown |
| Report quality | ready, missing: ... |

## Decision

- Submit only when validity is supported, eligibility is eligible, and quality is ready.
- Validity supported but impact below the floor: record it in the console, do not submit. An extra
  Not Applicable costs platform standing; a recorded observation costs nothing.
- Likely duplicate: submit only if the mechanism or fix differs and the report says how.
- Contacting a maintainer directly: lead with the fix and the minimal proof, ask nothing in return.

Record the answers on the finding in the console (`gate` field: q1..q7 with source, plus the four verdicts).
