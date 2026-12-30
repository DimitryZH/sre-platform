"""Offline DNS egress regression matrix; no cluster or packet operations."""
from copy import deepcopy
from pathlib import Path
import unittest

import yaml


POLICY = yaml.safe_load((Path(__file__).parent / "network-policy.yaml").read_bytes())


def selected(selector, labels):
    if not all(labels.get(k) == v for k, v in selector.get("matchLabels", {}).items()):
        return False
    for expression in selector.get("matchExpressions", []):
        if expression["operator"] != "In":
            raise ValueError("This focused matrix only models the In selector used here")
        if labels.get(expression["key"]) not in expression["values"]:
            return False
    return True


def permits(policy, namespace, labels, protocol, port):
    for rule in policy["spec"]["egress"]:
        if rule.get("ports") and not any(p.get("protocol", "TCP") == protocol and p["port"] == port for p in rule["ports"]):
            continue
        peers = rule.get("to")
        if not peers:
            return True
        for peer in peers:
            if not peer:
                return True
            if "ipBlock" in peer:
                raise ValueError("No IP allowlist is expected for pod-network DNS")
            if namespace is None:
                continue
            if "namespaceSelector" in peer:
                if not selected(peer["namespaceSelector"], {"kubernetes.io/metadata.name": namespace}):
                    continue
            elif namespace != policy["metadata"]["namespace"]:
                continue
            if selected(peer.get("podSelector", {}), labels):
                return True
    return False


class DnsEgress(unittest.TestCase):
    def test_both_trusted_dns_backends(self):
        for app in ("kube-dns", "node-local-dns"):
            for protocol in ("TCP", "UDP"):
                with self.subTest(app=app, protocol=protocol):
                    self.assertTrue(permits(POLICY, "kube-system", {"k8s-app": app}, protocol, 53))

    def test_original_selector_misses_cache(self):
        old = deepcopy(POLICY)
        old["spec"]["egress"][1]["to"][0]["podSelector"] = {"matchLabels": {"k8s-app": "kube-dns"}}
        self.assertFalse(permits(old, "kube-system", {"k8s-app": "node-local-dns"}, "UDP", 53))

    def test_dns_label_in_other_namespace_is_denied(self):
        for namespace in ("default", "monitoring", "untrusted"):
            self.assertFalse(permits(POLICY, namespace, {"k8s-app": "node-local-dns"}, "UDP", 53))

    def test_unrelated_system_pods_are_denied(self):
        for labels in ({}, {"k8s-app": "other"}, {"app": "node-local-dns"}):
            self.assertFalse(permits(POLICY, "kube-system", labels, "TCP", 53))

    def test_cache_non_dns_ports_are_denied(self):
        for port in (80, 443, 8080, 9253, 9353):
            self.assertFalse(permits(POLICY, "kube-system", {"k8s-app": "node-local-dns"}, "TCP", port))
        self.assertFalse(permits(POLICY, "kube-system", {"k8s-app": "node-local-dns"}, "SCTP", 53))

    def test_external_resolver_is_not_allowed(self):
        self.assertFalse(permits(POLICY, None, {}, "UDP", 53))
        self.assertFalse(permits(POLICY, None, {}, "TCP", 443))

    def test_overbroad_rule_is_detectable(self):
        for peers in (None, [], [{}]):
            widened = deepcopy(POLICY)
            if peers is None:
                del widened["spec"]["egress"][1]["to"]
            else:
                widened["spec"]["egress"][1]["to"] = peers
            self.assertTrue(permits(widened, None, {}, "UDP", 53))

    def test_existing_namespace_traffic_and_isolation(self):
        self.assertTrue(permits(POLICY, "online-shop-dev", {"app.kubernetes.io/name": "currencyservice"}, "TCP", 7000))
        self.assertEqual({}, POLICY["spec"]["podSelector"])
        self.assertEqual(["Ingress", "Egress"], POLICY["spec"]["policyTypes"])
        self.assertEqual([{"from": [{"podSelector": {}}]}], POLICY["spec"]["ingress"])
        self.assertEqual({"to": [{"podSelector": {}}]}, POLICY["spec"]["egress"][0])


if __name__ == "__main__":
    unittest.main(verbosity=2)
