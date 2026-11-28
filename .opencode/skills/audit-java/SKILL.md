---
name: audit-java
description: Audita o app Android/TWA do DG Folha Ponto (Java, manifest, Gradle, permissões, WebView, asset links) de forma estática; use na fase Java/PowerShell.
---

# Auditoria Java/Android — DG Folha Ponto

## Objetivo
Revisar o aplicativo Android/TWA e suas integrações sem compilar, assinar ou
instalar APK, identificando riscos de segurança, compatibilidade e manutenção.

## Escopo
- `android/**` (5 arquivos `.java`, manifest, Gradle, recursos, WebView/TWA).
- `config/android_assetlinks.json`, `runtime/apk/` (apenas metadados).
- Integração com o backend: URLs, login, cookies, offline, push e upload.

## Procedimento
1. Inventarie arquivos, `minSdk`/`targetSdk`, dependências e plugins Gradle.
2. Verifique `AndroidManifest.xml`: permissões excessivas, `exported`,
   `usesCleartextTraffic`, deep links, backup e componentes expostos.
3. Verifique WebView: `JavaScriptEnabled`, `addJavascriptInterface`, file access,
   mixed content, SSL errors, cookies e user agent.
4. Verifique TWA/asset links: host, fingerprints, fallback e escopo.
5. Verifique ciclo de vida, threads, memória, rede, timeout e tratamento de erro.
6. Verifique segurança: segredos no código, URLs fixas, logs sensíveis,
   armazenamento local e validação de certificado.
7. Verifique compatibilidade e dependências desatualizadas (estático).

## Ferramentas
Java/Gradle ausentes no ambiente. Fazer revisão estática e registrar a limitação;
não baixar toolchain sem aprovação. Não gerar/assinar APK.

## Entregáveis
`AUDITORIA/06_AUDITORIA_JAVA_POWERSHELL.md`, seção Java, com bugs, segurança,
dependências e recomendações.

## Restrições
- Não instalar APK, não usar aparelho real, não publicar em loja.
- Não ler APK/Asset Links operacionais além de metadados.
- Não alterar código Android nesta fase.
