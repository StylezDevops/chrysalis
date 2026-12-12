"""C22: a push carries its proof. Written from the clause before the code (A29 to A31).

The pre-push hook reads config_project.json and gates.toml from the commit being pushed. It refuses
unless every pushed commit's author and committer is in repo.commit_identities, and every automated gate
not marked `before_push = false` last passed in a `gates run` on that exact tree from a clean copy.
"""

import json
import pathlib
import subprocess
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from helpers import ROOT, DELETE, run, tempdir, valid_config  # noqa: E402

sys.path.insert(0, str(ROOT / "scripts"))
import project_config as pc  # noqa: E402

HOOK = ROOT / "hooks" / "git_pre_push.py"
CHECK = ROOT / "hooks" / "check.py"
ZERO = "0" * 40
ME = "dev@example.com"

OK = 'python -c "import sys; sys.exit(0)"'
GATES = f"""
[[gate]]
id = "A"
purpose = "a gate every push needs"
kind = "automated"
run = '{OK}'
pass = "exit 0"
control = 'python -c "print(1); import sys; sys.exit(1)"'
control_expect = '1'

[[gate]]
id = "B"
purpose = "a gate that needs a machine CI does not have"
kind = "automated"
run = 'python -c "import sys; sys.exit(1)"'
pass = "exit 0"
control = 'python -c "print(1); import sys; sys.exit(1)"'
control_expect = '1'
before_push = false
before_push_reason = "needs local data"
"""


def git(repo, *args, email=ME, check=True):
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", f"user.email={email}", *args],
                          capture_output=True, text=True, encoding="utf-8", check=check).stdout.strip()


class Repo:
    """A git repo on the method: config naming ME, the two gates above, one commit by ME."""

    def __init__(self, identities=(ME,), gates=GATES, config=None):
        self.tmp = tempdir()
        self.path = pathlib.Path(self.tmp.name) / "repo"
        self.path.mkdir()
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.path)], check=True)
        cfg = config if config is not None else valid_config(repo__commit_identities=list(identities))
        (self.path / "config_project.json").write_text(json.dumps(cfg, indent=2), encoding="utf-8")
        (self.path / "gates.toml").write_text(gates, encoding="utf-8")
        (self.path / ".gitignore").write_text(".chrysalis/\n", encoding="utf-8")
        (self.path / "app.py").write_text("x = 1\n", encoding="utf-8")
        git(self.path, "add", "-A")
        git(self.path, "commit", "-q", "-m", "base")

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.tmp.cleanup()

    def head(self):
        return git(self.path, "rev-parse", "HEAD")

    def gates(self, *only):
        return run("gates", "run", "--file", "gates.toml", *(("--only", *only) if only else ()), cwd=self.path)

    def push(self, sha=None, remote_sha=ZERO):
        line = f"refs/heads/main {sha or self.head()} refs/heads/main {remote_sha}\n"
        return subprocess.run([sys.executable, str(HOOK), "origin", "https://example.invalid/r.git"], input=line,
                              cwd=self.path, capture_output=True, text=True, encoding="utf-8")


class RealPush(unittest.TestCase):
    """Real input: git itself calls the installed hook during a `git push` to a bare remote."""

    def test_C22_git_push_through_the_installed_hook(self):
        with Repo() as r:
            bare = pathlib.Path(r.tmp.name) / "remote.git"
            subprocess.run(["git", "init", "-q", "--bare", str(bare)], check=True)
            git(r.path, "remote", "add", "origin", str(bare))
            hook = r.path / ".git" / "hooks" / "pre-push"
            hook.write_text(f'#!/bin/sh\nexec "{pathlib.Path(sys.executable).as_posix()}" '
                            f'"{HOOK.as_posix()}" "$@"\n', encoding="utf-8", newline="\n")
            hook.chmod(0o755)
            refused = subprocess.run(["git", "-C", str(r.path), "push", "origin", "main"], capture_output=True,
                                     text=True, encoding="utf-8")
            self.assertNotEqual(refused.returncode, 0, refused.stderr)
            self.assertIn("push REFUSED", refused.stderr)
            self.assertEqual(git(bare, "branch", "--list"), "")
            r.gates("A")
            sent = subprocess.run(["git", "-C", str(r.path), "push", "origin", "main"], capture_output=True,
                                  text=True, encoding="utf-8")
            self.assertEqual(sent.returncode, 0, sent.stderr)
            self.assertEqual(git(bare, "rev-parse", "main"), r.head())


