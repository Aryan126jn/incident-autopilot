#!/usr/bin/env bash
# Prints the allow/deny matrix and fails if any answer is not the expected one.
bad=0
total=0

# 'can-i' looks a resource up first, and the kind cluster has no metrics API.
# This sends the same question without the lookup.
ask_metrics() {
  local allowed
  allowed=$(kubectl create -f - -o jsonpath='{.status.allowed}' <<JSON
{"apiVersion": "authorization.k8s.io/v1", "kind": "SubjectAccessReview",
 "spec": {"user": "system:serviceaccount:incident-autopilot:$1",
  "resourceAttributes": {"namespace": "$2", "verb": "$3",
                         "group": "metrics.k8s.io", "resource": "pods"}}}
JSON
  )
  case "$allowed" in true) echo yes ;; false) echo no ;; *) echo ERROR ;; esac
}

# check <expected> <identity> <namespace> <verb> <resource> [extra flags]
check() {
  local want=$1 who=$2 ns=$3 verb=$4 resource=$5
  shift 5
  local got result=ok
  if [ "$resource" = pods.metrics.k8s.io ]; then
    got=$(ask_metrics "$who" "$ns" "$verb")
  else
    got=$(kubectl auth can-i "$verb" "$resource" -n "$ns" "$@" \
          --as="system:serviceaccount:incident-autopilot:$who" 2>/dev/null)
    got=${got%% *}
  fi
  total=$((total + 1))
  if [ "$got" != "$want" ]; then result=MISMATCH; bad=$((bad + 1)); fi
  printf '%-8s %-8s %-12s %-38s want=%-3s got=%-5s %s\n' \
    "$who" "$verb" "$ns" "$resource $*" "$want" "${got:-ERROR}" "$result"
}

check yes reader  shop        get    pods
check yes reader  shop        get    pods --subresource=log
check yes reader  shop        list   events
check yes reader  shop        list   deployments.apps
check yes reader  shop        list   pods.metrics.k8s.io
check no  reader  shop        get    secrets
check no  reader  shop        patch  deployments.apps
check no  reader  shop        delete pods
check no  reader  shop        create pods --subresource=exec
check no  reader  kube-system get    pods
check no  reader  shop        list   nodes

check yes planner shop        get    pods
check yes planner shop        list   nodes
check yes planner monitoring  get    services/http:prometheus-server:80 --subresource=proxy
check yes planner kube-system list   pods
check no  planner kube-system get    pods --subresource=log
check no  reader  monitoring  get    services/http:prometheus-server:80 --subresource=proxy
check no  planner shop        get    secrets
check no  planner monitoring  get    secrets
check no  planner shop        patch  deployments.apps
check no  planner shop        patch  nodes

check yes fixer   shop        get    deployments.apps
check yes fixer   shop        patch  deployments.apps
check yes fixer   shop        list   replicasets.apps
check no  fixer   shop        delete deployments.apps
check no  fixer   shop        create deployments.apps
check no  fixer   shop        get    secrets
check no  fixer   shop        list   pods.metrics.k8s.io
check no  fixer   shop        get    pods --subresource=log
check no  fixer   kube-system patch  deployments.apps

echo "$total checks, $bad mismatches"
[ "$bad" -eq 0 ]
