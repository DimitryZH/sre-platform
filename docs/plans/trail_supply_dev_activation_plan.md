# Trail Supply dev infrastructure and activation plan

Planning only; Related to #36. Baseline inspected: SRE
`f7cc97ae2b5d91ea7f3035e58d83eb0f66fcfda4`. No infrastructure, credentials,
active references, application inputs or workflows are changed by this document.
The owner has created a new project in a new account. There are no platform
resources; billing, quotas and access prerequisites are unconfirmed. Do not search
for an old cluster or import old resources/state. Public operator inputs are
`<TARGET_PROJECT>`, `<BILLING_ACCOUNT>`, `<OPERATOR>`, `<STATE_BUCKET>` and
`<GKE_REGULAR_PATCH>`; keep their actual values in ignored operator notes.

## Recommended first deployment

Use one **zonal Standard GKE cluster in us-central1-a**, a separate fixed node pool
with **one on-demand e2-standard-4 (4 vCPU, 16GiB), COS_CONTAINERD, linux/amd64**,
private nodes, a dedicated VPC/subnet, one Cloud Router/Public NAT egress path,
and DNS-based control-plane access with IP endpoints disabled. No Spot, regional
node replication, autoscaling, stage or prod. This is an ephemeral dev validation
environment without HA. Proposed lifetime is six hours from cluster creation,
including smoke and cleanup, with an operator present and a cleanup deadline.
The separate-pool implementation must account for GKE's transient initial default
pool: configure the same minimal node SA, remove it before controllers and count
one extra VM/disk in creation quota/cost margin. No simultaneous pool upgrade.
Use `deletion_protection=false` only for this explicitly approved disposable
runtime; teardown still requires a separately reviewed exact destroy plan.

