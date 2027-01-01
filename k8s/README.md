# Kubernetes local com Kiri

Modelo para rodar o sistema em um Kubernetes local do [Kiri](https://runkiri.com). Para uso normal, prefira a [instalação comum](../docs/INSTALACAO_E_OPERACAO.md).

> **Não use em produção como está.** Os anexos de funcionários ficam em área temporária e **somem quando o pod é recriado**. O mesmo vale para as chaves de fotos e de aparelhos guardadas em `/app/config`. O modelo também não foi validado para várias empresas.

## Antes de começar

Você precisa do Kiri, do `kubectl` usando o contexto `kiri` e de três itens que não vêm no repositório:

1. **Segredos**, em `k8s/.env.secrets`:

   ```bash
   cp k8s/.env.secrets.example k8s/.env.secrets
   ```

   Preencha `FOLHA_PONTO_SECRET`, `FOLHA_PONTO_BACKUP_KEY`, `FOLHA_PONTO_BACKUP_PASSWORD`, `FOLHA_PONTO_AUDIT_KEY`, `FOLHA_PONTO_FIELD_KEY` e `REDIS_PASSWORD`. O arquivo mostra como gerar cada um. Nunca o envie ao GitHub.

2. **Configuração**, em `k8s/config.ini`, com o mesmo conteúdo da seção `config.ini` de `configmap.example.yaml` e os valores preenchidos.

3. **Banco inicial**, na pasta `/var/lib/folha-ponto/seed/dados` do nó, com `folha_ponto.db`. Ele só é copiado se o volume estiver vazio. Sem a pasta, o pod não inicia. Use dados inventados.

Troque também `FOLHA_PONTO_TRUSTED_HOSTS` em `deployment.yaml` pelos nomes que você vai usar, e confira se o volume é gravável pelo usuário 1000, que roda o sistema.

## Comandos

No Windows, use `k8s\deploy-kiri.bat` no lugar de `./k8s/deploy-kiri.sh`.

| Comando | O que faz |
| --- | --- |
| `./k8s/deploy-kiri.sh build` | Monta a imagem |
| `./k8s/deploy-kiri.sh start` | Liga o Kubernetes e instala o sistema. Não monta a imagem |
| `./k8s/deploy-kiri.sh status` | Mostra a situação |
| `./k8s/deploy-kiri.sh logs` | Acompanha os registros |
| `./k8s/deploy-kiri.sh shell` | Abre o terminal do container |
| `./k8s/deploy-kiri.sh stop` | Desliga o Kubernetes |
| `./k8s/deploy-kiri.sh import` | Traz imagens de outro programa de containers |

Rode `build` antes do primeiro `start` e a cada versão nova. Depois de montar uma imagem nova, reinicie com:

```bash
kubectl rollout restart deployment/folha-ponto -n folha-ponto
```

## Endereços

- `https://folha-ponto.kiri.local`
- `https://api.folha-ponto.kiri.local`
- `https://tablet.folha-ponto.kiri.local`

O certificado é emitido pelo Kiri e vale só no computador local.

## O que fica guardado

| Volume | Tamanho | Conteúdo |
| --- | --- | --- |
| `folha-ponto-data` | 5 GB | Banco e demais arquivos de `/app/dados` |
| `folha-ponto-backup` | 10 GB | Cópias de segurança |
| `redis-data` | 2 GB | Dados temporários do Redis |

Use **uma réplica só**: o banco é SQLite. `kubectl delete namespace folha-ponto` apaga o sistema e os volumes; faça e teste uma [cópia](../docs/BACKUP_E_RESTAURACAO.md) antes.

## Saúde e métricas

O Kubernetes consulta `/health`. As métricas do sistema ficam em `/api/v1/system/metrics` e exigem login com permissão. A rota `/metrics`, que ainda aparece nas anotações do `deployment.yaml`, não existe.

## Problemas comuns

| O que aparece | O que verificar |
| --- | --- |
| Pod parado em `Init` ou `ContainerCreating` | A pasta do banco inicial e o arquivo `folha_ponto.db` |
| `ImagePullBackOff` | Rode `build` antes |
| Volume sem ligação | `kubectl get pvc -n folha-ponto` |
| Erro 400 | `FOLHA_PONTO_TRUSTED_HOSTS` |
| Erro de certificado | `kubectl get certificate -n folha-ponto` |
