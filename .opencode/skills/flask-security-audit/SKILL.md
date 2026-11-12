---
name: flask-security-audit
description: Audita autenticação, autorização, CSRF, sessões e escopo do Flask no DG Folha Ponto; use em rotas, portal e revisão de segurança.
---
# Segurança Flask
## Objetivo
Preservar controles reais e demonstrar recusas sem vazamento ou mutação.
## Quando utilizar
Ao alterar guards, tokens, portal, documentos ou permissões.
## Procedimento
Trace rota → guard → identidade persistida → escopo → operação. Teste sid/Bearer
válidos, expirados e revogados; cookie não pode resgatar Bearer inválido.
Verifique CSRF e escopo setorial/vinculado, incluindo usuário sem vínculo.
## Segurança
Dados, fotos, documentos e sessões exclusivamente sintéticos. Não escanear
produção nem abrir credenciais. Aceite é self-service; APIs legadas seguem 404.
## Critérios de aceite
Casos positivos e negativos comprovam resposta, escopo e estado intacto na recusa.
## Validações obrigatórias
Aplicar `folha-ponto-testing`; executar recortes pelo coordenador, Ruff/compileall,
e registrar evidência por arquivo/linha. Não chamar uma hipótese de vulnerabilidade.
