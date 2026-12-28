# Trail Supply profile assessment

Related to #34. This is an offline configuration proposal, not owner approval,
deployment authorization or runtime acceptance.

## Immutable basis

- SRE baseline: `d21d2c2bc9ae01504f6973a01168bb747cb0e5f9`.
- AML source: `e6a3be1aedebbca3573e7811bda8ceeb7f986c29`, annotated tag
  `trail-supply/v1.0.0` peeled to that commit; handoff
  `b9f7f5ca943de284cc751441586aa8fb3a47fc99`.
- Container canonical release: `03a19a5eb92dd1ea9fc4ba28007ed1c0154bbb24`,
  `releases/trail-supply-redis-reconciled-v2.json`, exact-byte SHA-256
  `9d3c5c49433137a755bfb5c659fa36df58a1f060fb8926cd7215a6674b299e05`.
- Container verifier: `44420428f554215205de926cbb9477e5b4ee1d94`.
  Profile `src/container_platform/profiles/trail-supply-sre-dev-v1.json`, hash
  `644c5b20b4e91c2b4839e11566d9cd33153193065ba4ca193b1d414abb9e481b`.

Assessment sources are AML `workloads/trail-supply/docs/RUNTIME.md`, source
listeners/profiler/telemetry code, Dockerfiles and Kubernetes resource examples at
the source pin; canonical release inventory/intake references; Container
`docs/evidence/issue-19/aml/redis.runtime.json`, reconciliation and owner-decision
records, and `runtime/20261227T162335Z/` at the canonical release pin. Historical
Redis publication/equality authorization is scoped and is not application release
approval. Historical pending AML files are not silently rewritten.

## Agreement and SRE adaptations

| Component | Helm alias / workload / internal Service | Container port | Service port |
| --- | --- | ---: | ---: |
| adservice | adservice | 9555 | 9555 |
| cartservice | cart | 7070 | 7070 |
| checkoutservice | checkout | 5050 | 5050 |
| currencyservice | currencyservice | 7000 | 7000 |
| emailservice | emailservice | 8080 | 8080 |
| frontend | frontend | 8080 | 80 |
| paymentservice | payment | 50051 | 50051 |
| productcatalogservice | productcatalogservice | 3550 | 3550 |
| recommendationservice | recommendationservice | 8080 | 8080 |
| shippingservice | shippingservice | 50051 | 50051 |
| redis-cart (third-party) | redis | 6379 | 6379 |
| loadgenerator (disabled helper) | loadgenerator | none | none |

All profile endpoints resolve to these internal Services. In particular cart uses
`redis:6379`, checkout uses `cart:7070` and `payment:50051`, and disabled
loadgenerator would use `frontend:80`. Aliases adapt DNS, not component telemetry
identities. All eleven producing associations and Redis classification remain in
Container-generated values, including disabled loadgenerator.

The portable disabled baseline agrees with AML's switch precedence:
`OTEL_SDK_DISABLED=true`, `ONLINE_SHOP_TELEMETRY_ENABLED=false`,
`DISABLE_PROFILER=1`, `ENABLE_PROFILER=0`. Java's legacy profiler is commented out;
Python checks DISABLE_PROFILER presence; Go enables only literal `1`.
`ONLINE_SHOP_VERSION` remains the full AML source SHA, environment is `dev`, and
service/namespace telemetry identities remain inherited `online-shop` identities.
No cloud backend variables, credentials or generic OTEL identity override are
introduced. Cart's actual listener uses `ASPNETCORE_HTTP_PORTS=7070`; no URL/Kestrel
override is supplied. Optional AlloyDB/Spanner/catalog backend bindings stay unset.

Frontend uses the profile's `ENV_PLATFORM=kubernetes` display hint; AML accepts a
display string. Its asynchronous metadata probe is inherited optional behavior,
not a cloud credential requirement. `ENABLE_ASSISTANT=false` hides the UI;
the required address `127.0.0.1:1` is an AML-documented disabled sentinel. Direct
assistant routes remain unsupported. Packaging URL stays unset. No fake backend
or helper image is added.

SRE selects exactly one frontend Rollout with matching subchart guard, Services
and optional ingress. The supported Deployment alternative is tested separately.
Baseline loadgenerator and fault fixtures are disabled. All applicable PodSpecs
explicitly select linux/amd64 and disable service-account token automounting.
The descriptor retains the profile's `online-shop-dev` namespace/releaseName;
candidate preparation does not authorize sharing existing sessions or storage.
Any activation requires review of namespace occupancy/isolation first.

SRE choices: singleton dev application replicas; inherited AML resource bounds;
30-second application grace period (above the documented 20-second aggregate
telemetry budget), 15 seconds for Redis; TCP readiness/liveness on declared backend
listeners and HTTP `/` on frontend. These are static listener checks, not proof of
dependency readiness. No shell-based probe is required in chiseled cart images.
Actual startup time, application health, resource sizing and Rollout behavior need
later authorized runtime validation. Ingress is disabled in the portable baseline;
an optional dedicated host is supported without provisioning a controller or LB.

## Redis equivalence assessment and limits

Agreed static contract: singleton/Recreate, internal ClusterIP, exact
`redis-server --save "" --appendonly no`, UID/GID/fsGroup 1000, non-root,
read-only root, no privilege escalation, drop ALL, no host namespaces,
only writable `/data` memory emptyDir limited to 256Mi, requests 70m/200Mi,
limits 125m/256Mi, shutdown grace 15s. No lifecycle, additional mounts/devices,
init/helper images or persistent storage are introduced.

The reconciled runtime record's command, identity, resources and shutdown agree.
Kubernetes fsGroup replaces validation-only privileged ownership setup; it is an
SRE adaptation, not reuse of a validation helper. Kubelet must create a fresh
volume with usable group permissions. Node/runtime tmpfs mount flags (including
nosuid/nodev/noexec), effective ownership/mode, writable-directory behavior and
signal delivery cannot be proven from rendered YAML. They remain explicit owner
review and runtime acceptance requirements. No Kubernetes runtime equivalence is
claimed by this assessment.

Memory emptyDir consumption counts against memory accounting alongside Redis
process/allocator overhead. A 256Mi sizeLimit does not establish that a 256Mi
container limit is sufficient. There is no Redis maxmemory override in the agreed
record; exhaustion/OOM behavior remains unvalidated. SIGTERM delivery and exit
within 15 seconds are assumptions pending authorized runtime evidence. Ephemeral
carts reset on Pod replacement; no data migration or shared Redis flush is allowed.

## Contract decision

No material runtime/mapping conflict was identified for offline implementation.
Agreement here is a configuration assessment with the qualifications above; it
does not manufacture separate SRE-owner runtime/storage acceptance.
The prior descriptor defect is corrected by the new pin: schema/runtime allow
only `charts/platform` and `preparation/trail-supply/charts/platform`; exact
Application equality and selected-tree hashing/rendering enforce the boundary.
Safe-path, regular commit/tree/blob and archive checks remain. No fallback exists.
Missing owner application release approval remains an independent blocker.
