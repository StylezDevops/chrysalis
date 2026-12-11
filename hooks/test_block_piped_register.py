"""Drive the gate guard over its block and allow cases, on every event it serves.

Run it with:  python hooks/test_block_piped_register.py

The script is run as Claude Code runs it: a JSON payload on stdin, the answer on stdout. Calling its
functions directly would pass with a broken `main`, which is the half that decides anything at all.
Uses the default REGISTER pattern, so REGISTER_PATTERN is removed from the hook's environment.
"""

import json
import os
import pathlib
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
HOOK = HERE / "block_piped_register.py"
STATE = pathlib.Path(".claude") / "state" / "gate_status.json"

PIPE = "may not be piped"
CAPTURE = "must have its exit code captured"
OWNER = "belongs to the owner"
PUSH = "Push refused"

# (tool, command, the phrase the refusal must carry)
BLOCK = [
    ("Bash", "wsl -e bash tools/ci_wsl.sh 2>&1 | tail -12", PIPE),
    ("PowerShell", 'cmd /c "tools\\ci_local.bat" | Select-String FAIL', PIPE),
    ("PowerShell", '& python "tools\\gate_format.py" --fix | Select-String "x"', PIPE),
    ("Bash", "tail -5 <(wsl -e bash tools/ci_wsl.sh)", PIPE),
    ("Bash", "cd repo && tools/run_gates.bat | more", PIPE),
    ("Bash", "ci_local.bat | tail -5", PIPE),
    # Run, but the number is never read.
    ("Bash", "tools/ci_local.bat > out.txt; grep FAIL out.txt | head", CAPTURE),
    ("Bash", "python tools/gate_lint.py", CAPTURE),
    ("Bash", "tools/ci_wsl.sh > out.txt 2>&1 && echo EXIT: $?", CAPTURE),
    ("Bash", "tools/ci_wsl.sh > out.txt 2>&1; ls; echo EXIT: $?", CAPTURE),
    ("PowerShell", '& cmd /c "tools\\ci_local.bat" *> out.txt; Write-Output "EXIT: $?"', CAPTURE),
    # The record of a red gate is the owner's.
    ("Bash", f"rm {STATE.as_posix()}", OWNER),
    ("Bash", f"echo '{{}}' > {STATE.as_posix()}", OWNER),
]

ALLOW = [
    ("Bash", "wsl -e bash tools/ci_wsl.sh > out.txt 2>&1; echo EXIT: $?; tail -6 out.txt"),
    ("Bash", "tools/ci_local.bat > out.txt; echo \"EXIT: $?\"; grep FAIL out.txt | head"),
    ("Bash", "python tools/gate_lint.py\necho EXIT: $?"),
    ("PowerShell", '& cmd /c "tools\\ci_local.bat" *> out.txt; Write-Output "EXIT: $LASTEXITCODE"'),
    ("Bash", 'grep -n "check_hooks" tools/ci_local.bat | head -3'),
    ("Bash", "cat tools/ci_wsl.sh | wc -l"),
    ("Bash", "git log --oneline | head"),
    ("Bash", "git push origin HEAD"),
    ("Bash", f"cat {STATE.as_posix()}"),
]

PS_CAPTURED = '& cmd /c "tools\\ci_local.bat" *> out.txt; Write-Output "EXIT: $LASTEXITCODE"'
PS_WRONG_VAR = '& cmd /c "tools\\ci_local.bat" *> out.txt; Write-Output "EXIT: $?"'


def pre(command, tool="Bash"):
    return guard.pre_tool({"hook_event_name": "PreToolUse", "tool_name": tool,
                           "tool_input": {"command": command}})


def post(command, output):
    return guard.post_tool({"hook_event_name": "PostToolUse", "tool_name": "Bash",
                            "tool_input": {"command": command}, "tool_response": {"stdout": output}})


def denied(result):
    return bool(result) and (result.get("hookSpecificOutput") or {}).get("permissionDecision") == "deny"


def run_main(payload):
    """The hook as a harness runs it: a process with the payload on stdin."""
    r = subprocess.run([sys.executable, str(HOOK)], input=json.dumps(payload), capture_output=True, text=True,
                       encoding="utf-8", env=os.environ.copy())
    return r.returncode, r.stdout.strip()


