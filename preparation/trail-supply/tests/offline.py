"""Real candidate Helm tests. No downloads, cluster operations or traffic."""
import argparse
import copy
import io
import json
from pathlib import Path
import subprocess
import tarfile
import unittest

import yaml
from container_platform.handoff import profile_bytes
from container_platform.sre_verify import helm_render, verify_resources
from container_platform.validation import Failure

BUNDLE = Path(__file__).resolve().parents[1]
REPOSITORY = BUNDLE.parents[1]
CHART = BUNDLE / "charts/platform"
SOURCE = BUNDLE / "charts/online-shop-service"
ARCHIVE = "charts/online-shop-service-0.1.0.tgz"
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--image-values", required=True)
parser.add_argument("--report", required=True)
args = parser.parse_args()
IMAGES = json.loads(Path(args.image_values).read_bytes())
PROFILE = json.loads(profile_bytes())
RENDERER = {"helmVersion": "v3.17.3", "kubeVersion": "1.31.0",
            "apiVersions": ["argoproj.io/v1alpha1", "argoproj.io/v1alpha1/Rollout", "monitoring.coreos.com/v1"]}
SRE = {"releaseName": "online-shop-dev", "namespace": "online-shop-dev"}
INPUTS = {p.relative_to(CHART).as_posix(): p.read_bytes() for p in CHART.rglob("*") if p.is_file()}
VALUES = [(BUNDLE / "values/runtime.yaml").read_bytes(), (BUNDLE / "values/selection.yaml").read_bytes()]


def render(overlay=None, images=None, inputs=None):
    values = list(VALUES)
    if overlay:
        values.append(yaml.safe_dump(overlay).encode())
    return helm_render(inputs or INPUTS, values, images or IMAGES, RENDERER, SRE, "helm")


def diagnostics(result):
    effective, resources, _ = result
    return verify_resources(effective, resources, IMAGES, PROFILE, SRE)


def changed_archive(inputs, old, new, template="deployment.yaml"):
    """Mutate only a scratch archive, retaining all other real candidate bytes."""
    result = dict(inputs)
    output = io.BytesIO()
    changed = False
    with tarfile.open(fileobj=io.BytesIO(inputs[ARCHIVE]), mode="r:gz") as source:
        with tarfile.open(fileobj=output, mode="w:gz") as target:
            for member in source:
                raw = source.extractfile(member).read()
                if member.name.endswith("templates/" + template):
                    assert old in raw
                    raw = raw.replace(old, new)
                    changed = True
                member.size = len(raw)
                target.addfile(member, io.BytesIO(raw))
    assert changed
    result[ARCHIVE] = output.getvalue()
    return result


