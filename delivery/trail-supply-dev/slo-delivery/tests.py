"""Focused real Helm, CRD schema and PromQL regression checks; offline only."""
import argparse
from copy import deepcopy
import json
import os
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch

import jsonschema
import yaml
import tool


class Delivery(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        cls.directory = Path(cls.temporary.name)
        cls.report = tool.review(ARGS.container_repository, ARGS.helm3, ARGS.helm4, cls.directory / "review")
        cls.resources = list(yaml.safe_load_all((cls.directory / "review/application-render.yaml").read_bytes()))
        cls.analysis = next(r for r in cls.resources if r["kind"] == "AnalysisTemplate")
        cls.rollout = next(r for r in cls.resources if r["kind"] == "Rollout")

    @classmethod
    def tearDownClass(cls):
        cls.temporary.cleanup()

    def promtool(self, fixture):
        path = self.directory / "test.yaml"
        path.write_text(yaml.safe_dump(fixture), encoding="utf-8")
        result = subprocess.run([ARGS.promtool, "test", "rules", str(path)], capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_configuration_native_parity_and_unchanged_pods(self):
        self.assertEqual(self.report["resources"], 35)
        self.assertEqual(self.report["diagnostics"], [])
        self.assertTrue(self.report["podTemplateUnchanged"])
        self.assertEqual(self.report["status"], "BLOCKED")

    def test_pinned_crd_schemas(self):
        with tarfile.open(tool.PARENT / "charts/argo-rollouts-2.44.2.tgz") as archive:
            self.assertEqual(yaml.safe_load(archive.extractfile("argo-rollouts/Chart.yaml").read())["appVersion"], "v1.11.0")
            inputs = {m.name.split("/", 1)[1]: archive.extractfile(m).read() for m in archive.getmembers() if m.isfile()}
        rendered, _ = tool.parent.native_render(ARGS.helm4, inputs, [(tool.PARENT / "values/argo-rollouts.yaml").read_bytes()], {"releaseName": "argo-rollouts", "namespace": "argo-rollouts"}, {"kubeVersion": "1.37.0", "apiVersions": []})
        crds = [r for r in rendered if r["kind"] == "CustomResourceDefinition"]
        for resource in (self.analysis, self.rollout):
            crd = next(c for c in crds if c["spec"]["names"]["kind"] == resource["kind"])
            schema = crd["spec"]["versions"][0]["schema"]["openAPIV3Schema"]
            jsonschema.validate(resource, schema)

    def test_real_weights_and_owner_checkpoint(self):
        strategy = self.rollout["spec"]["strategy"]["canary"]
        self.assertEqual(strategy["trafficRouting"], {"traefik": {"weightedTraefikServiceName": "trail-supply-weighted"}})
        self.assertEqual([s["setWeight"] for s in strategy["steps"] if "setWeight" in s], [10, 50, 100])
        self.assertEqual(strategy["steps"][-2], {"pause": {}})
        self.assertEqual(sum("analysis" in s for s in strategy["steps"]), 2)
        weighted = next(r for r in self.resources if r["kind"] == "TraefikService")
        self.assertEqual([(s["name"], s["weight"], s["nativeLB"]) for s in weighted["spec"]["weighted"]["services"]], [("frontend", 100, False), ("frontend-canary", 0, False)])

    def test_fail_closed_limits_and_distinct_hashes(self):
        for metric in self.analysis["spec"]["metrics"]:
            self.assertEqual((metric["failureLimit"], metric["consecutiveErrorLimit"], metric["consecutiveSuccessLimit"], metric["count"]), (0, 0, 3, 10))
            self.assertEqual(metric["inconclusiveLimit"], 9)
            self.assertEqual(metric["initialDelay"], "6m")
            self.assertIn('"{{args.canary-hash}}" != "{{args.stable-hash}}"', metric["successCondition"])
            self.assertIn("len(result) == 1 && result[0] == 1", metric["successCondition"])
            self.assertTrue(metric["provider"]["prometheus"]["query"].endswith("or on() vector(-1)"))

    def test_pinned_rollouts_controller_lifecycle(self):
        source = Path(ARGS.rollouts_source).resolve()
        expected = "4087e5cf7861c002e65dbb9052658a0f9fde46a7"
        revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=source, text=True).strip()
        self.assertEqual(revision, expected, "Use the unchanged v1.11.0 controller checkout")
        self.assertEqual(subprocess.check_output(["git", "status", "--porcelain"], cwd=source, text=True), "", "Upstream checkout must be clean")
        target = source / "analysis/trail_supply_lifecycle_test.go"
        self.assertFalse(target.exists())
        analysis = self.directory / "analysis.json"
        analysis.write_text(json.dumps(self.analysis), encoding="utf-8")
        env = dict(os.environ, TRAIL_SLO_ANALYSIS_JSON=str(analysis), GOPROXY="off", GOSUMDB="off", GOTOOLCHAIN="local", CGO_ENABLED="0")
        try:
            target.write_bytes((tool.BUNDLE / "lifecycle_test.go").read_bytes())
            result = subprocess.run([ARGS.go, "test", "-p", "2", "-count=1", "-run", "^TestTrailSupplyLifecycle$", "-v", "./analysis"], cwd=source, env=env, capture_output=True, text=True, timeout=600)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(result.stdout.count("--- PASS: TestTrailSupplyLifecycle/"), 45)
            print("Pinned Rollouts v1.11.0: 45 controller lifecycle cases PASS (offline)")
        finally:
            target.unlink(missing_ok=True)

    def test_review_application_immutable_and_narrow_ignore(self):
        app = tool.application("a" * 40, {"sre": {"repository": "https://github.com/DimitryZH/sre-platform", "namespace": "online-shop-dev", "chart": "unused", "releaseName": "online-shop-dev", "values": [{"path": "preparation/trail-supply/values/runtime.yaml"}, {"path": "preparation/trail-supply/values/selection.yaml"}]}, "renderer": {"kubeVersion": "1.31.0", "apiVersions": []}})
        self.assertEqual([s["targetRevision"] for s in app["spec"]["sources"]], ["a" * 40] * 2)
        self.assertNotIn("automated", app["spec"]["syncPolicy"])
        self.assertEqual(len(app["spec"]["sources"][0]["helm"]["valueFiles"]), 3)
        self.assertEqual(app["spec"]["ignoreDifferences"][0]["jsonPointers"], ["/spec/weighted/services/0/weight", "/spec/weighted/services/1/weight"])
        with self.assertRaises(ValueError):
            tool.application("main", {})

    def test_rbac_and_cache_boundaries(self):
        roles = [r for r in yaml.safe_load_all((tool.BUNDLE / "rbac.yaml").read_bytes()) if r["kind"] == "Role"]
        self.assertTrue(all(r["metadata"]["namespace"] == "online-shop-dev" for r in roles))
        self.assertEqual(roles[0]["rules"], [{"apiGroups": ["traefik.io"], "resources": ["traefikservices"], "resourceNames": ["trail-supply-weighted"], "verbs": ["get", "update"]}])
        self.assertEqual(next(r["verbs"] for r in roles[1]["rules"] if r["resources"] == ["analysisruns"]), ["get", "list", "watch"])
        inclusion = yaml.safe_load((tool.BUNDLE / "argo-cd-values.yaml").read_bytes())["configs"]["cm"]["resource.inclusions"]
        self.assertNotIn("Job", inclusion)
        self.assertNotIn("Secret", inclusion)

    def test_monitor_leaf_attribution_and_parent_exclusion(self):
        monitor = yaml.safe_load((tool.BUNDLE / "monitor.yaml").read_bytes())
        endpoint = monitor["spec"]["endpoints"][0]
        self.assertFalse(endpoint["honorLabels"])
        keep = endpoint["metricRelabelings"][1]
        self.assertEqual(keep["sourceLabels"][-1], "exported_service")
        leaf = "online-shop-dev_trail-supply-weighted_wrr_1_online-shop-dev_frontend-canary_80@kubernetescrd"
        self.assertIsNotNone(re.fullmatch(keep["regex"], "traefik_service_requests_total;;" + leaf))
        for name in ("online-shop-dev_trail-supply-weighted@kubernetescrd", "other", ""):
            self.assertIsNone(re.fullmatch(keep["regex"], "traefik_service_requests_total;;" + name))
        self.assertIsNone(re.fullmatch(keep["regex"], "traefik_entrypoint_requests_total;traefik;"))

    def test_real_promql_quality_missing_nan_and_low_samples(self):
        metrics = {m["name"]: m["provider"]["prometheus"]["query"] for m in self.analysis["spec"]["metrics"]}
        tests = []
        for name, ratio, latency, valid, expected in [("healthy", "0", "1", "1", 1), ("errors", "0.02", "1", "1", 0), ("slow", "0", "0.8", "1", 1), ("low", "0", "1", "0", -1), ("nan", "NaN", "1", "0", -1), ("missing", None, None, None, -1)]:
            # Healthy global metrics must not hide an unhealthy canary.
            series = [{"series": 'trail_http:' + metric + '_5m{application="trail-supply",environment="dev",cohort="all"}', "values": value + "x12"} for metric, value in (("error_ratio", "0"), ("latency_good_ratio", "1"), ("sample_valid", "1"))]
            for metric, value in [("error_ratio", ratio), ("latency_good_ratio", latency), ("sample_valid", valid)]:
                if value is not None:
                    series.append({"series": 'trail_delivery:' + metric + '_5m{application="trail-supply",environment="dev",cohort="canary"}', "values": " ".join([value] * 13)})
            labels = '{application="trail-supply",environment="dev",cohort="canary"}' if expected != -1 else '{}'
            tests.append({"name": name, "interval": "30s", "input_series": series, "promql_expr_test": [{"expr": metrics["canary-availability"], "eval_time": "5m", "exp_samples": [{"labels": labels, "value": expected}]}]})
            if name in ("healthy", "slow", "missing"):
                tests[-1]["promql_expr_test"].append({"expr": metrics["canary-latency"], "eval_time": "5m", "exp_samples": [{"labels": labels, "value": 0 if name == "slow" else expected}]})
        tests.append({"name": "missing-revision", "promql_expr_test": [{"expr": metrics["revision-readiness"].replace("{{args.canary-hash}}", "new").replace("{{args.stable-hash}}", "old"), "eval_time": "5m", "exp_samples": [{"labels": "{}", "value": -1}]}]})
        self.promtool({"rule_files": [], "evaluation_interval": "30s", "tests": tests})

    def test_real_recording_rules_quality_and_scrape_loss(self):
        tests = []
        for name, increment, up, expected in [("healthy", 20, "1x20", 1), ("low-count", 1, "1x20", 0), ("scrape-down", 20, "0x20", 0), ("duplicate-target", 20, "1x20", 0)]:
            labels = 'job="trail-supply-http",application="trail-supply",environment="dev",cohort="canary"'
            series = [{"series": 'up{job="trail-supply-http"}', "values": up}, {"series": 'traefik_service_requests_total{' + labels + ',code="200"}', "values": f"0+{increment}x20"}]
            series += [{"series": 'traefik_service_request_duration_seconds_bucket{' + labels + ',le="' + le + '"}', "values": f"0+{increment}x20"} for le in ("0.5", "+Inf")]
            if name == "duplicate-target":
                series.append({"series": 'up{job="trail-supply-http",instance="duplicate"}', "values": "1x20"})
            tests.append({"name": name, "interval": "30s", "input_series": series, "promql_expr_test": [{"expr": "trail_delivery:sample_valid_5m", "eval_time": "5m", "exp_samples": [{"labels": 'trail_delivery:sample_valid_5m{application="trail-supply",environment="dev",cohort="canary"}', "value": expected}]}]})
        self.promtool({"rule_files": [str(self.directory / "review/rules.yaml")], "evaluation_interval": "30s", "tests": tests})

    def test_actual_controller_overlays_and_contract_blocker(self):
        from container_platform.handoff import chart_path
        from container_platform.validation import Failure
        with self.assertRaises(Failure) as error:
            chart_path("preparation/trail-supply-slo/charts/platform")
        self.assertEqual(error.exception.code, "handoff_chart_unsupported")
        for name, overlay in (("argo-cd", "argo-cd-values.yaml"), ("kube-prometheus-stack", "monitoring-values.yaml")):
            lock = json.loads((tool.PARENT / "inputs.json").read_bytes())["charts"][name]
            archive_path = tool.PARENT / lock["archive"]
            self.assertEqual(tool.digest(archive_path.read_bytes()), lock["sha256"])
            with tarfile.open(archive_path) as archive:
                inputs = {m.name.split("/", 1)[1]: archive.extractfile(m).read() for m in archive.getmembers() if m.isfile()}
            # Same Helm 4 YAML 1.2 CRD scalar compatibility as render_platform;
            # application verification continues to use the strict SRE loader.
            loader = type("PlatformCRDLoader", (yaml.SafeLoader,), {})
            loader.add_constructor("tag:yaml.org,2002:value", lambda l, n: l.construct_scalar(n))
            def platform_documents(raw):
                return [d for d in yaml.load_all(raw, Loader=loader) if d]
            with patch.object(tool.parent, "documents", platform_documents):
                resources, _ = tool.parent.native_render(ARGS.helm4, inputs, [(tool.PARENT / ("values/" + name + ".yaml")).read_bytes(), (tool.BUNDLE / overlay).read_bytes()], {"releaseName": name, "namespace": lock["namespace"]}, {"kubeVersion": "1.37.0", "apiVersions": []})
            if name == "argo-cd":
                cm = next(r for r in resources if r["kind"] == "ConfigMap" and r["metadata"]["name"] == "argocd-cm")
                self.assertIn("AnalysisRun", cm["data"]["resource.inclusions"])
            else:
                ksm = next(r for r in resources if r["kind"] == "Deployment" and "kube-state-metrics" in r["metadata"]["name"])
                args = ksm["spec"]["template"]["spec"]["containers"][0]["args"]
                self.assertIn("--metric-labels-allowlist=pods=[app.kubernetes.io/name,rollouts-pod-template-hash]", args)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for name in ("container-repository", "helm3", "helm4", "promtool", "go", "rollouts-source"):
        parser.add_argument("--" + name, required=True)
    ARGS, rest = parser.parse_known_args()
    unittest.main(argv=[__file__, *rest])
