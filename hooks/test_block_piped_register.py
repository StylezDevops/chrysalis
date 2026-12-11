"""Drive the piped-register guard over its block and allow cases, on all three events it handles.

Run it with:  python hooks/test_block_piped_register.py

Uses the default REGISTER pattern, so unset REGISTER_PATTERN before running it. The gate state file
is written under a temporary CLAUDE_PROJECT_DIR, never under this repository.
"""

import importlib.util
import json
import os
import pathlib
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
HOOK = HERE / "block_piped_register.py"
sys.path.insert(0, str(HERE))
spec = importlib.util.spec_from_file_location("guard", HOOK)
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)

# Refused before they run: the pipe or process substitution throws the exit code away.
PIPED = [
    "wsl -e bash tools/ci_wsl.sh 2>&1 | tail -12",
    'cmd /c "tools\\ci_local.bat" | Select-String FAIL',
    '& python "tools\\gate_format.py" --fix | Select-String "x"',
    "tail -5 <(wsl -e bash tools/ci_wsl.sh)",
    "cd repo && tools/run_gates.bat | more",
]

# Refused before they run: the exit code is not captured in the very next statement.
UNCAPTURED = [
    "python tools/gate_lint.py",
    "tools/ci_local.bat > out.txt; grep FAIL out.txt | head",
    'tools/ci_wsl.sh > out.txt 2>&1 && echo "EXIT: $?"',
    'tools/ci_wsl.sh > out.txt; ls; echo "EXIT: $?"',
]

ALLOW_BASH = [
    'wsl -e bash tools/ci_wsl.sh > out.txt 2>&1; echo "EXIT: $?"; tail -6 out.txt',
    "tools/ci_local.bat > out.txt\necho EXIT: $?",
    'grep -n "check_hooks" tools/ci_local.bat | head -3',
    "cat tools/ci_wsl.sh | wc -l",
    "git log --oneline | head",
    "cat .claude/state/gate_status.json",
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


def main() -> int:
    wrong, blocks, allows = 0, 0, 0

    def expect(ok, label):
        nonlocal wrong
        if not ok:
            print(f"WRONG {label}")
            wrong += 1

    with tempfile.TemporaryDirectory() as d:
        os.environ["CLAUDE_PROJECT_DIR"] = d
        state = pathlib.Path(d) / ".claude" / "state" / guard.STATE_NAME
        register = "tools/ci_wsl.sh > out.txt 2>&1; echo \"EXIT: $?\""

        # PreToolUse: shapes of the command itself.
        for cmd in PIPED + UNCAPTURED:
            expect(denied(pre(cmd)), f"should be refused: {cmd!r}")
            blocks += 1
        for cmd in ALLOW_BASH:
            expect(not denied(pre(cmd)), f"should be allowed: {cmd!r}")
            allows += 1
        expect(not denied(pre(PS_CAPTURED, "PowerShell")), "PowerShell capture with $LASTEXITCODE")
        allows += 1
        expect(denied(pre(PS_WRONG_VAR, "PowerShell")), "PowerShell capture with $?, a boolean there")
        blocks += 1

        # The state file is the owner's.
        for tool, tool_input in (("Edit", {"file_path": str(state)}),
                                 ("Write", {"file_path": ".claude\\state\\gate_status.json"}),
                                 ("Bash", {"command": "rm .claude/state/gate_status.json"})):
            r = guard.pre_tool({"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": tool_input})
            expect(denied(r), f"{tool} on the state file should be refused")
            blocks += 1

        # PostToolUse: a red run records state and hands over the triage text.
        r = post(register, "build failed\nEXIT: 1\n")
        expect(bool(r) and r.get("decision") == "block" and "GRADE" in r.get("reason", ""),
               "a red run should block with the triage text")
        expect(json.loads(state.read_text(encoding="utf-8")).get("status") == "red", "a red run should save red state")
        blocks += 1

        # Push is refused while red, and allowed again once a rerun is green.
        expect(denied(pre("git push origin main")), "push while red should be refused")
        expect(denied(pre("gh pr merge 12")), "merge while red should be refused")
        blocks += 2
        r = post(register, "all good\nEXIT: 0\n")
        expect(not (r or {}).get("decision") and not state.exists(), "a green run should clear the state")
        expect(not denied(pre("git push origin main")), "push after green should be allowed")
        allows += 2

        # No EXIT line at all is red, not unknown.
        r = post(register, "the run was cut off")
        expect(bool(r) and r.get("decision") == "block" and "NONE" in r.get("reason", ""),
               "a run with no EXIT line should be red")
        blocks += 1

        # The third red in a row is the owner's call whatever it looks like.
        post(register, "EXIT: 1")
        r = post(register, "EXIT: 1")
        expect("G3, whatever the cause" in (r or {}).get("reason", ""), "red run 3 should force G3")
        blocks += 1

        # Stop: a red gate neither fixed nor raised may not end the turn, once.
        transcript = pathlib.Path(d) / "t.jsonl"
        transcript.write_text(json.dumps({"type": "assistant", "message": {"content": "done"}}) + "\n",
                              encoding="utf-8")
        stop = {"hook_event_name": "Stop", "transcript_path": str(transcript)}
        expect((guard.stop(stop) or {}).get("decision") == "block", "stop on an unraised red should block")
        expect(guard.stop({**stop, "stop_hook_active": True}) is None, "the stop block should fire only once")
        blocks += 1
        allows += 1
        raised = {"type": "assistant", "message": {"content": [{"type": "text",
                                                               "text": guard.ESCALATION_MARK + " -- x"}]}}
        transcript.write_text(json.dumps(raised) + "\n", encoding="utf-8")
        expect(guard.stop(stop) is None, "stop after the owner was asked should be allowed")
        expect(json.loads(state.read_text(encoding="utf-8")).get("status") == "red",
               "raising it with the owner should not clear red")
        allows += 1

        # R-34: a caller that sends no hook_event_name (hooks/check.py, an older PreToolUse-only setup)
        # is judged as PreToolUse, never waved through.
        state.unlink()
        code, out = run_main({"tool_name": "Bash", "tool_input": {"command": PIPED[0]}})
        expect(code == 0 and denied(json.loads(out or "{}")), "a payload with no event name should still be judged")
        blocks += 1
        code, out = run_main({"tool_name": "Bash", "tool_input": {"command": "ls"}})
        expect(code == 0 and not out, "an ordinary command with no event name should be allowed")
        allows += 1

    print(f"{blocks} block cases, {allows} allow cases, {wrong} wrong")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
