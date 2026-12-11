"""Drive the script-review nudge end to end: JSON in on stdin, context out on stdout.

Run it with:  python hooks/test_review_written_script.py

"Nudge" cases must get the review checklist; "quiet" cases must get nothing. Extensionless files are made on disk,
since the hook reads their first bytes.
"""

import json
import pathlib
import subprocess
import sys
import tempfile

HOOK = pathlib.Path(__file__).resolve().parent / "review_written_script.py"


def answer(payload) -> str:
    raw = payload if isinstance(payload, str) else json.dumps(payload)
    out = subprocess.run([sys.executable, str(HOOK)], input=raw, capture_output=True, text=True,
                         encoding="utf-8", check=True).stdout
    if not out.strip():
        return "quiet"
    spec = json.loads(out)["hookSpecificOutput"]
    if spec.get("hookEventName") == "PostToolUse" and "review" in spec.get("additionalContext", ""):
        return "nudge"
    return f"unreadable: {out[:200]}"


def write(path) -> dict:
    return {"tool_name": "Write", "tool_input": {"file_path": str(path)}}


def main() -> int:
    with tempfile.TemporaryDirectory() as d:
        root = pathlib.Path(d)
        githook = root / ".githooks" / "pre-push"
        githook.parent.mkdir()
        githook.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        licence = root / "LICENSE"
        licence.write_text("MIT\n", encoding="utf-8")

        nudge = [
            write("/repo/scripts/release.sh"),
            write(r"C:\repo\tools\deploy.ps1"),
            write("/repo/run.bat"),
            write("/repo/hooks/block_thing.py"),
            write(r"C:\Users\me\.claude\hooks\guard.py"),
            write("/repo/scripts/check-docs.mjs"),
            write(r"C:\Users\me\AppData\Local\Temp\claude\x\scratchpad\cases.py"),
            write("/home/me/bin/tool.js"),
            {"tool_name": "Edit", "tool_input": {"file_path": "/repo/scripts/build.ts"}},
            {"tool_name": "MultiEdit", "tool_input": {"file_path": "/repo/ci/gate.sh"}},
            {"tool_name": "Write", "tool_input": {}, "tool_response": {"filePath": "/repo/scripts/x.sh"}},
            write(githook),
        ]
        quiet = [
            write("/repo/services/api/app/indexer.py"),
            write("/repo/src/lib/store.ts"),
            write("/repo/scripts/tests/test_x.py"),
            write("/repo/node_modules/pkg/bin/cli.js"),
            write("/repo/.venv/Scripts/activate.ps1"),
            write("/repo/docs/guide.md"),
            write("/repo/.claude/settings.json"),
            write(licence),
            write(root / "does-not-exist"),
            {"tool_name": "Write", "tool_input": {}},
            {"tool_name": "Write", "tool_input": "scripts/x.sh", "tool_response": ["x"]},
            "not json",
            "[1, 2]",
            "",
        ]

        wrong = 0
        for p in nudge:
            got = answer(p)
            if got != "nudge":
                print(f"NO NUDGE (should be): {p!r} -> {got}")
                wrong += 1
        for p in quiet:
            got = answer(p)
            if got != "quiet":
                print(f"NUDGED (should not be): {p!r} -> {got}")
                wrong += 1

    print(f"{len(nudge)} nudge cases, {len(quiet)} quiet cases, {wrong} wrong")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
