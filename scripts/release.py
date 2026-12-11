"""A push carries its proof (C22): the run record `gates run` leaves, and the check a push must pass.

`gates run` writes record.json beside its logs: the tree it ran on, whether the working copy was clean
before and after, and each gate's result. The pre-push hook (hooks/git_pre_push.py) and `check.py push`
call check_push, which reads config_project.json and gates.toml from the commit being pushed, never from
the working copy, so neither can be edited to let a push through. It refuses unless:

- every pushed commit's author and committer address matches repo.commit_identities (A29), and
- every automated gate not marked `before_push = false` last passed, in a clean run, on that exact tree
  (A30). Records on other trees, from a dirty copy, or from `--controls` do not count.

It never runs a gate itself (A31): a push is not the moment to wait an hour.
"""

from __future__ import annotations

import datetime as dt
import fnmatch
import json
import pathlib
import subprocess

from common import sabotaged
from gates import parse_gates

ZERO = "0" * 40
RUNS = pathlib.Path(".chrysalis") / "gates"


def _git(repo, *args) -> tuple[int, str]:
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8")
    return r.returncode, r.stdout


def tree_state(repo) -> tuple[str | None, bool]:
    """(HEAD's tree, whether the working copy matches it). Run output under .chrysalis/ is not a change."""
    code, tree = _git(repo, "rev-parse", "HEAD^{tree}")
    if code:
        return None, False
    code, status = _git(repo, "status", "--porcelain", "--untracked-files=all")
    changed = [line for line in status.splitlines() if not line[3:].strip('"').startswith(".chrysalis/")]
    return tree.strip(), code == 0 and not changed


def write_record(folder: pathlib.Path, tree: str | None, clean_before: bool, clean_after: bool,
                 results: dict) -> None:
    record = {"tree": tree, "clean_before": clean_before, "clean_after": clean_after, "results": results,
              "finished": dt.datetime.now(dt.timezone.utc).isoformat()}
    (folder / "record.json").write_text(json.dumps(record, indent=2), encoding="utf-8")


def latest_results(repo, tree: str) -> dict:
    """Each gate's most recent result across the clean runs on `tree`."""
    records = []
    for f in (pathlib.Path(repo) / RUNS).glob("run-*/record.json"):
        try:
            rec = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(rec, dict) or not (rec.get("clean_before") and rec.get("clean_after")):
            continue
        if rec.get("tree") == tree or sabotaged("push-ignores-tree"):
            records.append(rec)
    latest: dict = {}
    for rec in sorted(records, key=lambda r: str(r.get("finished"))):
        latest.update(rec.get("results") or {})
    return latest


def _allowed(address: str, patterns: list) -> bool:
    return any(fnmatch.fnmatchcase(address.lower(), str(p).lower()) for p in patterns)


def check_push(repo, local_sha: str, remote_sha: str) -> list[str]:
    """Why pushing local_sha over remote_sha must be refused; empty when it may go."""
    if local_sha == ZERO:
        return []  # deleting a remote branch carries no new commit
    short = local_sha[:12]
    code, text = _git(repo, "show", f"{local_sha}:config_project.json")
    if code:
        return [f"{short} has no config_project.json, so nothing says who may push it (U17)"]
    try:
        cfg = json.loads(text.lstrip("﻿"))
    except ValueError as e:
        return [f"{short}: config_project.json does not parse ({e})"]
    identities = (cfg.get("repo") or {}).get("commit_identities") if isinstance(cfg, dict) else None
    problems = []
    if not (isinstance(identities, list) and identities):
        problems.append(f"{short}: repo.commit_identities is not set in config_project.json; it lists who may "
                        "appear on a pushed commit")
        identities = []

    span = [local_sha, "--not", "--remotes"] if remote_sha == ZERO else [f"{remote_sha}..{local_sha}"]
    code, out = _git(repo, "rev-list", *span)
    if code and remote_sha != ZERO:  # the remote tip is not here: check everything no remote has
        code, out = _git(repo, "rev-list", local_sha, "--not", "--remotes")
    if code:
        return problems + [f"{short}: cannot list the commits being pushed"]
    for commit in out.split():
        _, people = _git(repo, "log", "-1", "--format=%ae%n%ce", commit)
        for role, address in zip(("author", "committer"), people.splitlines()):
            if identities and not _allowed(address, identities) and not sabotaged("push-ignores-identity"):
                problems.append(f"{commit[:12]}: {role} {address} is not in repo.commit_identities")

    code, text = _git(repo, "show", f"{local_sha}:gates.toml")
    if code:
        return problems + [f"{short} has no gates.toml, so nothing shows the push was checked (U17)"]
    gates, gate_problems = parse_gates(text, "gates.toml")
    if gate_problems:
        return problems + [f"{short}: gates.toml: {p}" for p in gate_problems]
    _, tree = _git(repo, "rev-parse", f"{local_sha}^{{tree}}")
    latest = latest_results(repo, tree.strip())
    for g in gates:
        if g.get("kind") == "automated" and g.get("before_push", True) is not False:
            if latest.get(g["id"]) != "pass":
                problems.append(f"gate {g['id']}: no passing run on {short}'s tree from a clean working copy "
                                f"(last: {latest.get(g['id'], 'never run')}); commit, then run "
                                f"`chrysalis.py gates run`")
    return problems
