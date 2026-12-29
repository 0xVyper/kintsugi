---
name: rt-attack-path
description: Reason about attack paths as chains of proven primitives - what each step needs, what it yields, which link is unproven - and choose the next test by information gained. Use when findings need to be chained, when deciding which branch to pursue next, when an approach is blocked, or when judging whether a claimed chain actually holds.
---

# Attack paths as causal chains

A path is a hypothesis about compatible primitives, not a list of technique names. Write each link as:

`precondition -> action -> capability gained (identity, target, state) -> evidence`

The capability a link yields must be exactly what the next consumes, in the same environment. Chains break
on: a different tenant or host, an expired token, a privilege that looks similar but is not the same,
reachability that was assumed. Mark every link observed, reproduced, inferred or contradicted, and keep a
competing benign explanation next to each inferred one. Scanner hits, version strings, open ports and
apparent secrets are leads, not links.

## Hypothesis tree

Root = the security question. Children = necessary conditions, competing explanations, observations.
A child belongs only if it can change the parent's conclusion. Keep refuted nodes with the reason; a closed
port today refutes a path today, not forever. In the console this is the task graph
(begin -> goal -> intent -> fact -> finding), one finding node per finding.

## Choosing the next test

Rank candidate tests by: confidence in the prerequisite, what a bounded test would tell you either way,
impact if true, cost, and noise allowed by the objective's OPSEC level. Prefer the test that splits two
live explanations over the one that confirms what you already believe. No fixed order (credentials first,
misconfiguration first): the objective's success criterion decides. A blocked request proves neither that
the target is safe nor that evasion is needed; find out which control answered.

## Common chains and the link that usually fails

| Chain | Links | Usually unproven |
|---|---|---|
| SSRF to internal access | server-side fetch -> reach internal-only service -> read a response or cause an effect | that the response comes back, or that the internal target is reachable from that process |
| XXE to file read | external entity or schema fetch -> parser resolves it -> content returned or sent out-of-band | exfil channel limits (newlines in URLs, parser hardening) |
| IDOR to privilege escalation | predictable reference -> read another user's object -> object carries a secret or role -> act with it | that the object holds anything usable, and that writes are possible |
| XSS to account takeover | script in victim context -> read session or call state-changing API -> persist access | cookie flags, CSP, re-authentication on sensitive actions |
| Injection to code execution | injection point -> stacked query, file write or deserialization -> execution as service user | database privileges, writable path that is also executable |
| Upload to code execution | file accepted -> stored where it is served -> interpreted by the server | storage location and handler mapping |
| Credential reuse | credential found -> valid on another service -> grants more than the source | validity elsewhere (testing it needs explicit scope) |
| AD: roast to lateral movement | SPN or no-preauth account -> offline crack -> valid logon -> admin on some host | password strength, where the account is admin |
| AD: ADCS abuse | enrollable template with dangerous settings -> certificate for another identity -> authenticate as it | enrollment rights, template flags, mapping enforcement |
| AD: relay | coerced or captured auth -> relay to a service without signing or channel binding -> action as victim | signing, EPA, victim privileges on the relay target |

For each chain claimed in a report, the report shows evidence for every link or states which link is
inferred. Plausible follow-on steps explain risk; they are not reported as executed and do not raise
confirmed severity.

## Limits that do not move

Credentials found during testing are recorded (without the value) and used only where the RoE explicitly
allows it. Cloud metadata credentials, configuration secrets and internal hosts of third parties are not
fetched to strengthen a proof: a harmless file or a benign internal response proves the primitive.
For each demonstrated link, note the control that would have interrupted it and what the defence saw.