class Candidate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.baseline = render()

    def test_real_rollout_baseline(self):
        self.assertEqual([], diagnostics(self.baseline))
        _, resources, _ = self.baseline
        workloads = [r for r in resources if r["kind"] in ("Deployment", "Rollout")]
        self.assertEqual(11, len(workloads))
        self.assertEqual(["Rollout"], [r["kind"] for r in workloads if r["metadata"]["name"] == "frontend"])
        self.assertFalse(any(r["kind"] in ("Ingress", "Secret") for r in resources))
        for r in workloads:
            name = r["metadata"]["name"]
            pod = r["spec"]["template"]["spec"]
            self.assertFalse(pod["automountServiceAccountToken"])
            self.assertEqual(IMAGES[name]["image"]["repository"] + "@" + IMAGES[name]["image"]["digest"], pod["containers"][0]["image"])

    def test_deployment_alternative(self):
        result = render({"rollouts": {"enabled": False}, "frontend": {"rollouts": {"enabled": False}}})
        self.assertEqual([], diagnostics(result))
        self.assertFalse(any(r["kind"] == "Rollout" or r["metadata"]["name"] == "frontend-canary" for r in result[1]))

    def test_source_matches_actual_archive(self):
        with tarfile.open(fileobj=io.BytesIO(INPUTS[ARCHIVE]), mode="r:gz") as archive:
            members = {m.name.removeprefix("online-shop-service/"): archive.extractfile(m).read() for m in archive if m.isfile()}
        source = {p.relative_to(SOURCE).as_posix(): p.read_bytes() for p in SOURCE.rglob("*") if p.is_file()}
        self.assertEqual(source, members)
        chart = yaml.safe_load(INPUTS["Chart.yaml"])
        lock = yaml.safe_load(INPUTS["Chart.lock"])
        self.assertEqual(len(PROFILE["components"]), len(chart["dependencies"]))
        self.assertEqual([{k: d[k] for k in ("name", "repository", "version")} for d in chart["dependencies"]], lock["dependencies"])
        self.assertEqual({v["alias"] for v in PROFILE["components"].values()}, {d["alias"] for d in chart["dependencies"]})
        self.assertTrue(all(d["repository"] == "file://../online-shop-service" for d in chart["dependencies"]))

    def test_full_membership(self):
        self.assertEqual({v["alias"] for v in PROFILE["components"].values()}, set(IMAGES))
        self.assertEqual(12, len(IMAGES))
        self.assertIn("loadgenerator", self.baseline[0])

    def test_static_probe_targets(self):
        for r in self.baseline[1]:
            if r["kind"] not in ("Deployment", "Rollout"):
                continue
            c = r["spec"]["template"]["spec"]["containers"][0]
            ports = {p["name"] for p in c["ports"]}
            for key in ("readinessProbe", "livenessProbe"):
                probe = c[key]
                self.assertEqual(1, sum(probe.get(handler) is not None for handler in ("httpGet", "tcpSocket", "exec", "grpc")), (r["metadata"]["name"], key))
                action = probe.get("httpGet", probe.get("tcpSocket"))
                self.assertIn(action["port"], ports)
                self.assertNotIn("exec", probe)
                if r["metadata"]["name"] == "frontend":
                    self.assertEqual("/", action["path"])

    def test_invalid_selectors_both_paths(self):
        for alias in ("cart", "frontend", "loadgenerator"):
            for patch in ({"digest": ""}, {"digest": "sha256:bad"}, {"tag": "latest"},
                          {"repository": "example/app:latest"}, {"reference": "example/app:latest"},
                          {"sha256": "0" * 64}):
                with self.subTest(alias=alias, patch=patch):
                    images = copy.deepcopy(IMAGES)
                    images[alias]["image"].update(patch)
                    with self.assertRaises(Failure):
                        render(images=images)

    def test_conflicting_frontend_switch(self):
        with self.assertRaises(Failure):
            render({"frontend": {"rollouts": {"enabled": False}}})

    def test_frontend_deactivated(self):
        with self.assertRaises(Failure):
            render({"frontend": {"deployment": {"enabled": False}}})

    def test_fault_activation(self):
        with self.assertRaises(Failure):
            render({"break": {"enabled": True}})

    def test_load_activation(self):
        codes = {d["code"] for d in diagnostics(render({"loadgenerator": {"deployment": {"enabled": True}}}))}
        self.assertIn("loadgenerator_active", codes)

    def test_missing_active_backend(self):
        codes = {d["code"] for d in diagnostics(render({"cart": {"deployment": {"enabled": False}}}))}
        self.assertIn("baseline_activation_mismatch", codes)

    def test_platform_negatives(self):
        for alias in ("cart", "frontend", "redis"):
            with self.subTest(alias=alias):
                codes = {d["code"] for d in diagnostics(render({alias: {"nodeSelector": {"kubernetes.io/arch": "arm64"}}}))}
                self.assertIn("platform_constraint_missing", codes)

    def test_endpoints_and_ports(self):
        for overlay, code in (({"cart": {"configmap": {"data": {"REDIS_ADDR": "wrong:6379"}}}}, "runtime_endpoint_mismatch"),
                              ({"checkout": {"service": {"port": 9999}}}, "runtime_service_mismatch"),
                              ({"frontend": {"service": {"targetPort": 9999}}}, "runtime_service_mismatch"),
                              ({"frontend": {"configmap": {"data": {"ENABLE_ASSISTANT": "true"}}}}, "runtime_environment_mismatch")):
            with self.subTest(overlay=overlay):
                self.assertIn(code, {d["code"] for d in diagnostics(render(overlay))})

    def test_redis_negatives(self):
        for patch in ({"replicaCount": 2}, {"command": ["redis-server"]},
                      {"podSecurityContext": {"runAsUser": 0}},
                      {"securityContext": {"readOnlyRootFilesystem": False}},
                      {"volumes": [{"name": "data", "emptyDir": {}}]},
                      {"resources": {"limits": {"memory": "512Mi"}}},
                      {"terminationGracePeriodSeconds": 30},
                      {"volumeMounts": [{"name": "data", "mountPath": "/data", "readOnly": True}]}):
            with self.subTest(patch=patch):
                self.assertIn("redis_runtime_mismatch", {d["code"] for d in diagnostics(render({"redis": patch}))})

    def test_wrong_digest_is_detected(self):
        for alias in ("cart", "frontend"):
            images = copy.deepcopy(IMAGES)
            images[alias]["image"]["digest"] = "sha256:" + "0" * 64
            codes = {d["code"] for d in diagnostics(render(images=images))}
            self.assertIn("digest_not_consumed", codes)

    def test_generated_values_have_final_precedence(self):
        # The canonical CLI output, not a second inventory, wins over earlier overlays.
        result = render({a: {"image": {"repository": "example.invalid/wrong", "digest": "bad", "tag": "latest"}}
                         for a in ("cart", "frontend", "loadgenerator")})
        self.assertEqual([], diagnostics(result))

    def test_service_selector_mismatch(self):
        inputs = changed_archive(INPUTS,
                                 b'app.kubernetes.io/name: {{ .Values.name }}',
                                 b'app.kubernetes.io/name: wrong', "service.yaml")
        self.assertIn("runtime_service_mismatch", {d["code"] for d in diagnostics(render(inputs=inputs))})

    def test_wrong_digest_deployment_frontend(self):
        images = copy.deepcopy(IMAGES)
        images["frontend"]["image"]["digest"] = "sha256:" + "0" * 64
        result = render({"rollouts": {"enabled": False}, "frontend": {"rollouts": {"enabled": False}}}, images=images)
        self.assertIn("digest_not_consumed", {d["code"] for d in diagnostics(result)})

    def test_ignored_digest_in_actual_archive(self):
        inputs = dict(INPUTS)
        inputs = changed_archive(inputs, b'{{ include "trail.podSpec" . | indent 6 }}',
                                 b'{{ include "trail.podSpec" . | replace (include "trail.image" .) (printf "%s:latest" .Values.image.repository) | indent 6 }}')
        self.assertIn("digest_not_consumed", {d["code"] for d in diagnostics(render(inputs=inputs))})

    def test_duplicate_frontend_from_actual_archive(self):
        inputs = changed_archive(INPUTS, b'and .Values.deployment.enabled (not .Values.rollouts.enabled)', b'.Values.deployment.enabled')
        self.assertIn("frontend_selection_mismatch", {d["code"] for d in diagnostics(render(inputs=inputs))})

    def test_unresolved_environment(self):
        inputs = changed_archive(INPUTS, b'{{ include "trail.podSpec" . | indent 6 }}',
                                 b'{{ include "trail.podSpec" . | replace "-config" "-missing" | indent 6 }}')
        self.assertIn("runtime_environment_unresolved", {d["code"] for d in diagnostics(render(inputs=inputs))})

    def test_missing_vendored_dependency(self):
        inputs = dict(INPUTS)
        del inputs[ARCHIVE]
        with self.assertRaises(Failure):
            render(inputs=inputs)

    def test_optional_ingress_binding(self):
        result = render({"frontend": {"ingress": {"enabled": True, "host": "trail-supply.dev.example.invalid"}}})
        self.assertEqual([], diagnostics(result))
        ingress = next(r for r in result[1] if r["kind"] == "Ingress")
        backend = ingress["spec"]["rules"][0]["http"]["paths"][0]["backend"]["service"]
        self.assertEqual({"name": "frontend", "port": {"name": "http"}}, backend)


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Candidate)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    report = {"tests": result.testsRun, "failures": len(result.failures), "errors": len(result.errors),
              "skips": len(result.skipped), "renderer": RENDERER, "result": "pass" if result.wasSuccessful() else "fail",
              "scope": "Real isolated candidate and scratch-copy negative Helm rendering; no runtime acceptance"}
    if result.wasSuccessful():
        report["baselineRendering"] = Candidate.baseline[2]
    Path(args.report).write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    raise SystemExit(0 if result.wasSuccessful() else 1)
