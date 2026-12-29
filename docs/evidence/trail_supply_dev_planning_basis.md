# Trail Supply dev planning basis

Read with [the activation plan](../plans/trail_supply_dev_activation_plan.md).
This appendix records sizing, prices and offline observations; it is not runtime
evidence, an executable configuration or an authorization. Sources were checked
on **2026-12-29**. No target-project API/resource inventory was performed.

## Provenance and observations

Repository preflight: clean local HEAD `02b21f641daeb3818ec0a73ff4be1f4739e86e9c`,
then ordinary fetch confirmed main
`f7cc97ae2b5d91ea7f3035e58d83eb0f66fcfda4`. Only PR #35 merge separates those
trees; planning branch starts from main. Applicable instructions are the supplied
AGENTS instructions; no additional tracked AGENTS.md was found. Issue #36 has no
comments at inspection. Prior SRE #34 and Container #21 evidence is historical
offline/adoption input, not proof of a running platform in the new project.

Explicitly fetched Container merge
`4d916edd22f4e806b76ce77bc128c86dccf2cd6e` into a separate detached checkout.
Installed its package/dependencies in a task-local venv before offline work.
Git 2.42.0.windows.2, Python 3.13.3, Helm v3.17.3+ge4da497. The approved descriptor
at `docs/evidence/issue-21/approved-sre-f7cc97a/descriptor.json` was used directly;
no historical missing-approval descriptor was substituted or edited.

Fresh local `container_platform.handoff verify` against SRE f7cc97a returned
**release PASS, approval PASS (verified-as-observed), SRE PASS; exit 0**.
There were no diagnostics. Exact local binding-report SHA-256:
`50efdda7db878a72c5e12d5936268aa61ff87446aa2cb1c283a6385a007e6b3e`.
Outputs remain ignored local artifacts; no current authority/registry/runtime
check is implied. Recorded approval review and snapshot bindings are in the
approved descriptor; future adoption must recheck current status.

Application sizing used the Container merge's `release_inputs`, `chart_inputs`
and `helm_render`: committed defaults + ordered runtime/selection + generated
image values, actual vendored bytes, Kubernetes rendering input 1.31.0 and the
approved API capabilities. No dependency downloads, cluster access or hook
execution occurred during rendering. The 19 candidate-input manifest hashes
remain unchanged. The prior 23 tests / zero skips are historical regression
evidence; this planning issue did not repeat the entire test suite.

## Application footprint from the actual render

Each active workload has one replica; units are CPU millicores and memory MiB.
Internal Service/target ports remain: adservice 9555, cart 7070, checkout 5050,
currencyservice 7000, emailservice/recommendationservice 8080, payment/shippingservice
50051, productcatalogservice 3550, Redis 6379; frontend Service 80 targets 8080.
Required env endpoints use these approved aliases, not renamed branding identities.

| Workload | CPU request | CPU limit | Memory request | Memory limit |
| --- | ---: | ---: | ---: | ---: |
| adservice | 200 | 300 | 180 | 300 |
| cart | 200 | 300 | 64 | 128 |
| checkout | 100 | 200 | 64 | 128 |
| currencyservice | 100 | 200 | 64 | 128 |
| emailservice | 100 | 200 | 64 | 128 |
| payment | 100 | 200 | 64 | 128 |
| productcatalogservice | 100 | 200 | 64 | 128 |
| recommendationservice | 100 | 200 | 220 | 450 |
| redis | 70 | 125 | 200 | 256 |
| shippingservice | 100 | 200 | 64 | 128 |
| frontend Rollout | 100 | 200 | 64 | 128 |
| **Steady application** | **1270** | **2325** | **1112** | **2030** |
| One frontend surge Pod | 100 | 200 | 64 | 128 |

Loadgenerator has release identity but no workload; no fault/helper/init images.
Redis's memory volume is not added as a separate scheduling request: its usage
shares container/node memory accounting, and its 256Mi cap is not additional
guaranteed capacity. Approved resources are preserved; small requests are not a
runtime sufficiency claim.

## Controller and monitoring footprint

Explicit public archive acquisition preceded isolated **local Helm template**
renders; nothing was installed. Planning-only overlays are ignored local files,
not implementation changes. Charts and exact archives inspected:

