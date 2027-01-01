// Copied by tests.py into an unchanged, pinned upstream analysis package.
// Execute the real controller bookkeeping, reconciliation and run assessment;
// fake Kubernetes clients and a scripted metric provider perform no I/O.
package analysis

import (
	"encoding/json"
	"os"
	"testing"
	"time"

	"github.com/argoproj/argo-rollouts/pkg/apis/rollouts/v1alpha1"
	"github.com/argoproj/argo-rollouts/utils/evaluate"
	log "github.com/sirupsen/logrus"
	"github.com/stretchr/testify/mock"
	"github.com/stretchr/testify/require"
	metav1 "k8s.io/apimachinery/pkg/apis/meta/v1"
)

func TestTrailSupplyLifecycle(t *testing.T) {
	raw, err := os.ReadFile(os.Getenv("TRAIL_SLO_ANALYSIS_JSON"))
	require.NoError(t, err)
	var template v1alpha1.AnalysisTemplate
	require.NoError(t, json.Unmarshal(raw, &template))
	require.Len(t, template.Spec.Metrics, 5)
	const (
		U = v1alpha1.AnalysisPhaseInconclusive
		S = v1alpha1.AnalysisPhaseSuccessful
		F = v1alpha1.AnalysisPhaseFailed
		E = v1alpha1.AnalysisPhaseError
		R = v1alpha1.AnalysisPhaseRunning
	)
	cases := []struct {
		name         string
		measurements []v1alpha1.AnalysisPhase
		phases       []v1alpha1.AnalysisPhase
		streaks      []int32
		oldDefault   bool
	}{
		{"unknown-then-recovery", []v1alpha1.AnalysisPhase{U, S, S, S}, []v1alpha1.AnalysisPhase{R, R, R, S}, []int32{0, 1, 2, 3}, false},
		{"unknown-budget-exhausted", []v1alpha1.AnalysisPhase{U, U, U, U, U, U, U, U, U, U}, []v1alpha1.AnalysisPhase{R, R, R, R, R, R, R, R, R, U}, []int32{0, 0, 0, 0, 0, 0, 0, 0, 0, 0}, false},
		{"known-failure-after-unknown", []v1alpha1.AnalysisPhase{U, F}, []v1alpha1.AnalysisPhase{R, F}, []int32{0, 0}, false},
		{"three-consecutive-successes", []v1alpha1.AnalysisPhase{S, S, S}, []v1alpha1.AnalysisPhase{R, R, S}, []int32{1, 2, 3}, false},
		{"unknown-resets-success-streak", []v1alpha1.AnalysisPhase{S, S, U, S, S, S}, []v1alpha1.AnalysisPhase{R, R, R, R, R, S}, []int32{1, 2, 0, 1, 2, 3}, false},
		{"recovery-at-count-boundary", []v1alpha1.AnalysisPhase{U, U, U, U, U, U, U, S, S, S}, []v1alpha1.AnalysisPhase{R, R, R, R, R, R, R, R, R, S}, []int32{0, 0, 0, 0, 0, 0, 0, 1, 2, 3}, false},
		{"count-without-success-streak", []v1alpha1.AnalysisPhase{U, U, U, U, U, U, U, U, S, S}, []v1alpha1.AnalysisPhase{R, R, R, R, R, R, R, R, R, U}, []int32{0, 0, 0, 0, 0, 0, 0, 0, 1, 2}, false},
		{"provider-error-no-retry", []v1alpha1.AnalysisPhase{E}, []v1alpha1.AnalysisPhase{E}, []int32{0}, false},
		{"old-default-stops-at-first-unknown", []v1alpha1.AnalysisPhase{U}, []v1alpha1.AnalysisPhase{U}, []int32{0}, true},
	}
	for _, metric := range template.Spec.Metrics {
		for _, tc := range cases {
			t.Run(metric.Name+"/"+tc.name, func(t *testing.T) {
				f := newFixture(t)
				defer f.Close()
				c, _, _ := f.newController(noResyncPeriodFunc)
				m := *metric.DeepCopy()
				if tc.oldDefault {
					m.InconclusiveLimit = nil
				}
				started := metav1.NewTime(f.now.Add(-7 * time.Minute))
				canary, stable := "newhash", "oldhash"
				run := &v1alpha1.AnalysisRun{
					ObjectMeta: metav1.ObjectMeta{Name: "trail-supply-offline", Namespace: "online-shop-dev"},
					Spec:       v1alpha1.AnalysisRunSpec{Metrics: []v1alpha1.Metric{m}, Args: []v1alpha1.Argument{{Name: "canary-hash", Value: &canary}, {Name: "stable-hash", Value: &stable}}},
					Status:     v1alpha1.AnalysisRunStatus{StartedAt: &started},
				}
				f.provider.On("GetMetadata", mock.Anything).Return(map[string]string{})
				f.provider.On("GarbageCollect", mock.Anything, mock.Anything, mock.Anything).Return(nil).Maybe()
				for i, measurement := range tc.measurements {
					observed := newMeasurement(measurement)
					now := metav1.NewTime(f.now)
					observed.StartedAt, observed.FinishedAt = &now, &now
					f.provider.On("Run", mock.Anything, mock.Anything).Return(func(_ *v1alpha1.AnalysisRun, resolved v1alpha1.Metric) v1alpha1.Measurement {
						if measurement != E {
							score := map[v1alpha1.AnalysisPhase]float64{U: -1, S: 1, F: 0}[measurement]
							phase, err := evaluate.EvaluateResult([]float64{score}, resolved, *log.NewEntry(log.StandardLogger()))
							observed.Phase = phase
							if err != nil {
								observed.Message = err.Error()
							}
						}
						return observed
					}).Once()
					run = c.reconcileAnalysisRun(run)
					require.Len(t, run.Status.MetricResults, 1)
					result := run.Status.MetricResults[0]
					require.Equal(t, tc.phases[i], run.Status.Phase, "measurement %d run phase", i+1)
					require.Equal(t, tc.phases[i], result.Phase, "measurement %d metric phase", i+1)
					require.Equal(t, tc.streaks[i], result.ConsecutiveSuccess)
					require.Len(t, result.Measurements, i+1)
					if measurement != E {
						require.Equal(t, int32(i+1), result.Count)
					}
					// Upstream schedules only after (not exactly at) the interval.
					f.now = f.now.Add(31 * time.Second)
				}
				// A terminal run must not consume another provider result or promote.
				terminal := run.DeepCopy()
				run = c.reconcileAnalysisRun(run)
				require.Equal(t, terminal.Status.Phase, run.Status.Phase)
				require.Equal(t, terminal.Status.MetricResults, run.Status.MetricResults)
				f.provider.AssertExpectations(t)
			})
		}
	}
}
