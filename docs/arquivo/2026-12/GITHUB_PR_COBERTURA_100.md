# PR — cobertura 100% (lote 1 + consolidação docs)

> Branch: `feature/cobertura-100` → `main`
> Autor: coordenador sequencial (sem agentes paralelos)

## O quê

- 16 testes novos de erros em `tests/test_relatorios_erros_cobertura.py`
- documentação consolidada: handoff, retomada, evidências de lotes, plano de 100%
- arquivos de governança já na `main` (commits `96fe4ae`/`cc2cdc6`)

## Por quê

- Levar a cobertura dos 8 módulos do pedido a próximo de 100%; elo do
  maior intervalo entre a v18 (1.574) e a meta 100%; cumprimento da
  governança permanente do GitHub (branch → PR → merge), registrada em
  `docs/GOVERNANCA_GITHUB.md`.

## Como foi validado

- recorte combinado pós-v18: **63 passed** (cobertura legível em docstring)
- ruff dos arquivos novos e changelog: aprovados
- `tests/test_linux_ctl.py` novo limpo

## Risco

- nenhum código de aplicação foi alterado nesta branch
- risco: testes flakeys por caminhos de arquivo/tempo; mitigar com
  `--basetemp` novo e `FOLHA_PONTO_DISABLE_REDIS=1`

## Checklist

- [x] `CHANGELOG.md` atualizado (histórico e modalidade pública)
- [ ] suíte canônica verde — **v19 em execução**, resultado pendente
- [x] nenhum segredo/dado pessoal incluído (local.properties etc. gitignored)
- [x] docs atualizados (`README.md`, `AGENTS.md`, `docs/HANDOFF_SESSAO_2026-11-12.md`, `docs/RETOMADA_2026-11-12.md`)
- [x] governança do GitHub cumprida: branch + commits claros + PR

---

Após o merge, seguir `docs/PLANO_COBERTURA_100.md` com os lotes menores
(Lote 2: serviços de negócio; Lote 3: modelos+núcleo; Lote 4: resto).
