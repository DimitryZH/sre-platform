"""Focused offline policy checks for the new roots and isolated delivery bundle."""
import argparse
import ipaddress
import json
from pathlib import Path
import re
import subprocess

import hcl2
import yaml
from tool import BUNDLE, ROOT, require

BASE = "cf9a91618fc3b2dd115aaa48ff941b23ff8c5c83"


def configuration(directory):
    result = {"resource": [], "data": [], "terraform": [], "provider": [], "variable": []}
    for p in sorted(Path(directory).glob("*.tf")):
        require(not p.name.endswith("_override.tf"), "Private backend override must not enter offline/source checks")
        with p.open(encoding="utf-8") as stream:
            parsed = hcl2.load(stream)
        for key, value in parsed.items():
            result.setdefault(key, []).extend(value if isinstance(value, list) else [value])
    return result


def resources(config):
    return {(kind, name): attributes for block in config["resource"] for kind, entries in block.items() for name, attributes in entries.items()}


def infra(bootstrap, runtime):
    b, r = resources(bootstrap), resources(runtime)
    allowed_b = {"google_project_service", "google_storage_bucket", "google_service_account", "google_project_iam_member", "google_project_iam_custom_role", "google_storage_bucket_iam_member", "google_service_account_iam_member", "google_billing_budget"}
    allowed_r = {"google_compute_network", "google_compute_subnetwork", "google_compute_router", "google_compute_router_nat", "google_compute_firewall", "google_container_cluster", "google_container_node_pool"}
    require({k for k, n in b} <= allowed_b and {k for k, n in r} <= allowed_r, "Unexpected Terraform resource or project ownership")
    for config in (bootstrap, runtime):
        require(any("google_project" in d and "target" in d["google_project"] for d in config["data"]), "Existing project data reference required")
        raw = json.dumps(config)
        require(not any(s in raw for s in ("allUsers", "allAuthenticatedUsers", "roles/owner", "roles/editor", "roles/billing.admin", "local-exec", "remote-exec", "sre-platform-staging")), "Public/broad IAM or legacy/executable Terraform input")
        require('"required_version": "= 1.17.3"' in raw and '"version": "= 8.12.0"' in raw, "Exact Terraform/provider pins required")
        require(not any("default" in item["project_id"] for item in config["variable"] if "project_id" in item), "No operator project default")
    bucket = b[("google_storage_bucket", "state")]
    require(bucket["uniform_bucket_level_access"] is True and bucket["public_access_prevention"] == "enforced" and bucket["force_destroy"] is False, "State bucket access/deletion boundary")
    require(bucket["lifecycle"][0]["prevent_destroy"] is True and bucket["versioning"][0]["enabled"] is True, "Protected versioned state required")
    require(bucket["soft_delete_policy"][0]["retention_duration_seconds"] == 604800, "Bounded state soft delete required")
    require(not any("backend" in t for t in bootstrap["terraform"]), "Bootstrap must start in new local state")
    require(any(t.get("backend") == [{"gcs": {}}] for t in runtime["terraform"]), "Runtime backend must be partial GCS, without legacy bucket")
    require(len([1 for k, n in b if k == "google_service_account"]) == 2, "Only provisioner/node accounts")
    require(b[("google_service_account_iam_member", "act_as_node")]["role"] == "roles/iam.serviceAccountUser", "Scoped node actAs required")
    net = r[("google_compute_network", "dev")]
    require(net["auto_create_subnetworks"] is False, "Dedicated custom VPC required")
    require(r[("google_compute_subnetwork", "dev")]["private_ip_google_access"] is True, "Private Google Access required")
    nat = r[("google_compute_router_nat", "dev")]
    require(nat["source_subnetwork_ip_ranges_to_nat"] == "LIST_OF_SUBNETWORKS" and len(nat["subnetwork"]) == 1, "NAT scope must be one reviewed subnet")
    cluster, pool = r[("google_container_cluster", "dev")], r[("google_container_node_pool", "dev")]
    require(cluster["location"] == pool["location"] == "us-central1-a", "One approved zone only")
    require(cluster["initial_node_count"] == 0 and "remove_default_node_pool" not in cluster, "No transient initial pool on GKE 1.37+")
    require(cluster["private_cluster_config"][0]["enable_private_nodes"] is True, "Private nodes required")
    endpoints = cluster["control_plane_endpoints_config"][0]
    require(endpoints["ip_endpoints_config"][0]["enabled"] is False and endpoints["dns_endpoint_config"][0]["allow_external_traffic"] is True, "DNS endpoint only")
    require(cluster["datapath_provider"] == "ADVANCED_DATAPATH" and cluster["deletion_protection"] is False, "Reviewed network/cleanup settings required")
    require(cluster["logging_config"][0]["enable_components"] == ["SYSTEM_COMPONENTS"], "System logs only")
    require(cluster["monitoring_config"][0]["managed_prometheus"][0]["enabled"] is False, "No duplicate managed Prometheus")
    require(pool["node_count"] == 1 and "autoscaling" not in pool, "One fixed node")
    node = pool["node_config"][0]
    require(node["machine_type"] == "e2-standard-4" and node["image_type"] == "COS_CONTAINERD" and node["disk_type"] == "pd-standard" and node["disk_size_gb"] == 50, "Reviewed node/disk footprint")
    require(node["service_account"] == "${var.node_email}" and node["workload_metadata_config"][0]["mode"] == "GKE_METADATA", "Dedicated node identity and workload isolation")
    for (kind, name), attrs in r.items():
        if kind == "google_compute_firewall":
            require(attrs["direction"] == "EGRESS" and attrs["target_service_accounts"] == ["${var.node_email}"], "No public ingress or unscoped firewall")
    return {"bootstrapResourceBlocks": len(b), "runtimeResourceBlocks": len(r), "fixedNodes": 1,
            "diskQuota": {"steadyGiB": 60, "peakGiB": 110, "DISKS_TOTAL_GB": 100, "SSD_TOTAL_GB": 10}}


