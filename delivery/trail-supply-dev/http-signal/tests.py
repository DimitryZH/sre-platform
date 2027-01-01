"""Real Helm/schema/promtool offline checks; never uses a cluster or containers."""
import argparse
from copy import deepcopy
import hashlib
import ipaddress
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import jsonschema
import yaml
import tool


def selected(selector, labels):
    return all(labels.get(k) == v for k, v in selector.get("matchLabels", {}).items()) and all(e["operator"] == "In" and labels.get(e["key"]) in e["values"] for e in selector.get("matchExpressions", []))


def traffic_allowed(policies, source_ns, source_labels, target_ns, target_labels, protocol, port, ip=None):
    """Additive namespace/Pod/port/ipBlock model for this fixture, not a dataplane."""
    for direction, namespace, labels, peer_ns, peer_labels in (
            ("Ingress", target_ns, target_labels, source_ns, source_labels),
            ("Egress", source_ns, source_labels, target_ns, target_labels)):
        applicable = [p for p in policies if p["metadata"]["namespace"] == namespace and direction in p["spec"]["policyTypes"] and selected(p["spec"]["podSelector"], labels)]
        if not applicable:
            continue
        allowed = False
        for p in applicable:
            for r in p["spec"].get(direction.lower(), []):
                if r.get("ports") and not any(x["protocol"] == protocol and x["port"] == port for x in r["ports"]):
                    continue
                peers = r.get("from" if direction == "Ingress" else "to", [])
                if not peers:
                    allowed = True
                for peer in peers:
                    if "ipBlock" in peer:
                        allowed |= ip is not None and ipaddress.ip_address(ip) in ipaddress.ip_network(peer["ipBlock"]["cidr"])
                    elif (selected(peer["namespaceSelector"], {"kubernetes.io/metadata.name": peer_ns}) if "namespaceSelector" in peer else peer_ns == namespace) and selected(peer.get("podSelector", {}), peer_labels):
                        allowed = True
        if not allowed:
            return False
    return True


