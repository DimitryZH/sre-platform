# Review-only SLO delivery candidate

This additive candidate is inactive. It does not replace the approved delivery
tool, descriptor, chart, runtime values or image values. No application telemetry
override is introduced. The Container release is already accepted and is not
retested here. Historical evidence and local controller fixes remain intact.

## Routing and signals

`preparation/trail-supply-slo/charts/platform` adds one AnalysisTemplate and one
TraefikService. Only the existing frontend Rollout strategy changes; its Pod
template is byte-equivalent after rendering. Traefik's built-in Rollouts adapter
sets actual WRR backend weights at 10%, then 50%; these are not replica ratios.
Keep stable=1 and canary=1 using maxSurge=1, maxUnavailable=0 and no dynamic stable
scale. An owner pause follows both successful gates, before 100%. Never use
`promote --full` to bypass analysis. Same-hash installation does not create a new
canary: a separately reviewed candidate revision is necessary for validation.

The existing pinned Traefik chart/image and service metrics are reused without
new images. `monitor.yaml` retains global web-entrypoint metrics and adds only
the two WRR leaf service series. With honorLabels=false the backend's `service`
label becomes `exported_service`; Prometheus's target service label is retained.
The exact names follow the pinned v3.8.3 safe-name builder, WRR index and service
port. Parent WRR metrics are excluded to prevent double counting. Kubernetes
probes use the Pod directly, not this web route. Requests bypassing Traefik are
outside this signal path. No session, path, user or header metric labels are added.

Global `trail_http:*` rules remain unchanged. New `trail_delivery:*` records
separate stable/canary availability (99.9%) and latency (99% within 500ms).
Each cohort needs >=100 requests/5m, nine samples, one healthy scrape target,
fresh observations (<75s) and finite, bounded ratios. Missing/zero traffic,
insufficient samples and stale scrapes cannot qualify. Burn records use budgets
0.001 and 0.01. These are recording rules only: this bundle installs no burn-rate
alerts or notification routing. Alerting remains a separate gap and must not be
inferred from recorded burn ratios. These short dev windows do not establish a
30-day SLO or notification delivery.

Each gate evaluates canary availability, canary latency, stable health, overall
service SLO and distinct revision readiness. A diluted healthy global ratio
cannot override a failed canary. Score 1 is healthy, 0 is known bad, -1 is unknown.
Every metric explicitly sets count=10 and inconclusiveLimit=9: the first nine
unknown measurements may continue, while the tenth unknown ends Inconclusive
and pauses delivery. Unknown resets the consecutive-success streak. Recovery
within the same ten-measurement budget can qualify only after three consecutive
successes (including seven unknown followed by three successes). Reaching count
ten without that streak is Inconclusive, even with fewer than ten unknowns.
Any known bad result fails immediately (failureLimit=0), and the first provider
error ends Error (consecutiveErrorLimit=0); neither can promote. Empty vectors/
NaN do not pass. No measurement is retried after a terminal result. Do not
manually promote an Inconclusive/Error run.

Leaf metrics identify service cohorts, not Pod revisions. Six minutes of initial
delay flushes the preceding five-minute cohort history after each weight change.
The KSM overlay exposes only frontend identity/hash label keys; the gate requires
one Ready Pod with each distinct stable/latest hash. It relies on Rollouts owning
Service selectors. This does not prove endpoint-to-hash mapping against manual
selector mutation. Runtime validation must verify selectors, EndpointSlices,
hashes and measured routing distribution before accepting progressive delivery.

## Security, footprint and ownership

`rbac.yaml` grants Rollouts only get/update on the named TraefikService in
online-shop-dev. Argo gets writes for AnalysisTemplate/TraefikService and read-only
AnalysisRun discovery. No cluster grant or additional Secret access is added.
The AppProject adds only these two managed kinds. The cache inclusion overlay
adds AnalysisTemplate, AnalysisRun and TraefikService; Jobs and default
ServiceAccounts remain excluded. Existing NetworkPolicies already select both
frontend services' Pods; no wider application ingress is required. Rollouts to
Prometheus:9090 must be confirmed at activation; no policy is loosened here.

The only extra application Pod during rollout is one frontend: 100m CPU/64Mi
memory requests, within the planned surge budget. No new node, LB, PVC, exporter,
remote write or application instrumentation is introduced. KSM gains two bounded
label keys on its existing Pod collector. Actual capacity, label exposition and
query/controller reachability remain execution-plan prerequisites.

Argo ignores exactly the two weight fields on one named TraefikService and uses
RespectIgnoreDifferences=true, so resync cannot reset live Rollouts weights.
Other route fields remain reconciled. IngressRoute remains an infrastructure
artifact; it is not silently transferred into Application ownership.

