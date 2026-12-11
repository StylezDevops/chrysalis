# A push carries its proof

This page explains two checks added on 2026-12-11: what a push must show before it leaves the machine
(clause C22), and how lusser compares its assumed part reliability with the one it measures (C23). It
covers why each exists, how each works, how to install and adjust it, and what it does not do.

## Why

Chrysalis rests on one idea: the agent does not mark its own homework. Gates, controls and the
register make every claim checkable, but until now nothing tied those checks to the moment work leaves
the machine. A commit could be pushed with no gate run at all, after a gate run on a different tree, or
under an identity nobody chose: a work address on a personal project, say, or a name the project must
not carry (C14). Both have happened in this repository: a push that turned gate F1 red on main (R-34),
and commits made under the wrong address that had to be re-authored before they could go up.

Other fields that cannot afford a silent failure release a batch only with the record that proves that
batch passed. That record has to be for that exact batch, kept by the process rather than recalled by
the person releasing it. C22 applies the same rule to a push. The proof is a gate run on the exact
tree being pushed, and the commit's people are on a list the owner wrote.

C23 deals with a different gap. lusser's `p^n` figure uses an assumed per-part reliability (0.95). An
assumption is a claim (U13), so lusser now also prints the value measured from this project's own
escapes, part kind by part kind, beside the assumed one.

## How the push check works

1. **Each gate run leaves a record.** `chrysalis.py gates run` writes `record.json` beside its logs
   in `.chrysalis/gates/run-*/`. The record holds:
   - the tree it ran on (`HEAD^{tree}`);
   - whether the working copy matched that tree before the run and after it;
   - each gate's result: pass, fail or timeout.

   A `--controls` run writes no record, because a control proves a gate can fail, not that the code
   passes.
2. **The hook reads the commit, not the working copy.** git runs `hooks/git_pre_push.py` before a
   push and passes it each ref being pushed. For each one, `scripts/release.py` reads
   `config_project.json` and `gates.toml` from the commit itself. Editing either file in the working
   copy cannot let a push through.
3. **Identities.** Every commit the remote does not yet have is checked. Its author address and its
   committer address must each match an entry in `repo.commit_identities`. An entry is an address,
   or a pattern such as `*@users.noreply.github.com`; case is ignored.
4. **Gates.** Every automated gate must have passed, in its latest clean run, on the tree being
   pushed. A run counts as clean when the working copy matched that tree both before and after it.
   A gate can be left out of this check only with `before_push = false` and a reason (see below). A
   run on another tree, from a changed working copy, or older than a later failure does not count.
5. **Fail closed.** Anything the hook cannot read is a reason to refuse (U17). That covers a commit
   with no config, a `gates.toml` that does not parse, and commits it cannot list. The hook never runs
   a gate itself: a push is not the moment to wait an hour.

When it refuses, it lists every reason, each with what to do about it. Usually that is: commit, run
`chrysalis.py gates run`, push again. Deleting a remote branch carries no commits and is not checked.

## Using it

Install it in a project by putting this in `.git/hooks/pre-push`, or in the folder named by
`git config core.hooksPath`:

```sh
#!/bin/sh
exec python "CHRYSALIS/hooks/git_pre_push.py" "$@"
```

`python CHRYSALIS/hooks/check.py push` gives the same answer about HEAD without pushing.

`config_project.json` names who may appear on a pushed commit:

```json
"repo": {
  "existing": true,
  "default_branch": "main",
  "commit_identities": ["your.name@example.com", "*@users.noreply.github.com"]
}
```

`commit_identities` became required in config schema 2. `chrysalis.py config migrate --write` moves a
schema 1 config up, but it will not guess the list: it stops and asks for it, because only the owner
knows which addresses belong.

A gate that cannot run on every machine opts out in `gates.toml`, and must say why:

```toml
before_push = false
before_push_reason = "needs Docker and up to 40 minutes; run before a release, not every push"
```

This repository opts out I1 (it needs Docker) and V1 (it needs local copies of the source projects).
The other seven gates must pass before a push.

## What it does not do

- **It is a local hook.** `git push --no-verify` skips it, and a clone that never installed it never
  runs it. It stops the honest mistake, not someone set on getting round it. To enforce on the server
  as well, protect the branch and require CI, which runs the same gates.
- **The records are local and unsigned.** They live under `.chrysalis/`, which is not committed. The
  hook trusts a record on this machine; a record cannot travel with the push. That is the next step,
  and it is not built.
- **Identity is what git says.** Author and committer addresses are whatever the committer set. The
  list stops a wrong address by mistake; it does not prove who typed the commit. Signed commits are
  the stronger form.

## Measured p in lusser

lusser's verdict, `p^n` at an assumed p of 0.95, is unchanged. Below it, `lusser check` now prints the
reliability measured per part kind:

```
measured p by kind (escapes.md over 82 parts in 3 ledgers; the verdict uses the assumed p):
   module: 0.750 (1 of 4 escaped)
```

- **Where the numbers come from.** The parts are counted from `.lusser/parts.md` and every closed
  ledger in `.lusser/history/`. Escapes are counted from the `Parts:` line of each entry in
  `.lusser/escapes.md`, which names each escaped part by number and kind, for example
  `- Parts: #2 module, #5 rework`.
- **No escapes.** With none recorded, lusser says so ("no escapes recorded over 82 parts") rather
  than printing a perfect score.
- **Unknown kinds.** An escape whose line names no known kind is reported as a warning.

The measured figure stands beside the assumed one rather than replacing it, so a project with few parts
is not judged by a sample too small to mean much (decision A32). As escapes are recorded, the gap
between the two numbers shows whether 0.95 was optimistic for a given kind of part.

## Where the decisions are

C22 and C23 are in `.lusser/spec.md`, with decisions A29 to A33 as the owner gave them. The tests are
in `tests/test_release.py` and `tests/test_lusser.py`. One of the release tests pushes through the
installed hook with git itself, to a bare remote.

The sabotage sweep arms two deliberate defects, and the tests catch both by name:
- `push-ignores-tree`: a run on any tree counts;
- `push-ignores-identity`: any address passes.
