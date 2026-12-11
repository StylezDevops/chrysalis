#!/usr/bin/env python3
"""Gate guard: a register's exit code may not be thrown away, may not go unread, and a red one decides
what the agent is allowed to do next.

WHY THIS EXISTS. A shell pipeline reports the exit status of the LAST command in it. So

    wsl -e bash tools/ci_wsl.sh 2>&1 | tail -12

exits 0 when `tail` succeeds, which it always does, and the register's own `exit 1` is thrown away.
On 2026-09-22 the Linux register failed to BUILD, the harness reported "exited with code 0", and the
work was pushed to main on the strength of it. The tree on main did not compile under clang.

The first version of this hook stopped the status being THROWN AWAY. It said itself that it could not
make anybody READ it. This version does, and then goes one further: once the number is read, a red
one has to be graded, and the grade decides whether the agent fixes it or the owner is asked.

ONE SCRIPT, THREE EVENTS. Register it on PreToolUse, PostToolUse and Stop. It works out which from
`hook_event_name`.

  PreToolUse   Refuses a piped or process-substituted register (as before).
               Refuses a register whose exit code is not captured in the very next statement:
                   ci_wsl.sh > out.txt 2>&1; echo "EXIT: $?"
               Refuses `git push` / `gh pr merge` while the last register run is red.
               Refuses the agent editing or deleting the state file.

  PostToolUse  Reads the EXIT line the capture printed. 0 is green and clears the state. Anything
               else, or no EXIT line at all, is red: the state is recorded and the agent is handed
               the code and the grading rules and must open its next message with the grade.

  Stop         Refuses to let a turn end on a red gate that has been neither fixed nor raised with
               the owner. Once, so it cannot loop.

THE GRADES, in short. G1 mechanical, fix it. G2 a real error with one obvious fix inside the work
already in hand, fix it and say so. G3 anything that touches what the software is FOR, ask. The test
under all of it: if the quickest way to green is to make the CHECK agree with the CODE, rather than
the code agree with the check, that is against intent and it is the owner's call. The full wording is
TRIAGE in piped_register_text.py, beside this file, because that is the text the agent actually reads.
The two files travel together.

WHAT IT DOES NOT CATCH, said here rather than discovered later.
  - A register reached through a variable or a wrapper script is not seen, same as before.
  - It forces the agent to STATE a grade; it cannot make the grade honest. A G3 called G1 gets fixed
    without asking. The push block is the backstop: whatever the grade, red does not reach main.
  - The owner clears a red they have decided to live with by deleting the state file. The agent is
    refused that through its own tools, but a determined script could still reach it.
"""

import json
import os
import re
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

SHELL_TOOLS = {"Bash", "PowerShell"}
FILE_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}

# The registers and the gate scripts. `gate_*.py` is included because those print a verdict line and
# an exit code too, and `| Select-String "PASS"` on one has exactly the same hole.
# Set REGISTER_PATTERN to a regex of your own gate scripts to reuse this, for example
# `(ci\.sh|run_tests\.ps1)`.
REGISTER = re.compile(
    os.environ.get("REGISTER_PATTERN")
    or r"(ci_local\.bat|ci_wsl\.(?:sh|py)|run_gates\.bat|gate_[a-z_]+\.py)",
    re.IGNORECASE,
)

# Red runs in a row before the grade is G3 regardless. Two fixes that did not hold means the third
# guess belongs to the owner.
ESCALATE_AFTER = int(os.environ.get("GATE_ESCALATE_AFTER", "3"))

ESCALATION_MARK = "OWNER DECISION NEEDED"
STATE_NAME = "gate_status.json"

# A statement ends at `;`, `&&`, `||` or a newline. Anything past one of those is a DIFFERENT
# command whose pipe has nothing to do with the register's exit code.
STATEMENT_END = re.compile(r";|&&|\|\||\n")

# The capture that must follow a register, and the line it prints.
CAPTURE_BASH = re.compile(r"EXIT:\s*\$\?")
CAPTURE_PS = re.compile(r"EXIT:\s*\$LASTEXITCODE", re.IGNORECASE)
EXIT_LINE = re.compile(r"^\s*EXIT:\s*(-?\d+)\s*$", re.MULTILINE)

PUSH = re.compile(r"\bgit\s+push\b|\bgh\s+pr\s+merge\b", re.IGNORECASE)

# ── COMMANDS THAT READ A FILE RATHER THAN RUNNING IT ─────────────────────────────────────────────
#
# THIS LIST IS THE FIX FOR A FALSE POSITIVE THAT FIRED THREE TIMES IN ONE SESSION, on
#
#     grep -n "check_hooks" tools/ci_local.bat | head -3
#
# which is a READ. A guard that refuses correct work is one somebody routes around.
#
# The rule is narrow on purpose: a register is INVOKED when its name is not the argument of one of
# these. Anything else -- `python`, `bash`, `wsl`, `cmd /c`, `&`, `call`, or the bare path -- is
# still treated as an invocation, so the guard fails toward denying.
READERS = {
    "grep", "rg", "egrep", "fgrep", "cat", "sed", "awk", "head", "tail", "less", "more",
    "ls", "dir", "find", "wc", "file", "stat", "diff", "git", "type", "cut", "sort", "uniq",
    "select-string", "get-content", "get-childitem", "get-item", "measure-object", "resolve-path",
}

