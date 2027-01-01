# Checkpoint durável antes do reinício — 12/11/2026

Usuário pediu para encerrar e salvar antes de reiniciar o PC. **Nenhum pytest
ativo; nenhuma global v15 iniciada. Não iniciar mais testes nesta sessão.**

## Implementado e verificado

- 149 novos casos, em seis arquivos `tests/test_tablet_*` listados no manifesto.
- Dois ajustes apenas em `servicos/tablet_piloto_service.py`:
  `_total_comando` recusa listas/dicionários JSON; `excluir_biometria` restaura
  foto em quarentena se o UPDATE não altera nenhuma linha.
- Combinado final: **214 passed, zero falhas/erros/skips, 141,23s**, exit=0.
  JUnit: 141,276s. `final/` contém log, JUnit, cobertura, fases e metadados.
- Criptografia tablet: **171/171 linhas e 38/38 branches** no recorte, sem
  exclusões. Helpers de proteção e exclusão: linhas/branches completos no
  recorte. Isso não é cobertura global do sistema.
- Ruff dos seis novos testes aprovado; compileall global aprovado. Ruff global
  mantém **770 diagnósticos antigos/169 arquivos**, nenhum novo.
- Cópia integral anterior do serviço e hashes em
  `.opencode/safety/tablet-sensitive-20261112/`; só código, sem chaves/dados.

`manifest.json` confere hashes de todos os artefatos e dos arquivos alterados.
`summary.json` registra JUnit, fases e revisão AST: somente as duas funções acima
mudaram no serviço. Foram preservados também os logs/JUnit das reproduções:
8 falhas HTTP dos contadores e 2 falhas de preservação da foto.

## Limites e próxima ação

**Canônica preservada na v14:** 88,0953% linhas / 77,0689% branches, 1049 testes.
A v14 é anterior a este lote. Não somar recortes nem declarar 100% global.

**Antes da próxima execução**, isolar também os defaults do catálogo APK:
inspeção de `servicos/android_apk_service.py` mostrou caminhos padrão em
`runtime/apk/`, inclusive busca pelo Portal mais recente e hash de arquivo.
A serialização de dispositivo, usada pela autenticação HTTP dos novos testes,
pode consultar esses defaults. Não foram inspecionados manualmente os arquivos
de origem/existência/conteúdo, nem é possível certificar retrospectivamente todo
esse I/O como sintético. **Não abrir/limpar origens ou artefatos antigos.**

`tests/conftest.py` foi só inspecionado e teve hash conferido, **não foi alterado**
para APK. Planejado: backup de código; pinagem pré-coleta/por teste de BASE_DIR,
fallbacks do catálogo, variáveis de caminhos e Asset Links em temporários; teste
de isolamento; recorte com os testes Android existentes; repetir o combinado.
Depois, revisão/lint/compilação e uma única global posterior, com fontes
congeladas e datafile sob TMPDIR. Manter as ressalvas SQLite/VAPID antigas.

Não reinvestigar as duas falhas já reproduzidas/corrigidas. Não alterar regra de
ponto, criptografia ou autorização para aumentar a métrica. Sem agentes, IA,
Git, dados/fotos pessoais ou operações em produção.

## Retomada após reboot

Ler primeiro `AGENTS.md`, `docs/RETOMADA_2026-11-12.md` e início da auditoria.
Os scripts exatos usados estão preservados em `runners/`. Para restaurá-los:

```text
.venv/bin/python docs/EVIDENCIAS_TABLET_2026-11-12/checkpoint_tools.py --restore-runners
```

Esse comando só restaura/confronta os dois arquivos de código em `/tmp/opencode`,
não inicia testes e recusa sobrescrever arquivo divergente. Não reutilizar os
rótulos/basetemps de execução antigos, nem copiar bancos, fotos ou chaveiros.
O comando original completo do combinado está em `final/run.json`.
