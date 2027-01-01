# Offline validation

Base: merged PR #44, main c80cdfd7ec8906ce661f76506f6b11e573ec2969.

- Focused suite: 11 tests, zero skips. Real Helm 3.17.3 and 4.3.3, pinned
  Rollouts CRD schemas, real Prometheus promtool 3.17.0 expressions/rules.
- Lifecycle regression: 45 cases (nine sequences across all five rendered
  metrics) execute the unchanged Rollouts v1.11.0 analysis controller at
  4087e5cf7861c002e65dbb9052658a0f9fde46a7. Fake clients/provider isolate all I/O;
  the upstream evaluator maps scripted scores through the rendered conditions,
  and the real reconciler handles counters, streak reset and terminal run phases.
  Cases cover unknown -> recovery, ten unknowns, failure after unknown, three
  consecutive successes, streak interruption, success at measurement ten,
  exhausted count without a streak, immediate provider error, and a control
  reproducing first-unknown termination with the old default limit.
  Go module dependencies are prepared separately; lifecycle execution disables
  the module proxy and automatic toolchain downloads.
- Configuration checker: PASS, no diagnostics. Native Helm parity: PASS for
  descriptor Kubernetes 1.31.0 and dev 1.37.0. Render: 35 application resources.
- Existing-resource diff: frontend Rollout strategy/deadline only. Two additions:
  AnalysisTemplate and TraefikService. All application Pod templates, runtime
  values, generated image bytes and canonical release pins remain unchanged.
- Real controller chart renders validate the cache overlay and KSM label
  allowlist. Controller chart archive hashes are checked against existing pins.
- Negative cases include canary errors despite healthy global metrics, slow
  canary, missing/NaN data, missing revision evidence, insufficient traffic,
  unhealthy/duplicate scrape target, parent metric exclusion, probe-entrypoint
  exclusion, moving source ref and unsupported new handoff chart path.
- Final full-SHA review artifacts are generated separately in an ignored private
  output directory. They retain BLOCKED status and approval_missing; full
  Container handoff also requires coordinated new-path support. Configuration
  checking is not a substitute for that contract or formal approval.
- No cluster reads/writes, runtime HTTP/load tests, apply, sync, new images or
  Container release reacceptance were performed. Live route/hash attribution,
  in-cluster controller transitions and failure/abort recovery remain runtime
  gates requiring separate authorization. Burn records are not installed alerts;
  alerting/notification delivery is not claimed.