## Handoff and approval gates

The existing Container contract accepts only charts/platform and
preparation/trail-supply/charts/platform. The new candidate path yields
`handoff_chart_unsupported`; it needs a focused, coordinated Container contract
change before full generate/verify. This PR makes no Container changes and does
not weaken the existing guard. A new SRE binding/formal review and committed
approval snapshot are also required (`approval_missing`). Historical approval
is not transferred. Canonical release, images, profile and old evidence stay fixed.

`tool.py` runs the existing configuration checker directly and real Helm 3.17.3
versus native Argo Helm 4.3.3, at both descriptor and dev Kubernetes capabilities.
This is configuration-only verification, not full handoff/release/approval PASS
and not a running repo-server/controller test. It emits BLOCKED report evidence.
After committing, pass the full commit SHA explicitly to materialize both Argo
sources at the same revision. The descriptor.blocked.json and annotated
application.review-only.json are review artifacts, not activation inputs.

The lifecycle regression runs the real v1.11.0 upstream analysis controller at
commit `4087e5cf7861c002e65dbb9052658a0f9fde46a7`, using its fake Kubernetes
clients and scripted score provider. The upstream condition evaluator converts
scores -1/0/1 through the rendered success/failure expressions. Prepare a clean local checkout and
its Go module/build cache first; the test itself sets GOPROXY=off and executes
no Kubernetes client against a cluster. It temporarily adds only this PR's Go
test to that checkout, then removes it. The controller performs reconciliation,
measurement bookkeeping, consecutive-success reset and terminal run assessment;
this is not a Python lifecycle model or a PromQL-only assertion.

```powershell
python delivery/trail-supply-dev/slo-delivery/tests.py --container-repository <local-container> --helm3 <helm-3.17.3> --helm4 <helm-4.3.3> --promtool <promtool-3.17.0> --go <go-1.26.10-or-newer> --rollouts-source <clean-pinned-upstream-checkout> -v
python delivery/trail-supply-dev/slo-delivery/tool.py --container-repository <local-container> --helm3 <helm-3.17.3> --helm4 <helm-4.3.3> --revision <full-committed-SHA> --output <new-ignored-private-directory>
```

Values remain ordered runtime -> selection -> Container-generated image values,
with images included once. The preparation Application intentionally uses a
review branch and omits generated images (Container supplies them); it is not a
deployable artifact. The native review Application explicitly includes images.

## Future activation and bounded validation

1. Review/merge this candidate, coordinate the Container path contract and obtain
   new API-backed SRE approval evidence. Re-materialize at the final merged SHA.
2. Separately authorize reviewed monitoring/KSM, cache, RBAC and AppProject
   changes. Confirm rules, fresh cohorts, labels, reachability and surge capacity.
3. Authorize a manual sync of the approved candidate strategy with 100/0 initial
   routing. Confirm service selectors and Traefik weights, then separately switch
   the infrastructure IngressRoute to the weighted TraefikService. Do not prune
   the old route during this transition. No controller Helm upgrade is implied.
4. Separately authorize one bounded distinct-hash healthy -> controlled failure ->
   abort -> recovery window. At 10%, 100 canary requests/5m requires roughly 0.67
   total requests/s; cap duration and request budget explicitly with the owner.
   Each gate allows six-minute warmup and at most ten measurements spaced 30s
   apart (the last is due 10m30s after the gate starts, excluding query/runtime
   scheduling overhead). Earlier failure/error or three consecutive successes
   terminates the gate. Unknown may recover only within this fixed budget;
   exhaustion pauses with Inconclusive and requires diagnosis, not retry/promote.
   Verify measured distribution, leaf counters, hashes and automatic 100/0 abort. No traffic or
   failure injection is performed by this PR.
5. Stop on attribution mismatch, missing data, gate error, OOM/restart, saturation,
   unexpected resource/route drift or timeout. No automatic retry/promotion. After
   an authorized abort, confirm stable readiness, weights and service health;
   remove only validation traffic/fault after permission. Retention is not cleanup.

References: [Rollouts Traefik integration](https://argo-rollouts.readthedocs.io/en/stable/features/traffic-management/traefik/),
[analysis decisions](https://argo-rollouts.readthedocs.io/en/stable/features/analysis/),
[pinned Traefik name builder](https://github.com/traefik/traefik/blob/v3.8.3/pkg/provider/kubernetes/crd/name_builder.go),
[pinned WRR construction](https://github.com/traefik/traefik/blob/v3.8.3/pkg/provider/kubernetes/crd/kubernetes_http.go).
