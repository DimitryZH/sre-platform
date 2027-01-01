# Trail Supply HTTP signal preparation

This standalone bundle is outside active GitOps references. It prepares the
first HTTP signal path only: loopback port-forward -> one Traefik proxy ->
existing stable `frontend:80`. It does not change the Rollout, canary weights,
AnalysisTemplates, application telemetry, canonical images, release pins or
approved preparation inputs. No execution is authorized by this directory.

## Pins and capacity

`inputs.json` binds the vendored official chart 43.4.0, Proxy v3.8.3 and a
linux/amd64 manifest digest. The chart hash was checked against the official
[chart index](https://traefik.github.io/charts/index.yaml). Registry index,
platform manifest and config bytes were checked by digest over authenticated
TLS; no image layers were downloaded or containers started. This is pinning,
not a publisher signature/provenance attestation. Image values are generated
from that single lock by `tool.py`; do not maintain another digest list.

Use existing Helm 4.3.3 and checksum-verified official promtool 3.17.0 (matching
the installed Prometheus base version). Python uses the existing offline
environment with PyYAML and jsonschema. Pin selection follows the official
[Traefik support policy](https://doc.traefik.io/traefik/deprecation/releases/).

Added steady request: 100m CPU / 128Mi; limits: 250m / 256Mi. Exactly one Pod,
Recreate strategy, no helper image, Job, PVC, HPA, external LB, NodePort or host
port. The proxy uses non-root UID/GID 65532, read-only root, drop ALL,
NoNewPrivs and RuntimeDefault seccomp. Its temporary directories are disposable
emptyDirs. This adds no node/disk/LB cloud resource; CPU, memory, logs and TSDB
usage still need future observation. Single proxy downtime is accepted only as
a proposed dev limitation, not HA. Capacity must be rechecked before execution.

## Security and discovery boundary

The Kubernetes CRD provider watches only `online-shop-dev`, with a dedicated
class and CRD label selector. Cross-namespace, ExternalName, Gateway, legacy
Ingress and cluster-scope discovery are disabled. No public dashboard, access
logs, anonymous usage, version check or OTLP exporter is enabled.

**Owner security review is required:** the pinned provider starts Secret and
ConfigMap informers even for an HTTP-only route. A read-only Role therefore
allows get/list/watch of Services, ConfigMaps, Secrets, EndpointSlices and the
ten Traefik resource types in `online-shop-dev`, bound only to the edge SA.
The CRD label filter does not restrict Secret/Service reads. Kubernetes cannot
limit an unfiltered informer to a named Secret using resourceNames. Future
sensitive Secrets in this namespace expand this proxy's readable data; namespace
isolation is the security boundary. No writes or cluster grants are added.
The proxy's own namespace grants only Pod get for provider self-metadata.
This scope follows the [pinned informer source](https://github.com/traefik/traefik/blob/v3.8.3/pkg/provider/kubernetes/crd/client.go).
If this Secret read scope is rejected, stop and redesign the provider; do not
silently broaden access or suppress informer authorization failures.

The renderer selects only ten `traefik.io` CRDs from the verified chart, retaining
their upstream YAML. It excludes all Hub CRDs. CRD installation is a separate
cluster-scoped owner action; do not apply the chart's unfiltered CRD collection.

`network-policy.yaml` is a preparation template, not directly applicable YAML.
Materialization requires explicit ignored private `api_server_cidrs` (one to
four exact /32 or /128 hosts). Confirm the actual Kubernetes API Service and
post-DNAT endpoints for this cluster's dataplane before authorization; the
renderer neither discovers them nor guarantees runtime policy behavior.
No metadata, arbitrary HTTPS, other backend or external resolver egress is added.

Ingress permits monitoring Prometheus Pods -> proxy 9100 only. Egress permits
proxy -> frontend 8080, trusted kube-system DNS 53 and explicit API 443 hosts.
A separate additive policy permits only edge Traefik -> frontend 8080; the
existing isolation policy stays byte-identical. The business port has no Pod
ingress allow rule: access is through authorized Kubernetes port-forward, not
a general in-cluster/public endpoint. Confirm that access path without widening
policy automatically if the actual dataplane behaves differently.

## Signal contract

`ServiceMonitor` and `PrometheusRule` live in `monitoring` with
`release=kube-prometheus-stack`, matching installed selectors. The monitor
selects the edge metrics Service by `signal=trail-supply-http`; the same label
sets job=`trail-supply-http`. Existing Prometheus discovery RBAC already reads
Services/EndpointSlices/Pods; no Prometheus privilege expansion is needed.

Scrape every 30s, timeout 10s. Keep only dedicated `web` entrypoint request
counters and duration buckets/count/sum, adding bounded application/environment
labels. No path, customer, session, query or header labels. Service-level metrics
are available in the proxy but deliberately not ingested in this first phase;
no claim of canary/revision attribution follows.

Eligible traffic is all completed HTTP responses through `web`, including static
resources and 4xx. Availability failure is 5xx, including proxy 502/503/504; 4xx
does not consume this proposed availability budget. Latency uses all eligible
responses and an explicit 500ms bucket. Operator traffic sent directly to
frontend bypasses this signal. Kubelet frontend probes also bypass it; proxy
probes use `/ping` on a separate port/entrypoint. Internal/metrics requests are
excluded. Proxy unavailability is a scrape-validity failure, not zero errors.
Metric definitions follow [upstream metrics](https://doc.traefik.io/traefik/reference/install-configuration/observability/metrics/).

Seven rules compute 5m request/error counts, availability/latency ratios, burn
rates for proposed 99.9% availability / 99% <=500ms objectives, and sample
validity. **sample_valid=1 means usable measurement, not SLO PASS.** Zero or
absent means insufficient/unknown evidence. It requires >=100 requests, one up
target, >=9 samples per 5m, and fresh business/bucket series. Ratios can be zero
while sample_valid=0; future gates must require both validity and quality.
Missing 5xx series is zero-filled only from an existing denominator; there is
no unconditional vector(0). Counter resets use increase. The 6h/1GiB retention
is unchanged; this is not 30-day compliance or statistical proof of the targets.
No alert delivery, burn alert or promotion decision is enabled in this phase.

## Offline commands and remaining execution gates

Run from an isolated reviewed checkout. All output goes to ignored scratch:

```powershell
python delivery/trail-supply-dev/http-signal/tool.py --helm4 <pinned-helm4> --offline-fixture --output .private/http-fixture
python delivery/trail-supply-dev/http-signal/tests.py --helm4 <pinned-helm4> --promtool <verified-promtool-3.17.0> --report .private/http-tests.json
# Future materialization only; does not deploy anything:
python delivery/trail-supply-dev/http-signal/tool.py --helm4 <pinned-helm4> --private-inputs .private/http-inputs.local.json --output .private/http-final
```

Private input shape: `{"api_server_cidrs": ["<actual-api-host>/32"]}`. Never commit
actual operator/project identifiers, API inputs or generated environment outputs.
Offline fixtures use documentation-only addresses and report `fixtureOnly=true`;
they must not be deployed. No script here invokes apply, sync, kubectl or traffic.

Tests use actual Helm/PromQL engines, pinned CRD schemas and negative
security/network cases; a model is not a live NetworkPolicy/RBAC verification.
The 15 PromQL scenarios cover missing data, NaN, no traffic, low sample, failed/stale
scrapes, stale counters, duplicate targets, resets, latency, errors and probes.

After owner review, separate execution authorization must cover CRDs, RBAC,
proxy, policies, monitor/rules and a finite signal validation window. Check
capacity, namespace Secrets, API CIDRs, actual Prometheus labels, scrape/rule
health, port-forward behavior and eligible request/error/latency accounting.
Stop on RBAC errors, selector misses, missing metrics, digest drift or resource
pressure. No runtime acceptance is supplied by offline PASS.

Progressive delivery is later work: backend/revision signal mapping, actual
weighted routing, scoped Rollouts writes, AppProject/cache changes, new approved
SRE candidate/binding and native parity. This standalone infrastructure addition
is outside the existing application descriptor; application approval does not
authorize it. Do not enable telemetry by override or reuse approval for changed
application bytes. Container release acceptance is not repeated here.

Future cleanup: stop traffic/port-forward, remove this bundle's route/monitor/
rules/policies and proxy/roles only after authorization. Do not remove shared
monitoring or application resources. CRD removal needs separate review of all
consumers because it deletes their custom resources; never auto-uninstall them.
