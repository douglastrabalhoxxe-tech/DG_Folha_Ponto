#!/usr/bin/env bash
# Deploy DG Folha Ponto to Kiri Kubernetes
# Usage: ./deploy-kiri.sh [start|stop|status|logs|shell]

set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
K8S_DIR="${PROJECT_DIR}/k8s"

KIRI_CMD="kiri"

usage() {
    cat <<EOF
Usage: $0 [command]

Commands:
  start     - Start Kiri k8s cluster and deploy Folha Ponto
  stop      - Stop Kiri k8s cluster
  status    - Show deployment status
  logs      - Show application logs
  shell     - Open shell in app container
  build     - Build Docker image for Kiri
  import    - Import from Docker Desktop/OrbStack
  help      - Show this help

EOF
}

check_kiri() {
    if ! command -v "${KIRI_CMD}" &> /dev/null; then
        echo "Error: 'kiri' command not found. Install Kiri first:"
        echo "  brew install --cask libracoder/kiri/kiri   # macOS"
        echo "  Download from https://runkiri.com/releases  # Windows/Linux"
        exit 1
    fi
}

check_secrets() {
    if [[ ! -f "${K8S_DIR}/.env.secrets" ]]; then
        echo "Error: ${K8S_DIR}/.env.secrets not found!"
        echo "Copy ${K8S_DIR}/.env.secrets.example to ${K8S_DIR}/.env.secrets and fill in values"
        exit 1
    fi
}

start_k8s() {
    echo "Starting Kiri Kubernetes cluster..."
    "${KIRI_CMD}" k8s start --wait
    
    echo "Waiting for cluster to be ready..."
    kubectl wait --for=condition=Ready nodes --all --timeout=120s || true
}

deploy() {
    echo "Deploying Folha Ponto to Kiri Kubernetes..."
    
    # Apply kustomization
    cd "${K8S_DIR}"
    kubectl apply -k .
    
    echo "Waiting for deployment to be ready..."
    kubectl rollout status deployment/folha-ponto -n folha-ponto --timeout=300s
    
    echo "Deployment complete!"
    echo ""
    echo "Access the application at:"
    echo "  https://folha-ponto.kiri.local"
    echo "  https://api.folha-ponto.kiri.local"
    echo "  https://tablet.folha-ponto.kiri.local"
    echo ""
    echo "Kiri will automatically provision TLS certificates via its internal CA."
}

stop_k8s() {
    echo "Stopping Kiri Kubernetes cluster..."
    "${KIRI_CMD}" k8s stop
}

show_status() {
    echo "=== Kiri Status ==="
    "${KIRI_CMD}" k8s status
    echo ""
    echo "=== Nodes ==="
    kubectl get nodes -o wide
    echo ""
    echo "=== Pods ==="
    kubectl get pods -n folha-ponto -o wide
    echo ""
    echo "=== Services ==="
    kubectl get svc -n folha-ponto
    echo ""
    echo "=== Ingress ==="
    kubectl get ingress -n folha-ponto
}

show_logs() {
    kubectl logs -n folha-ponto -l app=folha-ponto -f --tail=100
}

open_shell() {
    kubectl exec -n folha-ponto -it deployment/folha-ponto -- /bin/sh
}

build_image() {
    echo "Building Docker image for Kiri..."
    cd "${PROJECT_DIR}"
    docker --context kiri build -t folha-ponto:latest .
}

import_images() {
    echo "Importing images from Docker Desktop/OrbStack..."
    "${KIRI_CMD}" import
}

main() {
    local command="${1:-help}"
    
    check_kiri
    
    case "${command}" in
        start)
            check_secrets
            start_k8s
            deploy
            ;;
        stop)
            stop_k8s
            ;;
        status)
            show_status
            ;;
        logs)
            show_logs
            ;;
        shell)
            open_shell
            ;;
        build)
            build_image
            ;;
        import)
            import_images
            ;;
        help|*)
            usage
            ;;
    esac
}

main "$@"