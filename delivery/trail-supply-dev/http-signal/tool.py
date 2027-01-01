"""Render a pinned, standalone HTTP signal bundle offline. No cluster operations."""
import argparse
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile

import yaml

BUNDLE = Path(__file__).resolve().parent


def require(ok, message):
    if not ok:
        raise ValueError(message)


def api_cidrs(inputs, fixture=False):
    require(set(inputs) == {"api_server_cidrs"}, "Only explicit API /32 inputs are accepted")
    cidrs = inputs["api_server_cidrs"]
    require(isinstance(cidrs, list) and 0 < len(cidrs) <= 4, "Supply one to four API host CIDRs")
    for cidr in cidrs:
        n = ipaddress.ip_network(cidr, strict=True)
        require(n.prefixlen == n.max_prefixlen and not (n.is_loopback or n.is_unspecified or n.is_multicast or n.is_link_local), "API egress requires exact unicast host CIDRs")
        if not fixture:
            documentation = ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24", "2001:db8::/32")
            require(not any(n.version == ipaddress.ip_network(d).version and n.subnet_of(ipaddress.ip_network(d)) for d in documentation), "Documentation address is an offline fixture only")
    require(len(set(cidrs)) == len(cidrs), "Duplicate API CIDR")
    return cidrs


def validate(values, documents, lock):
    workloads = [d for d in documents if d["kind"] in ("Deployment", "DaemonSet", "StatefulSet", "Job")]
    require(len(workloads) == 1 and workloads[0]["kind"] == "Deployment", "Exactly one proxy Deployment required")
    deployment = workloads[0]
    require(deployment["spec"]["replicas"] == 1 and deployment["spec"]["strategy"]["type"] == "Recreate", "No surge or autoscaling")
    pod = deployment["spec"]["template"]["spec"]
    require(not pod.get("initContainers") and len(pod["containers"]) == 1, "Unexpected helper image")
    require(not pod.get("hostNetwork") and not any(c.get("hostPort") for c in pod["containers"][0].get("ports", [])), "No host exposure")
    c = pod["containers"][0]
    require(c["image"] == lock["image"]["repository"] + "@" + lock["image"]["manifestDigest"], "Image pin drift")
    require(c["resources"] == {"requests": {"cpu": "100m", "memory": "128Mi"}, "limits": {"cpu": "250m", "memory": "256Mi"}}, "Proxy budget drift")
    require(c["securityContext"].get("readOnlyRootFilesystem") is True and c["securityContext"].get("allowPrivilegeEscalation") is False and c["securityContext"]["capabilities"]["drop"] == ["ALL"], "Proxy security drift")
    require(pod["securityContext"].get("runAsNonRoot") is True and pod["securityContext"].get("runAsUser") == 65532, "Proxy identity drift")
    require(pod["nodeSelector"] == {"kubernetes.io/os": "linux", "kubernetes.io/arch": "amd64"}, "Platform drift")
    require(values["providers"]["kubernetesCRD"]["namespaces"] == ["online-shop-dev"], "Discovery namespace widened")
    require(not values["providers"]["kubernetesCRD"]["allowCrossNamespace"] and not values["providers"]["kubernetesCRD"]["allowExternalNameServices"], "Cross-boundary backend access")
    require(not values["providers"]["kubernetesIngress"]["enabled"] and not values["providers"]["kubernetesGateway"]["enabled"] and not values["rbac"]["enabled"], "Unexpected provider/chart grants")
    for d in documents:
        require(d["kind"] not in ("ClusterRole", "ClusterRoleBinding", "PersistentVolumeClaim", "HorizontalPodAutoscaler", "Ingress", "Secret"), "Unexpected footprint or privilege")
        if d["kind"] == "Service":
            require(d["spec"].get("type", "ClusterIP") == "ClusterIP" and not d["spec"].get("externalIPs"), "External service exposure")
    for k in ("livenessProbe", "readinessProbe"):
        require(c[k]["httpGet"]["path"] == "/ping" and c[k]["httpGet"]["port"] != 8000, "Probe enters business signal")