# A leading `VAR=value` or a redirection is not the command.
LEADING_NOISE = re.compile(r"^(?:[A-Za-z_][A-Za-z0-9_]*=\S*\s+|[<>]\S*\s+|\d?[<>]&?\d?\s+)*")


# ── WHAT THE AGENT IS TOLD ──────────────────────────────────────────────────────────────────────
#
# The wording lives in piped_register_text.py, beside this file (R-35).

from piped_register_text import (  # noqa: E402
    CAPTURE_REASON,
    PIPE_REASON,
    PUSH_REASON,
    STATE_REASON,
    STOP_REASON,
    TRIAGE,
)


# ── PARSING ──────────────────────────────────────────────────────────────────────────────────────


@dataclass
class Invocation:
    name: str
    statement: str  # from the register's name to the end of its statement, quotes masked
    separator: str  # what ended the statement: ";", "\n", "&&", "||", or "" at end of command
    following: str  # the next statement, ORIGINAL text, so a quoted `"EXIT: $?"` is still visible


def leading_command(segment: str) -> str:
    """The first real word of a statement, lowercased and basename'd, or "" if there is not one."""
    text = LEADING_NOISE.sub("", segment.strip())
    if not text:
        return ""

    word = text.split()[0].strip("\"'&")
    word = word.replace("\\", "/").rsplit("/", 1)[-1]

    return word.lower()


def mask_quoted(command: str) -> str:
    """Blank out quoted spans, KEEPING LENGTH, so offsets into the original still line up.

    Stripping them instead was the first draft's second bug. `& python "tools\\gate_format.py" --fix
    | Select-String "x"` matches the register INSIDE the quoted path, so the remainder begins with
    that path's CLOSING quote; a strip pairs it with the next quote and eats the pipe between them.
    """
    out = []
    quote = ""

    for ch in command:
        if quote:
            out.append(" ")
            if ch == quote:
                quote = ""
        elif ch in "'\"":
            quote = ch
            out.append(" ")
        else:
            out.append(ch)

    return "".join(out)


def invocations(command: str) -> list:
    """Every place a register is RUN in this command, as opposed to read.

    The NAME is found in the original, because the path is often quoted and masking would hide it.
    Pipes and statement ends are looked for in the masked copy, because a `|` or `;` inside an
    argument is not one. Positions line up because masking preserves length.
    """
    masked = mask_quoted(command)
    found = []

    for match in REGISTER.finditer(command):
        before = masked[: match.start()]
        starts = list(STATEMENT_END.finditer(before))
        segment = before[starts[-1].end() :] if starts else before

        if leading_command(segment) in READERS:
            continue

        end = STATEMENT_END.search(masked, match.end())
        statement = masked[match.end() : end.start()] if end else masked[match.end() :]

        following = ""
        if end:
            nxt = STATEMENT_END.search(masked, end.end())
            following = command[end.end() : nxt.start() if nxt else len(command)]

        found.append(
            Invocation(
                name=match.group(0),
                statement=statement,
                separator=end.group(0) if end else "",
                following=following,
            )
        )

    return found


def response_text(response) -> str:
    """Whatever the tool printed, from whatever shape the harness hands it over in."""
    if isinstance(response, str):
        return response
    if isinstance(response, dict):
        return "\n".join(v for v in response.values() if isinstance(v, str))
    if isinstance(response, list):
        return "\n".join(response_text(item) for item in response)
    return ""


def recent_assistant_text(transcript_path) -> str:
    """The agent's own words since the owner last spoke, from the transcript."""
    try:
        lines = Path(transcript_path).read_text(encoding="utf-8", errors="replace").splitlines()
    except (OSError, TypeError, ValueError):
        return ""

    parts = []
    for raw in reversed(lines[-400:]):
        try:
            entry = json.loads(raw)
        except ValueError:
            continue

        content = (entry.get("message") or {}).get("content")
        kind = entry.get("type")

        if kind == "user":
            # A tool result arrives as a "user" entry too. Only a real message from the owner ends
            # the search.
            if isinstance(content, str) or (
                isinstance(content, list)
                and any(isinstance(b, dict) and b.get("type") == "text" for b in content)
            ):
                break
            continue

        if kind == "assistant":
            if isinstance(content, str):
                parts.append(content)
            elif isinstance(content, list):
                parts += [b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text"]

    return "\n".join(parts)


# ── STATE ────────────────────────────────────────────────────────────────────────────────────────


def state_path(payload: dict) -> Path:
    root = os.environ.get("CLAUDE_PROJECT_DIR") or payload.get("cwd") or os.getcwd()
    return Path(root) / ".claude" / "state" / STATE_NAME


def load_state(payload: dict) -> dict:
    try:
        return json.loads(state_path(payload).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_state(payload: dict, state: dict) -> None:
    path = state_path(payload)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=2), encoding="utf-8")


def clear_state(payload: dict) -> None:
    try:
        state_path(payload).unlink()
    except OSError:
        pass


