"""Offline controller RBAC/cache regressions; requires real pinned Helm output."""
import argparse
from copy import deepcopy
from pathlib import Path
import unittest

import yaml


BUNDLE = Path(__file__).resolve().parent
DOCUMENTS = list(yaml.safe_load_all((BUNDLE / "rbac.yaml").read_bytes()))
VALUES = yaml.safe_load((BUNDLE / "values/argo-cd.yaml").read_bytes())
INCLUSIONS = yaml.safe_load(VALUES["configs"]["cm"]["resource.inclusions"])
CORE_EXCLUSIONS = [{"apiGroups": ["events.k8s.io", "metrics.k8s.io"]},
                   {"apiGroups": [""], "kinds": ["Event"]},
                   {"apiGroups": ["coordination.k8s.io"], "kinds": ["Lease"]}]


def permits(sa, sa_namespace, namespace, group, resource, verb, name="", documents=DOCUMENTS):
    """Resolve repository bindings and additive rules; not live authorization."""
    roles = {(d["kind"], d["metadata"].get("namespace"), d["metadata"]["name"]): d
             for d in documents if d["kind"] in ("Role", "ClusterRole")}
    for binding in documents:
        if binding["kind"] not in ("RoleBinding", "ClusterRoleBinding"):
            continue
        if binding["kind"] == "RoleBinding" and binding["metadata"]["namespace"] != namespace:
            continue
        if not any(s["kind"] == "ServiceAccount" and s["name"] == sa and s.get("namespace") == sa_namespace
                   for s in binding["subjects"]):
            continue
        ref = binding["roleRef"]
        key = (ref["kind"], binding["metadata"].get("namespace") if ref["kind"] == "Role" else None, ref["name"])
        for rule in roles[key]["rules"]:
            if not all(value in rule[field] or "*" in rule[field] for field, value in
                       (("apiGroups", group), ("resources", resource), ("verbs", verb))):
                continue
            # A create request has no resourceName at RBAC authorization time.
            if rule.get("resourceNames") and (verb == "create" or name not in rule["resourceNames"]):
                continue
            return True
    return False


def matches(rule, group, kind, host):
    # Only exact and '*' patterns are used here. Mirror Argo CD v3.6.7
    # resources_filter.go/filtered_resource.go, not a generic glob library.
    return all(not rule.get(key) or value in rule[key] or "*" in rule[key]
               for key, value in (("apiGroups", group), ("kinds", kind), ("clusters", host)))


def excluded(inclusions, group, kind, host, exclusions=()):
    if any(matches(r, group, kind, host) for r in CORE_EXCLUSIONS + list(exclusions)):
        return True
    if any(matches(r, group, kind, host) for r in inclusions):
        return False
    return any(not r.get("clusters") or host in r["clusters"] or "*" in r["clusters"] for r in inclusions)


class ControllerRbac(unittest.TestCase):
    def rollouts(self, group, resource, verb, name="", namespace="argo-rollouts", sa="trail-supply-rollouts", sa_ns="argo-rollouts"):
        return permits(sa, sa_ns, namespace, group, resource, verb, name)

    def test_named_configmap_get_only(self):
        self.assertTrue(self.rollouts("", "configmaps", "get", "argo-rollouts-config"))
        for verb in ("list", "watch", "create", "update", "patch", "delete"):
            with self.subTest(verb=verb):
                self.assertFalse(self.rollouts("", "configmaps", verb, "argo-rollouts-config"))
        self.assertFalse(self.rollouts("", "configmaps", "get", "other-config"))

    def test_named_lease_reads_and_updates(self):
        for verb in ("get", "update"):
            self.assertTrue(self.rollouts("coordination.k8s.io", "leases", verb, "argo-rollouts-controller-lock"))
            self.assertFalse(self.rollouts("coordination.k8s.io", "leases", verb, "other-lock"))
        for verb in ("list", "watch", "patch", "delete", "deletecollection"):
            self.assertFalse(self.rollouts("coordination.k8s.io", "leases", verb, "argo-rollouts-controller-lock"))

    def test_lease_create_namespace_limitation_is_explicit(self):
        for name in ("", "argo-rollouts-controller-lock", "another-name"):
            self.assertTrue(self.rollouts("coordination.k8s.io", "leases", "create", name))
        documents = deepcopy(DOCUMENTS)
        role = next(d for d in documents if d["kind"] == "Role" and d["metadata"]["name"] == "trail-supply-rollouts-notifications")
        create = next(r for r in role["rules"] if r["resources"] == ["leases"] and r["verbs"] == ["create"])
        create["resourceNames"] = ["argo-rollouts-controller-lock"]
        self.assertFalse(permits("trail-supply-rollouts", "argo-rollouts", "argo-rollouts", "coordination.k8s.io", "leases", "create", documents=documents))

    def test_rollouts_principal_namespace_and_resource_boundaries(self):
        for resource, group, name in (("configmaps", "", "argo-rollouts-config"), ("leases", "coordination.k8s.io", "argo-rollouts-controller-lock")):
            self.assertFalse(self.rollouts(group, resource, "get", name, namespace="monitoring"))
            self.assertFalse(self.rollouts(group, resource, "get", name, namespace=None))
            self.assertFalse(self.rollouts(group, resource, "get", name, sa="other"))
            self.assertFalse(self.rollouts(group, resource, "get", name, sa_ns="default"))
        self.assertFalse(self.rollouts("", "secrets", "get", "argo-rollouts-config"))
        self.assertFalse(self.rollouts("", "configmaps", "create", "anything"))

    def test_monitor_status_update_only_and_scoped(self):
        for resource in ("servicemonitors/status", "podmonitors/status", "probes/status", "prometheusrules/status"):
            with self.subTest(resource=resource):
                self.assertTrue(permits("trail-supply-prometheus-operator", "monitoring", "monitoring", "monitoring.coreos.com", resource, "update"))
                for verb in ("get", "list", "watch", "create", "patch", "delete"):
                    self.assertFalse(permits("trail-supply-prometheus-operator", "monitoring", "monitoring", "monitoring.coreos.com", resource, verb))
                for namespace, sa_ns in (("online-shop-dev", "monitoring"), (None, "monitoring"), ("monitoring", "default")):
                    self.assertFalse(permits("trail-supply-prometheus-operator", sa_ns, namespace, "monitoring.coreos.com", resource, "update"))

    def test_no_wildcards_or_cluster_writes(self):
        for d in DOCUMENTS:
            if d["kind"] not in ("Role", "ClusterRole"):
                continue
            for rule in d["rules"]:
                for field in ("apiGroups", "resources", "verbs"):
                    self.assertNotIn("*", rule[field])
                if d["kind"] == "ClusterRole":
                    self.assertLessEqual(set(rule["verbs"]), {"get", "list", "watch"})