def private_inputs(values):
    """Validate private operator CIDRs offline, before any future init/plan/apply."""
    networks = [ipaddress.ip_network(values[k], strict=True) for k in ("node_cidr", "pod_cidr", "service_cidr")]
    rfc1918 = [ipaddress.ip_network(s) for s in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]
    require([n.prefixlen for n in networks] == [24, 20, 24], "Expected /24 nodes, /20 Pods, /24 Services")
    require(all(n.version == 4 and any(n.subnet_of(p) for p in rfc1918) for n in networks), "RFC1918 IPv4 inputs required")
    require(not any(a.overlaps(b) for i, a in enumerate(networks) for b in networks[i + 1:]), "Operator CIDRs overlap")


def project_policy(project):
    require(project["kind"] == "AppProject" and project["metadata"] == {"name": "trail-supply-dev", "namespace": "argocd"}, "Unexpected AppProject identity")
    spec = project["spec"]
    require(spec["sourceRepos"] == ["https://github.com/DimitryZH/sre-platform"], "Unexpected project repository")
    require(spec["destinations"] == [{"namespace": "online-shop-dev", "server": "https://kubernetes.default.svc"}], "Unexpected project destination")
    require(spec["clusterResourceWhitelist"] == [], "No application cluster writes")
    require({(x["group"], x["kind"]) for x in spec["namespaceResourceWhitelist"]} == {("", "ConfigMap"), ("", "Service"), ("apps", "Deployment"), ("argoproj.io", "Rollout")}, "Unexpected application kind")
    require(set(spec) == {"sourceRepos", "destinations", "clusterResourceWhitelist", "namespaceResourceWhitelist"}, "Hidden AppProject privilege override")


def rbac_policy(documents):
    identities = {(d["kind"], d["metadata"].get("namespace"), d["metadata"]["name"]) for d in documents if d["kind"] in ("Role", "ClusterRole")}
    for d in documents:
        if d["kind"] in ("RoleBinding", "ClusterRoleBinding"):
            ref = d["roleRef"]
            namespace = d["metadata"].get("namespace") if ref["kind"] == "Role" else None
            require((ref["kind"], namespace, ref["name"]) in identities, "Binding references an unreviewed role")
            require(all(s["kind"] == "ServiceAccount" and s.get("namespace") in ("argocd", "argo-rollouts", "monitoring", "online-shop-dev") for s in d["subjects"]), "Unreviewed RBAC principal")
        if d["kind"] not in ("Role", "ClusterRole"):
            continue
        for rule in d["rules"]:
            require("*" not in rule["verbs"] and "*" not in rule["resources"] and "*" not in rule["apiGroups"], "No wildcard custom RBAC")
            if d["kind"] == "ClusterRole":
                require(set(rule["verbs"]) <= {"get", "list", "watch"} and "secrets" not in rule["resources"], "Cluster RBAC must be read-only without Secrets")
            if "secrets" in rule["resources"] and d["metadata"]["namespace"] != "monitoring":
                require("resourceNames" in rule and set(rule["verbs"]) <= {"get", "list", "watch"}, "Only named Rollouts notification Secret reads outside monitoring")


