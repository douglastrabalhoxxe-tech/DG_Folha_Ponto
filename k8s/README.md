# DG Folha Ponto - Kubernetes Deployment with Kiri

This directory contains Kubernetes manifests for deploying DG Folha Ponto using [Kiri](https://runkiri.com) - a lightweight, fast container runtime with built-in Kubernetes support.

## Prerequisites

- [Kiri](https://runkiri.com) installed and running
- `kubectl` configured to use Kiri's context (`kiri`)

### Install Kiri

**macOS:**
```bash
brew install --cask libracoder/kiri/kiri
```

**Windows:**
Download installer from [runkiri.com/releases](https://runkiri.com/releases/)

**Linux:**
```bash
# Ubuntu/Debian
wget https://runkiri.com/releases/kiri_latest_amd64.deb
sudo dpkg -i kiri_latest_amd64.deb
```

## Quick Start

### 1. Prepare Secrets

```bash
cd k8s
cp .env.secrets.example .env.secrets
# Edit .env.secrets with your actual values
```

**Required secrets:**
- `FOLHA_PONTO_SECRET` - Flask secret key (generate: `python -c "import secrets; print(secrets.token_urlsafe(48))"`)
- `FOLHA_PONTO_BACKUP_KEY` - Fernet key for backups (generate: `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`)
- `REDIS_PASSWORD` - Secure password for Redis

### 2. Deploy

**Linux/macOS:**
```bash
./deploy-kiri.sh start
```

**Windows:**
```cmd
deploy-kiri.bat start
```

This will:
1. Start Kiri's Kubernetes cluster (`kiri k8s start`)
2. Build the Docker image (`docker --context kiri build -t folha-ponto:latest .`)
3. Deploy all Kubernetes resources
4. Provision TLS certificates via Kiri's internal CA

### 3. Access the Application

After deployment, access at:
- **Main App:** https://folha-ponto.kiri.local
- **API:** https://api.folha-ponto.kiri.local
- **Tablet/Quiosque:** https://tablet.folha-ponto.kiri.local

Kiri automatically provisions HTTPS certificates via its internal CA for `*.kiri.local` domains.

## Commands

| Command | Description |
|---------|-------------|
| `./deploy-kiri.sh start` | Start k8s cluster and deploy |
| `./deploy-kiri.sh stop` | Stop k8s cluster |
| `./deploy-kiri.sh status` | Show deployment status |
| `./deploy-kiri.sh logs` | Follow application logs |
| `./deploy-kiri.sh shell` | Open shell in app container |
| `./deploy-kiri.sh build` | Build Docker image |
| `./deploy-kiri.sh import` | Import from Docker Desktop/OrbStack |

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                    Kiri Kubernetes (k3s)                    │
├─────────────────────────────────────────────────────────────┤
│  Ingress (nginx) ──────► Service (folha-ponto:5000)        │
│         │                                                    │
│         ▼                                                    │
│  Deployment (folha-ponto)                                    │
│  ┌─────────────────────────────────────────────────────┐    │
│  │ Pod: folha-ponto                                     │    │
│  │   - Container: folha-ponto:latest                    │    │
│  │   - Ports: 5000                                      │    │
│  │   - Volumes: dados, backup, config, runtime          │    │
│  └─────────────────────────────────────────────────────┘    │
│         │                  │                                │
│         ▼                  ▼                                │
│  PVC: folha-ponto-data   PVC: folha-ponto-backup           │
│         │                  │                                │
│         ▼                  ▼                                │
│  Service: redis ──────► Deployment: redis                  │
│                            │                                │
│                            ▼                                │
│                      PVC: redis-data                        │
└─────────────────────────────────────────────────────────────┘
```

## Resource Requirements

| Component | CPU Request | CPU Limit | Memory Request | Memory Limit | Storage |
|-----------|-------------|-----------|----------------|--------------|---------|
| folha-ponto | 250m | 1000m | 512Mi | 1Gi | 5Gi (data) + 10Gi (backup) |
| redis | 100m | 500m | 128Mi | 512Mi | 2Gi |

## Configuration

### ConfigMap (template: `configmap.example.yaml`)
- Application settings (Jornada, security, jobs, Redis)
- Mounted as `/app/config.ini` (read-only)
- O arquivo `configmap.yaml` com valores reais **não é versionado**: copie o
  template e preencha localmente (chaves reais ficam fora do repositório).

### Secrets (template: `secrets.example.yaml`)
- `FOLHA_PONTO_SECRET` - Flask session encryption
- `FOLHA_PONTO_BACKUP_KEY` - Fernet key for backup encryption
- `REDIS_PASSWORD` - Redis authentication
- `EXTERNAL_HEALTHCHECK_URLS` - Optional external monitoring URLs

### Persistent Volumes
- `folha-ponto-data` (5Gi) - SQLite database, uploads, documents
- `folha-ponto-backup` (10Gi) - Encrypted backups
- `redis-data` (2Gi) - Redis persistence

## Local Development with Kiri

Kiri provides a local development experience that mirrors production:

```bash
# Start Kubernetes cluster
kiri k8s start

# Build and deploy
docker --context kiri build -t folha-ponto:latest .
kubectl apply -k k8s/

# View logs
kubectl logs -n folha-ponto -l app=folha-ponto -f

# Access container shell
kubectl exec -n folha-ponto -it deployment/folha-ponto -- /bin/sh

# Run tests in cluster
kubectl exec -n folha-ponto deployment/folha-ponto -- pytest -q

# Stop cluster when done
kiri k8s stop
```

## SSL/TLS Certificates

Kiri automatically provisions TLS certificates for `*.kiri.local` domains using its internal Certificate Authority (kiri-ca). No manual certificate management needed.

The ingress is configured with:
- Automatic HTTPS redirect
- HSTS headers
- Automatic certificate provisioning via cert-manager with Kiri's internal CA
- Wildcard certificate for `*.folha-ponto.kiri.local`

## Monitoring

The deployment includes Prometheus metrics at `/metrics` endpoint.
Add Prometheus scrape annotations to the deployment for monitoring.

## Backup Strategy

Backups are handled by the application's internal backup service:
- Scheduled daily at 22:00 (configurable)
- Encrypted with `FOLHA_PONTO_BACKUP_KEY`
- Stored in `/app/backup` (10Gi PVC)
- Can be restored via application UI or CLI

## Troubleshooting

### Pod stuck in Pending
```bash
kubectl describe pod -n folha-ponto -l app=folha-ponto
# Check events for resource constraints or PVC binding issues
```

### ImagePullBackOff
```bash
# Ensure image is built in Kiri context
docker --context kiri build -t folha-ponto:latest .
```

### PVC not binding
```bash
kubectl get pvc -n folha-ponto
# Check storage class availability
kubectl get storageclass
```

### Certificate issues
```bash
# Check cert-manager status
kubectl get certificate -n folha-ponto
kubectl describe certificate folha-ponto-tls -n folha-ponto
```

## Import from Docker Desktop / OrbStack

If migrating from Docker Desktop or OrbStack:

```bash
# Import images, volumes, and containers
kiri import

# Then deploy
./deploy-kiri.sh start
```

## Updating

```bash
# Build new image
docker --context kiri build -t folha-ponto:v1.2.3 .

# Update deployment
kubectl set image deployment/folha-ponto folha-ponto=folha-ponto:v1.2.3 -n folha-ponto

# Or rollout restart
kubectl rollout restart deployment/folha-ponto -n folha-ponto
```

## Cleanup

```bash
# Stop and remove everything
./deploy-kiri.sh stop
kiri k8s delete  # Removes the k3s cluster

# Or just remove the namespace (keeps cluster)
kubectl delete namespace folha-ponto
```

## Security Notes

- All secrets stored in Kubernetes Secrets (base64 encoded, not encrypted at rest by default)
- Consider enabling encryption at rest for etcd in production
- Network policies can be added for additional isolation
- Redis password is required and passed via secret
- Flask sessions use server-side storage with HMAC signing

## License

Part of DG Folha Ponto project. See root LICENSE for details.