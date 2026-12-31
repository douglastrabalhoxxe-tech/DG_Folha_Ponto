# Containerização — DG Folha Ponto

Guia passo a passo para um usuário sem experiência em Docker. A imagem final
contém a aplicação **e** os dados de produção (banco SQLite, fotos, biometria e
modelos faciais). Os segredos (chaves, .env, vapid_keys.json) **não** são
embutidos: vêm de variáveis de ambiente no runtime.

> ⚠️ **Atenção de segurança:** uma imagem construída com este Dockerfile contém
> dados reais (banco, fotos, biometria). Publique-a **apenas em registro privado**
> e nunca em registro público (Docker Hub público, etc.). Quem tiver acesso à
> imagem tem acesso aos dados.

## Pré-requisitos

- Docker Desktop (Windows) ou Docker Engine (Linux) instalado e em execução.
- Git (opcional).
- Terminal (PowerShell no Windows).

Verifique:
```powershell
docker --version
docker compose version
```

## 1. Preparar segredos (.env)

Na raiz do projeto (mesma pasta do Dockerfile):

```powershell
Copy-Item .env.example .env
```

Edite `.env` e preencha **todas** as chaves (gere valores fortes):
```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```
Use o comando acima para cada chave (`FOLHA_PONTO_SECRET`, `FOLHA_PONTO_FIELD_KEY`,
`FOLHA_PONTO_BACKUP_KEY`, `FOLHA_PONTO_AUDIT_KEY`). **Não reutilize a mesma chave
em campos diferentes.**

O arquivo `.env` **não** vai para a imagem (está no .dockerignore) e **não** deve
ser commitado.

## 2. Verificar dados antes do build

Confirme que os dados de produção estão presentes:
```powershell
dir dados
# deve existir: folha_ponto.db, funcionarios_fotos/, modelos_face/, tablet_biometria/
```
Backup de segurança (recomendado antes de qualquer build):
```powershell
New-Item -ItemType Directory -Force -Path .opencode\safety\pre-kiri-migration-20261129
Copy-Item dados\folha_ponto.db .opencode\safety\pre-kiri-migration-20261129\folha_ponto.db.bak
```

## 3. Construir a imagem

```powershell
docker build -t dg-folha-ponto:kiri .
```
A primeira build demora (dependências Python). O `dados/` é copiado para a imagem.

## 4. Subir o container

```powershell
docker compose up -d
```

Aguarde ~40s (healthcheck). Verifique:
```powershell
docker compose ps
docker compose logs -f folha-ponto
```

Acesse: http://localhost:5000

### Publicar em https://ponto.tail4df93c.ts.net/ (Tailscale Funnel)

O container escuta em `0.0.0.0:5000` (definido explicitamente por
`FOLHA_PONTO_HOST=0.0.0.0` no `Dockerfile`/`docker-compose.yml`; o padrao da
aplicacao e `127.0.0.1`) e confia nos cabecalhos `X-Forwarded-*`
(`FOLHA_PONTO_TRUST_PROXY=1`), portanto o Tailscale Funnel pode terminar o HTTPS
na frente dele, como antes:

```powershell
tailscale funnel --bg 5000
```

Depois disso o sistema fica disponível em `https://ponto.tail4df93c.ts.net/`
com cookie `Secure`, HSTS e redirecionamento HTTPS já configurados pelo compose.

Se a porta 5000 estiver ocupada (ex.: serviço Windows antigo), altere
`FOLHA_PONTO_PORT` no `.env` (ex.: 5001) e ajuste o Funnel:
```powershell
tailscale funnel --bg 5001
```

## 5. Como os dados persistem

- O Docker cria um volume nomeado `folha_ponto_data` montado em `/app/dados`.
- **Primeira execução:** o volume está vazio, então o Docker copia os dados da
  imagem (banco, fotos, biometria, modelos) para o volume. A partir daí, o volume
  é a fonte de verdade.
- **Execuções seguintes:** o volume mantém as alterações (novas marcações, fotos
  novas, etc.), mesmo após rebuild da imagem.
- Para **resetar** os dados para o estado original da imagem (CUIDADO: apaga
  alterações feitas dentro do container):
  ```powershell
  docker compose down
  docker volume rm folha_ponto_data
  docker compose up -d
  ```

## 6. Backup dos dados do container

```powershell
docker run --rm -v folha_ponto_data:/data -v ${PWD}:/backup alpine \
  tar czf /backup/dados-backup.tar.gz -C /data .
```
Gera `dados-backup.tar.gz` na pasta atual.

## 7. Atualizar a aplicação (rebuild) sem perder dados

```powershell
docker compose build
docker compose up -d
```
O volume `folha_ponto_data` é preservado; só o código é atualizado.

## 8. Comandos úteis

```powershell
docker compose stop          # parar
docker compose start         # iniciar
docker compose restart      # reiniciar
docker compose down         # parar e remover container (volume fica)
docker compose down -v      # parar e APAGAR volume (PERDE DADOS)
docker compose logs -f      # logs em tempo real
```

## 9. Solução de problemas

- **Porta 5000 em uso:** altere `FOLHA_PONTO_PORT` no `.env` (ex.: 5001).
- **Healthcheck falhando:** verifique logs com `docker compose logs`.
- **Chave inválida no boot:** confirme que `.env` tem todas as chaves com >=32
  caracteres e sem placeholders.
- **Dados não aparecem:** confirme que o build incluiu `dados/` (veja
  `docker build` sem erros) e que não há volume antigo. Use `docker volume ls`.

## 10. Avisos importantes

- `vapid_keys.json` não é embutido: o app gera/regenera automaticamente no volume.
- `config.ini` não é embutido: a configuração vem de variáveis de ambiente (.env).
- A imagem contém dados reais: trate-a como segredo. Use registro privado.
- Para deploy em servidor remoto, transfira a imagem via `docker save`/`docker load`
  ou push para registro privado; nunca para registro público.
