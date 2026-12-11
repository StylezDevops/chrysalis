# Parts ledger: Chrysalis, tools named by job (closed 2026-12-11, commit 8262eb5)

One ledger per change (METHOD U10, A28). Earlier changes are in `.lusser/history/`. Counted as added,
not as planned. Documentation is not a part: nothing executes it and no kind fits it. Tests and
fixtures are checks, not parts.

Change: tools named by job (C21, A26), and the faults found while placing the client-delivery skill
(R-33 to R-37). Opened 2026-12-11.

| # | Part | Kind | Justification | Proven |
|---|------|------|---------------|--------|
| 1 | tools named by job: U12 text, handover and AGENTS templates, chrysalis-init, deferral hook judged by input shape | module | C21 (A26) | no |
| 2 | fix R-33: the piped-register hook test drives the three-event hook | rework | C10 | no |
| 3 | fix R-34: check.py sends the event, and the hook reads none as PreToolUse | rework | C18, U17 | no |
| 4 | fix R-35: the piped-register wording moved to hooks/piped_register_text.py | rework | U9 line limit | no |
| 5 | fix R-36: the deep-tree boundary test fits a default Windows path | rework | C6 | no |
| 6 | fix R-37: lusser check prints "nothing" for an uncovered clause | rework | U13 | no |