| Chart / version | Archive SHA-256 |
| --- | --- |
| argo-cd 10.20.14 / app v3.6.7 | `7968492da54e6185dfcdb87d51b15cea29b8a07025e263111d20bc77a2e5fb43` |
| argo-rollouts 2.44.2 / app v1.11.0 | `b18653d5b25ae50e46cf856570d2794a35f81e8affbb843590fd496abf6aff13` |
| kube-prometheus-stack 96.11.1 | `1127cfb0cdc3615b8a60936d3001a1bc471fdec05eef4a299ef513e6eaf6ff6f` |

The proposed scalar budgets below are the render inputs, not new active values.
All replicas are one, except ApplicationSet at zero and node-exporter once per
node. Dex, notifications, Redis HA and Rollouts dashboard are off. No rendered
Ingress or LoadBalancer Service. A short Argo Redis secret-init Job is counted,
not executed. Repo-server's copyutil init container has the same resources as its
main container and does not add concurrent scheduling demand.

| Component | CPU request / limit | Memory request / limit |
| --- | --- | --- |
| Argo CD application-controller | 200m / 500m | 256Mi / 512Mi |
| Argo CD repo-server | 100m / 250m | 256Mi / 384Mi |
| Argo CD server | 75m / 200m | 128Mi / 256Mi |
| Argo CD Redis | 50m / 150m | 64Mi / 128Mi |
| Rollouts controller | 75m / 200m | 128Mi / 256Mi |
| Prometheus Operator | 75m / 250m | 128Mi / 256Mi |
| Prometheus | 300m / 750m | 512Mi / 1024Mi |
| Prometheus config-reloader | 20m / 100m | 64Mi / 128Mi |
| kube-state-metrics | 50m / 100m | 64Mi / 128Mi |
| node-exporter | 20m / 100m | 32Mi / 64Mi |
| **Steady platform subtotal** | **965m / 2600m** | **1632Mi / 3136Mi** |
| Temporary Redis secret-init Job | 50m / 100m | 64Mi / 128Mi |
| Ingress / Collector / Grafana / Alertmanager | 0 | 0 |

Prometheus is an Operator CR in Helm output, not yet a rendered StatefulSet.
The CR contains its resource/PVC/retention inputs; Operator deployment arguments
set the reloader budget explicitly. The table includes the expected runtime
reloader and init maxima; future implementation must inspect the actual Operator
generated PodSpec for additional containers/resources before activation.
The chart requires Operator TLS disabled if admission/certgen are both disabled;
that condition was included in the successful local render. Inaccessible managed
etcd/scheduler/controller-manager/kube-proxy targets are disabled. Node-exporter
renders hostNetwork/hostPID and read-only host filesystem mounts: infrastructure
security exception requires explicit review, not a Redis/application permission.

Helm rendering capabilities were Kubernetes **1.36.0** for these platform previews,
not a selected GKE version or a compatibility test on an actual API server.
Raw previews, overlays and command scripts remain under ignored
`.private/issue-36-platform-render/`; no generated Secret values are published.
Implementation must turn the table into reviewed values, re-render exact pins,
enumerate all Jobs/CRDs/RBAC and hash final archives/manifests before execution.

## Capacity decision and margins

Steady requests: **2235m CPU / 2744Mi**; steady limits **4925m / 5166Mi**.
Add frontend surge 100m/64Mi, temporary Job 50m/64Mi, a conservative system-Pod
envelope **700m/1024Mi**, and operational headroom **500m/1024Mi**. Planning peak
requests including reserves are **3585m CPU / 4920Mi**. The corresponding memory
envelope using workload limits is **7470Mi**, including surge/Job/system/headroom.
CPU limits overcommit a four-core node; scheduling uses requests. This is suitable
only for bounded low-traffic smoke; sustained throttling/latency requires stop
and a reviewed resize, not reduced approved requests or hidden limits overrides.

