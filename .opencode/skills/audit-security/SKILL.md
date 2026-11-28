---
name: audit-security
description: Audita autenticação, autorização, CSRF, sessões, isolamento multi-tenant, segredos, uploads, XSS/SQLi/path traversal e dependências do DG Folha Ponto; use na fase de segurança.
---

# Auditoria de Segurança — DG Folha Ponto

## Objetivo
Identificar vulnerabilidades e configurações inseguras de forma defensiva,
com evidência reproduzível e sem explorar produção.

## Escopo
- Autenticação/sessões: `nucleo/auth.py`, `rotas/auth_rotas.py`, portal.
- Autorização/escopo: permissões, setor, vínculo, tenant, portal vs admin.
- CSRF, cookies, headers, CSP, rate limiting, CORS e cache.
- Uploads, anexos, fotos, documentos e validação de caminho.
- Segredos e configuração: nomes de arquivos e padrões, **sem imprimir valores**.
- Dependências e superfície de rede (métricas, health, assets, APK).

## Procedimento
1. Trace rota → guard → identidade persistida → escopo → operação → auditoria.
2. Teste sessões reais: válida, expirada, revogada, versão obsoleta e Bearer
   inválido; cookie não pode resgatar Bearer inválido.
3. Verifique CSRF em métodos mutáveis, SameSite, Secure, HttpOnly e rotação.
4. Verifique isolamento: usuário de um setor/tenant não lê nem altera outro;
   portal não acessa admin; funcionário não acessa colega.
5. Verifique injeção: SQL parametrizado, identificadores dinâmicos validados,
   XSS em templates/JS, path traversal em anexos/downloads, SSRF em URLs.
6. Verifique segredos por caminho/padrão (`config/segredos`, `cloudflared`,
   `.env`, `config.ini`) e por `git ls-files`; reporte apenas o caminho, nunca o
   conteúdo. Confirme `.gitignore` e histórico sem expor valores.
7. Verifique headers, `/metrics`, `/health`, mensagens de erro e logs (sem PII).
8. Verifique dependências: `pip check`; `pip-audit` ausente → documentar.

## Classificação
CRÍTICA, ALTA, MÉDIA, BAIXA, com CVSS conceitual quando aplicável. Cada achado:
ID, ativo, vetor, evidência, impacto, recomendação e esforço.

## Entregáveis
`AUDITORIA/07_AUDITORIA_SEGURANCA.md`, com classificação e evidências em
`AUDITORIA/evidencias/`.

## Restrições
- Avaliação defensiva; não executar ataques destrutivos ou negação de serviço.
- Não ler/imprimir `.env`, `config.ini`, chaveiros, tokens ou dados pessoais.
- Não alterar regras de registro de ponto para testar.
- Não declarar seguro por ausência de achado superficial.
