# DG Folha Ponto Helm Chart

Helm Chart para deploy do DG Folha Ponto via Kiri Desktop / Kubernetes.

## Deploy rápido (1 comando) — recomendado

Tudo sobe de uma vez no cluster do Kiri Desktop, com HTTPS via Tailscale em `https://ponto.<sua-tailnet>.ts.net`:

**Windows:**
```powershell
.\scripts\deploy-kiri.ps1 -Tailnet "SUA-TAILNET"
```

**Linux/macOS:**
```bash
./scripts/deploy-kiri.sh SUA-TAILNET
```

O script faz: build da imagem → carrega no cluster do Kiri (kind/minikube/Docker integrado) → `helm upgrade --install` → mostra o status.

Depois ative o HTTPS público (precisa estar logado na sua conta Tailscale na máquina do Kiri):
```bash
tailscale funnel --bg 443
```
Endereço final: `https://ponto.<sua-tailnet>.ts.net`

## Deploy manual via interface do Kiri

1. Abra o Kiri Desktop → aba "Charts" → "Import Chart" → selecione `helm/folha-ponto`
2. Configure os valores:
   - `image.repository`: `folha-ponto`, `image.tag`: `latest`
   - `ingress.hosts[0].host`: `ponto.<sua-tailnet>.ts.net`
3. Clique em "Deploy"

## Recursos Criados

- **Deployment**: Application principal
- **Service**: ClusterIP na porta 80
- **PersistentVolumeClaim**: Armazenamento para banco de dados
- **ConfigMap**: Configurações da aplicação
- **Redis**: Cache e filas de jobs (opcional)
- **CronJobs**: Backup, limpeza e monitoramento

## Configurações Importantes

### Secrets (Criados automaticamente pelo Kiri)

- `FOLHA_PONTO_SECRET`: Secret Flask para sessions
- `FOLHA_PONTO_BACKUP_KEY`: Chave para backups criptografados
- `REDIS_PASSWORD`: Password do Redis

### Variáveis de Ambiente

| Variável | Valor Padrão | Descrição |
|----------|-------------|-----------|
| `FOLHA_PONTO_PORT` | 5000 | Porta da aplicação |
| `FOLHA_PONTO_DISABLE_REDIS` | false | Desabilitar Redis |
| `FOLHA_PONTO_ENABLE_JOBS` | true | Habilitar jobs background |
| `FOLHA_PONTO_COOKIE_SECURE` | true | Cookies HTTPS |

## Monitoramento

### Health Check

- Endpoint: `http://localhost:5000/health`
- Resposta: `{"status": "ok"}`

### Logs

Logs são enviados para stdout e podem ser visualizados no Kiri Desktop.

## Backup

- CronJob diário às 02:00
- Retenção: 7 dias
- Local: `/app/dados/backup/`

## Troubleshooting

### Verificar pods
```bash
kubectl get pods -n <namespace>
```

### Ver logs
```bash
kubectl logs -n <namespace> -l app.kubernetes.io/instance=folha-ponto
```

### Reiniciar deployment
```bash
kubectl rollout restart deployment/folha-ponto -n <namespace>
```