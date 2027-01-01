"""Review-only offline SLO candidate renderer. Never authorizes deployment."""
import argparse
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import re

import yaml
from container_platform.dependency import canonical, digest
from container_platform.handoff import read_git, profile_bytes
from container_platform.sre_verify import helm_render, input_hashes, verify_resources

BUNDLE = Path(__file__).resolve().parent
ROOT = BUNDLE.parents[2]
PARENT = BUNDLE.parent
spec = importlib.util.spec_from_file_location("approved_delivery", PARENT / "tool.py")
parent = importlib.util.module_from_spec(spec)
spec.loader.exec_module(parent)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def chart(path):
    return {p.relative_to(path).as_posix(): p.read_bytes() for p in sorted(path.rglob("*")) if p.is_file()}


def application(revision, descriptor):
    require(re.fullmatch(r"[a-f0-9]{40}", revision), "Full immutable delivery SHA required")
    app = parent.application(revision, descriptor)
    app["metadata"]["annotations"] = {"trail-supply/review-only": "approval_missing"}
    app["spec"]["sources"][0]["path"] = "preparation/trail-supply-slo/charts/platform"
    app["spec"]["ignoreDifferences"] = [{"group": "traefik.io", "kind": "TraefikService", "name": "trail-supply-weighted", "namespace": "online-shop-dev", "jsonPointers": ["/spec/weighted/services/0/weight", "/spec/weighted/services/1/weight"]}]
    app["spec"]["syncPolicy"]["syncOptions"].append("RespectIgnoreDifferences=true")
    return app


def review(container, helm3, helm4, output, revision=None):
    lock = json.loads((PARENT / "inputs.json").read_bytes())
    raw = read_git(container, lock["containerRevision"], lock["approvedDescriptor"])
    require(digest(raw) == lock["approvedDescriptorSha256"], "Historical descriptor changed")
    descriptor = json.loads(raw)
    profile_raw = profile_bytes()
    require(digest(profile_raw) == descriptor["profile"]["sha256"], "Profile changed")
    images_raw = (PARENT / "generated/image-values.json").read_bytes()
    require(images_raw == read_git(ROOT, descriptor["sre"]["revision"], parent.IMAGE_PATH), "Generated image bytes changed")
    images = json.loads(images_raw)
    values = [(ROOT / ref["path"]).read_bytes() for ref in descriptor["sre"]["values"]]
    for raw, ref in zip(values, descriptor["sre"]["values"]):
        require(digest(raw) == ref["sha256"], "Approved ordered values changed")
    inputs = chart(ROOT / "preparation/trail-supply-slo/charts/platform")
    old_inputs = chart(ROOT / descriptor["sre"]["chart"])
    effective, resources, provenance = helm_render(inputs, values, images, descriptor["renderer"], descriptor["sre"], helm3)
    diagnostics = verify_resources(effective, resources, images, json.loads(profile_raw), descriptor["sre"])
    require(not diagnostics, "Configuration diagnostics: " + str(diagnostics))
    _, old, _ = helm_render(old_inputs, values, images, descriptor["renderer"], descriptor["sre"], helm3)
    before, after = parent.normalized(old), parent.normalized(resources)
    changed = [k for k in before if before[k] != after.get(k)]
    require(len(changed) == 1 and "/Rollout/" in changed[0], "Unexpected existing-resource changes")
    require(before[changed[0]]["spec"]["template"] == after[changed[0]]["spec"]["template"], "Pod configuration changed")
    native, parity = parent.native_render(helm4, inputs, values + [images_raw], descriptor["sre"], descriptor["renderer"])
    require(parent.normalized(native) == after, "Native Helm parity failed")
    renderer = dict(descriptor["renderer"], kubeVersion="1.37.0")
    current, _ = parent.native_render(helm4, inputs, values + [images_raw], descriptor["sre"], renderer)
    require(parent.normalized(current) == after, "GKE capability parity failed")
    out = Path(output)
    out.mkdir(parents=True, exist_ok=False)
    (out / "application-render.yaml").write_text(yaml.safe_dump_all(resources, sort_keys=False), encoding="utf-8")
    rules = yaml.safe_load((BUNDLE / "recording-rules.yaml").read_bytes())
    (out / "rules.yaml").write_text(yaml.safe_dump({"groups": rules["spec"]["groups"]}), encoding="utf-8")
    blocked = deepcopy(descriptor)
    blocked["approval"] = None
    blocked["sre"]["chart"] = "preparation/trail-supply-slo/charts/platform"
    blocked["sre"]["chartInputsSha256"] = digest(canonical(input_hashes(inputs)))
    if revision:
        require(read_git(ROOT, revision, "delivery/trail-supply-dev/slo-delivery/tool.py").replace(b"\r\n", b"\n") == Path(__file__).read_bytes().replace(b"\r\n", b"\n"), "Run committed tool")
        for name, content in inputs.items():
            require(read_git(ROOT, revision, blocked["sre"]["chart"] + "/" + name) == content, "Uncommitted chart")
        for ref, content in zip(descriptor["sre"]["values"], values):
            require(read_git(ROOT, revision, ref["path"]) == content, "Uncommitted ordered values")
        require(read_git(ROOT, revision, parent.IMAGE_PATH) == images_raw, "Uncommitted images")
        for path in BUNDLE.glob("*.yaml"):
            require(read_git(ROOT, revision, path.relative_to(ROOT).as_posix()).replace(b"\r\n", b"\n") == path.read_bytes().replace(b"\r\n", b"\n"), "Uncommitted delivery artifact")
        blocked["sre"]["revision"] = revision
        app_path = "preparation/trail-supply-slo/application.yaml"
        blocked["sre"]["argoApplication"] = {"path": app_path, "sha256": digest(read_git(ROOT, revision, app_path))}
        (out / "descriptor.blocked.json").write_bytes(canonical(blocked) + b"\n")
        (out / "application.review-only.json").write_bytes(canonical(application(revision, blocked)) + b"\n")
        for path in BUNDLE.glob("*.yaml"):
            (out / path.name).write_bytes(path.read_bytes())
    report = {"status": "BLOCKED", "configuration": "PASS", "diagnostics": diagnostics, "nativeHelmParity": "PASS", "approval": "approval_missing", "contract": "handoff_chart_unsupported: new candidate path requires coordinated Container contract change", "release": "not rerun; immutable historical release preserved", "resources": len(resources), "changedExistingResources": changed, "addedResources": sorted(set(after) - set(before)), "podTemplateUnchanged": True, "imagesSha256": digest(images_raw), "chartInputsSha256": blocked["sre"]["chartInputsSha256"], "renderer": provenance, "native": parity, "files": {p.name: digest(p.read_bytes()) for p in sorted(out.iterdir())}}
    (out / "report.json").write_bytes(canonical(report) + b"\n")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--container-repository", required=True)
    parser.add_argument("--helm3", required=True)
    parser.add_argument("--helm4", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--revision")
    args = parser.parse_args()
    print(json.dumps(review(args.container_repository, args.helm3, args.helm4, args.output, args.revision), indent=2))
