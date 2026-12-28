"""Bind the candidate's committed bytes; run with the pinned Container package."""
import argparse
import json
from pathlib import Path

from container_platform.dependency import canonical, digest
from container_platform.handoff import read_git
from container_platform.release_approval import schema_check
from container_platform.sre_verify import chart_inputs, documents, input_hashes

ROOT = "preparation/trail-supply"
VERIFIER = "44420428f554215205de926cbb9477e5b4ee1d94"


def descriptor(container, sre, revision):
    baseline = json.loads(read_git(container, VERIFIER,
                                   "docs/evidence/issue-21/baseline-descriptor.json"))
    chart = ROOT + "/charts/platform"
    application = ROOT + "/application.yaml"
    app_bytes = read_git(sre, revision, application)
    app = documents(app_bytes)[0]
    source = next(s for s in app["spec"]["sources"] if s.get("path"))
    values = source["helm"]["valueFiles"]
    baseline["sre"].update(
        revision=revision, chart=chart,
        chartInputsSha256=digest(canonical(input_hashes(chart_inputs(sre, revision, chart)))),
        argoApplication={"path": application, "sha256": digest(app_bytes)},
        values=[{"path": p.removeprefix("$values/"),
                 "sha256": digest(read_git(sre, revision, p.removeprefix("$values/")))}
                for p in values])
    schema_check(baseline, "gitops-handoff-v1.schema.json")
    return baseline


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--container-repository", required=True)
    parser.add_argument("--sre-repository", default=".")
    parser.add_argument("--revision", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    result = descriptor(args.container_repository, args.sre_repository, args.revision)
    with Path(args.output).open("xb") as output:
        output.write(canonical(result) + b"\n")