def render(helm, output, private_inputs, fixture=False):
    lock = json.loads((BUNDLE / "inputs.json").read_bytes())
    archive = BUNDLE / lock["chart"]["archive"]
    require(hashlib.sha256(archive.read_bytes()).hexdigest() == lock["chart"]["sha256"], "Chart archive hash mismatch")
    cidrs = api_cidrs(private_inputs, fixture)
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    values = yaml.safe_load((BUNDLE / "values.yaml").read_bytes())
    override = {"image": {"registry": "docker.io", "repository": "library/traefik", "digest": lock["image"]["manifestDigest"], "tag": lock["image"]["tag"]}, "versionOverride": lock["image"]["tag"]}
    with tempfile.TemporaryDirectory() as temporary:
        temp = Path(temporary)
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("HELM_", "KUBE"))}
        for key in ("HELM_CONFIG_HOME", "HELM_CACHE_HOME", "HELM_DATA_HOME", "HELM_PLUGINS"):
            d = temp / key; d.mkdir(); env[key] = str(d)
        kc = temp / "kubeconfig"; kc.write_text("apiVersion: v1\nkind: Config\nclusters: []\ncontexts: []\nusers: []\n"); env["KUBECONFIG"] = str(kc)
        require(subprocess.check_output([helm, "version", "--template", "{{.Version}}"], env=env).decode().strip() == lock["helmVersion"], "Pinned Helm required")
        pinfile = temp / "image.json"; pinfile.write_text(json.dumps(override))
        raw = subprocess.check_output([helm, "template", lock["release"], str(archive), "--namespace", lock["namespace"], "--kube-version", lock["kubeVersion"], "-f", str(BUNDLE / "values.yaml"), "-f", str(pinfile)], env=env, timeout=90)
    docs = [d for d in yaml.safe_load_all(raw) if d]
    validate(values, docs, lock)
    (output / "traefik.yaml").write_bytes(raw)
    # Only the ten traefik.io CRDs required by the pinned provider informers.
    crds = []
    crd_sources = []
    with tarfile.open(archive, "r:gz") as chart:
        for member in chart.getmembers():
            if member.isfile() and member.name.startswith("traefik/crds/traefik.io_") and member.name.endswith(".yaml"):
                raw_crd = chart.extractfile(member).read()
                crd_sources.append(raw_crd.strip())
                crds.extend(d for d in yaml.safe_load_all(raw_crd) if d)
    require(len(crds) == 10 and all(d["spec"]["group"] == "traefik.io" for d in crds), "Unexpected CRD surface")
    (output / "crds.yaml").write_bytes(b"\n---\n".join(crd_sources) + b"\n")
    policies = list(yaml.safe_load_all((BUNDLE / "network-policy.yaml").read_bytes()))
    policies[0]["spec"]["egress"][-1]["to"] = [{"ipBlock": {"cidr": c}} for c in cidrs]
    (output / "network-policy.yaml").write_text(yaml.safe_dump_all(policies, sort_keys=False), encoding="utf-8")
    for name in ("resources.yaml", "recording-rules.yaml"):
        (output / name).write_bytes((BUNDLE / name).read_bytes())
    rule = yaml.safe_load((BUNDLE / "recording-rules.yaml").read_bytes())
    (output / "prometheus-rules.yaml").write_text(yaml.safe_dump({"groups": rule["spec"]["groups"]}, sort_keys=False), encoding="utf-8")
    index = {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in output.iterdir()}
    report = {"result": "offline-render-only", "fixtureOnly": fixture, "hashes": index, "proxyRequests": {"cpuM": 100, "memoryMi": 128}, "crds": 10, "routing": "stable-only; no Rollout/AnalysisTemplate changes", "approval": "owner review and separate execution authorization required"}
    (output / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--helm4", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--private-inputs", help="Ignored JSON with api_server_cidrs; never printed")
    p.add_argument("--offline-fixture", action="store_true")
    args = p.parse_args()
    require(bool(args.private_inputs) != args.offline_fixture, "Choose explicit private inputs OR offline fixture")
    inputs = json.loads(Path(args.private_inputs).read_bytes()) if args.private_inputs else {"api_server_cidrs": ["192.0.2.1/32"]}
    print(json.dumps(render(args.helm4, args.output, inputs, args.offline_fixture), indent=2))
