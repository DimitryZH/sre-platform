"""Focused, real-artifact offline regressions. No cloud/cluster/container use."""
import argparse
import copy
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import yaml
import checks
import tool
from container_platform.validation import Failure

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--container-repository", required=True)
parser.add_argument("--helm4", required=True)
parser.add_argument("--report", required=True)
args = parser.parse_args()
CONTAINER = str(Path(args.container_repository).resolve())
HELM4 = str(Path(args.helm4).resolve())


class Platform(unittest.TestCase):
    def test_real_render_and_negative_budget(self):
        with tempfile.TemporaryDirectory(dir=tool.ROOT / ".private") as directory:
            output = Path(directory) / "render"
            tool.render_platform(output, HELM4)
            self.assertEqual(965, checks.platform_policy(output)["steadyCpuRequestM"])
            p = output / "argo-cd.yaml"
            original = p.read_bytes()
            p.write_bytes(original.replace(b"cpu: 200m", b"cpu: 999m"))
            self.assertNotEqual(original, p.read_bytes())
            with self.assertRaises(ValueError):
                checks.platform_policy(output)


class Infrastructure(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bootstrap = checks.configuration(tool.ROOT / "terraform/dev-bootstrap")
        cls.runtime = checks.configuration(tool.ROOT / "terraform/dev-runtime")

    def test_real_configuration(self):
        self.assertEqual(1, checks.infra(self.bootstrap, self.runtime)["fixedNodes"])

    def test_infrastructure_boundaries(self):
        for kind, name, key, value in [
            ("google_container_node_pool", "dev", "node_count", 2),
            ("google_container_cluster", "dev", "initial_node_count", 1),
            ("google_compute_network", "dev", "auto_create_subnetworks", True),
            ("google_compute_firewall", "https_egress", "direction", "INGRESS")]:
            with self.subTest(key=key):
                config = copy.deepcopy(self.runtime)
                checks.resources(config)[kind, name][key] = value
                with self.assertRaises(ValueError):
                    checks.infra(self.bootstrap, config)

    def test_private_cluster_and_identity(self):
        for key in ("private", "endpoint", "identity", "machine"):
            config = copy.deepcopy(self.runtime)
            resources = checks.resources(config)
            if key == "private":
                resources["google_container_cluster", "dev"]["private_cluster_config"][0]["enable_private_nodes"] = False
            elif key == "endpoint":
                resources["google_container_cluster", "dev"]["control_plane_endpoints_config"][0]["ip_endpoints_config"][0]["enabled"] = True
            elif key == "identity":
                resources["google_container_node_pool", "dev"]["node_config"][0]["service_account"] = "default"
            else:
                resources["google_container_node_pool", "dev"]["node_config"][0]["machine_type"] = "e2-standard-8"
            with self.subTest(key=key), self.assertRaises(ValueError):
                checks.infra(self.bootstrap, config)

    def test_state_and_iam(self):
        for key in ("public", "destroy", "owner", "project"):
            config = copy.deepcopy(self.bootstrap)
            resources = checks.resources(config)
            if key == "public":
                resources["google_storage_bucket", "state"]["public_access_prevention"] = "inherited"
            elif key == "destroy":
                resources["google_storage_bucket", "state"]["lifecycle"][0]["prevent_destroy"] = False
            elif key == "owner":
                resources["google_project_iam_member", "node"]["role"] = "roles/owner"
            else:
                config["resource"].append({"google_project": {"unexpected": {"project_id": "example-only"}}})
            with self.subTest(key=key), self.assertRaises(ValueError):
                checks.infra(config, self.runtime)

    def test_cidr_inputs(self):
        good = {"node_cidr": "10.10.0.0/24", "pod_cidr": "10.20.0.0/20", "service_cidr": "10.30.0.0/24"}
        checks.private_inputs(good)
        for value in ("10.20.0.0/24", "8.8.8.0/24", "10.10.0.1/24"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                checks.private_inputs({**good, "node_cidr": value})

    def test_project_and_rbac(self):
        project = yaml.safe_load((tool.BUNDLE / "appproject.yaml").read_bytes())
        checks.project_policy(project)
        project["spec"]["clusterResourceWhitelist"] = [{"group": "*", "kind": "*"}]
        with self.assertRaises(ValueError):
            checks.project_policy(project)
        roles = list(yaml.safe_load_all((tool.BUNDLE / "rbac.yaml").read_bytes()))
        checks.rbac_policy(roles)
        for resource in roles:
            if resource["kind"] == "ClusterRole":
                resource["rules"][0]["verbs"].append("create")
                break
        with self.assertRaises(ValueError):
            checks.rbac_policy(roles)


class Delivery(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix="issue38-git-", dir=tool.ROOT / ".private")
        cls.repository = Path(cls.temp.name) / "repository"
        cls.env = dict(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        def git(*argv):
            return subprocess.check_output(["git", "-C", str(cls.repository), *argv], env=cls.env, stderr=subprocess.DEVNULL)
        subprocess.run(["git", "clone", "--local", "--shared", "--quiet", tool.ROOT.as_posix(), cls.repository.as_posix()], env=cls.env, check=True)
        shutil.copytree(tool.BUNDLE, cls.repository / tool.PREFIX, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))
        git("config", "user.name", "Offline regression")
        git("config", "user.email", "offline@example.invalid")
        git("add", "--", tool.PREFIX)
        git("commit", "-qm", "test: snapshot real delivery inputs locally")
        cls.revision = git("rev-parse", "HEAD").decode().strip()
        cls.context = tool.approved_context(CONTAINER, cls.repository)
        cls.output = Path(cls.temp.name) / "materialized"
        tool.materialize(cls.repository, CONTAINER, cls.revision, cls.output)

    @classmethod
    def tearDownClass(cls):
        # Git can leave read-only pack files on Windows. The temporary directory
        # stays inside ignored scratch if platform cleanup cannot unlink one.
        try:
            cls.temp.cleanup()
        except PermissionError:
            pass

    def test_materialization_determinism_and_parity(self):
        second = Path(self.temp.name) / "materialized-second"
        tool.materialize(self.repository, CONTAINER, self.revision, second)
        self.assertEqual({p.name: p.read_bytes() for p in self.output.iterdir()}, {p.name: p.read_bytes() for p in second.iterdir()})
        report = tool.parity(self.repository, CONTAINER, self.revision, self.output, HELM4)
        self.assertEqual("offline_native_helm_parity", report["result"])
        self.assertEqual(33, report["resources"])
        app = json.loads((self.output / "application.json").read_bytes())
        self.assertEqual([self.revision, self.revision], [s["targetRevision"] for s in app["spec"]["sources"]])
        self.assertTrue(report["approvedChartBytesEqual"])
        self.__class__.parity_report = report

    def test_pin_lock_mismatch_is_rejected(self):
        with patch("tool.CONTAINER", "0" * 40), self.assertRaisesRegex(ValueError, "pins disagree"):
            tool.approved_context(CONTAINER, self.repository)

    def test_approval_snapshot_hash_is_enforced(self):
        descriptor = self.context[0]
        reference = descriptor["approval"]
        read = tool.read_git

        def changed_snapshot(repository, revision, path):
            raw = read(repository, revision, path)
            return raw + b"\n" if (revision, path) == (reference["revision"], reference["path"]) else raw

        with patch("tool.read_git", side_effect=changed_snapshot), self.assertRaisesRegex(Failure, "Approval snapshot bytes differ"):
            tool.approved_context(CONTAINER, self.repository)

    def test_changed_delivery_chart_is_rejected(self):
        descriptor, images, inputs, runtime = self.context
        with tempfile.TemporaryDirectory(dir=self.temp.name) as directory:
            repository = Path(directory) / "repository"
            subprocess.run(["git", "clone", "--local", "--shared", "--quiet", str(self.repository), str(repository)], env=self.env, check=True)
            path = repository / descriptor["sre"]["chart"] / "Chart.yaml"
            path.write_bytes(path.read_bytes() + b"\n# unapproved change\n")
            subprocess.run(["git", "-C", str(repository), "add", str(path)], env=self.env, check=True)
            subprocess.run(["git", "-C", str(repository), "-c", "user.name=Offline regression", "-c", "user.email=offline@example.invalid", "commit", "-qm", "test: alter chart bytes in isolated fixture"], env=self.env, check=True)
            revision = subprocess.check_output(["git", "-C", str(repository), "rev-parse", "HEAD"], env=self.env).decode().strip()
            with self.assertRaisesRegex(ValueError, "approved chart/dependency bytes"):
                tool.delivery_chart_inputs(repository, revision, descriptor, inputs)

    def test_application_negative_inputs(self):
        # Cache already-validated immutable inputs, not a fake chart/approval.
        for key in ("moving", "split-revision", "path", "namespace", "automated", "inline", "duplicate", "order"):
            with tempfile.TemporaryDirectory(dir=self.temp.name) as directory:
                destination = Path(directory) / "artifact"
                shutil.copytree(self.output, destination)
                p = destination / "application.json"
                app = json.loads(p.read_bytes())
                spec = app["spec"]
                if key == "moving":
                    spec["sources"][1]["targetRevision"] = "main"
                elif key == "split-revision":
                    spec["sources"][0]["targetRevision"] = tool.CANDIDATE
                elif key == "path":
                    spec["sources"][0]["path"] = "charts/platform"
                elif key == "namespace":
                    spec["destination"]["namespace"] = "default"
                elif key == "automated":
                    spec["syncPolicy"]["automated"] = {"prune": True, "selfHeal": True}
                elif key == "inline":
                    spec["sources"][0]["helm"]["valuesObject"] = {"frontend": {"image": {"tag": "latest"}}}
                elif key == "duplicate":
                    spec["sources"][0]["helm"]["valueFiles"].append(spec["sources"][0]["helm"]["valueFiles"][-1])
                else:
                    spec["sources"][0]["helm"]["valueFiles"].reverse()
                tool.write_json(p, app)
                with self.subTest(key=key), patch("tool.approved_context", return_value=self.context), self.assertRaises(ValueError):
                    tool.parity(self.repository, CONTAINER, self.revision, destination, HELM4)

    def test_changed_or_missing_values(self):
        for name in ("runtime.yaml", "selection.yaml", "image-values.json"):
            with tempfile.TemporaryDirectory(dir=self.temp.name) as directory:
                destination = Path(directory) / "artifact"
                shutil.copytree(self.output, destination)
                (destination / name).write_bytes(b"{}\n")
                # Rehash the modified observation to exercise canonical binding,
                # not just detection of a stale local manifest hash.
                manifest = json.loads((destination / "materialization.json").read_bytes())
                manifest["files"][name] = tool.digest(b"{}\n")
                tool.write_json(destination / "materialization.json", manifest)
                with self.subTest(name=name), patch("tool.approved_context", return_value=self.context), self.assertRaises(ValueError):
                    tool.parity(self.repository, CONTAINER, self.revision, destination, HELM4)

    def test_no_renderer_fallback(self):
        descriptor, images, inputs, runtime = self.context
        with self.assertRaises(ValueError):
            tool.native_render("helm", inputs, runtime + [tool.canonical(images)], descriptor["sre"], descriptor["renderer"])
        with self.assertRaises(FileNotFoundError):
            tool.native_render(str(Path(self.temp.name) / "absent-helm"), inputs, runtime, descriptor["sre"], descriptor["renderer"])

    def test_manifest_binding(self):
        with tempfile.TemporaryDirectory(dir=self.temp.name) as directory:
            destination = Path(directory) / "artifact"
            shutil.copytree(self.output, destination)
            p = destination / "materialization.json"
            manifest = json.loads(p.read_bytes())
            manifest["unexpected"] = "unbound observation"
            tool.write_json(p, manifest)
            with patch("tool.approved_context", return_value=self.context), self.assertRaises(ValueError):
                tool.parity(self.repository, CONTAINER, self.revision, destination, HELM4)

    def test_missing_actual_dependency(self):
        descriptor, images, inputs, runtime = self.context
        changed = {k: v for k, v in inputs.items() if not k.endswith(".tgz")}
        with self.assertRaises(ValueError):
            tool.native_render(HELM4, changed, runtime + [tool.canonical(images)], descriptor["sre"], descriptor["renderer"])

    def test_non_activation(self):
        self.assertIn("none", checks.non_activation(self.repository)["activation"])
        p = self.repository / "environments/dev/argocd/apps/unsafe.yaml"
        p.write_text("kind: Application\n")
        subprocess.run(["git", "-C", str(self.repository), "add", str(p)], env=self.env, check=True)
        with self.assertRaises(ValueError):
            checks.non_activation(self.repository)


if __name__ == "__main__":
    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromModule(__import__(__name__)))
    report = {"tests": result.testsRun, "failures": len(result.failures), "errors": len(result.errors),
              "skips": len(result.skipped), "result": "pass" if result.wasSuccessful() else "fail",
              "scope": "Real committed scratch copy of delivery inputs, actual Helm binaries; no deployment/runtime/approval fabrication"}
    tool.write_json(Path(args.report), report)
    raise SystemExit(0 if result.wasSuccessful() else 1)
