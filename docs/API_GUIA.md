# Guia da API

Todos os caminhos públicos começam com `/api/v1/`. A lista completa está no [catálogo](API_CATALOGO_ATUAL.md), e os detalhes de cada um aparecem em `/api/docs` na sua instalação.

## Entrar

```bash
curl -X POST https://ponto.exemplo.com.br/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username": "integracao", "password": "SUA_SENHA", "client_name": "Meu sistema"}'
```

A resposta traz `access_token`, `refresh_token`, a validade e os dados do usuário. Envie o primeiro em cada pedido:

```text
Authorization: Bearer SEU_TOKEN
```

| Item | Padrão |
|---|---|
| `access_token` | 30 minutos |
| `refresh_token` | 14 dias |
| Renovar | `POST /api/v1/auth/refresh` com `refresh_token` |
| Conferir o usuário | `GET /api/v1/auth/me` |
| Sair | `POST /api/v1/auth/logout` |

Renovar troca os dois tokens. Guarde os novos: usar de novo um `refresh_token` antigo encerra a sessão.

Crie um usuário só para a integração, com as permissões mínimas. As páginas do sistema usam o cookie de sessão e proteção CSRF. Os aparelhos usam credencial própria.

## Formato da resposta

Sucesso:

```json
{"ok": true, "data": {}, "meta": {"api_version": "v1"}}
```

Erro:

```json
{"ok": false, "error": {"code": "campos_obrigatorios", "message": "...", "detail": ""}, "meta": {"api_version": "v1"}}
```

O cabeçalho `X-API-Version` traz `1`. Use `error.code` no programa; o texto pode mudar.

| Código | Significado |
|---|---|
| 400 | Dado inválido ou faltando |
| 401 | Sem login ou token vencido |
| 403 | Sem permissão ou fora do escopo |
| 404 | Não encontrado |
| 409 | Conflito: já existe, mudou ou está fechado |
| 429 | Pedidos demais. Aguarde |
| 500 | Falha interna |

## Áreas

| Caminho | Assunto |
|---|---|
| `/auth`, `/sessoes`, `/conta` | Acesso |
| `/funcionarios`, `/usuarios`, `/permissoes` | Cadastros |
| `/ponto` | Registros, importação e pendências |
| `/dispositivos` | Aparelhos, rosto, fila e aplicativos |
| `/portal` | Serviços do próprio funcionário |
| `/relatorios` | Relatórios, fechamento e aceites |
| `/rh` | Férias, locais, documentos e equipamentos |
| `/folha` | Folha CLT |
| `/vales`, `/trabalho`, `/notifications` | Vales, pendências e avisos |
| `/analytics`, `/dashboard` | Painéis |
| `/configuracao`, `/system`, `/logs`, `/auditoria` | Administração |

## Boas práticas

- Envie datas como `AAAA-MM-DD` e trate os horários com o fuso informado.
- Ao repetir uma batida depois de falha de rede, mantenha o **mesmo identificador (UUID)** e o mesmo horário.
- Só considere a batida entregue com `status_aplicacao=aplicado`, `registro_ponto_id` e `campo_ponto` no recibo. Um código 200 sozinho não basta.
- Espere mais a cada nova tentativa depois de 429 ou 5xx.
- Não registre tokens, fotos ou dados pessoais nos seus logs.
- Caminhos antigos, sem `/v1/`, foram retirados.

## Manter o catálogo

```bash
python scripts/auditar_apis.py --output docs/API_CATALOGO_ATUAL.md
python scripts/auditar_apis.py --check
```

O segundo comando falha quando o catálogo não corresponde ao código.
