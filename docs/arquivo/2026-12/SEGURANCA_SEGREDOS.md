# Configuração de Segredos — DG Folha Ponto

> Nenhum valor real de chave, senha ou token sobe para o repositório.
> Este guia diz o que baixar da máquina do operador/painel e onde colocar.

## O que NÃO subir (já no `.gitignore`)

| Item | Por quê |
|---|---|
| `.env` | Contém segredos locais (fallback de setup) |
| `config.ini` | `[server] secret_key`, `field_key`, `backup_key` reais |
| `dados/` | Banco real (`folha_ponto.db`), WAL, backups `.db.enc`, fotos faciais cifradas |
| `runtime/` | Keystore de assinatura Android (`folha-ponto-internal.jks`), certificados |
| `android/*/local.properties` | **Contém as credenciais do keystore em texto claro nesta máquina** |
| `tools/` | Toolchain vendorizada (~716 MB) |
| `documentação/` | PDFs de pessoas (dados pessoais) |
| `dist/`, `android/*/app/build/`, `android/*/.gradle/` | Artefatos de build |
| `local_server.log`, `local_server.pid` | Logs operacionais locais |

## Exemplo público seguro

- `config.ini.example` ← base para criar um `config.ini` local (preencher com valores novos)
- `.env.example` ← base para um `.env` local. As chaves de cada empresa criada pela tela são geradas no servidor ([EMPRESAS.md](../../EMPRESAS.md))

## Como provisionar uma nova máquina

1. Copiar os templates:
   ```bash
   cp config.ini.example config.ini
   # editar [server] secret_key com um valor gerado por máquina
   ```
2. Gerar `field_key` dedicado (32+ caracteres aleatórios) e `backup_key` dedicado.
3. Copiar `folha-ponto-internal.jks` **fora do git** para `runtime/keys/android/`.
4. Em `android/*/local.properties`, definir `FOLHA_PONTO_SIGNING_*` com as credenciais do keystore — **arquivo nunca versionado**.
5. `dados/` nunca vem do git: backup/restore é feito pelos próprios scripts (vide `docs/`).

## Higiene de segredos

1. O keystore `runtime/keys/android/folha-ponto-internal.jks` e as credenciais de
   `android/*/local.properties` ficam **fora do git** pelo `.gitignore`; o sistema
   roda apenas localmente nesta máquina.
2. Nunca cole `local.properties`, `config.ini` ou `.env` em chats/PRs/issues.
3. Se este diretório for compartilhado com alguém no futuro, rotacionar chaves antes.

## Checklist antes de `git add -A`/`git push`

```bash
git status --short
git add -A --dry-run | grep -E '\.env|config\.ini|\.db|\.jks|local\.properties|dados/|runtime/' || echo "OK: nada sensível"
```

Esse grep deve retornar vazio antes de qualquer push.
