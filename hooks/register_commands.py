"""Finding where a gate register is RUN in a shell command, as opposed to read.

Split out of block_piped_register.py, which imports it, so each file holds one responsibility: this
one parses a command, that one decides what to do about it.
"""

import os
import re
from dataclasses import dataclass

# The registers and the gate scripts. `gate_*.py` is included because those print a verdict line and
# an exit code too, and `| Select-String "PASS"` on one has exactly the same hole.
# Set REGISTER_PATTERN to a regex of your own gate scripts to reuse this, for example
# `(ci\.sh|run_tests\.ps1)`.
REGISTER = re.compile(
    os.environ.get("REGISTER_PATTERN")
    or r"(ci_local\.bat|ci_wsl\.(?:sh|py)|run_gates\.bat|gate_[a-z_]+\.py)",
    re.IGNORECASE,
)

# A statement ends at `;`, `&&`, `||` or a newline. Anything past one of those is a DIFFERENT
# command whose pipe has nothing to do with the register's exit code.
STATEMENT_END = re.compile(r";|&&|\|\||\n")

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
