"""Spec tests for the infrastructure simulation's own proofs (C20), with Docker replaced by a scripted
fake, so each proof is shown to fail for the right reason on any machine: a finding counts only on the
evidence it names, and the run never touches a container it did not start.
"""

import json
import pathlib
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import infra_sim  # noqa: E402

BAD_UP = (infra_sim.FIX / "bad" / "migrations" / "001_up.sql").read_text(encoding="utf-8")
DUPLICATE = 'ERROR:  42P07: relation "release" already exists'


def ids(findings):
    return [f for f, _ in findings]


class FakePostgres:
    """psql and pg_dump over a pretend database: the good migrations behave, and the planted one's two
    runs give the scripted results."""

    def __init__(self, bad_runs):
        self.tables, self.bad_runs = set(), list(bad_runs)

    def psql(self, sql):
        if sql == BAD_UP:
            code, out = self.bad_runs.pop(0)
            if code == 0:
                self.tables.add("release")
            return code, out
        if "DROP TABLE" in sql:
            self.tables.clear()
        elif "CREATE TABLE" in sql:
            self.tables.add("release")
        return 0, ""

    def schema(self):
        return "schema:" + ",".join(sorted(self.tables))


class Migration(unittest.TestCase):
    def run_stage(self, bad_runs):
        pg = FakePostgres(bad_runs)
        with mock.patch.object(infra_sim, "sh", return_value=(0, "")), \
                mock.patch.object(infra_sim, "psql", pg.psql), mock.patch.object(infra_sim, "schema", pg.schema), \
                mock.patch.object(infra_sim.time, "sleep"):
            return infra_sim.stage_migration(False)

    def test_C20_a_duplicate_object_on_the_second_run_is_the_finding(self):
        problems, findings = self.run_stage([(0, ""), (3, DUPLICATE)])
        self.assertEqual(problems, [])
        self.assertIn("MIGRATION-NOT-IDEMPOTENT", ids(findings))

    def test_C20_a_failed_first_run_is_not_reported_as_non_idempotent(self):
        problems, findings = self.run_stage([(3, "ERROR:  42501: permission denied for schema public"),
                                             (3, DUPLICATE)])
        self.assertNotIn("MIGRATION-NOT-IDEMPOTENT", ids(findings))
        self.assertTrue(any("first run" in p for p in problems), problems)

    def test_C20_a_second_run_failing_for_another_reason_is_not_the_finding(self):
        problems, findings = self.run_stage([(0, ""), (2, "psql: error: connection to server failed")])
        self.assertNotIn("MIGRATION-NOT-IDEMPOTENT", ids(findings))
        self.assertTrue(problems)


class Plan(unittest.TestCase):
    def run_stage(self, changes):
        plan = {"resource_changes": [{"address": a, "change": {"actions": acts}} for a, acts in changes]}

        def sh(args, **_):
            return (0, json.dumps(plan)) if "show" in args else (0, "")
        with mock.patch.object(infra_sim, "sh", sh):
            return infra_sim.stage_plan(False)

    def test_C20_the_one_planned_create_passes(self):
        self.assertEqual(self.run_stage([("local_file.release_notes", ["create"])]),
                         ([], [("TF-PLAN-CAPTURED", "plan")]))

    def test_C20_a_plan_that_also_deletes_or_replaces_fails(self):
        for extra in (["delete"], ["delete", "create"], ["update"]):
            with self.subTest(extra=extra):
                problems, findings = self.run_stage([("local_file.release_notes", ["create"]),
                                                     ("local_file.old", extra)])
                self.assertTrue(problems)
                self.assertEqual(findings, [])


class Kubernetes:
    """kubectl over a pretend cluster. `script` maps a kubectl verb (with its first object) to a queue of
    results; anything unscripted succeeds."""

    def __init__(self, script, template='{"spec":{"containers":[{"name":"web"}]}}'):
        self.script, self.template, self.calls = script, template, []

    def kubectl(self, *args, timeout=180, input=None):
        self.calls.append(args)
        key = " ".join(a for a in args if not a.startswith("-") and a != "sim")
        for k, results in self.script.items():
            if key.startswith(k) and results:
                return results.pop(0)
        if "jsonpath={.spec.template}" in args:
            return 0, self.template
        return 0, ""