def non_activation(repository=ROOT):
    changed = subprocess.check_output(["git", "diff", "--name-only", BASE], cwd=repository).decode().splitlines()
    allowed = ("terraform/dev-bootstrap/", "terraform/dev-runtime/", "delivery/trail-supply-dev/")
    require(all(p.startswith(allowed) for p in changed), "Existing inputs changed outside implementation scope")
    untracked = subprocess.check_output(["git", "ls-files", "--others", "--exclude-standard"], cwd=repository).decode().splitlines()
    require(all(p.startswith(allowed) for p in untracked), "Untracked file outside implementation scope")
    old = subprocess.check_output(["git", "ls-tree", "-r", "--name-only", BASE], cwd=repository).decode().splitlines()
    references = 0
    for path in old:
        if not path.endswith((".yaml", ".yml")) or "/templates/" in path:
            continue
        raw = subprocess.check_output(["git", "show", BASE + ":" + path], cwd=repository)
        for d in yaml.safe_load_all(raw):
            if not isinstance(d, dict) or d.get("kind") not in ("Application", "ApplicationSet"):
                continue
            require(d["kind"] != "ApplicationSet", "Review generator boundary")
            references += 1
            sources = d["spec"].get("sources", [d["spec"]["source"]] if "source" in d["spec"] else [])
            for s in sources:
                p = s.get("path")
                if p:
                    require(p not in (".", "delivery", "terraform") and not p.startswith("delivery/"), "Implementation consumed by active source")
    return {"inspectedApplications": references, "activation": "none; materialization is separate, first manual sync requires authorization"}


