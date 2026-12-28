# Immutable offline candidate observation

Related to #34. Verified implementation revision **A**:
`e0794664ae53bdfa32bdc716fe06fea3b071bcec`.
The subsequent evidence commit **B** contains only this evidence directory;
its full SHA is the PR HEAD and is reported separately in the coordination handoff.
No self-referential implementation SHA is used. The descriptor continues to verify
A; B is not represented as having undergone a separate complete handoff run.
The final owner-merged revision requires a later verification step.

## Results

| Operation | Result | Exit |
| --- | --- | ---: |
| Canonical Container release validation | offline rules passed | 0 |
| Real Helm candidate suite | 23 tests passed, zero failures/errors/skips | 0 |
| Container generate | release pass; SRE not evaluated; approval missing | 1 |
| Container verify, candidate A | release pass; SRE pass, no diagnostics; approval missing | 1 |

The full handoff is **blocked**, not PASS. The sole verification blocker is
`approval_missing`. There are no reported SRE configuration defects. These results
do not establish owner approval, current authorization/availability, runtime
equivalence or deployment acceptance.

The 33 rendered resources contain ten backend Deployments, exactly one frontend
Rollout, twelve internal Services (including frontend-canary) and ten ConfigMaps.
There is no loadgenerator workload/Service/ConfigMap, fault fixture, ingress,
Secret, init container, sidecar or helper image in the baseline. An independent
test renders the supported frontend Deployment alternative. Optional ingress
binding is also rendered offline with a dedicated example.invalid host.

Negatives exercise malformed/mutable/conflicting/unknown selectors, valid wrong
digests in both frontend paths, ignored digest consumption inside a scratch copy
of the actual archive, duplicated frontend, missing/active components, platform,
Service selector/port, required endpoint/env, unresolved ConfigMap and Redis
security/storage/resources/shutdown violations. Removing the selected vendored
dependency blocks. Generated final values overriding earlier conflicting runtime
selectors is tested explicitly.

`helm-tests.json` and `handoff-report.json` have identical original chart-file and
application-stream hashes. `candidate-inputs.json` records every committed source
chart, umbrella/archive, Application and ordered-values input at A. Only evidence
is added afterward; compare A to PR HEAD on those paths to confirm preservation.
All 54 active chart/environment/Argo inputs remain equal to baseline and no
`.github` file changes. `references.json` enumerates 31 Applications, sources,
ordered/inline overrides, sync policies and active file hashes. No ApplicationSet
or preparation-consuming generator/source was found.

## Exact bindings

| Input | SHA-256 |
| --- | --- |
| Candidate chart file-set (Container canonical hash map algorithm) | `385abb299b7fe76ebb184ec483f934f1e536681fab0bd0a739e54aea9b75a9ed` |
| Actual `online-shop-service-0.1.0.tgz` | `b7dbbb6272f98dda643ac0fdef9598590022866217cb840ec2e80a8c38b65cf4` |
| `application.yaml` | `52d28e36cb4b14849aca5c629164723458e906c0cc91187bc46918d2528fc8a5` |
| Ordered `values/runtime.yaml` | `c3de5d065536b97bbc95d569de756a82ec4a4a81210bdabaf07514860cac5192` |
| Ordered `values/selection.yaml` | `8da30a8deefe6d70b128840ce3aceb603a60535183f53b8284dee206335e7c7c` |
| Container-generated `image-values.json` | `19d759232e4c0f63b188798d8a0fe81f11b08f3d3a9fd0a671f8964e88cc1d44` |

The saved image-values file is an exact generated observation, never a manually
maintained image list or another ordered descriptor values input. Regenerate it
from the descriptor/release. Both generated invocations produced identical bytes.
The source chart's Chart.yaml is normalized to Helm's packaged metadata bytes;
all source members and actual archive members compare byte-for-byte. Bundle-local
`.gitattributes` keeps source text LF across Windows checkouts.

