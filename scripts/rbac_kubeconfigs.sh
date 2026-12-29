#!/usr/bin/env bash
# Creates one short-lived login file per identity in .state/kube/.
# Run it with admin access. It never prints a token.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
umask 077
DURATION=${RBAC_TOKEN_DURATION:-8h}
DIR=.state/kube
mkdir -p "$DIR"
chmod 700 "$DIR"

context=$(kubectl config current-context)
server=$(kubectl config view --minify -o jsonpath='{.clusters[0].cluster.server}')
ca=$(kubectl config view --raw --minify --flatten \
     -o jsonpath='{.clusters[0].cluster.certificate-authority-data}')
[ -n "$server" ] && [ -n "$ca" ] || { echo "STOP: no server or CA found"; exit 1; }

for who in reader planner fixer; do
  answer=$(kubectl create token "$who" -n incident-autopilot --duration="$DURATION" \
           -o jsonpath='{.status.token} {.status.expirationTimestamp}')
  token=${answer% *}
  expires=${answer##* }
  cat > "$DIR/$who.yaml" <<CONFIG
apiVersion: v1
kind: Config
current-context: $context
clusters:
  - name: $context
    cluster:
      server: $server
      certificate-authority-data: $ca
users:
  - name: $who
    user:
      token: $token
contexts:
  - name: $context
    context:
      cluster: $context
      user: $who
CONFIG
  chmod 600 "$DIR/$who.yaml"
  echo "created $DIR/$who.yaml (expires $expires)"
done
