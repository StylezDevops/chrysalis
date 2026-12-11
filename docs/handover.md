# Chrysalis: handover

Rewritten at the end of every session (U12). Read it first.

## The loop

1. `python scripts/chrysalis.py classify` to see the change's class and what it asks for.
2. A defect: register row, regression test shown red, fix, row CLOSED with its numbers (U3).
3. `python tests/run_all.py`, then `python tests/run_all.py --sweep`; every injection must be SEEN.
4. `python scripts/chrysalis.py gates run` and `gates run --controls`; every control red.
5. `python scripts/chrysalis.py doctor --repo . --release` passes (gate D1).
6. A part-budget change or an ambiguity resolution is written only after a human gives it.

## Tools this session (2026-12-11)

- Reading code by symbol: none available; files read whole or in ranges, searched first.
- Trimming command output: none available; long output redirected to a file, its exit code read, then
  its tail.
- Searching: the agent's built-in file and content search.
- Editing: the agent's built-in edit and write tools.

## Where it stopped (2026-12-11), merged to main

- C21 (A26): tools named by job, never by product. U12, the handover and AGENTS templates and
  `chrysalis-init` say so; the deferral-marker hook judges any edit tool by its input's shape;
  `tests/test_tooling.py` fails if a rule, template or hook names a product tool.
- R-33 to R-36 closed: the three-event piped-register hook (61d7e0a) had a test calling a removed
  function, let every command through `check.py`, and was over 500 lines; the deep-tree test broke on
  Windows without long paths; `lusser check` printed `, ` for an uncovered clause. Merging main on
  GitHub dropped these rows; they were restored and renumbered (see the note under the register).
- C22 (A29 to A31): `hooks/git_pre_push.py` refuses a push by an identity outside
  `repo.commit_identities`, or of a tree whose gates did not last pass from a clean copy. Install it
  per `hooks/README.md`; I1 and V1 are `before_push = false`. C23 (A32): `lusser check` prints
  measured p per part kind beside the assumed p.
- A28: the cumulative ledger (71 parts, 2.6%) is closed in `.lusser/history/`; each change now has its
  own ledger and budget (U10). This change: 6 parts of 7.
- audio-plugin-audit, npm-slopsquat-guard and client-delivery moved out of the repo to
  `agent-skills`, a folder beside this checkout (a local git repo, nothing committed). The worktree procedure
  moved from METHOD.md to `docs/worktrees.md` to keep METHOD.md under its size limit.

## Open

- The commit, and closing this change's ledger into `.lusser/history/` once it lands.
- client-delivery's own `.lusser/` fails until its clauses have checks by people or real data; its R7
  and R9 record defects in lusser files where a Chrysalis project uses the register (U8).
- Gate A1 was renewed by the owner on 2026-11-28; nothing new waits on it.

## Closed 2026-11-28

- R-12: `scripts/chrysalis.py` (1,341 lines) split into 14 modules by responsibility, and
  `tests/test_chrysalis.py` (768) into 3 files. `chrysalis.py check` (gate F1) now fails on any Python
  file over 500 lines; the largest is now `tests/test_governance.py`.
- R-13: `gates run --controls` counted any non-zero exit as a control going red. Every automated
  gate now declares `control_expect`, the finding its own detector prints for the planted defect, and
  a control counts only when it fails and its output matches.
- R-14 to R-18 from a source-level review: worktree finish refuses a build folder inside the repo,
  worktree or git directory; gate ids required and file-name safe; `--only` must select real automated
  gates; apply refuses any target that resolves outside the repo; sensitive risk flags need
  `change.critical_paths`, and doctor fails a stale entry.
- The same review: the generated workflow follows `ci.remote` and runs the project's gates and
  controls; generated files say `${CHRYSALIS_HOME}`, which the gate runner sets and expands; the
  framework pin is a full commit or apply refuses; every action is pinned to a SHA.
- `hooks/block_unverified_install.py`: an install of a package no manifest declares needs a
  human-approved entry in `docs/dependencies.md`.

- R-19 to R-26: gate timeouts are the gate's own failure and the run goes on; a symlinked build folder
  is refused; the install guard reads nested shells and parses manifests by format; the simulation's
  NetworkPolicy proof needs the admitted probe to work, a refused connection, and the policy shown as
  the cause; register test paths stay inside the repo; a malformed gates file is refused; an
  interrupted worktree finish can be completed.
- R-27 to R-32 (A25, budget 64): the simulation's findings need their own evidence. The planted
  migration's first run must apply and its second fail with SQLSTATE 42P07 or 42710; a broken release
  needs the rollout timeout and a container failing now (not a past restart), and undo must restore the pod template; the plan must be
  exactly the one create; containers are named and labelled per run and only labelled ones removed; the
  policy put back after the positive control is asserted. `tests/test_infra_sim.py` tests each without
  Docker.
- C19: `schema_version`, four problem kinds, `config migrate`, and `check` failing on a missing
  migration. C20: `PACKS.md` (K11 infrastructure, K12 migrations), `tests/infra_sim.py` (gate I1,
  its own CI job), the infra-change record, and gate examples for Go, Rust, Java, .NET and IaC.
- `chrysalis.py risk`: declared risks, their paths and coverage, recent commits by class.

## Deferred, as decided on 2026-11-28

- The architecture refactor (typed policy model, CLI only doing I/O), as a refactor of its own (U15).
- From the simulation review (A25): egress, SSRF containment and IPv6 policy cases as planted defects
  of their own, and requiring checkov's exit code on the good fixtures.

## How changes land now

`main` requires the 6 CI checks. Push work to a branch, let CI pass on it, then merge or fast-forward
`main` to that commit; a direct push of an unchecked commit to `main` is refused.
