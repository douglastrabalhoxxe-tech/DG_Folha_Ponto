# Auditoria 100% — 2026-12-03 — escolha do modelo de IA

## Decisão

**Modelo principal: `nvidia/moonshotai/kimi-k3.1-pro` na variante `max`.**
Modelo de reserva nº 1: `nvidia/stepfun-ai/step-5-preview#max`.
Modelo de reserva nº 2: `nvidia/mistralai/mistral-large-4-1t-a52b#high`.
Complemento visual (fase 5 — HTML/CSS/UX): `opencode/nemotron-3.5-super-vl-free`
(visão), com validação textual obrigatória pelo modelo principal.

Coordenador (esta sessão) permanece em `opencode/deepseek-v4.1-flash-free#high`:
ele não audita sozinho, apenas orquestra, integra, executa testes e valida
evidências — exatamente o papel que o `WORKFLOW_AUDITORIA.md` reserva ao
coordenador.

## Evidência da escolha (catálogo `opencode.models`, 2026-12-03)

Filtro aplicado conforme `AGENTS.md`: somente providers `opencode` e `nvidia`,
somente modelos com `cost.input == 0 && cost.output == 0`.

| Modelo | Lançamento | Variantes | Status | Custo | Papel |
|---|---|---|---|---|---|
| `nvidia/moonshotai/kimi-k3.1-pro` | 2026-10-23 | low/high/max | active | 0/0 | **principal** |
| `nvidia/mistralai/mistral-large-4-1t-a52b` | 2026-10-05 | none/high | active | 0/0 | reserva 2 |
| `nvidia/stepfun-ai/step-5-preview` | 2026-09-16 | none…max | active | 0/0 | reserva 1 |
| `nvidia/nvidia/nemotron-3.5-super-vl-120b-a12b` | 2026-10-15 | none/thinking | active | 0/0 | visão |
| `nvidia/minimaxai/minimax-m3.1-flash` | 2026-10-19 | none/thinking | active | 0/0 | apoio JS |
| `nvidia/z-ai/glm-5.3-flash` | 2026-08-26 | none/thinking | active | 0/0 | apoio |
| `opencode/seaglass-alpha-free` | 2026-11-26 | minimal…max | active (alpha) | 0/0 | descartado |
| `opencode/tidepool-alpha-free` | 2026-11-18 | minimal…max | active (alpha) | 0/0 | descartado |
| `opencode/deepseek-v4.1-flash-free` | 2026-10-17 | low/high/max | active | 0/0 | coordenador |

`enabled_providers` do workspace: `openai`, `opencode`, `nvidia`.

## Por que Kimi K3.1 Pro

1. **Maior tier gratuito disponível**: é o único "Pro" entre os free de
   `opencode`/`nvidia`; os demais são *flash*, *preview*, *lightning*, *bolt*
   ou *alpha*.
2. **Variante `max`** de raciocínio — adequada a revisão de código extensa,
   análise de concorrência e correlação de achados entre módulos.
3. **Já validado neste repositório**: unidade F3 (gauge de conexões SQLite por
   thread viva) entregue com `#max`, commit `0c1a60a`, PR #95 integrado; e o
   usuário autorizou explicitamente até 5 agentes com este modelo em
   2026-12-01 (`.opencode/ownership.json` → `parallel_2026_12_01`).
4. **Custo zero** no catálogo (input/output = 0), compatível com a regra de
   cota do projeto.
5. **Contexto longo** (linhagem Kimi, voltada a bases grandes): necessário
   para correlacionar `app.py`, `nucleo/`, `servicos/`, `rotas/` e `tests/`.

## Riscos conhecidos e mitigação

| Risco | Evidência | Mitigação |
|---|---|---|
| HTTP 429 / cota | `ownership.json` bloqueio de 2026-12-01 | reserva 1 (`step-5-preview#max`) no mesmo prompt e mesma reserva de arquivos |
| Indisponibilidade do provider | bloqueios de 2026-12-02 | reserva 2 (`mistral-large-4#high`) |
| Alucinação de achado | histórico de auditoria | exigir `arquivo:linha` + reprodução/inspeção; achado sem evidência vira INFO |
| Perda de trabalho | `filter-repo` de 2026-11-27 | commit + push + PR ao fim de cada fase (regra de ouro) |

## Modelos descartados (e por quê)

- **`opencode/seaglass-alpha-free` / `tidepool-alpha-free`**: status `alpha`,
  disponibilidade instável (já houve "model is unavailable" no histórico) e
  sem garantia de continuidade para 12 fases.
- **`opencode/deepseek-v4.1-flash-free`**: tier *flash*; fica como coordenador,
  não como auditor principal.
- **`nvidia/nvidia/nemotron-3.5-bolt-e4b`**: 4B — capacidade insuficiente
  para auditoria de 27k linhas (já esgotou cota em unidade G4).
- **`nvidia/poolside/laguna-xs-2.1`**: "XS"; usado antes, mas tier menor.
- **`nvidia/nvidia/ising-calibration-1.5-31b`** e **`riva-translate-4b`**:
  modelos especializados (calibração/tradução), não auditores.

## Protocolo de execução

- **Sequencial**: uma fase por vez, sem agentes paralelos (regra vigente do
  projeto). O coordenador lança, espera, valida e integra.
- **Fases** (mesma matriz de 12 fases já usada no projeto):
  1. Mapeamento/arquitetura → 2. Python → 3. SQLite → 4. JavaScript →
  5. HTML/CSS/UX → 6. Java/PowerShell → 7. Segurança → 8. Desempenho →
  9. Testes/cobertura → 10. Arquitetura/manutenibilidade →
  11. Relatório consolidado → 12. Correções (uma por vez, com teste).
- **Regras herdadas**: dados sintéticos, `set_db_path_for_testing` + `init_db`
  + `create_app({"TESTING": True})`; nada de `dados/`, `backups/`, `.env`,
  `config.ini`, biometria/fotos reais; nenhum teste removido/afrouxado/pulado;
  aceite de espelho é self-service do funcionário.
- **Saída por fase**: `AUDITORIA/2026-12-03/NN_*.md`, com IDs únicos,
  severidade, evidência `arquivo:linha`, e comparativo
  confirmar/refutar/ampliar contra a auditoria de 2026-11-28.
- **Fase 11** consolida em `11_RELATORIO_FINAL.md` + `12_PLANO_DE_CORRECOES.md`
  e só então o coordenador inicia correções.

## Estado

- Modelo escolhido: **Kimi K3.1 Pro#max**.
- Fase 1 lançada em 2026-12-03 na branch `audit/2026-12-03-auditoria-100`
  (base `origin/main` = `57f340c`).
- Nenhum dado operacional lido; nenhuma alteração de código nesta etapa.
