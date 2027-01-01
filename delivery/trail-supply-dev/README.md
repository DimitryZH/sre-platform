# Trail Supply isolated dev implementation

The additive [HTTP signal preparation](http-signal/README.md) is a separate
stable-only Traefik bundle with pinned chart/image, scoped discovery, monitoring
and offline regressions. Existing controller/application commands below do not
include or activate that bundle. Execution requires separate owner approval.

Related to #38. This directory remains outside active GitOps paths. This update
prepares offline delivery artifacts; it does not execute infrastructure or
application operations.
The accepted [plan](../../docs/plans/trail_supply_dev_activation_plan.md) and
[planning basis](../../docs/evidence/trail_supply_dev_planning_basis.md) remain
the authority for separate owner authorization of each future execution stage.

## Immutable inputs and representation

`inputs.json` records full approved SRE and Container revisions, approved
descriptor hash, real vendored controller chart hashes and tool versions.
The approved application chart, dependency, runtime and selection values remain
under `preparation/trail-supply/` without changes. `generated/image-values.json`
is canonical Container tooling output from the approved descriptor, never a
second hand-maintained image inventory. Controller images come from pinned charts.

The approved SRE candidate is `81240e8262f25d66bd2d69c18e5bf8b37987bd5d`.
Container merge `0621983401fcc0e29561f1745962a3d4b13e15ce` supplies
`docs/evidence/issue-21/approved-sre-81240e8/descriptor.json`, SHA-256
`c811b6318acd4b20b9a0116e2f9eb837a2c701dcb5f2e30d6c11065c09cd31df`.
Its owner review is [6566475234](https://github.com/DimitryZH/container-platform/pull/23#pullrequestreview-6566475234).
Historical and blocked evidence remain unchanged in Container. Canonical release,
profile, image pins and controller chart/tool versions are unchanged. The
materializer verifies the actual snapshot reference and exact release binding;
the checked-in lock must agree with its immutable tooling pins.

The standalone AppProject only permits the application namespace and its four
approved resource kinds. `tool.py materialize` creates the standalone manual-sync
Application after committing implementation. Its chart and values sources use
the same explicitly supplied full delivery SHA: Argo CD 3.6.7 [rejects different
revisions of the same repository](https://github.com/argoproj/argo-cd/blob/v3.6.7/reposerver/repository/repository.go#L850-L852)
for a chart and its `$values`. The chart,
including its vendored dependency, must be byte-identical to the approved SRE
candidate; the approved descriptor and candidate SHA remain the approval basis.
Ordered values are runtime, selection, generated images exactly once. There is
no automated sync, prune or self-heal. No SHA is written into its own commit.
The Application explicitly pins approved Helm kubeVersion/API capabilities;
parity additionally renders proposed GKE 1.37 capabilities and requires equality.
Materialization fails if committed tooling, chart/dependency bytes, generated
images or approved inputs do not match. Output belongs in ignored scratch,
not in active references.
The supplied delivery SHA is distinct from the approved candidate SHA: it must
contain this tooling and byte-identical approved chart/runtime/image inputs.
Create the final artifact after committing, with that full SHA explicitly passed.
After merging the delivery PR, materialize again using its actual merge SHA.
Observed approval is GitOps-review-only and grants no deployment authorization.

`parity` compares all normalized rendered resources against Container's approved
Helm 3 render. The actual native Helm 4.3.3 binary uses Argo CD 3.6.7 template
flags, not a substitute renderer. See Argo's [tool pin](https://github.com/argoproj/argo-cd/blob/v3.6.7/hack/tool-versions.sh)
and [Helm invocation](https://github.com/argoproj/argo-cd/blob/v3.6.7/util/helm/cmd.go).
Parity reads the actual chart bytes at the delivery SHA and compares them with
the approved chart before rendering. This proves offline native-binary parity,
not a running repo-server or Kubernetes integration. A missing or different
renderer is a blocker; no fallback exists.

## Terraform and private inputs

The new [bootstrap root](../../terraform/dev-bootstrap/) and
[runtime root](../../terraform/dev-runtime/) require Terraform 1.17.3 and Google
provider 8.12.0, with checked-in dependency locks. Existing project lookup uses
data sources; no project creation, old state import or backend migration occurs.
Operator identifiers, bucket names and selected full GKE patch belong only in
ignored `*.tfvars`, `*.tfvars.json` and backend `*.hcl` stored under `.private/`.
Never put real operator identifiers in this document or PR discussion.

Bootstrap inputs: `project_id`, `state_bucket_name`, explicit `operator_members`;
optional budget inputs `enable_budget_alert` and sensitive `billing_account_id`.
Runtime inputs: `project_id`, dedicated `provisioner_email`, `node_email`, full
`gke_version`, `node_cidr`, `pod_cidr`, `service_cidr` and maintenance UTC time.
Use three non-overlapping RFC1918 ranges (/24, /20, /24 respectively), checked
against the future organization's network allocations before execution.
Run `checks.py --private-inputs <ignored-runtime.json>` for local CIDR checks;
it does not authenticate, check quotas or inspect cloud inventory.

Bootstrap initially uses **new local state**. It creates a regional protected
GCS bucket (uniform access, public access prevention, versioning, seven-day soft
delete, 30-day noncurrent-object cleanup). Only after an approved bootstrap apply,
create ignored `terraform/dev-bootstrap/backend_override.tf` containing an empty
GCS backend block, and an ignored backend file with the new bucket and prefix
`dev/bootstrap`. Future `terraform init -migrate-state -backend-config=<file>`
migrates only this new local state. Runtime uses the same new bucket with separate
`dev/runtime` prefix and explicit backend impersonation of the provisioner.
No remote-state data source or legacy state/backend reference is used.

The bootstrap operator needs temporarily scoped API enablement, service account,
custom role/IAM and bucket administration; optional billing budget administration
is separate. Do not grant project Owner/Editor. Bootstrap grants only additive
bindings: keyless operator Token Creator on provisioner; provisioner actAs on node
identity, bucket object access, Container Admin, Network Admin, API consumption,
and a firewall-only custom role. Node identity has the default GKE node role.
Revoke temporary bootstrap grants after validation; retain explicit recovery
authority and inspect the reviewed IAM diff before any apply. No keys are created.

Runtime has a dedicated VPC/subnet, private nodes, DNS-only control-plane endpoint,
Workload Identity, Shielded nodes, Dataplane V2, one zonal linux/amd64
`e2-standard-4`, 50GiB `pd-standard`, and private Google access. DNS endpoint
external access still requires IAM; it is not anonymous public access. Egress
allows internal ranges, HTTPS and metadata DNS/time, then denies other traffic.
Cloud NAT serves this subnet; there is no application external LoadBalancer.
Only system logging/metrics are enabled; managed Prometheus is disabled.
Deletion protection is off for this disposable runtime, while state is protected.

Deviation: a full GKE 1.37+ patch is required, and the cluster starts with zero
initial nodes using the provider's supported zero-node creation mode instead of
creating/deleting a temporary default pool. The separately managed pool has one
node, auto-repair/upgrade and maximum one surge node. Future patch availability,
provider/API compatibility and actual allocatable resources remain execution
gates. Do not silently lower this version requirement or add nodes for a PASS.

## Controllers, RBAC and capacity

Pinned chart archives are committed for real offline rendering: Argo CD 10.20.14
(3.6.7), Rollouts 2.44.2 (1.11.0), kube-prometheus-stack 96.11.1. Values set explicit
budgets, namespaces, service accounts, one replica and linux/amd64 scheduling.
Dex, notifications, ApplicationSet replicas, dashboards, Grafana, Alertmanager,
default rules and admission webhook/cert Jobs are disabled. Redis initialization
is a real transient Job, not omitted from capacity checks. Argo's repo-server
copy-util init container is covered by init maximum accounting.

Chart-wide cluster RBAC is disabled. `rbac.yaml` supplies scoped application writes,
namespaced Rollouts and Operator writes, plus read-only discovery ClusterRoles.
Rollouts can `get` only `argo-rollouts-config` and `get/update` only the
`argo-rollouts-controller-lock` Lease in `argo-rollouts`. Lease `create` is
namespace-scoped: Kubernetes cannot restrict create by `resourceNames`, so the
controller can create other Lease names there. No Lease patch/delete/list/watch
is added. Monitoring Operator can `update` only the four added status subresources
(`servicemonitors`, `podmonitors`, `probes`, `prometheusrules`) in `monitoring`;
existing parent-resource permissions remain unchanged.

Argo CD 3.6.7 cache discovery uses the REST host, which can differ from the
registered cluster DNS address. The [upstream filter](https://github.com/argoproj/argo-cd/blob/v3.6.7/util/settings/resources_filter.go)
allows resources when no inclusion matches the cluster. `clusters: ['*']` makes
the existing six-kind allowlist apply across address aliases; it adds no RBAC.
This filter applies to every cluster registered with this dedicated Argo instance;
new registrations need review. Registration namespace scope and RBAC remain
separate boundaries. Jobs, Secrets, ServiceAccounts and cluster objects remain
outside this cache allowlist; the namespace's default ServiceAccount is not an
application-managed object. A full Helm reconciliation also changes `checksum/cm`
on controller/repo-server/server Pod templates and can restart them; this PR
performs no reconciliation or runtime action.
No wildcard custom permissions or cluster-wide Secret reads are granted.
`cluster-registration.yaml` uses the in-cluster service account and restricts
Argo cache to `online-shop-dev`; it contains no bearer token. AppProject denies
cluster-resource delivery. NetworkPolicy isolates application ingress/egress to
its own namespace plus kube-dns; no external metadata or backend is required.
Monitoring has the explicit host-access exception for node-exporter, while other
namespaces have baseline Pod Security admission labels.

The raw Helm render includes CRDs/RBAC, four Argo components, disabled zero-replica
ApplicationSet, Redis Job, Rollouts, Operator, kube-state-metrics, node-exporter
and Prometheus CR. The known Operator-generated Pod adds Prometheus and reloader,
init maximum and a 10GiB PVC. These are counted, but the actual generated PodSpec,
controller readiness and effective RBAC must be inspected after separately
authorized controller bootstrap, before application activation. Offline Helm
cannot generate that runtime observation. Deviation: kubelet and inaccessible
managed-control-plane scraping are disabled; GKE system metrics and node-exporter
cover the initial node view. Telemetry/SLO expansion is a separate follow-up.

| Capacity | CPU requests | Memory requests | CPU limits | Memory limits |
|---|---:|---:|---:|---:|
| Platform steady, including reloader | 965m | 1632Mi | 2600m | 3136Mi |
| Approved application | 1270m | 1112Mi | 2325m | 2030Mi |
| Combined steady | 2235m | 2744Mi | 4925m | 5166Mi |
| Temporary Redis Job | 50m | 64Mi | 100m | 128Mi |
| Frontend surge | 100m | 64Mi | 200m | 128Mi |

Adding 700m/1024Mi system reservation and 500m/1024Mi headroom gives peak
requests 3585m/4920Mi; the memory-limit envelope is 7470Mi. CPU limits overcommit
the four-core node intentionally; requests must fit. Activation requires measured
allocatable at least 3800m CPU, 12Gi memory and 60 Pod slots; stop if absent.
Actual Jobs/init budgets are validated from rendered manifests; reloader and
Operator-generated resources are separately identified rather than hidden.

Disk steady footprint is 60GiB (50 boot + 10 PVC), peak 110GiB (one extra 50GiB
surge node). Required unused regional quota is 100GiB `DISKS_TOTAL_GB` for standard
disks and 10GiB `SSD_TOTAL_GB` for zonal balanced PVC; no additional disk reserve
is required by this scope. See the accepted plan's official GCP quota references.
The plan's six-hour estimate remains about $2.05 with its traffic assumptions,
and $3 review envelope, not a cap. Monthly gross baseline is about $178.51 before
variable traffic/logging and credits. NAT, public NAT address, logs, storage and
retained state versions continue billing independently; optional $10 alerts do
not stop spending. See the plan for official price references and assumptions.

## Offline validation and final materialization

Use an isolated Python environment with Container tooling installed from the
exact Container commit in `inputs.json`, plus `requirements-offline.txt`. No
container is needed. Use real Helm 3.17.3 and Argo's Helm 4.3.3 binary, verifying
official distribution checksums before use. Commands below use local placeholders.

```powershell
terraform -chdir=terraform/dev-bootstrap fmt -check
terraform -chdir=terraform/dev-bootstrap init -backend=false -input=false
terraform -chdir=terraform/dev-bootstrap validate
terraform -chdir=terraform/dev-runtime fmt -check
terraform -chdir=terraform/dev-runtime init -backend=false -input=false
terraform -chdir=terraform/dev-runtime validate
python delivery/trail-supply-dev/tool.py render-platform --helm4 <helm4> --output .private/platform-render
python delivery/trail-supply-dev/checks.py --platform .private/platform-render
python delivery/trail-supply-dev/tests_controller_policy.py --rendered-platform .private/platform-render
python delivery/trail-supply-dev/tests.py --container-repository <pinned-container> --helm4 <helm4> --report .private/tests.json
python -I -B -m container_platform.handoff verify --descriptor <pinned-container>/docs/evidence/issue-21/approved-sre-81240e8/descriptor.json --container-repository <pinned-container> --sre-repository . --output .private/approved-verify
# After implementation commit; supply the actual full SHA explicitly:
python delivery/trail-supply-dev/tool.py materialize --revision <full-implementation-sha> --container-repository <pinned-container> --output .private/final-delivery
python delivery/trail-supply-dev/tool.py parity --revision <full-implementation-sha> --container-repository <pinned-container> --helm4 <helm4> --output .private/final-delivery
```

Tests use real committed local Git fixtures, actual approved dependency archives
and real Helm binaries. Negative cases include moving revisions, wrong paths,
namespaces, automated sync, inline overrides, reordered/duplicate values,
modified canonical inputs, absent dependencies/renderers, unsafe IAM/private
cluster settings and activation references. No fake approval or renderer exists.
Raw controller renders may contain randomly generated bootstrap Secret values;
keep them ignored. Application materialization is deterministic; do not describe
random chart bootstrap Secrets as byte-deterministic or publish them.

## Future authorized execution and stop conditions

1. Owner reviews this implementation, approves a finite dev window and each
   execution stage. Confirm billing, fresh regional CPU/disk/address quotas,
   operator authority, compatible exact GKE patch and registry pull availability.
   Stop on mismatch; no cloud preflight has been run in this implementation task.
2. Bootstrap: use private inputs and `terraform plan -out=<ignored-plan>` in the
   bootstrap root. Review the exact saved plan before separately authorized apply;
   then migrate only new state as above. Initialize runtime with its explicit
   new backend; review its saved plan, then separately authorize runtime apply.
   Never reuse a stale plan, old backend or an unreviewed replacement plan.
3. Controllers: validate node allocatable and system footprint. Apply namespaces
   and required CRDs, then scoped RBAC and pinned chart releases using the checked
   values. Register the namespace-limited Argo cluster and apply NetworkPolicy.
   Inspect real Jobs/init/CR-generated PodSpecs, PVC, RBAC failures and readiness;
   stop on capacity, privilege, admission, storage or render differences.
4. Delivery: materialize the final reviewed full SHA, pass parity again, inspect
   hashes and apply **only** the generated AppProject/Application. First manual
   application sync needs separate explicit approval. No directory-wide apply or
   automated/prune sync. Preserve the approved application PodSpecs and images.
5. Smoke/load or image operations need additional explicit authorization. First
   deployment has no previous healthy revision for whole-application rollback;
   on failure stop reconciliation and inspect scoped resources. Do not call a
   Rollouts abort a complete first-deployment recovery strategy.
6. At the end of the finite window, stop manual sync, use reviewed scoped cleanup
   and a saved runtime destroy plan. Confirm removal of cluster/node disks,
   Prometheus PVC, NAT/router and dedicated network. Retain protected new state
   and required evidence until owner approves their separate retention cleanup.
   Never delete the project or legacy resources. State bucket prevent_destroy,
   versions and soft-delete require explicit separate treatment, not force flags.

Redis remains approved ephemeral application storage with memory-backed volume,
non-root ownership/mount assumptions, 256Mi capacity and 15-second shutdown.
The volume's 256Mi size plus process overhead may exceed its 256Mi memory limit;
stop on OOM or memory pressure and require profile/descriptor revalidation for
changes. Validate these on the future node before application success is
claimed; persistence/HA, backups, warm rollback, sustained load, SLOs and expanded
telemetry are unresolved follow-ups, not outcomes of offline verification.
Historical application approval is verified as observed by Container; it is not
infrastructure execution or deployment authorization.

The following command templates are **future execution only**, after the stage
approvals and checks above. Read private outputs into variables locally; do not
paste their expanded values into public evidence. Run them individually, with
stop-on-error behavior. No command in this block was executed for this PR.

```powershell
# Stage A: initially local bootstrap state; private var file is outside source.
terraform -chdir=terraform/dev-bootstrap plan -var-file=<private-bootstrap.tfvars.json> -out=<private-bootstrap.tfplan>
# Only after review and explicit approval of this exact saved plan:
terraform -chdir=terraform/dev-bootstrap apply <private-bootstrap.tfplan>
# Add the ignored backend override and new bootstrap backend configuration first:
terraform -chdir=terraform/dev-bootstrap init -migrate-state -backend-config=<private-bootstrap-backend.hcl>
terraform -chdir=terraform/dev-runtime init -backend-config=<private-runtime-backend.hcl>
terraform -chdir=terraform/dev-runtime plan -var-file=<private-runtime.tfvars.json> -out=<private-runtime.tfplan>
# Separate approval of the exact runtime plan:
terraform -chdir=terraform/dev-runtime apply <private-runtime.tfplan>
# Stage B: only after explicit controller authorization and node checks:
kubectl apply -f delivery/trail-supply-dev/namespaces.yaml
kubectl apply -f delivery/trail-supply-dev/rbac.yaml
helm install argo-cd delivery/trail-supply-dev/charts/argo-cd-10.20.14.tgz -n argocd -f delivery/trail-supply-dev/values/argo-cd.yaml
helm install argo-rollouts delivery/trail-supply-dev/charts/argo-rollouts-2.44.2.tgz -n argo-rollouts -f delivery/trail-supply-dev/values/argo-rollouts.yaml
helm install kube-prometheus-stack delivery/trail-supply-dev/charts/kube-prometheus-stack-96.11.1.tgz -n monitoring -f delivery/trail-supply-dev/values/kube-prometheus-stack.yaml
kubectl apply -f delivery/trail-supply-dev/cluster-registration.yaml
kubectl apply -f delivery/trail-supply-dev/network-policy.yaml
# Stage C: only after final full-SHA materialization/parity and readiness gates:
kubectl apply -f .private/final-delivery/appproject.yaml
kubectl apply -f .private/final-delivery/application.json
# Separate authorization of the first manual sync:
argocd app sync trail-supply-dev
# Cleanup: halt traffic/reconciliation, remove Application non-cascading first.
argocd app delete trail-supply-dev --cascade=false
terraform -chdir=terraform/dev-runtime plan -destroy -var-file=<private-runtime.tfvars.json> -out=<private-destroy.tfplan>
# Review every deletion and separately approve this saved destroy plan:
terraform -chdir=terraform/dev-runtime apply <private-destroy.tfplan>
```

Before these commands, use an explicitly selected new-cluster kube-context and
authenticated DNS-endpoint credentials, and confirm it targets the expected
project/cluster. Do not embed or publish credentials. Bootstrap chart installs
include their pinned CRDs; inspect Helm install output and subsequent generated
resources before proceeding. Prometheus PVC/CSI reclaim and remaining disks must
be confirmed during cleanup rather than assumed from a successful destroy exit.

## SLO delivery preparation

The additive [SLO delivery candidate](slo-delivery/README.md) prepares Traefik
10/50 weighted routing and fail-closed canary analysis. It remains blocked on
the Container path contract and a new SRE approval binding; the approved
materializer and existing application inputs are unchanged.
