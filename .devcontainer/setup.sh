#!/usr/bin/env bash
set -euo pipefail

KUBECTL_VERSION="v1.37.4"
HELM_VERSION="v4.3.3"
K3D_VERSION="v5.9.0"

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO_ROOT"

echo "==> Remove unused Git LFS hooks (they block git push)"
HOOKS="$(git rev-parse --git-path hooks)"
for hook in pre-push post-commit post-checkout post-merge; do
  if grep -q "git-lfs" "${HOOKS}/${hook}" 2>/dev/null; then
    rm -f "${HOOKS}/${hook}"
  fi
done

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
cd "$TMP"

echo "==> kubectl ${KUBECTL_VERSION}"
URL="https://dl.k8s.io/release/${KUBECTL_VERSION}/bin/linux/amd64/kubectl"
curl -fsSLO "$URL"
echo "$(curl -fsSL "${URL}.sha256")  kubectl" | sha256sum -c -
sudo install -m 0755 kubectl /usr/local/bin/kubectl

echo "==> helm ${HELM_VERSION}"
TARBALL="helm-${HELM_VERSION}-linux-amd64.tar.gz"
curl -fsSLO "https://get.helm.sh/${TARBALL}"
curl -fsSL "https://get.helm.sh/${TARBALL}.sha256sum" | sha256sum -c -
tar -xzf "$TARBALL"
sudo install -m 0755 linux-amd64/helm /usr/local/bin/helm

echo "==> k3d ${K3D_VERSION}"
BASE="https://github.com/k3d-io/k3d/releases/download/${K3D_VERSION}"
curl -fsSLO "${BASE}/k3d-linux-amd64"
SUM="$(curl -fsSL "${BASE}/checksums.txt" | awk '/k3d-linux-amd64$/ {print $1}')"
echo "${SUM}  k3d-linux-amd64" | sha256sum -c -
sudo install -m 0755 k3d-linux-amd64 /usr/local/bin/k3d

echo "==> Python dependencies"
pip install --no-cache-dir --require-hashes -r "${REPO_ROOT}/requirements.lock"

echo "==> Setup complete"
