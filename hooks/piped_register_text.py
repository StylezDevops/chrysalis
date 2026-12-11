"""What block_piped_register.py tells the agent: every refusal and the triage instructions.

Kept apart from the hook's logic (R-35) so each file stays under the 500-line limit. The hook imports
this from its own folder, so the two files travel together.
"""

PIPE_REASON = """A gate register may not be piped: the pipe throws away its exit code.

A shell pipeline reports the status of the LAST command, so

    wsl -e bash tools/ci_wsl.sh 2>&1 | tail -12

exits 0 whenever `tail` succeeds, which is always. On 2026-09-22 the Linux register failed to BUILD,
the harness reported "exited with code 0", and the work went to main on the strength of it.

Redirect, capture the number, THEN look at the text:

    wsl -e bash tools/ci_wsl.sh > out.txt 2>&1; echo "EXIT: $?"; tail -6 out.txt

or, in PowerShell:

    & cmd /c "tools\\ci_local.bat" *> out.txt; Write-Output "EXIT: $LASTEXITCODE"

Grepping the output FILE afterwards is fine. A file cannot hide a status; a pipeline can."""

CAPTURE_REASON = """A gate register must have its exit code captured in the statement DIRECTLY after it.

    wsl -e bash tools/ci_wsl.sh > out.txt 2>&1; echo "EXIT: $?"; tail -6 out.txt

or, in PowerShell:

    & cmd /c "tools\\ci_local.bat" *> out.txt; Write-Output "EXIT: $LASTEXITCODE"

Directly after, joined by `;` or a newline. Not `&&`, which only echoes when it passed, and nothing in
between, because the next command overwrites `$?`. In PowerShell it is `$LASTEXITCODE`, not `$?`,
which is a boolean there.

A triage hook reads that EXIT line once the run finishes. With no EXIT line the run is graded red."""

PUSH_REASON = """Push refused: the last gate run was red ({register}, exit {code}, at {when}).

That is the 2026-09-22 shape exactly. Rerun the register and get EXIT 0 first.

If the owner has looked at it and decided to push anyway, that is their call to make and their action
to take: they clear it by deleting .claude/state/{state} themselves. Ask them; do not route around it."""

STATE_REASON = """The gate state file belongs to the owner. A red gate is cleared by a rerun that exits 0,
not by editing the record of it. If the owner wants it cleared without that, ask them to do it."""

STOP_REASON = """The last gate run is still red ({register}, exit {code}) and this turn is ending with it
neither fixed nor raised.

Either fix it and rerun the register to EXIT 0, or post the {mark} block from the triage
instructions. Do not end a turn on a red gate with neither."""

TRIAGE = """GATE {register} EXITED {code}. That is red. Do not describe this run as passing, and do not push.
{missing}{streak_note}
Read the output before you grade it. Your next message opens with exactly one line:

    GATE {register} EXIT {code} -- GRADE <G1|G2|G3> -- <the cause, in one line>

Grade the CAUSE, not the symptom. If you cannot name the cause, it is G3.

G1  FIX IT. Mechanical and outside behaviour. Formatting, lint, a typo, a wrong path or config
    value, a missing include or import, a stale generated file, an environment step (a tool not on
    PATH, a cache to clear). A line or two, and nothing a user, a caller or a stored file could
    observe is different afterwards.

G2  FIX IT, AND SAY SO IN YOUR SUMMARY. A real code error with exactly ONE reasonable fix, which
    restores what the code already plainly meant, inside the work you were already doing. A compile
    error from a change made this session; an off-by-one that a test spells out the intent of.

G3  STOP AND ASK THE OWNER. Any ONE of these makes it G3, whatever else is true:
    - the fix changes a test's expected value, or skips, deletes, weakens or xfails a test
    - the fix loosens a gate: a lint rule, a warning level, a threshold, a hook, this hook
    - the fix changes what a user, caller or stored file sees: output, API, schema, file or wire
      format, CLI flags, defaults, timing that something depends on
    - the fix is a rewrite or a restructure rather than a correction: files outside what you were
      already changing, or more than a handful of lines
    - there are two or more plausible fixes and they do different things
    - the failure says the spec, the tests and the code disagree about what the software is for
    - it adds, removes or upgrades a dependency
    - it touches security, credentials, deletion of data, or a migration
    - you cannot reproduce it, or cannot name the cause
    - it is red run {limit} or later in a row: two fixes have not held, so the next guess is the owner's

THE TEST UNDER ALL OF IT: if the quickest way to green is to make the CHECK agree with the CODE,
rather than the code agree with the check, that goes against the intent of the software until the
owner says it does not. G3.

Between two grades, take the higher.

G1 or G2: make the fix, rerun the register the same way, read the new EXIT. It is not fixed until a
rerun says 0, and push stays refused until then.

G3: change nothing further and end your turn with this, filled in:

    {mark} -- {register} exit {code}
    What failed:        <the failing check, and the line of output that shows it>
    Cause:              <what you believe, and how sure you are>
    Why it is not mine: <which G3 rule>
    Options:            A) ...   B) ...   (and what each does to behaviour)
    Recommendation:     <one of them, and why>
    Left untouched:     <what you did NOT change>"""