class Rollback(unittest.TestCase):
    def run_stage(self, cluster, probes=((0, "<html>"),)):
        with mock.patch.object(infra_sim, "kubectl", cluster.kubectl), \
                mock.patch.object(infra_sim, "probe", side_effect=list(probes)):
            return infra_sim.stage_rollback(False)

    def crashing(self):
        return (0, json.dumps({"items": [{"status": {"containerStatuses": [
            {"restartCount": 2, "state": {"waiting": {"reason": "CrashLoopBackOff"}}}]}}]}))

    def test_C20_a_broken_release_is_detected_by_its_failing_pods(self):
        cluster = Kubernetes({"rollout status": [(1, "error: timed out waiting for the condition"), (0, "")],
                              "get pods": [self.crashing()]})
        problems, findings = self.run_stage(cluster)
        self.assertEqual(problems, [])
        self.assertEqual(ids(findings), ["K8S-BROKEN-RELEASE-DETECTED", "K8S-ROLLBACK-VERIFIED"])

    def test_C20_only_a_pod_failing_now_shows_the_broken_release(self):
        def pods(*statuses):
            return 0, json.dumps({"items": [{"status": {"containerStatuses": list(statuses)}}]})
        recovered = {"restartCount": 3, "ready": True, "state": {"running": {}}}
        for result, counts in ((pods(recovered), False),
                               (pods({"restartCount": 0, "state": {"terminated": {"exitCode": 1}}}), True),
                               (pods({"restartCount": 0, "state": {"terminated": {"exitCode": 0}}}), False),
                               (pods({"restartCount": 1, "state": {"waiting": {"reason": "CrashLoopBackOff"}}}), True)):
            with self.subTest(pod=result[1]), mock.patch.object(infra_sim, "kubectl", return_value=result):
                self.assertIs(infra_sim.failing_pods(), counts)

    def test_C20_an_api_error_is_not_a_detected_broken_release(self):
        cluster = Kubernetes({"rollout status": [(1, "error: the server is currently unable to handle the request")],
                              "get pods": [(0, json.dumps({"items": []}))]})
        problems, findings = self.run_stage(cluster)
        self.assertNotIn("K8S-BROKEN-RELEASE-DETECTED", ids(findings))
        self.assertTrue(problems)

    def test_C20_rollback_must_bring_back_the_previous_template(self):
        cluster = Kubernetes({"rollout status": [(1, "error: timed out waiting for the condition"), (0, "")],
                              "get pods": [self.crashing()],
                              "get deploy/web": [(0, ""), (0, '{"spec":{"containers":[{"name":"web"}]}}'),
                                                 (0, '{"spec":{"containers":[{"name":"web","command":["x"]}]}}')]})
        problems, findings = self.run_stage(cluster)
        self.assertNotIn("K8S-ROLLBACK-VERIFIED", ids(findings))
        self.assertTrue(any("previous" in p for p in problems), problems)


class NetworkPolicy(unittest.TestCase):
    def test_C20_a_policy_that_is_not_put_back_fails_the_stage(self):
        cluster = Kubernetes({"apply": [(0, ""), (1, "error: unable to recognize")]})
        probes = [(0, "<html>"), (1, "wget: can't connect to remote host: Connection refused"), (0, "<html>")]
        with mock.patch.object(infra_sim, "start_k3s", return_value=None), \
                mock.patch.object(infra_sim, "kubectl", cluster.kubectl), \
                mock.patch.object(infra_sim, "probe", side_effect=probes), mock.patch.object(infra_sim.time, "sleep"):
            problems, _ = infra_sim.stage_deploy(False)
        self.assertTrue(any("put back" in p for p in problems), problems)


class Ownership(unittest.TestCase):
    """The simulation removes only containers it started: by this run's label, never by a fixed name."""

    def fake(self, theirs_named):
        calls = []

        def sh(args, **_):
            calls.append(list(args))
            if args[:2] == ["docker", "ps"]:
                return 0, "c0ffee01\n"
            if args[:2] == ["docker", "inspect"]:
                return 0, "someone-else\n" if theirs_named else infra_sim.RUN_ID + "\n"
            return 0, ""
        return sh, calls

    def removed(self, calls):
        return [a for c in calls if c[:2] == ["docker", "rm"] for a in c[2:] if not a.startswith("-")]

    def test_C20_cleanup_removes_only_this_runs_containers(self):
        sh, calls = self.fake(theirs_named=True)
        with mock.patch.object(infra_sim, "sh", sh), mock.patch.object(infra_sim, "STAGES", {}), \
                mock.patch.object(sys, "argv", ["infra_sim.py"]), mock.patch("shutil.which", return_value="docker"):
            infra_sim.main()
        self.assertEqual(self.removed(calls), ["c0ffee01"])
        self.assertTrue(any(f"label=chrysalis.sim.run={infra_sim.RUN_ID}" in c for c in calls), calls)

    def test_C20_starting_a_cluster_never_removes_a_container_it_does_not_own(self):
        sh, calls = self.fake(theirs_named=True)
        with mock.patch.object(infra_sim, "sh", sh), mock.patch.object(infra_sim, "kubectl", return_value=(1, "")), \
                mock.patch.object(infra_sim.time, "time", side_effect=[0, 1000]):
            infra_sim.start_k3s()
        self.assertEqual(self.removed(calls), [])
        run = next(c for c in calls if c[:3] == ["docker", "run", "-d"])
        self.assertIn(f"chrysalis.sim.run={infra_sim.RUN_ID}", run)
        self.assertNotEqual(run[run.index("--name") + 1], "chrysalis-sim-k3s")


if __name__ == "__main__":
    unittest.main()
