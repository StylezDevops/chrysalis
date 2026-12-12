# Worktree procedure

The steps behind METHOD U16 (parallel work is earned), for when a package has earned an agent of its
own. When not to use a worktree is in U16 itself.

1. Create the worktree from the current `main`, then have the agent fast-forward and report its base.
   `chrysalis.py worktree new NAME` does the first part and prints the base.
2. Give it its own build directory, ports, database and temp folders.
3. It must not run the full gate set, push, or edit shared registration files. It returns the exact
   text for each shared file and the main session applies it.
4. If the session's code tool (U12) is bound to the main checkout, the agent uses it for reading
   only.
5. After merging, the main session runs `git status --porcelain` and `git diff --exit-code` on its own
   checkout, then removes the worktree, its branch and its build directory with
   `chrysalis.py worktree finish NAME --build-dir DIR`. DIR is deleted outright, so it must be a
   disposable build folder; a symlink, the repo, the worktree or a folder inside them is refused.
6. At the end of a session, `chrysalis.py worktree sweep` lists every merged agent branch
   (`agent/*`, `worktree-agent-*`) and its worktree; `--apply` removes them. Unmerged or dirty ones stay.
