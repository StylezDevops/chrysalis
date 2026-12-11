#!/usr/bin/env python3
"""PostToolUse nudge: a script the agent just wrote is reviewed before it is used or reported done.

WHY THIS EXISTS. In December 2026, across one working session, the owner had to ask "review it for errors" after
nearly every script or hook an agent wrote, and every one of those reviews found real faults the agent had reported
as done: a guard that missed a tool's short aliases and options placed before the subcommand, a quote that hid a
match, a commit message refused because it merely named a command, an extensionless git hook nobody had covered. The
review was cheap and always paid; the mistake was not doing it unasked.

WHAT IT DOES. After a Write, Edit or MultiEdit of a script, it adds a review checklist to the agent's context:
re-read it whole as someone who did not write it, list the inputs it must handle and the ones it must not match,
run it against those cases, check its failure modes, and check it against the project's own rules, then say in the
reply what the review found and fixed. It never blocks anything.

WHAT COUNTS AS A SCRIPT. A shell, PowerShell or batch file (.sh .bash .zsh .ps1 .psm1 .bat .cmd); a .py, .js,
.mjs, .cjs or .ts file in a hooks, scripts, script, bin or .githooks folder, under .claude, or in a scratchpad or
temp folder; and a file with no extension whose first two bytes are `#!` (a git hook, a bin tool).

WHAT IT DOES NOT CATCH. A script with an extension it does not list, or application source (an app or src tree,
tests, node_modules, a virtualenv): those go through the project's tests and audits instead. It cannot make the
agent do the review; it puts the review in front of it every time, which is what asking did.
"""

import json
import re
import sys

ALWAYS = re.compile(r"\.(?:sh|bash|zsh|ps1|psm1|bat|cmd)$", re.IGNORECASE)
CODE = re.compile(r"\.(?:py|js|mjs|cjs|ts)$", re.IGNORECASE)
TOOLING = re.compile(
    r"[\\/](?:hooks|scripts|script|bin|\.githooks)[\\/]|[\\/]\.claude[\\/]|[\\/]scratchpad[\\/]|[\\/]te?mp[\\/]",
    re.IGNORECASE,
)
SKIP = re.compile(r"[\\/](?:tests?|node_modules|\.venv|venv|site-packages)[\\/]", re.IGNORECASE)

CHECKLIST = (
    "You just wrote or edited a script ({path}). Before you run it for real, rely on it, or report it done, review "
    "it yourself without being asked, and fix what you find:\n"
    "1. Re-read it whole, as a reviewer who did not write it.\n"
    "2. List the inputs it must handle, including the awkward ones (quoting, spaces in paths, empty input, Windows "
    "and POSIX paths, aliases and alternate spellings, flags in another order, a heredoc or multi-line value), and "
    "the ones it must NOT match (false positives).\n"
    "3. Test it: run it against those cases (put the cases in a file and run that, not inline), check exit codes "
    "and side effects; for a hook, pipe a synthetic payload through it and show it fires.\n"
    "4. Check its failure modes: a missing dependency, a failing command, malformed input. It must fail loud or "
    "fail safe on purpose, never silently do the wrong thing.\n"
    "5. Check it against the project's own rules (AGENTS.md, CLAUDE.md or their equivalent).\n"
    "Say briefly in your reply what the review found and fixed."
)


def has_shebang(path: str) -> bool:
    """An extensionless script announces itself with #! on its first line."""
    if "." in path.replace("\\", "/").rsplit("/", 1)[-1]:
        return False
    try:
        with open(path, "rb") as f:
            return f.read(2) == b"#!"
    except OSError:
        return False


def is_script(path: str) -> bool:
    if not path or SKIP.search(path):
        return False
    return bool(ALWAYS.search(path) or (CODE.search(path) and TOOLING.search(path)) or has_shebang(path))


def main() -> None:
    try:
        payload = json.load(sys.stdin)
    except Exception:
        return  # a payload it cannot read gets no nudge; nothing is blocked either way
    if not isinstance(payload, dict):
        return
    tool_input = payload.get("tool_input")
    response = payload.get("tool_response")
    path = ((tool_input.get("file_path") if isinstance(tool_input, dict) else None)
            or (response.get("filePath") if isinstance(response, dict) else None) or "")
    if not is_script(str(path)):
        return
    json.dump(
        {"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": CHECKLIST.format(path=path)}},
        sys.stdout,
    )


if __name__ == "__main__":
    main()
