#!/usr/bin/env python3
"""git pre-push hook: a push carries its proof (METHOD U13, C22).

git runs it as `pre-push <remote> <url>` with one stdin line per ref being pushed:
"<local ref> <local sha> <remote ref> <remote sha>". Each pushed tip is checked by scripts/release.py:
every new commit's author and committer is in repo.commit_identities, and every automated gate not
marked `before_push = false` last passed on that exact tree from a clean working copy.

Exit 0 lets the push go; exit 1 refuses it, with every reason on stderr. A check that cannot run
refuses too (U17). Install: hooks/README.md.
"""

import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
import release  # noqa: E402


def main() -> int:
    r = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    if r.returncode:
        print("git_pre_push.py: not inside a git working copy, so nothing is pushed", file=sys.stderr)
        return 1
    root = r.stdout.strip()
    problems = []
    try:
        for line in sys.stdin.read().splitlines():
            parts = line.split()
            if len(parts) != 4:
                continue
            _, local_sha, _, remote_sha = parts
            problems += release.check_push(root, local_sha, remote_sha)
    except Exception as e:  # a check that cannot answer never allows (U17)
        print(f"git_pre_push.py: the check could not run, so the push is refused: {e}", file=sys.stderr)
        return 1
    if problems:
        print("push REFUSED (C22):\n" + "\n".join(f"  - {p}" for p in problems), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
