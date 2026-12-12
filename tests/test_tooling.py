"""C21: nothing in the method depends on a named tool. Tools are chosen by job at the start of a session
and recorded in the handover; the deferral-marker hook judges an edit by its input, not its tool's name.
"""

import json
import pathlib
import re
import subprocess
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from helpers import ROOT, git  # noqa: E402

# Product names the method once wrote into its rules. The README's description of the author's own
# setup and docs/discovery.md's account of the source projects may name them; nothing an agent is told
# to follow may.
PRODUCTS = re.compile(r"(?i)\bserena\b|\brtk\b")

FOLLOWED = ("METHOD.md", "PROPORTION.md", "PACKS.md", "AGENTS.md", "docs/worktrees.md", "templates/",
            "guardrails/", "skills/chrysalis-init/", "hooks/")


def followed_files() -> list[str]:
    files = git(ROOT, "ls-files").splitlines()
    files += git(ROOT, "ls-files", "--others", "--exclude-standard").splitlines()
    return sorted({f for f in files if f.startswith(FOLLOWED) and not pathlib.PurePosixPath(f).name.startswith("test_")})


def named(text: str) -> list[str]:
    """Product names in text an agent follows. A METHOD.md "Evidence:" line cites where a rule came
    from, not what to use, so it may name them."""
    return [m for line in text.splitlines() if not line.startswith("Evidence:") for m in PRODUCTS.findall(line)]


class NoNamedTool(unittest.TestCase):
    def test_C21_no_rule_template_or_hook_names_a_product_tool(self):
        files = followed_files()
        self.assertGreater(len(files), 20)
        hits = {}
        for rel in files:
            path = ROOT / rel
            if path.is_file():
                found = named(path.read_text(encoding="utf-8", errors="replace"))
                if found:
                    hits[rel] = found
        self.assertEqual(hits, {}, "a rule, template or hook names a product tool; name the job instead")

    def test_C21_the_detector_sees_a_planted_name(self):
        self.assertEqual(len(named("read it with Serena, filter with rtk")), 2)
        self.assertEqual(named("a serenade; the rtkx build"), [])
        self.assertEqual(named("Evidence: the rtk and Serena rule"), [])


class ToolsByJob(unittest.TestCase):
    JOBS = ("Reading code by symbol", "Trimming command output", "Searching", "Editing")

    def test_C21_the_handover_template_asks_for_each_job(self):
        text = (ROOT / "templates" / "handover.md").read_text(encoding="utf-8")
        self.assertIn("## Tools this session", text)
        for job in self.JOBS:
            self.assertRegex(text, rf"(?m)^- {job}:", job)
        self.assertIn('"none"', text)

    def test_C21_the_rule_says_none_when_nothing_does_the_job(self):
        method = (ROOT / "METHOD.md").read_text(encoding="utf-8")
        u12 = method.split("### U12.")[1].split("### U13.")[0]
        self.assertIn("never by product", u12)
        self.assertIn("that it has none", u12)


class HookByShape(unittest.TestCase):
    HOOK = ROOT / "hooks" / "block_deferral_markers.py"
    MARK = "TO" + "DO"

    def hook(self, payload):
        r = subprocess.run([sys.executable, str(self.HOOK)], input=json.dumps(payload), capture_output=True,
                           text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout) if r.stdout.strip() else {}

    def test_C21_an_edit_through_a_tool_the_hook_was_never_told_about_is_judged(self):
        out = self.hook({"hook_event_name": "PreToolUse", "tool_name": "mcp__anytool__write_file",
                         "tool_input": {"path": "src/a.py", "content": f"x = 1  # {self.MARK}\n"}})
        self.assertEqual((out.get("hookSpecificOutput") or {}).get("permissionDecision"), "deny", out)

    def test_C21_a_read_through_the_same_tool_is_not(self):
        out = self.hook({"hook_event_name": "PreToolUse", "tool_name": "mcp__anytool__read_file",
                         "tool_input": {"path": "src/a.py"}})
        self.assertEqual(out, {})


if __name__ == "__main__":
    unittest.main()