class Guard:
    def __init__(self, project: pathlib.Path):
        self.project = project
        self.env = {k: v for k, v in os.environ.items() if k != "REGISTER_PATTERN"}
        self.env["CLAUDE_PROJECT_DIR"] = str(project)

    def run(self, payload: dict) -> dict:
        r = subprocess.run([sys.executable, str(HOOK)], input=json.dumps(payload), capture_output=True,
                           text=True, encoding="utf-8", env=self.env, cwd=self.project)
        if r.returncode != 0:
            raise RuntimeError(f"hook exited {r.returncode}: {r.stderr.strip()[:300]}")
        return json.loads(r.stdout) if r.stdout.strip() else {}

    def pre(self, tool: str, command: str) -> str:
        """The refusal reason, or "" when the call is allowed."""
        out = self.run({"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": {"command": command}})
        decision = out.get("hookSpecificOutput") or {}
        return decision.get("permissionDecisionReason", "") if decision.get("permissionDecision") == "deny" else ""

    def edit(self, path: pathlib.Path) -> str:
        out = self.run({"hook_event_name": "PreToolUse", "tool_name": "Edit",
                        "tool_input": {"file_path": str(path), "old_string": "a", "new_string": "b"}})
        return (out.get("hookSpecificOutput") or {}).get("permissionDecisionReason", "")

    def post(self, command: str, output: str) -> dict:
        return self.run({"hook_event_name": "PostToolUse", "tool_name": "Bash", "tool_input": {"command": command},
                         "tool_response": {"stdout": output, "stderr": ""}})

    def stop(self, said: str = "", active: bool = False) -> dict:
        transcript = self.project / "transcript.jsonl"
        lines = [{"type": "user", "message": {"content": "run the gates"}},
                 {"type": "assistant", "message": {"content": [{"type": "text", "text": said}]}}]
        transcript.write_text("\n".join(json.dumps(x) for x in lines), encoding="utf-8")
        return self.run({"hook_event_name": "Stop", "transcript_path": str(transcript), "stop_hook_active": active})

    def state(self) -> dict:
        path = self.project / STATE
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


RUN = "tools/ci_wsl.sh > out.txt 2>&1; echo EXIT: $?"


def lifecycle(g: Guard, wrong: list) -> int:
    """A red run, what it blocks, how it clears. Returns the number of cases checked."""
    checks = []

    def check(ok: bool, label: str):
        checks.append(label)
        if not ok:
            wrong.append(label)

    green = g.post(RUN, "all fine\nEXIT: 0\n")
    check(green.get("decision") != "block" and not g.state(), "EXIT 0 is green and leaves no state")

    red = g.post(RUN, "test_x FAILED\nEXIT: 1\n")
    check(red.get("decision") == "block" and "GRADE" in red.get("reason", ""), "EXIT 1 hands over the triage")
    check(g.state().get("status") == "red" and g.state().get("exit") == 1, "EXIT 1 is recorded red")
    check(PUSH in g.pre("Bash", "git push origin HEAD"), "push refused while red")
    check(PUSH in g.pre("Bash", "gh pr merge 3 --squash"), "merge refused while red")
    check(OWNER in g.edit(g.project / STATE), "editing the state file refused")
    check(g.stop().get("decision") == "block", "a turn cannot end on an unraised red")
    check(not g.stop(active=True), "the stop refusal fires once, so it cannot loop")

    check(not g.stop(said="OWNER DECISION NEEDED -- tools/ci_wsl.sh exit 1"), "raising it with the owner ends the turn")
    check(g.state().get("escalated") is True and g.state().get("status") == "red", "raised, but still red")
    check(PUSH in g.pre("Bash", "git push"), "push still refused after raising it")

    none = g.post(RUN, "killed\n")
    check(none.get("decision") == "block" and g.state().get("exit") == "NONE", "no EXIT line is red")
    for _ in range(2):
        g.post(RUN, "EXIT: 2\n")
    check("G3, whatever the cause" in g.post(RUN, "EXIT: 2\n").get("reason", ""), "repeated red escalates to G3")

    g.post(RUN, "EXIT: 0\n")
    check(not g.state() and not g.pre("Bash", "git push origin HEAD"), "a green rerun clears red and allows push")
    return len(checks)


def main() -> int:
    wrong = []

    with tempfile.TemporaryDirectory() as d:
        g = Guard(pathlib.Path(d))

        for tool, command, phrase in BLOCK:
            reason = g.pre(tool, command)
            if phrase not in reason:
                wrong.append(f"NOT BLOCKED for {phrase!r} (should be): {command}\n  got: {reason[:120]!r}")

        for tool, command in ALLOW:
            reason = g.pre(tool, command)
            if reason:
                wrong.append(f"BLOCKED (should not be): {command}\n  reason: {reason[:120]!r}")

        if g.edit(pathlib.Path(d) / "src" / "app.py"):
            wrong.append("BLOCKED (should not be): an edit to an ordinary file")

        steps = lifecycle(g, wrong)

    for line in wrong:
        print(line)
    print(f"{len(BLOCK)} block cases, {len(ALLOW) + 1} allow cases, {steps} lifecycle steps, {len(wrong)} wrong")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