def platform_policy(directory):
    """Inspect actual chart workloads and CR budgets, not just values keys."""
    directory = Path(directory)
    resources = []
    loader = type("PlatformLoader", (yaml.SafeLoader,), {})
    loader.add_constructor("tag:yaml.org,2002:value", lambda l, n: l.construct_scalar(n))
    for p in directory.glob("*.yaml"):
        resources.extend(d for d in yaml.load_all(p.read_bytes(), Loader=loader) if d)
    # Recompute from actual rendered manifests; an observation summary cannot
    # establish the budgets of bytes which will be installed.
    summary = [{"workloads": [{"kind": d["kind"], "name": d["metadata"]["name"], "spec": d["spec"]}
                               for d in resources if d["kind"] in ("Deployment", "StatefulSet", "DaemonSet", "Job", "Prometheus")]}]
    custom_roles = list(yaml.safe_load_all((BUNDLE / "rbac.yaml").read_bytes()))
    require(not any(d["kind"] in ("ClusterRole", "ClusterRoleBinding") for d in resources), "Disable chart-wide aggregate/write roles before adding reviewed discovery roles")
    rbac_policy(custom_roles)
    expected = {
        "argo-cd-argocd-application-controller": (200, 256, 500, 512),
        "argo-cd-argocd-repo-server": (100, 256, 250, 384),
        "argo-cd-argocd-server": (75, 128, 200, 256),
        "argo-cd-argocd-redis": (50, 64, 150, 128),
        "argo-rollouts": (75, 128, 200, 256),
        "kube-prometheus-stack-operator": (75, 128, 250, 256),
        "kube-prometheus-stack-kube-state-metrics": (50, 64, 100, 128),
        "kube-prometheus-stack-prometheus-node-exporter": (20, 32, 100, 64),
        "kube-prometheus-stack-prometheus": (300, 512, 750, 1024)}
    def budget(c):
        r = c["resources"]
        return (int(r["requests"]["cpu"].removesuffix("m")), int(r["requests"]["memory"].removesuffix("Mi")),
                int(r["limits"]["cpu"].removesuffix("m")), int(r["limits"]["memory"].removesuffix("Mi")))
    found = set()
    job_found = False
    for component in summary:
        for w in component["workloads"]:
            name, spec = w["name"], w["spec"]
            if name.endswith("applicationset-controller"):
                require(spec["replicas"] == 0, "ApplicationSet must be disabled")
                continue
            if w["kind"] == "Job":
                require(name == "argo-cd-argocd-redis-secret-init", "Unexpected installation Job")
                require(budget(spec["template"]["spec"]["containers"][0]) == (50, 64, 100, 128), "Transient Job budget drift")
                job_found = True
                continue
            require(name in expected and name not in found, "Unexpected/duplicate platform workload")
            found.add(name)
            require(spec.get("replicas", 1) == 1, "One platform replica required")
            if w["kind"] == "Prometheus":
                require(budget(spec) == expected[name], "Prometheus resource drift")
                require(not spec.get("containers") and not spec.get("initContainers"), "Unreviewed Prometheus container override")
                claim = spec["storage"]["volumeClaimTemplate"]["spec"]
                require(claim["resources"]["requests"]["storage"] == "10Gi" and claim["storageClassName"] == "standard-rwo", "Monitoring disk drift")
                require(spec["retention"] == "6h" and spec["retentionSize"] == "1GiB", "Bounded monitoring retention")
                continue
            pod = spec["template"]["spec"]
            require(len(pod["containers"]) == 1 and budget(pod["containers"][0]) == expected[name], "Controller resource/container drift")
            for init in pod.get("initContainers", []):
                require(name.endswith("repo-server") and init["name"] == "copyutil" and budget(init) == expected[name], "Unreviewed init container or budget")
            if pod.get("hostNetwork") or pod.get("hostPID"):
                require(name.endswith("prometheus-node-exporter"), "Unexpected host-namespace access")
            if name.endswith("operator"):
                arguments = pod["containers"][0]["args"]
                require("--namespaces=monitoring" in arguments and not any(a.startswith("--kubelet-service=") for a in arguments), "Operator write/discovery scope drift")
                for arg in ("--config-reloader-cpu-request=20m", "--config-reloader-cpu-limit=100m", "--config-reloader-memory-request=64Mi", "--config-reloader-memory-limit=128Mi"):
                    require(arg in arguments, "Known CR reloader budget drift")
    require(found == set(expected) and job_found, "Incomplete platform footprint")
    # Add the known Operator-generated reloader; classic init is a max, not a sum.
    totals = [sum(v[i] for v in expected.values()) + (20, 64, 100, 128)[i] for i in range(4)]
    require(totals == [965, 1632, 2600, 3136], "Steady platform capacity differs from plan")
    return {"steadyCpuRequestM": totals[0], "steadyMemoryRequestMi": totals[1], "steadyCpuLimitM": totals[2],
            "steadyMemoryLimitMi": totals[3], "temporaryJob": [50, 64, 100, 128],
            "applicationPlusPlatformRequests": [2235, 2744], "withSurgeJobSystemHeadroomRequests": [3585, 4920],
            "knownCRGeneratedResources": "One Prometheus Pod plus reloader/init maxima and 10Gi PVC; actual Operator PodSpec remains a pre-activation inspection gate"}


def check_all():
    result = infra(configuration(ROOT / "terraform/dev-bootstrap"), configuration(ROOT / "terraform/dev-runtime"))
    project_policy(yaml.safe_load((BUNDLE / "appproject.yaml").read_bytes()))
    rbac_policy(list(yaml.safe_load_all((BUNDLE / "rbac.yaml").read_bytes())))
    result["references"] = non_activation()
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--platform")
    parser.add_argument("--private-inputs", help="Ignored JSON runtime inputs; only validates CIDRs, never prints values")
    args = parser.parse_args()
    result = check_all()
    if args.platform:
        result["platform"] = platform_policy(args.platform)
    if args.private_inputs:
        private_inputs(json.loads(Path(args.private_inputs).read_bytes()))
        result["privateCidrs"] = "valid; target overlap/quota/authority still require future checks"
    print(json.dumps(result, indent=2))