class Signal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(dir=Path(ARGS.report).resolve().parent)
        cls.output = Path(cls.temp.name) / "render"
        cls.render = tool.render(ARGS.helm4, cls.output, {"api_server_cidrs": ["192.0.2.1/32"]}, True)
        cls.documents = [d for d in yaml.safe_load_all((cls.output / "traefik.yaml").read_bytes()) if d]
        cls.resources = list(yaml.safe_load_all((tool.BUNDLE / "resources.yaml").read_bytes()))
        cls.values = yaml.safe_load((tool.BUNDLE / "values.yaml").read_bytes())
        cls.lock = json.loads((tool.BUNDLE / "inputs.json").read_bytes())

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_pins_and_real_render(self):
        tool.validate(self.values, self.documents, self.lock)
        self.assertEqual("v3.8.3", self.lock["chart"]["appVersion"])
        self.assertEqual("linux/amd64", self.lock["image"]["platform"])
        self.assertRegex(self.lock["image"]["manifestDigest"], r"^sha256:[a-f0-9]{64}$")
        self.assertEqual(10, self.render["crds"])
        for d in self.documents:
            self.assertNotIn(d["kind"], ("ClusterRole", "ClusterRoleBinding", "Secret", "Job"))

    def test_wrong_archive_hash_is_rejected(self):
        bundle = Path(self.temp.name) / "bad-pin"
        bundle.mkdir()
        lock = deepcopy(self.lock)
        lock["chart"]["archive"] = str(tool.BUNDLE / lock["chart"]["archive"])
        lock["chart"]["sha256"] = "0" * 64
        (bundle / "inputs.json").write_text(json.dumps(lock))
        with patch.object(tool, "BUNDLE", bundle), self.assertRaisesRegex(ValueError, "archive hash"):
            tool.render(ARGS.helm4, bundle / "output", {"api_server_cidrs": ["192.0.2.1/32"]}, True)

    def test_image_budget_and_exposure_negative_cases(self):
        for key in ("image", "replicas", "memory", "privilege", "service", "probe"):
            docs = deepcopy(self.documents)
            deployment = next(d for d in docs if d["kind"] == "Deployment")
            c = deployment["spec"]["template"]["spec"]["containers"][0]
            if key == "image": c["image"] = "traefik:latest"
            elif key == "replicas": deployment["spec"]["replicas"] = 2
            elif key == "memory": c["resources"]["requests"]["memory"] = "512Mi"
            elif key == "privilege": c["securityContext"]["allowPrivilegeEscalation"] = True
            elif key == "probe": c["readinessProbe"]["httpGet"] = {"path": "/", "port": 8000}
            elif key == "service": next(d for d in docs if d["kind"] == "Service")["spec"]["type"] = "LoadBalancer"
            with self.subTest(key=key), self.assertRaises(ValueError):
                tool.validate(self.values, docs, self.lock)

    def test_provider_namespace_negative_cases(self):
        for key in ("namespace", "cross", "external", "ingress", "rbac"):
            values = deepcopy(self.values)
            if key == "namespace": values["providers"]["kubernetesCRD"]["namespaces"] = []
            elif key == "cross": values["providers"]["kubernetesCRD"]["allowCrossNamespace"] = True
            elif key == "external": values["providers"]["kubernetesCRD"]["allowExternalNameServices"] = True
            elif key == "ingress": values["providers"]["kubernetesIngress"]["enabled"] = True
            elif key == "rbac": values["rbac"]["enabled"] = True
            with self.subTest(key=key), self.assertRaises(ValueError):
                tool.validate(values, self.documents, self.lock)

    def test_rbac_informer_surface_and_scope(self):
        roles = [d for d in self.resources if d["kind"] == "Role"]
        self.assertEqual({("online-shop-dev", "trail-http-discovery"), ("trail-supply-edge", "trail-http-self")}, {(d["metadata"]["namespace"], d["metadata"]["name"]) for d in roles})
        discovery = next(d for d in roles if d["metadata"]["name"] == "trail-http-discovery")
        self.assertEqual(["services", "configmaps", "secrets"], discovery["rules"][0]["resources"])
        self.assertEqual(["endpointslices"], discovery["rules"][1]["resources"])
        self.assertEqual(10, len(discovery["rules"][2]["resources"]))
        for rule in discovery["rules"]:
            self.assertEqual({"get", "list", "watch"}, set(rule["verbs"]))
            for field in ("verbs", "resources", "apiGroups"):
                self.assertNotIn("*", rule[field])
        own = next(d for d in roles if d["metadata"]["name"] == "trail-http-self")
        self.assertEqual([{"apiGroups": [""], "resources": ["pods"], "verbs": ["get"]}], own["rules"])
        for b in (d for d in self.resources if d["kind"] == "RoleBinding"):
            self.assertEqual([{"kind": "ServiceAccount", "name": "trail-http", "namespace": "trail-supply-edge"}], b["subjects"])
            self.assertEqual("Role", b["roleRef"]["kind"])
        self.assertFalse(any(d["kind"].startswith("ClusterRole") for d in self.resources))

    def test_namespace_and_service_account_exist(self):
        ns = next(d for d in self.resources if d["kind"] == "Namespace")
        self.assertEqual("restricted", ns["metadata"]["labels"]["pod-security.kubernetes.io/enforce"])
        sa = next(d for d in self.resources if d["kind"] == "ServiceAccount")
        self.assertEqual("trail-http", sa["metadata"]["name"])
        self.assertTrue(sa["automountServiceAccountToken"])

    def test_stable_only_and_no_retry_or_gate(self):
        route = next(d for d in self.resources if d["kind"] == "IngressRoute")
        self.assertEqual(["web"], route["spec"]["entryPoints"])
        self.assertEqual([{"kind": "Rule", "match": "PathPrefix(`/`)", "services": [{"name": "frontend", "port": 80, "nativeLB": False}]}], route["spec"]["routes"])
        self.assertFalse(any(d["kind"] in ("Rollout", "AnalysisTemplate", "TraefikService", "Middleware") for d in self.resources))
        args = next(d for d in self.documents if d["kind"] == "Deployment")["spec"]["template"]["spec"]["containers"][0]["args"]
        self.assertIn("--providers.kubernetescrd.disableClusterScopeResources=true", args)
        self.assertFalse(any("api.dashboard=true" in a or "kubernetesingress=" in a or "checknewversion=true" in a.lower() for a in args))

    def test_monitor_selector_and_probe_exclusion(self):
        m = next(d for d in self.resources if d["kind"] == "ServiceMonitor")
        self.assertEqual("monitoring", m["metadata"]["namespace"])
        self.assertEqual("kube-prometheus-stack", m["metadata"]["labels"]["release"])
        self.assertEqual(["trail-supply-edge"], m["spec"]["namespaceSelector"]["matchNames"])
        self.assertEqual({"signal": "trail-supply-http"}, m["spec"]["selector"]["matchLabels"])
        services = [d for d in self.documents if d["kind"] == "Service"]
        selected = [s for s in services if s['metadata'].get('labels', {}).get('signal') == 'trail-supply-http']
        self.assertEqual(1, len(selected))
        self.assertEqual([{"port": 9100, "name": "metrics", "targetPort": "metrics", "protocol": "TCP"}], selected[0]["spec"]["ports"])
        endpoint = m["spec"]["endpoints"][0]
        self.assertEqual(("30s", "10s", "metrics", "/metrics"), (endpoint["interval"], endpoint["scrapeTimeout"], endpoint["port"], endpoint["path"]))
        filters = [r for r in endpoint["metricRelabelings"] if r.get("action", "replace") == "keep"]
        self.assertEqual("web", filters[1]["regex"])
        self.assertIsNone(re.fullmatch(filters[0]["regex"], "traefik_service_requests_total"))
        self.assertIsNotNone(re.fullmatch(filters[0]["regex"], "traefik_entrypoint_requests_total"))

    def test_network_boundary_and_no_metadata(self):
        policies = list(yaml.safe_load_all((self.output / "network-policy.yaml").read_bytes()))
        edge, frontend = policies
        self.assertEqual(["Ingress", "Egress"], edge["spec"]["policyTypes"])
        self.assertEqual([{"protocol": "TCP", "port": 9100}], edge["spec"]["ingress"][0]["ports"])
        peer = edge["spec"]["ingress"][0]["from"][0]
        self.assertEqual("monitoring", peer["namespaceSelector"]["matchLabels"]["kubernetes.io/metadata.name"])
        self.assertEqual({"app.kubernetes.io/name": "prometheus"}, peer["podSelector"]["matchLabels"])
        self.assertEqual([{"protocol": "TCP", "port": 8080}], edge["spec"]["egress"][0]["ports"])
        self.assertEqual([{"ipBlock": {"cidr": "192.0.2.1/32"}}], edge["spec"]["egress"][-1]["to"])
        self.assertEqual({"matchLabels": {"app.kubernetes.io/name": "frontend"}}, frontend["spec"]["podSelector"])
        self.assertEqual([{"protocol": "TCP", "port": 8080}], frontend["spec"]["ingress"][0]["ports"])
        self.assertEqual(3, len(edge["spec"]["egress"]))
        self.assertNotIn("169.254", (self.output / "network-policy.yaml").read_text())
        for cidr in ("0.0.0.0/0", "10.0.0.0/24", "127.0.0.1/32", "169.254.169.254/32", "224.0.0.1/32"):
            with self.subTest(cidr=cidr), self.assertRaises(ValueError):
                tool.api_cidrs({"api_server_cidrs": [cidr]})
        with self.assertRaises(ValueError):
            tool.api_cidrs({"api_server_cidrs": ["192.0.2.1/32"]})

    def test_route_and_monitor_openapi(self):
        crds = [d for d in yaml.safe_load_all((self.output / "crds.yaml").read_bytes()) if d]
        self.assertEqual(10, len(crds))
        for d in self.resources:
            if d["kind"] == "IngressRoute":
                crd = next(c for c in crds if c["spec"]["names"]["kind"] == d["kind"])
                schema = next(v["schema"]["openAPIV3Schema"] for v in crd["spec"]["versions"] if v["name"] == "v1alpha1")
                jsonschema.Draft7Validator(schema).validate(d)
        # ServiceMonitor/PrometheusRule CRDs come from the already-pinned stack.
        import tarfile
        loader = type("CRDLoader", (yaml.SafeLoader,), {})
        loader.add_constructor("tag:yaml.org,2002:value", lambda l, n: l.construct_scalar(n))
        with tarfile.open(tool.BUNDLE.parent / "charts/kube-prometheus-stack-96.11.1.tgz") as chart:
            schemas = {}
            for member in chart.getmembers():
                if member.isfile() and "/crds/" in member.name and any(n in member.name for n in ("servicemonitors", "prometheusrules")) and member.name.endswith(".yaml"):
                    for d in yaml.load_all(chart.extractfile(member).read(), Loader=loader):
                        if d and d.get("kind") == "CustomResourceDefinition":
                            schemas[d["spec"]["names"]["kind"]] = next(v["schema"]["openAPIV3Schema"] for v in d["spec"]["versions"] if v["name"] == "v1")
            # Some chart versions vendor CRDs in a dependency archive.
            if not schemas:
                import io
                for member in chart.getmembers():
                    if member.isfile() and member.name.endswith(".tgz"):
                        with tarfile.open(fileobj=io.BytesIO(chart.extractfile(member).read())) as dependency:
                            for m in dependency.getmembers():
                                if m.isfile() and m.name.endswith(".yaml") and any(n in m.name for n in ("servicemonitors", "prometheusrules")):
                                    for d in yaml.load_all(dependency.extractfile(m).read(), Loader=loader):
                                        if d and d.get("kind") == "CustomResourceDefinition":
                                            schemas[d["spec"]["names"]["kind"]] = next(v["schema"]["openAPIV3Schema"] for v in d["spec"]["versions"] if v["name"] == "v1")
        self.assertEqual({"ServiceMonitor", "PrometheusRule"}, set(schemas))
        for d in self.resources + [yaml.safe_load((tool.BUNDLE / "recording-rules.yaml").read_bytes())]:
            if d["kind"] in schemas:
                jsonschema.Draft7Validator(schemas[d["kind"]]).validate(d)

    def test_additive_network_policy_positive_and_negative_matrix(self):
        policies = list(yaml.safe_load_all((self.output / "network-policy.yaml").read_bytes()))
        policies += list(yaml.safe_load_all((tool.BUNDLE.parent / "network-policy.yaml").read_bytes()))
        edge = {"app.kubernetes.io/name": "traefik"}
        frontend = {"app.kubernetes.io/name": "frontend"}
        self.assertTrue(traffic_allowed(policies, "trail-supply-edge", edge, "online-shop-dev", frontend, "TCP", 8080))
        for namespace, labels, port in (("online-shop-dev", {"app.kubernetes.io/name": "redis"}, 6379), ("online-shop-dev", frontend, 9100), ("default", frontend, 8080)):
            self.assertFalse(traffic_allowed(policies, "trail-supply-edge", edge, namespace, labels, "TCP", port))
        self.assertFalse(traffic_allowed(policies, "trail-supply-edge", {"app.kubernetes.io/name": "other"}, "online-shop-dev", frontend, "TCP", 8080))
        self.assertTrue(traffic_allowed(policies, "monitoring", {"app.kubernetes.io/name": "prometheus"}, "trail-supply-edge", edge, "TCP", 9100))
        for namespace, labels, port in (("monitoring", {"app.kubernetes.io/name": "other"}, 9100), ("online-shop-dev", {"app.kubernetes.io/name": "prometheus"}, 9100), ("monitoring", {"app.kubernetes.io/name": "prometheus"}, 8000)):
            self.assertFalse(traffic_allowed(policies, namespace, labels, "trail-supply-edge", edge, "TCP", port))
        for backend in ("kube-dns", "node-local-dns"):
            self.assertTrue(traffic_allowed(policies, "trail-supply-edge", edge, "kube-system", {"k8s-app": backend}, "UDP", 53))
        self.assertTrue(traffic_allowed(policies, "trail-supply-edge", edge, None, {}, "TCP", 443, "192.0.2.1"))
        self.assertFalse(traffic_allowed(policies, "trail-supply-edge", edge, None, {}, "TCP", 443, "192.0.2.2"))
        self.assertFalse(traffic_allowed(policies, "trail-supply-edge", edge, None, {}, "TCP", 80, "169.254.169.254"))

    def test_deterministic_materialization(self):
        second = tool.render(ARGS.helm4, Path(self.temp.name) / "second", {"api_server_cidrs": ["192.0.2.1/32"]}, True)
        self.assertEqual(self.render["hashes"], second["hashes"])

    def test_real_promtool_and_signal_negatives(self):
        version = subprocess.check_output([ARGS.promtool, "--version"], text=True)
        self.assertIn("version 3.17.0", version)
        subprocess.run([ARGS.promtool, "check", "rules", str(self.output / "prometheus-rules.yaml")], check=True)
        shutil.copyfile(tool.BUNDLE / "rules.test.yaml", self.output / "rules.test.yaml")
        subprocess.run([ARGS.promtool, "test", "rules", str(self.output / "rules.test.yaml")], check=True)
        rules = yaml.safe_load((tool.BUNDLE / "recording-rules.yaml").read_bytes())
        self.assertEqual("kube-prometheus-stack", rules["metadata"]["labels"]["release"])
        raw = (tool.BUNDLE / "recording-rules.yaml").read_text()
        self.assertNotIn("vector(0)", raw.replace("never vector(0)", ""))
        self.assertNotIn("nginx_ingress", raw)
        self.assertFalse(any("canary" in r["record"] for r in rules["spec"]["groups"][0]["rules"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--helm4", required=True)
    parser.add_argument("--promtool", required=True)
    parser.add_argument("--report", required=True)
    ARGS = parser.parse_args()
    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Signal))
    report = {"result": "PASS" if result.wasSuccessful() else "FAIL", "tests": result.testsRun, "failures": len(result.failures), "errors": len(result.errors), "skips": len(result.skipped), "promqlCases": len(yaml.safe_load((tool.BUNDLE / "rules.test.yaml").read_bytes())["tests"]), "scope": "real pinned Helm/promtool + static schema/security checks; no runtime acceptance"}
    Path(ARGS.report).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    raise SystemExit(0 if result.wasSuccessful() else 1)
