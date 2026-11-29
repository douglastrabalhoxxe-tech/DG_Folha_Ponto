#!/usr/bin/env bash
# Deploy completo do DG Folha Ponto no Kiri Desktop (Kubernetes local).
# Uso: ./scripts/deploy-kiri.sh <sua-tailnet>   (endereco final: https://ponto.<tailnet>.ts.net)
set -euo pipefail

TAILNET="${1:?Informe sua tailnet Tailscale (ex: abc123)}"
NAMESPACE="folha-ponto"
RELEASE="folha-ponto"
IMAGE="folha-ponto:latest"
HOST="ponto.${TAILNET}.ts.net"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

echo "========================================"
echo " Deploy DG Folha Ponto no Kiri Desktop"
echo " Endereco final: https://${HOST}"
echo "========================================"

echo "[1/4] Build da imagem..."
docker build -t "$IMAGE" .

echo "[2/4] Carregando imagem no cluster Kiri..."
if command -v kind >/dev/null 2>&1 && kind get clusters 2>/dev/null | grep -q .; then
  kind load docker-image "$IMAGE"
elif command -v minikube >/dev/null 2>&1 && minikube status >/dev/null 2>&1; then
  minikube image load "$IMAGE"
else
  echo "  -> usando imagem local do Docker (Kiri integrado)"
fi

echo "[3/4] Instalando Helm chart..."
helm upgrade --install "$RELEASE" "$ROOT/helm/folha-ponto" \
  --namespace "$NAMESPACE" --create-namespace \
  --set image.repository=folha-ponto \
  --set image.tag=latest \
  --set image.pullPolicy=Never \
  --set "ingress.hosts[0].host=${HOST}" \
  --set "ingress.tls[0].hosts[0]=${HOST}" \
  --set ingress.tls[0].secretName=ponto-tls \
  --wait --timeout 10m

echo "[4/4] Status:"
kubectl get pods,svc,ingress -n "$NAMESPACE"

echo "========================================"
echo " DEPLOY CONCLUIDO"
echo " Local:      kubectl port-forward -n $NAMESPACE svc/$RELEASE 5000:80"
echo " Tailscale:  https://${HOST}"
echo " Ativar Funnel (logado na sua conta): tailscale funnel --bg 443"
echo "========================================"