GKE's kube/system-reserved and eviction reservations reduce raw node capacity;
**they are not the same as the additional system-Pod envelope above**. Require
measured allocatable at least **3800m CPU / 12Gi memory**, all system requests
within the envelope, and the specified margin before installing apps. Older
four-core reservation arithmetic suggests roughly 3920m, but new releases also
factor Pod counts; do not promise that value. See [official node sizing](https://docs.cloud.google.com/kubernetes-engine/docs/concepts/plan-node-sizes).
Leave maxPods at a reviewed value sufficient for app/controller/system/surge Pods;
target at least 60 allocatable Pod slots, record actual reservations and recheck
the formula. Disk ephemeral allocatable and image space require a separate gate.

An e2-standard-2 cannot fit the CPU request envelope. A fixed e2-standard-4 meets
the proposed envelope without reducing application settings; e2-medium's shared
CPU and old allocatable values are not comparable. Two nodes or e2-standard-8
are alternatives only after a measured capacity gate failure/new scope. One node
has maintenance downtime and ephemeral-cart loss, accepted only for this dev
window. No simultaneous controller upgrades during smoke; serialize changes.
Headroom covers bounded churn, not arbitrary additional stacks. Maintenance must
avoid the window; budget/quota still allow a single temporary node-pool surge.

## Current official price basis, USD

### Disk footprint and regional quota mapping

| Planned phase | pd-standard: `DISKS_TOTAL_GB` | pd-balanced: `SSD_TOTAL_GB` | Combined provisioned footprint |
| --- | ---: | ---: | ---: |
| Steady: one boot disk and Prometheus PVC | 50GiB | 10GiB | 60GiB |
| One temporary initial/surge node, incremental | +50GiB | +0GiB | +50GiB |
| Peak: two boot disks and the same PVC | 100GiB | 10GiB | 110GiB |
| Additional reserve beyond that peak | 0GiB | 0GiB | 0GiB |

The [official allocation guide](https://docs.cloud.google.com/compute/resource-usage#disk_quota)
assigns standard PD to the standard-capacity pool and balanced PD to the SSD-backed
pool; the [official regions API example](https://docs.cloud.google.com/compute/docs/regions-zones/viewing-regions-zones)
uses the underscore metric names above. Quota amounts are labelled GB by GCP;
this calculation uses provisioned GiB disk sizes. All planned disks are zonal:
no regional-PD replication multiplier, Hyperdisk or Local SSD quota applies.
Redis tmpfs consumes memory, and GCS state consumes object storage, not either PD
quota. They are not additional disk-quota entries.

Before baseline creation, require `limit - usage >= 100` for `DISKS_TOTAL_GB` and
`>= 10` for `SSD_TOTAL_GB` in the selected region. During steady operation with
the boot/PVC already allocated, the temporary node needs another 50 standard
quota units; do not add the existing 60 again. One initial or surge node is
budgeted at a time, never both concurrently. No unexplained 1010GiB minimum or
extra allocation is proposed. Retained disks, changed sizes or overlapping node
lifecycles require recalculation before execution; current usage is not checked
in this planning issue. The unchanged baseline prices below cover steady disks;
the temporary boot disk is charged only while provisioned within the window.

### Cost assumptions

Assumptions: Iowa/us-central1, Linux on-demand, six hours, no CUD/Spot/trial/tax or
free-credit assumptions, one NAT address, 50GiB boot disk, 10GiB Prometheus PVC.
Billing currency conversion/contract prices can differ; reconfirm before apply.

| Item | Rate / calculation | Six-hour estimate |
| --- | --- | ---: |
| e2-standard-4 | USD 0.13402284/hour | 0.80414 |
| GKE management fee | USD 0.10/cluster/hour | 0.60000 |
| 50GiB pd-standard | 50 × USD 0.04/GiB-month ÷ 730 × 6 | 0.01644 |
| 10GiB pd-balanced | 10 × USD 0.10/GiB-month ÷ 730 × 6 | 0.00822 |
| Public NAT gateway, one assigned VM | USD 0.0014/hour | 0.00840 |
| One NAT IPv4 | USD 0.005/hour | 0.03000 |
| **Gross time-based subtotal** | **USD 0.24453243/hour** | **1.46719** |
| NAT data | USD 0.045/GiB; allow 10GiB initial pulls | 0.45000 |
| Internet egress allowance | 1GiB at USD 0.12/GiB for common destinations | 0.12000 |
| State/operations allowance | small versioned state and API operations | 0.01000 |

About **USD 2.05** under these traffic assumptions; propose **USD 3** envelope for
one six-hour window. A temporary second node during repair/upgrade adds compute,
disk and NAT VM charges and consumes this margin; stop/re-estimate if the margin
or traffic allowance is exceeded. This envelope is not provider-enforced.
Leaving the baseline on for 730h costs roughly **USD 178.51/month gross** before
NAT data, state, egress and logs. GKE's billing-account USD 74.40 monthly credit
may offset eligible zonal management charges if available; never subtract it
from the approval estimate automatically. No free-credit claim for node costs.

Official sources (checked above, not third-party price aggregators):

- [Compute general-purpose rate table](https://cloud.google.com/products/compute/pricing/general-purpose): E2 standard rows, Iowa, default on-demand model. The web text parser could not expose this table; a direct public HTTPS read returned the official HTML and exact E2 rows. Local snapshot is ignored; no project authentication was used.
- [GKE pricing](https://cloud.google.com/kubernetes-engine/pricing): management fee and billing-account credit scope.
- [Disk pricing](https://cloud.google.com/compute/disks-image-pricing): provisioned pd-standard/pd-balanced, including unused capacity; 730h/month is an estimation convention.
- [Network pricing](https://cloud.google.com/vpc/network-pricing): Public NAT gateway, IPv4, processed GiB and destination-dependent egress. Same-zone traffic avoids cross-zone charges; downloads are ingress but still NAT-processed bytes. No LB/DNS/TLS or private registry fee is in this baseline.
- [Cloud Storage pricing](https://cloud.google.com/storage/pricing): state storage, version/soft-delete overhead and operations are additional, persist after runtime cleanup and are not identically zero.
- [Observability pricing](https://cloud.google.com/products/observability/pricing): Logging USD 0.50/GiB above the applicable free allotment; seven-day configurable retention is below the included storage duration. Managed Prometheus is disabled, local Prometheus consumes node/PVC resources. Audit logs/platform metrics and later exporters can still incur charges. Confirm actual ingestion/retention policy and account allowances rather than promising zero.

No egress allowance covers arbitrary destinations, image churn, heavy traces or
long-running traffic. A second node also adds a node-exporter and system DaemonSet
footprint; recalculate the schedule, not just the VM price. Stop on unexpected
LB/extra node, excessive telemetry/disk growth, price/quota mismatch or an
unattended window. Cleanup deadline, scoped deletion verification and manual
escalation are required because budget emails are not an automatic shutdown.

## Reproduction and implementation version gates

Reproduce application checks using the package from Container merge, locally
available pinned Git objects and Helm 3.17.3:

```text
python -m container_platform.handoff verify --descriptor CONTAINER/docs/evidence/issue-21/approved-sre-f7cc97a/descriptor.json --container-repository CONTAINER --sre-repository SRE --output NEW_LOCAL_OUTPUT
```

The output includes original chart-file hashes, vendored members, effective-values
and application-stream hashes. Read-only calculation sums container requests and
limits from Deployment/Rollout PodSpecs times replicas. Platform previews used
`helm template` on the three explicitly downloaded archives, isolated Helm homes,
an empty kubeconfig and local resource budgets above; no `install/upgrade` or hook
execution. CR-produced Prometheus resources remain an explicit runtime inspection
gate. Final implementation must preserve reproducible values and command/hash
evidence, including native Argo Helm 4 parity; the preview is not that parity test.

Controller source versions: [Argo CD chart metadata](https://github.com/argoproj/argo-helm/blob/argo-cd-10.20.14/charts/argo-cd/Chart.yaml),
[Rollouts release](https://github.com/argoproj/argo-rollouts/releases/tag/v1.11.0),
[monitoring chart release](https://github.com/prometheus-community/helm-charts/releases/tag/kube-prometheus-stack-96.11.1).
Security/current support, checksum/provenance and actual GKE compatibility need a
fresh implementation gate; available chart versions are not deployment approval.
Avoid floating latest tags. The complete application graph and immutable pins are
in the plan and approved descriptor; this appendix does not replace them.