def deny(reason: str) -> dict:
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }
    }


# ── EVENTS ───────────────────────────────────────────────────────────────────────────────────────


def pre_tool(payload: dict):
    tool = payload.get("tool_name")
    tool_input = payload.get("tool_input") or {}

    if tool in FILE_TOOLS:
        target = str(tool_input.get("file_path") or tool_input.get("notebook_path") or "")
        if target.replace("\\", "/").endswith(f".claude/state/{STATE_NAME}"):
            return deny(STATE_REASON)
        return None

    if tool not in SHELL_TOOLS:
        return None

    command = tool_input.get("command")
    if not isinstance(command, str):
        return None

    masked = mask_quoted(command)

    if STATE_NAME in command and leading_command(masked) not in READERS:
        return deny(STATE_REASON)

    state = load_state(payload)
    if state.get("status") == "red" and PUSH.search(masked):
        return deny(
            PUSH_REASON.format(
                register=state.get("register", "?"),
                code=state.get("exit", "?"),
                when=state.get("updated", "?"),
                state=STATE_NAME,
            )
        )

    runs = invocations(command)

    # PROCESS SUBSTITUTION loses the status the same way and has no `|` in it at all:
    # `tail -5 <(wsl -e bash tools/ci_wsl.sh)` reports tail's code. Checked on the bare NAME, not on
    # invocations, because the reader exemption would otherwise wave `tail` through.
    if any("|" in run.statement for run in runs) or ("<(" in masked and REGISTER.search(command)):
        return deny(PIPE_REASON)

    capture = CAPTURE_PS if tool == "PowerShell" else CAPTURE_BASH
    for run in runs:
        if run.separator not in (";", "\n") or not capture.search(run.following):
            return deny(CAPTURE_REASON)

    return None


def post_tool(payload: dict):
    if payload.get("tool_name") not in SHELL_TOOLS:
        return None

    command = (payload.get("tool_input") or {}).get("command")
    if not isinstance(command, str):
        return None

    runs = invocations(command)
    if not runs:
        return None

    register = ", ".join(dict.fromkeys(run.name for run in runs))
    codes = [int(c) for c in EXIT_LINE.findall(response_text(payload.get("tool_response")))]

    # The LAST n EXIT lines, one per register, in case the register's own output happens to print
    # one. Fewer than n means a run did not finish or was not captured, and that fails toward red.
    codes = codes[-len(runs) :]
    missing = len(codes) < len(runs)
    worst = next((c for c in codes if c != 0), None)

    if not missing and worst is None:
        clear_state(payload)
        return {
            "hookSpecificOutput": {
                "hookEventName": "PostToolUse",
                "additionalContext": f"GATE {register}: EXIT 0. Green. Any earlier red is cleared.",
            }
        }

    previous = load_state(payload)
    streak = int(previous.get("red_streak", 0)) + 1
    code = "NONE" if worst is None else worst

    save_state(
        payload,
        {
            "status": "red",
            "register": register,
            "exit": code,
            "red_streak": streak,
            "escalated": False,
            "updated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        },
    )

    missing_note = (
        "\nNo EXIT line came back for every register run. It did not finish, was interrupted, or the\n"
        "capture was wrong. That is red until a rerun prints EXIT 0.\n"
        if missing
        else ""
    )
    streak_note = (
        f"\nThis is red run {streak} in a row. The grade is G3, whatever the cause looks like.\n"
        if streak >= ESCALATE_AFTER
        else ""
    )

    return {
        "decision": "block",
        "reason": TRIAGE.format(
            register=register,
            code=code,
            missing=missing_note,
            streak_note=streak_note,
            limit=ESCALATE_AFTER,
            mark=ESCALATION_MARK,
        ),
    }


def stop(payload: dict):
    state = load_state(payload)
    if state.get("status") != "red" or state.get("escalated"):
        return None

    if ESCALATION_MARK in recent_assistant_text(payload.get("transcript_path")):
        # Raised with the owner. The streak restarts, so their answer gets fresh attempts, but the
        # gate stays red and push stays refused until a rerun is green.
        state["escalated"] = True
        state["red_streak"] = 0
        save_state(payload, state)
        return None

    if payload.get("stop_hook_active"):
        return None

    return {
        "decision": "block",
        "reason": STOP_REASON.format(
            register=state.get("register", "?"),
            code=state.get("exit", "?"),
            mark=ESCALATION_MARK,
        ),
    }


HANDLERS = {"PreToolUse": pre_tool, "PostToolUse": post_tool, "Stop": stop}


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return 0

    # R-34: no event name is a PreToolUse caller (hooks/check.py, a setup wired before this hook
    # handled three events). Reading it as "no event" waved every piped register through.
    handler = HANDLERS.get(payload.get("hook_event_name") or "PreToolUse")
    if handler is None:
        return 0

    try:
        result = handler(payload)
    except Exception as exc:  # a broken guard should say so, loudly, not silently pass everything
        print(f"gate_guard: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    if result:
        json.dump(result, sys.stdout)

    return 0


if __name__ == "__main__":
    sys.exit(main())