ALLOWED = [("", "ConfigMap", "configmaps"), ("", "Service", "services"), ("", "Pod", "pods"),
           ("apps", "Deployment", "deployments"), ("apps", "ReplicaSet", "replicasets"), ("argoproj.io", "Rollout", "rollouts")]
BLOCKED = [("batch", "Job"), ("batch", "CronJob"), ("", "Secret"), ("", "ServiceAccount"),
           ("", "Namespace"), ("", "Node"), ("", "PersistentVolumeClaim"), ("apps", "StatefulSet"),
           ("apps", "DaemonSet"), ("networking.k8s.io", "NetworkPolicy"), ("networking.k8s.io", "Ingress"),
           ("apiextensions.k8s.io", "CustomResourceDefinition"), ("autoscaling", "HorizontalPodAutoscaler")]


class CacheFilter(unittest.TestCase):
    def test_exact_allowlist_across_cluster_aliases(self):
        self.assertEqual([{"apiGroups": ["", "apps", "argoproj.io"], "clusters": ["*"],
                           "kinds": ["Deployment", "ReplicaSet", "Pod", "Service", "ConfigMap", "Rollout"]}], INCLUSIONS)
        for host in ("https://kubernetes.default.svc", "https://192.0.2.10:443", "https://other-alias.invalid:443"):
            for group, kind, _ in ALLOWED:
                self.assertFalse(excluded(INCLUSIONS, group, kind, host))
            for group, kind in BLOCKED:
                self.assertTrue(excluded(INCLUSIONS, group, kind, host))

    def test_original_rest_host_fail_open_is_reproduced(self):
        old = deepcopy(INCLUSIONS)
        old[0]["clusters"] = ["https://kubernetes.default.svc"]
        self.assertFalse(excluded(old, "batch", "Job", "https://192.0.2.10:443"))
        self.assertTrue(excluded(old, "batch", "Job", "https://kubernetes.default.svc"))

    def test_exclusions_take_precedence(self):
        for group, kind in (("", "Event"), ("coordination.k8s.io", "Lease"), ("metrics.k8s.io", "PodMetrics")):
            self.assertTrue(excluded(INCLUSIONS, group, kind, "any"))
        self.assertTrue(excluded(INCLUSIONS, "", "Pod", "any", [{"apiGroups": [""], "kinds": ["Pod"]}]))

    def test_selected_apis_have_namespace_reads_without_extra_grants(self):
        for group, _, resource in ALLOWED:
            for verb in ("get", "list", "watch"):
                self.assertTrue(permits("trail-supply-argocd-controller", "argocd", "online-shop-dev", group, resource, verb))
                self.assertFalse(permits("trail-supply-argocd-controller", "argocd", "default", group, resource, verb))
        for resource, group in (("jobs", "batch"), ("serviceaccounts", ""), ("secrets", "")):
            self.assertFalse(permits("trail-supply-argocd-controller", "argocd", "online-shop-dev", group, resource, "list"))
        self.assertTrue(permits("trail-supply-argocd-controller", "argocd", None, "", "namespaces", "get"))

    def test_real_helm_configmap_contains_the_filter(self):
        rendered = list(yaml.safe_load_all((RENDERED / "argo-cd.yaml").read_bytes()))
        cm = next(d for d in rendered if d and d["kind"] == "ConfigMap" and d["metadata"]["name"] == "argocd-cm")
        self.assertEqual(INCLUSIONS, yaml.safe_load(cm["data"]["resource.inclusions"]))
        self.assertFalse(VALUES["createClusterRoles"])
        self.assertFalse(VALUES["createAggregateRoles"])
        self.assertEqual("trail-supply-argocd-controller", VALUES["controller"]["serviceAccount"]["name"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rendered-platform", required=True, type=Path)
    args = parser.parse_args()
    RENDERED = args.rendered_platform
    unittest.main(argv=[__file__], verbosity=2)