Install non-HA Argo CD and Argo Rollouts, plus a constrained local Prometheus
Operator/Prometheus/kube-state-metrics/node-exporter stack. Initial storefront,
Argo CD and Prometheus access uses authenticated Kubernetes API port-forward,
bound to loopback only. **No ingress controller, public application IP, external
LB, DNS zone or certificate is needed for this window.** The approved application
already disables ingress. Ingress-nginx is retired and is not a new-install
candidate ([official retirement notice](https://kubernetes.io/blog/2025/11/11/ingress-nginx-retirement/)).

The capacity and cost basis is [the planning evidence appendix](../evidence/trail_supply_dev_planning_basis.md).
The gross six-hour infrastructure subtotal is about **USD 1.47**; allow **USD 3**
including bounded NAT traffic, network and small state/telemetry charges. This is
an estimate, not a spending cap. Do not carry the prior staging node size or its
incremental-only cost estimate forward.

## Repository gaps and reuse boundary

| Existing input | Reuse | Required future change; do not run it as-is |
| --- | --- | --- |
| `terraform/` | Existing-project data lookup, additive IAM pattern, UBLA/public-access prevention/versioning concepts | Foundation currently adopts/imports a project, existing budget and old hard-coded state bucket. Create a new dev bootstrap root; remove project ownership/import, old backend and budget ignore-all assumptions. |
| `terraform/runtime/` | Standard zonal GKE, COS, labels, API dependency ordering | It assumes default network/subnet, old backend, default node identity, old names and e2-medium/temporary-capacity gates. Implement dedicated network/private egress, node identity, separate pool and explicit settings below. |
| `scripts/check-staging-*-guardrails.ps1`, plan checks | Exact-plan review, resource allowlists, public-principal rejection and bounded capacity concepts | Their staging names, backend, resource counts and machine gates are not dev checks. New checks must target the new roots, never pass by editing old expected values. |
| `Makefile`, deployment guide | Useful inventory of operations | `bootstrap` chains apply/controllers/root; `kubeconfig` depends on apply; several targets auto-approve or use floating charts. Even `preflight` can plan with provider reads and `render` rebuilds active dependencies. None is a planning or new-dev execution entrypoint. |
| Controller/monitoring values and render scripts | Resource budgets, isolated render pattern, no public UI | Old chart pins, staging namespaces, PagerDuty/Secret Manager/WI/CSI integration and assumed monitoring sources must not be installed. Controller render scripts download charts; distinguish preparation from offline checks. |
| Historical plans/evidence and `docs/validation-history.md` | Diagnostic patterns and earlier lessons | They establish historical Online Shop behavior, not current resources, Trail Supply acceptance or a usable rollback release. Old guide's fresh-project provisioning claim no longer matches current Terraform. |
| `preparation/trail-supply/` | Approved chart, aliases, vendored archive, values and isolation assessment, unchanged | Future delivery wiring is a separate artifact. Do not edit candidate/profile to fit infrastructure. |
| `.github/workflows/slo-gate.yaml` | Policy demonstration only | Uses mocked SLO numbers; not a live adoption gate. No workflow changes in this issue. |

Issue #26/Evidence Gateway remains separate. No HolmesGPT, AI Operations,
PagerDuty, cloud secrets integration or application image build is needed here.

## Immutable adoption inputs

Use Container **merge `4d916edd22f4e806b76ce77bc128c86dccf2cd6e`** as the verifier,
schema, snapshot and evidence source. Its approved descriptor is
`docs/evidence/issue-21/approved-sre-f7cc97a/descriptor.json`, SHA-256
`2a28525df358f340502263fcf1457cd1a7f5456fce82ffc5502dcd55ee7ce4f1`.
The descriptor binds SRE `f7cc97ae2b5d91ea7f3035e58d83eb0f66fcfda4` and:

| Input | Exact path in SRE |
| --- | --- |
| Chart | `preparation/trail-supply/charts/platform` |
| Reusable source | `preparation/trail-supply/charts/online-shop-service` |
| Vendored bytes | `preparation/trail-supply/charts/platform/charts/online-shop-service-0.1.0.tgz` |
| Application contract | `preparation/trail-supply/application.yaml` |
| Ordered runtime values | `preparation/trail-supply/values/runtime.yaml`, then `preparation/trail-supply/values/selection.yaml` |

Generate image values last from canonical membership; never maintain another image
list. Canonical Container revision remains
`03a19a5eb92dd1ea9fc4ba28007ed1c0154bbb24`, manifest
`releases/trail-supply-redis-reconciled-v2.json`, exact-byte SHA-256
`9d3c5c49433137a755bfb5c659fa36df58a1f060fb8926cd7215a6674b299e05`.
AML source/handoff pins, release/publication-set IDs and twelve component
associations remain the descriptor's exact values. Historical SRE reports with
older verifier pins and missing approval are preserved history, not today's
adoption inputs. The approved snapshot is verified-as-observed, not a deployment
permit or a claim that the decision remains current.

## Foundation, state and identities

Treat the already-created project as **`data.google_project` only**. Do not create
or import a `google_project` resource or take ownership of project deletion/billing
linkage. The owner confirms active billing separately. Future proposed roots are
`terraform/dev-bootstrap/` and `terraform/dev-runtime/`; they do not yet exist.

Bootstrap starts with a new, encrypted, ignored **local state**, no old backend.
After explicit bootstrap authorization, create one regional Standard GCS bucket
and the minimal identities/APIs. Set UBLA, enforced public-access prevention,
versioning, seven-day soft delete, no locked retention policy, and prevent bucket
destruction by default. Bound noncurrent-version retention to 30 days after owner
review; state retention is deliberately independent of the six-hour runtime.
Back up the new local state privately, then use a separately reviewed
`init -migrate-state` to move **only this new bootstrap state** to
`dev/bootstrap`. Verify lineage, resources and a no-change plan, then retire the
local copy under the operator's backup policy. Never migrate old state.
Initialize runtime directly into the same bucket's separate `dev/runtime` prefix;
do not share state ownership across roots. GCS locking/version recovery is used;
do not force-unlock without identifying the lock holder. See
[HashiCorp GCS backend](https://developer.hashicorp.com/terraform/language/backend/gcs).

| Identity / scope | Purpose and proposed grants |
| --- | --- |
| Time-limited bootstrap operator | `roles/serviceusage.serviceUsageAdmin` and temporary `roles/storage.admin` on target for APIs/bucket; `roles/iam.serviceAccountAdmin` for two accounts; temporary `roles/resourcemanager.projectIamAdmin` only to establish reviewed additive bindings. Remove elevated bootstrap grants afterward. |
| Billing operator, separate from runtime | Confirm billing association. Only if linking is required, obtain Billing Account User on the chosen billing account plus Project Billing Manager on target; budget creation uses Billing Account Costs Manager. No billing role for nodes/apps. |
| Infrastructure provisioner SA | Keyless Terraform impersonation; `roles/container.admin`, `roles/compute.networkAdmin`, narrowly reviewed firewall permissions (temporary Compute Security Admin if a custom firewall-only role is not used), Service Usage Consumer. Storage Object Admin on the **state bucket only**; Service Account User on **node SA only**. No project IAM admin or service-account admin in steady operation. |
| Operator impersonating provisioner | Service Account Token Creator on that SA only. No downloaded JSON keys; backend and provider impersonation configured explicitly. Bootstrap operator grants node/provisioner bindings before runtime apply. |
| Dedicated GKE node SA | `roles/container.defaultNodeServiceAccount` on target, as required by [GKE service-account guidance](https://docs.cloud.google.com/kubernetes-engine/docs/how-to/service-accounts). No Editor, bucket access, secret access or private-registry role by default. |
| GKE/Compute managed service agents | Let API enablement establish documented service-agent roles; verify expected bindings before execution. Never grant service-agent roles to users or app KSAs. |
| Argo CD/Rollouts/monitoring KSAs | Kubernetes RBAC, no cloud IAM. Argo app reconciliation writes only approved kinds in `online-shop-dev`; prevent namespace/cluster-resource writes. Review chart-created ClusterRoles and replace broad controller write grants with namespace RoleBindings. Rollouts requires reviewed read/watch plus writes to Rollouts/ReplicaSets/Services in the application namespace. Monitoring discovery is read-only, with kubelet metric rights and no application Secret reads/listing. Operator configuration Secret/ConfigMap writes are confined to `monitoring`; disable unnecessary kube-state-metrics Secret collection/RBAC. |
| Trail Supply workloads | No cloud SA, credentials or Workload Identity binding. Token automount remains false. Separate operator RBAC for logs/port-forward; `pods/exec` is limited to the explicitly authorized Redis diagnostic stage. |

Two user-managed cloud SAs are justified: a bounded provisioner and a node runtime
identity. No additional CI/deployer SA, registry or app cloud identity is proposed.
Enable Workload Identity Federation for GKE to isolate future workload identity;
enable GKE metadata mode, without granting workload cloud permissions now.

Required APIs: Service Usage, Resource Manager (existing-project reads), IAM,
IAM Credentials, Cloud Storage, Compute, Kubernetes Engine, Cloud Logging and
Cloud Monitoring. Billing Budgets is conditional on the owner-approved alert.
Do not enable Artifact Registry, Secret Manager, Trace or unrelated services.

## Network, storage and execution prerequisites

Custom VPC, one regional subnet; proposed non-overlapping primary `/24`, Pod `/20`
and Service `/24` ranges supplied privately after overlap checks. VPC-native IP
allocation, Dataplane V2/network-policy capability and Private Google Access.
Private nodes need **Router + Public NAT** for Docker Hub, GitHub, Quay and chart
artifact egress; this justifies NAT despite the small extra cost. No bastion/VPN
is needed for the DNS endpoint. No public SSH, NodePort, app ingress firewall or
default-network reliance. Review GKE-managed firewall rules; limit additional
intra-cluster rules to required node/Pod/control-plane traffic. Keep HTTPS/DNS/time
egress working; domain-level egress restriction is not claimed by an IP firewall.
See [GKE network isolation](https://docs.cloud.google.com/kubernetes-engine/docs/how-to/latest/network-isolation).

Proposed node boot disk: 50GiB pd-standard; Prometheus: 10GiB zonal pd-balanced via
`standard-rwo`, six-hour retention/1GiB TSDB cap, ReclaimPolicy Delete. Redis uses
only its approved memory emptyDir. The monitoring PVC uses 10GiB to meet the
[documented Persistent Disk minimum](https://docs.cloud.google.com/compute/docs/disks/add-persistent-disk);
the TSDB remains capped at 1GiB. No app PVC, shared session storage, snapshots,
local SSD or image mirror. Image churn must fit boot-disk ephemeral allocatable;
stop on disk pressure or sustained >70% usage. Keep sanitized diagnostics before
deleting temporary storage; Prometheus is disposable, not an evidence archive.

Before execution the owner must confirm region/data residency, billing status,
E2 availability, organization policies (private nodes, external NAT address,
service-account creation/impersonation), DNS endpoint client access and permissions.
Check **targeted prerequisites**, not an inventory for old platform resources:
regional E2/CPU quota at least 8 vCPU, two instances/in-use node slots for one
temporary initial/surge node, one regional external NAT IPv4,
one network/subnet/router/NAT and GKE cluster/node-pool quota. Check separate
all-regions CPU and relevant disk/API operation quotas where enforced. These are
required headroom categories, not claims of granted quota or available capacity.

Disk capacity is **60GiB steady** (50GiB boot + 10GiB Prometheus) and **110GiB
peak** (two 50GiB boot disks + one 10GiB PVC). Before creating this footprint,
require regional free quota of **100GiB in `DISKS_TOTAL_GB`** for pd-standard and
**10GiB in `SSD_TOTAL_GB`** for pd-balanced; these are separate pools, not a single
110GiB quota. The [allocation guide](https://docs.cloud.google.com/compute/resource-usage#disk_quota)
maps disk types; the [regions API example](https://docs.cloud.google.com/compute/docs/regions-zones/viewing-regions-zones)
shows these `quotas[].metric` names. The guide also labels them `DISKS-TOTAL-GB`
and `SSD-TOTAL-GB`. Its quota labels say GB; amounts here follow provisioned disk
GiB sizes, not filesystem usage. The extra 50GiB boot disk is the planned reserve;
no additional disk margin is required for the stated serial initial/surge lifecycle.
Subtract existing usage separately per metric at execution; if the baseline/PVC
already exist, their consumption must not be counted twice. Retained disks or
more overlapping nodes require a new calculation. See the appendix's quota table.

Use Regular release channel, supported regional patch `<GKE_REGULAR_PATCH>` selected
at execution; record control-plane/node versions and maintenance window. The
approved Helm **1.31.0 is a rendering input**, not the requested GKE release.
Controller planning renders used 1.36.0 only as another offline capability input.
Re-render/validate CRDs on the actual proposed GKE APIs before authorization.
Use Terraform 1.x with a supported exact patch and Google provider **8.12.0** as
the planning candidate, recording lockfile/checksums in the implementation PR;
reconcile existing `~>7.0` roots rather than silently upgrading them. Check supported
patches/advisories again before execution ([provider](https://registry.terraform.io/providers/hashicorp/google/8.12.0/docs)).

## Activation graph and exact first reconciliation

The existing graph must **not** be bootstrapped:

`argocd/apps/root.yaml` → recursive `argocd/apps/apps` filtered to `envs-dev.yaml`
→ `environments/dev/argocd/apps` → `online-shop-dev.yaml` → active `charts/platform`
+ `environments/dev/values/platform.yaml` → active vendored service archive.
Both root/dev follow main with automated prune/selfHeal. Stage/prod roots and
legacy `envs.yaml`, `online-shop.yaml`, `legacy-online-shop.yaml` and backend
Applications likewise target old chart/values paths or old monitoring sources.
External monitoring/Rollouts charts use their own pinned chart versions and
ref-only ordered environment values. No ApplicationSet currently consumes
preparation. The complete 31-Application graph is preserved in
[the baseline reference evidence](../../preparation/trail-supply/evidence/references.json).
Do not apply any old root, `make bootstrap`, `argocd-root` or stage/prod source.

Future implementation creates **one new standalone delivery Application**, outside
existing consumed app directories, and a constrained AppProject. Keep the approved
candidate Application unchanged. Name the delivery app `trail-supply-dev`; retain
approved releaseName/namespace `online-shop-dev` in this entirely new cluster.
Create that namespace explicitly and verify no shared workloads/sessions/storage.
Use annotation-based Argo tracking to avoid changing Helm identity labels.

The delivery chart source pins **full SRE SHA f7cc97a…**, unchanged vendored bytes
and no dependency build/download. A separate values source pins a full future
delivery commit `<DELIVERY_SHA>` containing exact copies of both approved runtime
files plus the Container-generated immutable image-values artifact and its hash.
Actual delivery order is runtime → selection → generated images, **once**.
No inline values, parameters, tag fallback or moving main reference.

There is a representation boundary: the approved verifier automatically appends
generated values, while a native Argo Application needs the image-bearing file
explicitly. Do not append it to the historical verifier descriptor and have it
generated twice, or claim the new delivery Application was checked as that original
descriptor. The implementation PR must retain approved-descriptor verification and
add a delivery adapter/parity report binding the new Application, source SHAs,
ordered file hashes and generated artifact to identical final resources. Owner
must explicitly accept that delivery evidence boundary; if direct Container
verification of the new activation descriptor is required, coordinate a supported
descriptor extension before activation, without weakening checks.

Planning controller candidates are Argo CD chart **10.20.14 / v3.6.7** and Rollouts
**2.44.2 / v1.11.0**, with one replica each (four non-HA Argo CD components).
Current Argo CD bundles **Helm 4.3.3**, whereas approved handoff uses **3.17.3**
([upstream tooling pin](https://github.com/argoproj/argo-cd/blob/v3.6.7/hack/tool-versions.sh)).
Native repo-server render parity against approved Helm output is a **hard gate**:
compare full object identities/specs and effective images/env/security using the
actual chart, ordered values and target APIs, allowing only reviewed Argo tracking
metadata. This parity is not yet established. If it differs, stop and coordinate
renderer/contract support; do not downgrade to unsupported Argo CD or substitute
raw hand-written application manifests to bypass it.

Merging the future delivery file alone causes **no cluster action** when it remains
outside old sources and no root is installed. Applying its standalone Application
first enables Argo comparison/reconciliation but, with automated sync absent,
does not deploy app resources. **The first explicitly authorized manual app sync
is the workload activation trigger.** First sync has no prune or selfHeal. Keep
them off throughout smoke/recovery; later enabling either is a separately reviewed
owner action ([Argo sync semantics](https://argo-cd.readthedocs.io/en/stable/user-guide/auto_sync/)).

## Ordered stages and separate authorizations

| Stage | Future changes and readiness gate | Stop / cost / cleanup boundary |
| --- | --- | --- |
| Preparation PRs | Implement new Terraform roots, guards, pinned controller values/archives, delivery adapter and offline tests. Verify candidate bytes, native renderer parity, API compatibility and capacity totals. | No resources. Stop on contract/render mismatch, unbounded permissions or cost. No saved remote-refresh plan in this planning issue. |
| A: infrastructure/bootstrap | Owner authorizes exact project placeholders resolved privately, role grants, new bucket/local-state migration, APIs/network/NAT/GKE/pool and exact future plan hash. Then require node Ready, architecture/allocatable, egress/pulls, DNS/API and disk class readiness. | Cost starts at first resource creation; deadline includes provisioning. Stop on wrong target, unavailable quota, extra nodes/resources, unexpected access/exposure. Remove runtime/NAT at deadline; preserve protected state bucket. |
| B: controllers | Separate approval for CRDs/RBAC and controller installs, monitoring and disposable PVC. Install Argo/Rollouts CRDs before controllers; monitoring CRDs before Operator/Prometheus; wait Available/healthy targets/PVC Bound after each. Inspect all hook/Job resources before the future install. | Require the appendix budgets, no Pending/OOM/eviction, no public Service, expected selectors and no old Applications. Stop and remove only new scoped controller resources on failure. |
| C: application activation | Fresh adoption checks below; approve exact delivery SHA/rendered diff. Create isolated namespace/AppProject and manual Application; approve and perform first manual sync. Require 11 workloads, canonical selectors, matching internal Services and probes. | No other app or root sync. Stop on digest drift, duplicate frontend, load/fault workload, unresolved env, unexpected Secret/image/exposure or Redis mismatch. Keep automated sync off and remove the new Application non-cascading before scoped recovery. |
| D: smoke/traffic/recovery | Separate approval for the bounded tests below, diagnostic exec and explicit restart actions; 30-minute smoke plus at most 30 minutes of controlled recovery within six-hour total. | No load generator, k6, chaos or open-ended traffic. Stop immediately on cross-session leakage, 5xx, failed cart/checkout, OOM/storage/security/shutdown failure. Capture sanitized evidence; halt traffic and reconciliation before cleanup. |
| E: expansion | Separate telemetry/profile or external access/SLO proposal with resource/cost changes and renewed evidence/approval-scope review. | No reuse of approval as universal permission. Do not hold the dev cluster open awaiting this work. |

## Monitoring and later progressive delivery

First-window stack: kube-prometheus-stack **96.11.1**, one Operator and Prometheus,
one kube-state-metrics and one node-exporter per node. No Grafana, Alertmanager,
PagerDuty, Thanos, recording/alert default rules, webhook/certgen or remote write.
Operator admission TLS is disabled together with admission webhooks in this
bounded profile, not wired to an absent secret. Keep operator endpoints internal.
Node-exporter's read-only host mounts/host namespace access are an explicitly
reviewed infrastructure exception, never inherited by application Pods; if denied,
revise/re-render this monitoring choice before installation. Managed Prometheus
is off to avoid duplicate ingestion. Enable GKE **SYSTEM** logging/monitoring for
platform diagnosis; app stdout is inspected/exported privately for smoke, without
turning on app exporters or a second log agent. GKE audit/platform storage may
still incur costs. Set default log-bucket retention to seven days where configurable;
required audit retention is separate, and deletion is not assumed to erase it.

Restrict local scrape discovery to the required monitoring, controller, app and
kube-system targets with explicit labels/namespace selectors. Disable inaccessible
GKE etcd/scheduler/controller-manager and kube-proxy targets. Validate actual target
health; do not treat missing managed-control-plane endpoints as healthy. Node/Pod
readiness, requests, restarts, memory, disk and API/controller health are the first
signals, not application SLO evidence. Local retention six hours / 1GiB on 10GiB
PVC; stop at 75% PVC use, failed scrapes, OOM or unexpected cardinality growth.

| Later change | Dependencies / approval and handoff implications |
| --- | --- |
| Application OTel traces/metrics | Collector endpoint/TLS/trust, sampling/cardinality/queue budgets and runtime resources first. Enabling master switches changes the disabled approved profile: separate SRE/Container agreement, descriptor/profile revalidation and review whether a new owner decision is required. |
| Central application logs | Privacy/redaction, retention, bounded collection and cost; distinguish stdout collection from app SDK exporters. Any new agent is infrastructure, not an unapproved sidecar. Revalidate exact rendered delivery if PodSpecs/bindings change. |
| External access / ingress SLO | Select supported Gateway/controller and transport, authenticated exposure, DNS/TLS ownership and LB costs first. Baseline nginx-specific ingress/routing is not enabled. New routing/Service changes require delivery/handoff and approval-scope review. |
| SLO-gated Rollout | Establish real request/error/latency signals, meaningful windows and traffic volume, new PromQL/labels/selectors, AnalysisTemplate and bounded abort semantics. Then review new candidate/profile/approval implications. Old `nginx_ingress_controller_requests`, host and `exported_namespace` rules/dashboards do not automatically apply. |

First deployment of a Rollout establishes its initial stable ReplicaSet; it does
not exercise upgrade canary pauses. With one replica and no traffic router, 10/50
weights cannot prove precise traffic percentages. Verify initial stability now;
test manual pause/promote/abort only with a **separately approved subsequent
PodTemplate/release change**, keeping its immutable evidence distinct. Never invent
a second release just to demonstrate a canary ([Rollouts behavior](https://argo-rollouts.readthedocs.io/en/stable/features/canary/)).

## Future smoke, Redis and recovery runbook

The following are future tests, **not commands executed in planning**.

| Test boundary | Expected result / evidence | Stop and diagnosis |
| --- | --- | --- |
| Readiness and internal bindings | Ten backend Deployments + one frontend Rollout, all linux/amd64; canonical images, ready endpoints, DNS/service ports and probe targets match the approved render. No loadgenerator/faults or extra images. | Pending, CrashLoop, wrong digest/entrypoint/port or missing endpoint: stop sync/traffic; capture events, controller logs, Pod status/describe and resource use. Do not add a debug helper image. |
| Storefront | Loopback port-forward to `frontend:80` (container 8080), browse catalog/product/currency with no 5xx or required external backend. | Capture sanitized HTTP status/browser/server diagnostics; do not invoke disabled assistant endpoints as acceptance. Port-forward offers operator access, not external-user ingress testing. |
| Cart/session isolation | Two independent browser cookie jars; add/remove item, verify each session's cart is independent; cart uses internal `redis:6379`. | Any cross-session/cart leakage or backend failure stops adoption. No shared namespace/Redis flush or migrated old sessions. |
| Checkout/payment | One bounded simulated checkout from each test cart, confirmation and expected cart reset; payment/email remain simulation, not real finance/SMTP. | Trace frontend/checkout/payment/cart logs privately with no customer/payment secrets in evidence; no retry storm. |
| Redis identity/storage | UID/GID/fsGroup 1000, writable group permissions on only `/data`, read-only root, drop ALL, no privilege escalation/host namespace. Inspect `/proc/mounts`, ownership/mode and actual tmpfs flags through authorized Redis-container exec using existing image tools. | Unsupported tools/visibility means unresolved evidence, not permission to add an image. Stop on unsafe flags/permissions or unexpected mounts; coordinate runtime/storage adjustment. |
| Redis memory/termination | Observe process + tmpfs/cgroup usage with a tiny bounded test dataset; persistence-off command exact. Record SIGTERM receipt and exit within 15 seconds on an authorized replacement; fresh memory volume contains no prior cart/session data. | No claim that a small dataset proves saturation safety. 256Mi emptyDir + process overhead may exceed 256Mi limit. Stop on OOM/pressure/forced kill; resource changes require explicit profile/descriptor revalidation, never a hidden limit override. |
| Restart/recovery | Separately authorize frontend restart and Redis Pod replacement one at a time. Expect bounded unavailability, Redis ephemeral data loss and application reconnection; return to healthy exact approved image/config. | Single node is not failure tolerant. Do not drain/test node failure or run chaos. Capture termination times/restarts/events; stop on failed recovery and remove only the new scoped application. |

For a failed **first deployment**, halt traffic; remove the new Application
non-cascading and verify reconciliation is stopped; preserve sanitized evidence; then remove
only reviewed new namespaced resources. Correct infrastructure or produce a new
reviewed candidate, and redeploy the same approved release only if its bindings
remain valid. A frontend abort handles only frontend progression when a stable
revision exists. Neither it nor an Online Shop Git revert is whole-application
rollback: **no previous approved compatible full Trail Supply rollback target exists**.

Runtime cleanup order: stop traffic/port-forwards; stop new reconciliation; remove
application/controller/monitoring resources and Prometheus PVC/PV as authorized;
verify intended disk deletion; review/apply an exact runtime destroy plan for
cluster/pool/NAT/router/firewalls/subnet/VPC. Do not delete the already-created
project, state bucket or unrelated identities. Revoke temporary IAM grants;
retain the two SAs only if an owner-approved next window needs them, otherwise
remove their bindings/accounts through bootstrap maintenance. Confirm no billable
runtime disks/addresses/LBs/NAT remain using scoped checks after authorized cleanup.
If cleanup fails, keep the operator on task and escalate before the deadline;
budget alerts or closing a terminal do not stop charges.

## Adoption freshness and owner decisions

Immediately before Stage C, re-read owner authority and formal release review,
review body/commit/state, full relevant review/comment/timeline collections and
withdrawal/supersession/dismissal status. Confirm exact snapshot/release/SRE hashes
and allowed scope; the saved snapshot alone cannot discover revocation. Re-run
the approved verifier from the **Container merge**, preserve all twelve identities,
and verify platform-manifest availability and pull access from the actual target
network/identity, including Docker Hub rate limits and controller registries.
No image rebuild/push/retag or mirror substitution is implied. Missing upstream
availability/authority or an incompatible delivery render is a stop condition.

Owner decisions for the implementation stage are: confirm region/zone and billing;
approve the six-hour / USD 3 estimate and proposed USD 10 project-scoped monthly
alert thresholds (50/80/100%, actual and forecast where supported); approve fresh
bootstrap IAM/state retention and private NAT; approve controller/version and
monitoring security/resource choices; accept or resolve the delivery descriptor /
Helm-renderer evidence boundary; then separately authorize A, B, C and D with exact
future plans/diffs. An alerts-only budget is **not** an automatic spending cap
([Billing budgets](https://docs.cloud.google.com/billing/docs/how-to/budgets)).
No execution authorization is granted by this plan or by its eventual merge.