Canonical release revision: `03a19a5eb92dd1ea9fc4ba28007ed1c0154bbb24`;
manifest hash: `9d3c5c49433137a755bfb5c659fa36df58a1f060fb8926cd7215a6674b299e05`.
Release ID: `trail-supply-1.0.0-reconciled-1edc5da9dbbbbcb7d612034dcf4ed214`.
Publication set:
`trail-supply-1.0.0-set-sha256-af58981a7cc3a0fe3f74a0e2c48eac130f4cf452574221ff9e57a00369a2d0f2`.
Verifier revision: `44420428f554215205de926cbb9477e5b4ee1d94`.
Original AML source/handoff pins are unchanged; see [assessment](../docs/profile-assessment.md).

`upstream-inputs.json` records 70 immutable file bindings: original producer indexes
and bundles at the inventory pin, AML source/runtime records, manifest-referenced
reconciliation and its declared inputs, scoped owner authorization snapshot,
canonical runtime evidence hash set, profile and schema. Reconciliation input
hashes and runtime evidence hashes were checked against their recorded revisions.
Historical publication/equality confirmation is not application release approval.

## Commands and environment

The local preflight used Git 2.42.0.windows.2, Python 3.13.3 and Helm
v3.17.3+ge4da497. The exact Helm version template is `v3.17.3`.
Kubernetes `1.31.0` and additional API capabilities are recorded in descriptor.json.
`environment.json` records installed package versions and initial/resumed Git state;
`verifier-hashes.json` binds installed verifier modules/schema/profile to the pin.
Installed module and schema bytes matched the pinned checkout. A task-local venv
was prepared explicitly before offline checks, without changing project requirements.
No tool installation or dependency fetching occurs inside the checks.

Executed from SRE root using `.private/issue-34-venv/Scripts/python.exe` as Python,
with `.private/issue-34-container` as the separate pinned Container checkout:

```text
python preparation/trail-supply/scripts/descriptor.py --container-repository .private/issue-34-container --revision e0794664ae53bdfa32bdc716fe06fea3b071bcec --output .private/issue-34-descriptor.json
python -m container_platform.handoff generate --descriptor .private/issue-34-descriptor.json --container-repository .private/issue-34-container --output .private/issue-34-candidate-generation
python preparation/trail-supply/tests/offline.py --image-values .private/issue-34-generation/image-values.json --report .private/issue-34-tests.json
python preparation/trail-supply/scripts/references.py --output .private/issue-34-references-final.json
python -m container_platform.handoff verify --descriptor .private/issue-34-descriptor.json --container-repository .private/issue-34-container --sre-repository . --output .private/issue-34-candidate-verification
container-release .private/issue-34-container/releases/trail-supply-redis-reconciled-v2.json --repository .private/issue-34-container --format json
```

The preliminary `.private/issue-34-generation` was generated by the same pinned
CLI from its baseline descriptor before A existed. Its image bytes are exactly
equal to the subsequent candidate-descriptor generation saved here. Tests therefore
use the same generated values; no synthetic compatible fixture or fake approval
was used. Generate/verify CLI help and strict descriptor schema were inspected first.

Explicit packaging used task-isolated Helm config/cache/data/plugin directories:
`helm dependency update preparation/trail-supply/charts/platform --skip-refresh`.
Every dependency was local; no dependency download occurred. Actual rendering used
only Helm version/template with isolated homes/plugins and empty kubeconfig.
No cluster/cloud, hook execution, runtime/load/failure testing, image operation,
active GitOps edit, GitHub Actions edit, approval submission or merge occurred.

## Remaining handoff limits

Redis static settings agree with reconciled records. fsGroup-based ownership,
tmpfs mount flags/mode, aggregate memory sufficiency and shutdown need separate
SRE-owner/runtime review. The 256Mi emptyDir sizeLimit does not prove the 256Mi
memory limit sufficient. Probes/resources and Rollout behavior require later
authorized runtime acceptance. Namespace occupancy/session isolation must be
reviewed before any future activation. See the assessment for detailed assumptions.

Keep SRE and Container PRs Draft. The missing substantive owner application release
review remains separate from implementation review. Fresh authority/availability,
activation authorization, runtime acceptance and whole-application rollback
readiness are downstream work, not claims of this iteration.
