"""Offline delivery materialization and native Helm parity; never contacts a cluster."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

import yaml
from container_platform.dependency import canonical, digest
from container_platform.handoff import read_git, release_inputs
from container_platform.release_approval import schema_check, verify_snapshot
from container_platform.sre_verify import chart_inputs, documents, helm_render, input_hashes

BUNDLE = Path(__file__).resolve().parent
ROOT = BUNDLE.parents[1]
PREFIX = "delivery/trail-supply-dev"
CONTAINER = "0621983401fcc0e29561f1745962a3d4b13e15ce"
CANDIDATE = "81240e8262f25d66bd2d69c18e5bf8b37987bd5d"
DESCRIPTOR = "docs/evidence/issue-21/approved-sre-81240e8/descriptor.json"
DESCRIPTOR_HASH = "c811b6318acd4b20b9a0116e2f9eb837a2c701dcb5f2e30d6c11065c09cd31df"
IMAGE_PATH = PREFIX + "/generated/image-values.json"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def write_json(path, value):
    path.write_bytes(canonical(value) + b"\n")


def approved_context(container, repository=ROOT):
    lock = json.loads((BUNDLE / "inputs.json").read_bytes())
    require({key: lock.get(key) for key in ("containerRevision", "sreCandidateRevision", "approvedDescriptor", "approvedDescriptorSha256")} == {
        "containerRevision": CONTAINER, "sreCandidateRevision": CANDIDATE,
        "approvedDescriptor": DESCRIPTOR, "approvedDescriptorSha256": DESCRIPTOR_HASH},
        "Delivery pins disagree with inputs.json")
    raw = read_git(container, CONTAINER, DESCRIPTOR)
    require(digest(raw) == DESCRIPTOR_HASH, "Approved descriptor bytes changed")
    descriptor = json.loads(raw)
    schema_check(descriptor, "gitops-handoff-v1.schema.json")
    require(descriptor["sre"]["revision"] == CANDIDATE, "Unexpected SRE binding")
    approval = descriptor["approval"]
    require(approval is not None, "Approved descriptor requires owner approval evidence")
    verify_snapshot(read_git(container, approval["revision"], approval["path"]), approval, descriptor["release"])
    images, identities, profile = release_inputs(descriptor, container)
    inputs = chart_inputs(repository, CANDIDATE, descriptor["sre"]["chart"])
    require(digest(canonical(input_hashes(inputs))) == descriptor["sre"]["chartInputsSha256"], "Candidate chart hash mismatch")
    runtime = []
    for ref in descriptor["sre"]["values"]:
        raw = read_git(repository, CANDIDATE, ref["path"])
        require(digest(raw) == ref["sha256"], "Approved runtime values hash mismatch")
        runtime.append(raw)
    return descriptor, images, inputs, runtime


def application(revision, descriptor):
    require(re.fullmatch(r"[a-f0-9]{40}", revision) is not None, "Full delivery commit SHA required")
    sre = descriptor["sre"]
    return {
        "apiVersion": "argoproj.io/v1alpha1", "kind": "Application",
        "metadata": {"name": "trail-supply-dev", "namespace": "argocd"},
        "spec": {
            "project": "trail-supply-dev",
            "destination": {"server": "https://kubernetes.default.svc", "namespace": sre["namespace"]},
            "sources": [
                {"repoURL": sre["repository"], "targetRevision": revision,
                 "path": sre["chart"], "helm": {"releaseName": sre["releaseName"],
                    "kubeVersion": descriptor["renderer"]["kubeVersion"],
                    "apiVersions": descriptor["renderer"]["apiVersions"],
                    "valueFiles": ["$values/" + r["path"] for r in sre["values"]] + ["$values/" + IMAGE_PATH]}},
                {"repoURL": sre["repository"], "targetRevision": revision, "ref": "values"}],
            "syncPolicy": {"syncOptions": ["FailOnSharedResource=true"]}}}


def delivery_chart_inputs(repository, revision, descriptor, approved_inputs):
    # Argo CD cannot check out different revisions of the same repository for
    # a chart and its $values. Bind both to one SHA, without changing approval.
    inputs = chart_inputs(repository, revision, descriptor["sre"]["chart"])
    require(inputs == approved_inputs, "Delivery source changed approved chart/dependency bytes")
    return inputs


def materialize(repository, container, revision, output):
    descriptor, images, inputs, runtime = approved_context(container, repository)
    # read_git rejects moving refs, missing commits, symlinks and submodules.
    require(read_git(repository, revision, PREFIX + "/tool.py").replace(b"\r\n", b"\n") == Path(__file__).read_bytes().replace(b"\r\n", b"\n"), "Run the tool from the requested delivery revision")
    delivery_chart_inputs(repository, revision, descriptor, inputs)
    app = application(revision, descriptor)
    for ref in descriptor["sre"]["values"]:
        require(read_git(repository, revision, ref["path"]) == read_git(repository, CANDIDATE, ref["path"]), "Delivery source changed approved runtime bytes")
    image_bytes = canonical(images) + b"\n"
    require(read_git(repository, revision, IMAGE_PATH) == image_bytes, "Committed images must be Container-generated exact bytes")
    project = read_git(repository, revision, PREFIX + "/appproject.yaml")
    from checks import project_policy
    project_policy(yaml.safe_load(project))
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    write_json(output / "application.json", app)
    (output / "appproject.yaml").write_bytes(project)
    for name, raw in zip(("runtime.yaml", "selection.yaml", "image-values.json"), runtime + [image_bytes]):
        (output / name).write_bytes(raw)
    manifest = {"deliveryRevision": revision, "approvedSreRevision": CANDIDATE,
                "containerRevision": CONTAINER, "approvedDescriptorSha256": DESCRIPTOR_HASH,
                "files": {p.name: digest(p.read_bytes()) for p in sorted(output.iterdir())}}
    write_json(output / "materialization.json", manifest)
    return manifest


def normalized(resources):
    result = {}
    for resource in resources:
        key = "/".join((resource["apiVersion"], resource["kind"], resource["metadata"].get("namespace", "online-shop-dev"), resource["metadata"]["name"]))
        require(key not in result, "Duplicate rendered resource")
        result[key] = resource
    return result


def native_render(executable, inputs, value_inputs, sre, renderer):
    """Execute the upstream Helm binary with Argo CD v3.6.7 template arguments.

    This is not a replacement template renderer or a running repo-server test.
    Argo's util/helm/cmd.go uses chart, --name-template, namespace, values,
    Kubernetes/API capabilities and --include-crds. No plugins/build/network.
    """
    with tempfile.TemporaryDirectory(prefix="trail-supply-native-") as temporary:
        root = Path(temporary)
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("HELM_", "KUBE"))}
        for key in ("HELM_CONFIG_HOME", "HELM_CACHE_HOME", "HELM_DATA_HOME", "HELM_PLUGINS"):
            p = root / key
            p.mkdir()
            env[key] = str(p)
        config = root / "kubeconfig"
        config.write_text("apiVersion: v1\nkind: Config\nclusters: []\ncontexts: []\nusers: []\n")
        env["KUBECONFIG"] = str(config)
        def run(args):
            r = subprocess.run([str(executable), *args], capture_output=True, env=env, timeout=60)
            require(r.returncode == 0, "Native Helm rejected inputs; no network retry or fallback")
            return r.stdout
        version = run(["version", "--template", "{{.Version}}"])
        require(version.strip() == b"v4.3.3", "Native Argo Helm must be exactly v4.3.3")
        chart = root / "chart"
        for name, raw in inputs.items():
            p = chart / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(raw)
        args = ["template", str(chart), "--name-template", sre["releaseName"], "--namespace", sre["namespace"], "--kube-version", renderer["kubeVersion"]]
        for api in renderer["apiVersions"]:
            args += ["--api-versions", api]
        for i, raw in enumerate(value_inputs):
            p = root / f"values-{i}.yaml"
            p.write_bytes(raw)
            args += ["--values", str(p)]
        args += ["--include-crds"]
        raw = run(args)
        return documents(raw), {"helmVersion": version.decode().strip(), "streamSha256": digest(raw),
                               "resourcesSha256": digest(canonical(normalized(documents(raw)))),
                               "orderedValuesSha256": [digest(b) for b in value_inputs]}


def parity(repository, container, revision, directory, helm4, helm3="helm"):
    descriptor, images, inputs, runtime = approved_context(container, repository)
    delivery_inputs = delivery_chart_inputs(repository, revision, descriptor, inputs)
    directory = Path(directory)
    app = json.loads((directory / "application.json").read_bytes())
    require(app == application(revision, descriptor), "Application differs from exact manual immutable delivery contract")
    manifest = json.loads((directory / "materialization.json").read_bytes())
    require(set(manifest) == {"deliveryRevision", "approvedSreRevision", "containerRevision", "approvedDescriptorSha256", "files"}, "Materialization fields mismatch")
    require(manifest["deliveryRevision"] == revision and manifest["approvedSreRevision"] == CANDIDATE and manifest["containerRevision"] == CONTAINER and manifest["approvedDescriptorSha256"] == DESCRIPTOR_HASH, "Materialization binding mismatch")
    require(set(manifest["files"]) == {"application.json", "appproject.yaml", "runtime.yaml", "selection.yaml", "image-values.json"}, "Materialized file set mismatch")
    for name, expected in manifest["files"].items():
        require(name in ("application.json", "appproject.yaml", "runtime.yaml", "selection.yaml", "image-values.json"), "Unexpected materialized input")
        require(digest((directory / name).read_bytes()) == expected, "Materialized input hash mismatch")
    require((directory / "appproject.yaml").read_bytes() == read_git(repository, revision, PREFIX + "/appproject.yaml"), "AppProject changed after materialization")
    from checks import project_policy
    project_policy(yaml.safe_load((directory / "appproject.yaml").read_bytes()))
    image_bytes = canonical(images) + b"\n"
    require(read_git(repository, revision, IMAGE_PATH) == image_bytes, "Committed images are not canonical generation")
    actual_values = [(directory / p).read_bytes() for p in ("runtime.yaml", "selection.yaml", "image-values.json")]
    require(actual_values == runtime + [image_bytes], "Ordered delivery values differ from approved inputs")
    for ref in descriptor["sre"]["values"]:
        require(read_git(repository, revision, ref["path"]) == read_git(repository, CANDIDATE, ref["path"]), "Values source SHA changed runtime bytes")
    effective, approved_resources, provenance = helm_render(inputs, runtime, images, descriptor["renderer"], descriptor["sre"], helm3)
    actual_resources, native = native_render(helm4, delivery_inputs, actual_values, descriptor["sre"], descriptor["renderer"])
    require(normalized(approved_resources) == normalized(actual_resources), "Native delivery resources differ from approved render")
    target_renderer = dict(descriptor["renderer"], kubeVersion="1.37.0")
    target_resources, target_native = native_render(helm4, delivery_inputs, actual_values, descriptor["sre"], target_renderer)
    require(normalized(approved_resources) == normalized(target_resources), "Proposed GKE capability render differs from approved render")
    return {"result": "offline_native_helm_parity", "deliveryRevision": revision,
            "chartSourceRevision": revision, "approvedChartBytesEqual": True,
            "approvedSreRevision": CANDIDATE, "containerRevision": CONTAINER,
            "approvedDescriptorSha256": DESCRIPTOR_HASH, "resources": len(actual_resources),
            "native": native, "proposedGkeCapabilities": target_native, "approvedRendering": provenance,
            "limitations": ["Native Helm 4.3.3, matching the selected Argo CD tooling/arguments; no repo-server, cluster or controller process was run.",
                            "Approved rendering capabilities are not the future GKE API discovery result.",
                            "Full Container approval verification is reported separately; this adapter does not modify the Container descriptor/schema.",
                            "Fresh authority, availability, execution authorization and runtime acceptance remain required."]}


def render_platform(output, helm):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    lock = json.loads((BUNDLE / "inputs.json").read_bytes())
    summary = []
    # Values/archives are task-reviewed, but Helm may create random controller
    # bootstrap Secrets. Never publish those values or call their bytes deterministic.
    for name, settings in lock["charts"].items():
        archive = BUNDLE / settings["archive"]
        require(digest(archive.read_bytes()) == settings["sha256"], "Controller archive hash mismatch")
        with tempfile.TemporaryDirectory(prefix="trail-platform-") as temporary:
            root = Path(temporary)
            env = dict(os.environ)
            for key in list(env):
                if key.upper().startswith(("HELM_", "KUBE")):
                    del env[key]
            for key in ("HELM_CONFIG_HOME", "HELM_CACHE_HOME", "HELM_DATA_HOME", "HELM_PLUGINS"):
                p = root / key
                p.mkdir()
                env[key] = str(p)
            p = root / "kubeconfig"
            p.write_text("apiVersion: v1\nkind: Config\nclusters: []\ncontexts: []\nusers: []\n")
            env["KUBECONFIG"] = str(p)
            version = subprocess.check_output([str(helm), "version", "--template", "{{.Version}}"], env=env)
            require(version.strip() == b"v4.3.3", "Platform renderer must be Helm 4.3.3")
            result = subprocess.run([str(helm), "template", name, str(archive), "--namespace", settings["namespace"],
                                     "--kube-version", "1.37.0", "--include-crds", "-f", str(BUNDLE / "values" / (name + ".yaml"))], env=env, capture_output=True, timeout=90)
            require(result.returncode == 0, "Platform Helm rendering failed")
        (output / (name + ".yaml")).write_bytes(result.stdout)
        # Helm 4 emits YAML 1.2 CRD scalars that PyYAML 1.1 tags as value.
        loader = type("CRDLoader", (yaml.SafeLoader,), {})
        loader.add_constructor("tag:yaml.org,2002:value", lambda l, n: l.construct_scalar(n))
        resources = [d for d in yaml.load_all(result.stdout, Loader=loader) if d]
        workloads = []
        for r in resources:
            require(r["kind"] != "Ingress" and not (r["kind"] == "Service" and r["spec"].get("type") in ("LoadBalancer", "NodePort")), "Unexpected platform exposure")
            if r["kind"] in ("Deployment", "StatefulSet", "DaemonSet", "Job", "Prometheus"):
                workloads.append({"kind": r["kind"], "name": r["metadata"]["name"], "spec": r["spec"]})
        summary.append({"chart": name, "archiveSha256": settings["sha256"], "workloads": workloads,
                        "resourceKinds": {k: sum(r["kind"] == k for r in resources) for k in sorted({r["kind"] for r in resources})}})
    write_json(output / "summary.json", summary)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=["materialize", "parity", "render-platform"])
    parser.add_argument("--revision")
    parser.add_argument("--container-repository")
    parser.add_argument("--sre-repository", default=str(ROOT))
    parser.add_argument("--output", required=True)
    parser.add_argument("--helm4")
    parser.add_argument("--helm3", default="helm")
    args = parser.parse_args()
    if args.operation == "materialize":
        require(args.revision and args.container_repository, "Explicit revision and pinned Container repository required")
        materialize(args.sre_repository, args.container_repository, args.revision, args.output)
    elif args.operation == "parity":
        require(args.revision and args.container_repository and args.helm4, "Explicit pins and native renderer required")
        report = parity(args.sre_repository, args.container_repository, args.revision, args.output, args.helm4, args.helm3)
        write_json(Path(args.output) / "parity-report.json", report)
        print(json.dumps({k: v for k, v in report.items() if k not in ("approvedRendering", "native")}, indent=2))
    else:
        require(args.helm4, "Explicit native renderer required")
        render_platform(args.output, args.helm4)


if __name__ == "__main__":
    main()