class Gates(unittest.TestCase):
    def test_C22_no_gate_run_means_no_push(self):
        with Repo() as r:
            p = r.push()
            self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
            self.assertIn("A", p.stderr)
            self.assertIn("no passing run", p.stderr)

    def test_C22_a_clean_passing_run_on_the_tree_allows_the_push(self):
        with Repo() as r:
            self.assertEqual(r.gates("A").returncode, 0)
            p = r.push()
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def test_C22_a_gate_marked_before_push_false_is_not_required(self):
        with Repo() as r:
            r.gates("A")  # B is never run and would fail; it is opted out with a reason
            self.assertEqual(r.push().returncode, 0)

    def test_C22_a_run_on_another_tree_does_not_count(self):
        with Repo() as r:
            r.gates("A")
            (r.path / "app.py").write_text("x = 2\n", encoding="utf-8")
            git(r.path, "commit", "-q", "-am", "change")
            p = r.push()
            self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
            self.assertIn("no passing run", p.stderr)

    def test_C22_a_run_from_a_dirty_working_copy_does_not_count(self):
        with Repo() as r:
            (r.path / "app.py").write_text("x = 3\n", encoding="utf-8")  # uncommitted: not what is pushed
            r.gates("A")
            git(r.path, "checkout", "--", "app.py")
            self.assertEqual(r.push().returncode, 1)

    def test_C22_the_latest_result_wins(self):
        with Repo() as r:
            r.gates("A")
            gates = r.path / "gates.toml"
            # A later run of A on the same tree fails: rewrite A's command outside git, then restore it.
            original = gates.read_text(encoding="utf-8")
            failing = original.replace(f"run = '{OK}'", "run = 'python -c \"import sys; sys.exit(1)\"'", 1)
            gates.write_text(failing, encoding="utf-8")
            git(r.path, "update-index", "--assume-unchanged", "gates.toml")
            r.gates("A")
            git(r.path, "update-index", "--no-assume-unchanged", "gates.toml")
            gates.write_text(original, encoding="utf-8")
            p = r.push()
            self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
            self.assertIn("A", p.stderr)

    def test_C22_before_push_false_needs_a_reason(self):
        with Repo(gates=GATES.replace('before_push_reason = "needs local data"\n', "")) as r:
            v = run("gates", "validate", "--file", "gates.toml", cwd=r.path)
            self.assertEqual(v.returncode, 1, v.stdout)
            self.assertIn("before_push", v.stdout)
        with Repo(gates=GATES.replace("before_push = false", 'before_push = "no"')) as r:
            self.assertEqual(run("gates", "validate", "--file", "gates.toml", cwd=r.path).returncode, 1)


class Identity(unittest.TestCase):
    def test_C22_a_commit_by_an_unlisted_author_is_refused(self):
        with Repo() as r:
            (r.path / "app.py").write_text("x = 4\n", encoding="utf-8")
            git(r.path, "commit", "-q", "-am", "by someone else", email="someone@work.example")
            r.gates("A")
            p = r.push()
            self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
            self.assertIn("someone@work.example", p.stderr)

    def test_C22_every_pushed_commit_is_checked_not_only_the_tip(self):
        with Repo() as r:
            (r.path / "app.py").write_text("x = 5\n", encoding="utf-8")
            git(r.path, "commit", "-q", "-am", "middle", email="someone@work.example")
            (r.path / "app.py").write_text("x = 6\n", encoding="utf-8")
            git(r.path, "commit", "-q", "-am", "tip")
            r.gates("A")
            self.assertEqual(r.push().returncode, 1)

    def test_C22_an_allowed_pattern_matches(self):
        with Repo(identities=("*@example.com",)) as r:
            r.gates("A")
            self.assertEqual(r.push().returncode, 0)

    def test_C22_the_config_is_read_from_the_commit_not_the_working_copy(self):
        with Repo(identities=("nobody@example.org",)) as r:
            cfg = json.loads((r.path / "config_project.json").read_text(encoding="utf-8"))
            cfg["repo"]["commit_identities"] = [ME]  # edited, never committed
            (r.path / "config_project.json").write_text(json.dumps(cfg), encoding="utf-8")
            git(r.path, "update-index", "--assume-unchanged", "config_project.json")
            r.gates("A")
            self.assertEqual(r.push().returncode, 1)

    def test_C22_a_commit_with_no_config_is_refused(self):
        with Repo() as r:
            git(r.path, "rm", "-q", "config_project.json")
            git(r.path, "commit", "-q", "-m", "drop config")
            r.gates("A")
            p = r.push()
            self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
            self.assertIn("config_project.json", p.stderr)

    def test_C22_deleting_a_remote_branch_checks_nothing(self):
        with Repo() as r:
            line = f"(delete) {ZERO} refs/heads/old {r.head()}\n"
            p = subprocess.run([sys.executable, str(HOOK), "origin", "u"], input=line, cwd=r.path,
                               capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(p.returncode, 0, p.stderr)


class Schema(unittest.TestCase):
    def test_C22_schema_2_requires_commit_identities(self):
        qs = pc.questions(valid_config(repo__commit_identities=DELETE))
        self.assertTrue(any("repo.commit_identities" in q for q in qs), qs)
        qs = pc.questions(valid_config(repo__commit_identities=[]))
        self.assertTrue(any("repo.commit_identities" in q for q in qs), qs)
        qs = pc.questions(valid_config(repo__commit_identities=["not-an-address"]))
        self.assertTrue(any("not-an-address" in q for q in qs), qs)

    def test_C22_migrating_from_1_leaves_the_identities_for_the_owner(self):
        old = valid_config(schema_version=1, repo__commit_identities=DELETE)
        new, passed = pc.migrate(old)
        self.assertEqual(passed, [2])
        self.assertNotIn("commit_identities", new["repo"])
        with tempdir() as d:
            path = pathlib.Path(d) / "config_project.json"
            path.write_text(json.dumps(old), encoding="utf-8")
            r = run("config", "migrate", "--config", path, "--write")
            self.assertEqual(r.returncode, 2, r.stdout)
            self.assertIn("repo.commit_identities", r.stdout)
            self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["schema_version"], 1, "written anyway")


class Adapter(unittest.TestCase):
    def test_C22_check_py_push_runs_the_same_check(self):
        with Repo() as r:
            p = subprocess.run([sys.executable, str(CHECK), "push"], cwd=r.path, capture_output=True, text=True,
                               encoding="utf-8")
            self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
            r.gates("A")
            p = subprocess.run([sys.executable, str(CHECK), "push"], cwd=r.path, capture_output=True, text=True,
                               encoding="utf-8")
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)


if __name__ == "__main__":
    unittest.main()
