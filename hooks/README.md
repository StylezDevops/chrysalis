# Hooks

Hooks that refuse a known mistake before it lands (METHOD U7). Each one exists because of a mistake
that happened, and the docstring at the top of each file says which one, what the hook refuses and what
it does not catch. Each has a test with block cases and allow cases. They read Claude Code's PreToolUse
payload; `check.py` runs them for any other tool (below).

| Hook | Refuses | Origin |
|---|---|---|
| `block_piped_register.py` | piping a gate or CI script's output, which throws away its exit code; running one without capturing its exit code; pushing or merging while the last run is red | a red build pushed to main on a piped "exit 0" |
| `block_undeclared_npx.py` | `npx`, `npm exec`, `pnpm dlx`, `yarn dlx`, `bunx` on a tool the project has not installed | `npx prettier` downloaded a formatter and reflowed about 240 untouched lines |
| `block_unverified_install.py` | installing a package (npm, pnpm, yarn, bun, pip, uv, poetry, pipx, cargo, go, gem, composer, dotnet) that no manifest declares and `docs/dependencies.md` has no human-approved entry for | agents name packages that do not exist and attackers register them; the npm-slopsquat-guard skill was advice until this made its check a precondition |
| `no-heredoc-file-write.py` | writing a file with a cat/tee heredoc, and Python heredocs containing backslashes | files corrupted by halved backslashes through the Bash tool |
| `block_deferral_markers.py` | an edit that adds TODO, FIXME, HACK, "for now" or a workaround marker to a source file, unless the marker's line cites a register row such as `(R-12)` | 30 "for now" comments in the in-work project hid placeholders that reported success |

One hook asks rather than refuses. It reads the PostToolUse payload and adds context; its test has nudge cases and
quiet cases instead of block and allow.

| Hook | Asks for | Origin |
|---|---|---|
| `review_written_script.py` | a review of each script just written or edited (shell, PowerShell, batch, a script in a hooks, scripts or bin folder, an extensionless `#!` file): re-read it, list the inputs it must and must not match, run it against them, check its failure modes and the project's rules, and say what was fixed | the owner had to ask for a review after nearly every script an agent wrote, and every review found faults the agent had reported as done |

## Without Claude Code

`check.py` builds the payload from plain arguments, runs the hooks and answers with an exit code: 0
allowed, 2 refused (the reason on stderr), 1 when a hook could not answer, which is never read as an
allow. Point any agent's pre-command or post-edit hook, an editor task or a CI step at it:

```
python CHRYSALIS/hooks/check.py command "<shell command>"   # piped gate output, undeclared npx, unverified installs, heredoc writes
python CHRYSALIS/hooks/check.py file PATH [PATH ...]         # deferral markers added since HEAD
python CHRYSALIS/hooks/check.py staged                       # deferral markers in the staged change
python CHRYSALIS/hooks/check.py review PATH [PATH ...]       # the review checklist for each script (always exit 0)
python CHRYSALIS/hooks/check.py --json command "<cmd>"       # {"decision": ..., "hook": ..., "reason": ...}
```

