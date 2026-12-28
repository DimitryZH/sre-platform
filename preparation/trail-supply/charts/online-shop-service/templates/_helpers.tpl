{{/* Immutable selectors have no tag/appVersion fallback. Shared by Deployment and Rollout. */}}
{{- define "trail.image" -}}
{{- $image := .Values.image -}}
{{- if not (regexMatch "^[a-z0-9][a-z0-9./_-]*$" $image.repository) -}}
{{- fail "image.repository must be an untagged registry repository" -}}
{{- end -}}
{{- if or (not (regexMatch "^sha256:[a-f0-9]{64}$" $image.digest)) (ne $image.tag "") -}}
{{- fail "image requires a sha256 manifest digest and empty tag; conflicting selectors are forbidden" -}}
{{- end -}}
{{- printf "%s@%s" $image.repository $image.digest -}}
{{- end -}}

{{- define "trail.podSpec" -}}
automountServiceAccountToken: false
nodeSelector:
{{ toYaml .Values.nodeSelector | indent 2 }}
terminationGracePeriodSeconds: {{ .Values.terminationGracePeriodSeconds }}
{{- with .Values.podSecurityContext }}
securityContext:
{{ toYaml . | indent 2 }}
{{- end }}
containers:
  - name: {{ .Values.name }}
    image: {{ include "trail.image" . | quote }}
    imagePullPolicy: {{ .Values.image.pullPolicy }}
    securityContext:
{{ toYaml .Values.securityContext | indent 6 }}
    ports:
      - name: http
        containerPort: {{ .Values.service.targetPort }}
        protocol: TCP
{{- with .Values.command }}
    command:
{{ toYaml . | indent 6 }}
{{- end }}
{{- with .Values.args }}
    args:
{{ toYaml . | indent 6 }}
{{- end }}
{{- if .Values.configmap.data }}
    envFrom:
      - configMapRef:
          name: {{ .Values.name }}-config
{{- end }}
    readinessProbe:
{{ toYaml .Values.probes.readiness | indent 6 }}
    livenessProbe:
{{ toYaml .Values.probes.liveness | indent 6 }}
    resources:
{{ toYaml .Values.resources | indent 6 }}
{{- with .Values.volumeMounts }}
    volumeMounts:
{{ toYaml . | indent 6 }}
{{- end }}
{{- with .Values.volumes }}
volumes:
{{ toYaml . | indent 2 }}
{{- end }}
{{- end -}}
