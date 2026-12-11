# Parts ledger: Chrysalis, current change

One ledger per change (METHOD U10, A28). Earlier changes are in `.lusser/history/`. Counted as added,
not as planned. Documentation is not a part: nothing executes it and no kind fits it. Tests and
fixtures are checks, not parts.

Change: a push carries its proof (C22), and lusser shows measured p beside the assumed one (C23).
Opened 2026-12-11; budget 8 (A33).

| # | Part | Kind | Justification | Proven |
|---|------|------|---------------|--------|
| 1 | repo.commit_identities: schema 2, required, a migration that leaves it for the owner | schema-change | C22 (A29) | no |
| 2 | before_push and before_push_reason in gates.toml, checked when it loads | config | C22 (A30) | no |
| 3 | gates run writes a record of its tree, clean copy before and after, and results | module | C22 | no |
| 4 | release.check_push, hooks/git_pre_push.py and check.py push | module | C22 (A31) | no |
| 5 | lusser check prints measured p per part kind from escapes over every ledger | module | C23 (A32) | no |