For the [pre-commit](https://pre-commit.com) framework, add to the project's `.pre-commit-config.yaml`:

```yaml
repos:
  - repo: https://github.com/StylezDevops/chrysalis
    rev: <a commit or tag>
    hooks:
      - id: chrysalis-deferral-markers
```

`tests/precommit_real.sh` runs it through pre-commit itself, in CI.

`git_pre_commit.py` applies the deferral-marker rule as a plain git pre-commit hook. It compares each
staged source file with HEAD and refuses the commit if uncited markers were added.
To install it in a project, put this in `.git/hooks/pre-commit` (or in a folder named by
`git config core.hooksPath`):

```sh
#!/bin/sh
exec python "CHRYSALIS/hooks/git_pre_commit.py"
```

`git_pre_push.py` refuses a push (C22) unless every new commit's author and committer address matches
`repo.commit_identities` and every automated gate not marked `before_push = false` last passed, in a
`gates run` from a clean working copy, on the exact tree being pushed. It reads both files from the
commit, not the working copy, and never runs a gate itself. Put this in `.git/hooks/pre-push`:

```sh
#!/bin/sh
exec python "CHRYSALIS/hooks/git_pre_push.py" "$@"
```

`python hooks/check.py push` says the same about HEAD without pushing.

The other 4 hooks guard shell commands an agent runs, so they have no git equivalent; `check.py command` runs them for any agent.

Run the tests:

```
python tests/run_all.py --only hooks
```

## Settings

`block_piped_register.py` matches `ci_local.bat`, `ci_wsl.sh`, `run_gates.bat` and `gate_*.py` by
default. Set `REGISTER_PATTERN` to a regex of your own gate scripts. `block_undeclared_npx.py` looks in
`$CLAUDE_PROJECT_DIR/node_modules/.bin`; list sub-packages in `NPX_GUARD_SUBDIRS` (separated by `;` on
Windows, `:` elsewhere).

## Installing

Chrysalis never edits `.claude/settings.json` for you. Add this to the project's `.claude/settings.json`
(or `~/.claude/settings.json` for every project), replacing `CHRYSALIS` with the repo path:

```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Bash|PowerShell",
        "hooks": [
          {"type": "command", "command": "python \"CHRYSALIS/hooks/block_piped_register.py\"", "timeout": 10},
          {"type": "command", "command": "python \"CHRYSALIS/hooks/block_undeclared_npx.py\"", "timeout": 10},
          {"type": "command", "command": "python \"CHRYSALIS/hooks/no-heredoc-file-write.py\"", "timeout": 10}
        ]
      },
      {
        "matcher": "Write|Edit|MultiEdit|NotebookEdit|mcp__serena__.*",
        "hooks": [
          {"type": "command", "command": "python \"CHRYSALIS/hooks/block_deferral_markers.py\"", "timeout": 10},
          {"type": "command", "command": "python \"CHRYSALIS/hooks/block_piped_register.py\"", "timeout": 10}
        ]
      }
    ],
    "PostToolUse": [
      {
        "matcher": "Bash|PowerShell",
        "hooks": [
          {"type": "command", "command": "python \"CHRYSALIS/hooks/block_piped_register.py\"", "timeout": 10}
        ]
      }
    ],
    "Stop": [
      {
        "hooks": [
          {"type": "command", "command": "python \"CHRYSALIS/hooks/block_piped_register.py\"", "timeout": 10}
        ]
      }
    ],
    "PostToolUse": [
      {
        "matcher": "Write|Edit|MultiEdit",
        "hooks": [
          {"type": "command", "command": "python \"CHRYSALIS/hooks/review_written_script.py\"", "timeout": 10}
        ]
      }
    ],
    "PostToolUse": [
      {
        "matcher": "Bash|PowerShell",
        "hooks": [
          {"type": "command", "command": "python \"CHRYSALIS/hooks/block_piped_register.py\"", "timeout": 10}
        ]
      }
    ],
    "Stop": [
      {
        "hooks": [
          {"type": "command", "command": "python \"CHRYSALIS/hooks/block_piped_register.py\"", "timeout": 10}
        ]
      }
    ]
  }
}
```

`block_piped_register.py` is registered on three events and works out which from the payload. On
PostToolUse it reads the `EXIT:` line a register run printed and records a red one in
`.claude/state/gate_status.json`; on PreToolUse it then refuses `git push` and `gh pr merge` until a
rerun exits 0; on Stop it refuses to end a turn on a red run that has been neither fixed nor raised with
the owner. Registered on PreToolUse alone it still refuses pipes and uncaptured runs, but never sees a
result, so nothing is ever red. It imports `register_commands.py` from its own folder; copy both.

Each hook reads the tool call as JSON on stdin and prints a `deny` decision, or nothing. A payload it
cannot read is let through rather than blocked. That is a deliberate exception to U17: a hook that
refused every call it could not parse would stop all work, not just the mistake it targets.
