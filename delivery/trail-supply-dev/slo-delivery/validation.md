# Offline validation

Base: merged PR #44, main c80cdfd7ec8906ce661f76506f6b11e573ec2969.

- Focused suite: 10 tests, zero skips. Real Helm 3.17.3 and 4.3.3, pinned
  Rollouts CRD schemas, real Prometheus promtool 3.17.0 expressions/rules.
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
  controller analysis state transitions and failure/abort recovery are untested
  runtime gates requiring separate authorization.
