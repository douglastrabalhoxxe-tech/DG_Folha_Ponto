# Status atual — DG Folha Ponto (2026-11-24)

> Snapshot do estado do projeto neste horário. Útil para retomada rápida.

## 1. Cobertura e qualidade

- **v30** (canônica publicada): **100.0% linhas** (26.798/26.798), 0 linhas faltando
- 7.690 branches cobertos
- 2985 testes passando, 0 falhas/erros/skips
- Artefatos: `docs/coverage.json`, `docs/coverage_full_2026-11-17_v30.json`, `docs/pytest_full_2026-11-17_v30.xml`

## 2. Correções de Performance Concluídas ✅

### 1. Redis Desabilitado por Padrão
- **Arquivo**: `servicos/cache_service.py`
- **Mudança**: `FOLHA_PONTO_DISABLE_REDIS` agora é `True` por padrão
- **Impacto**: Elimina warnings de conexão Redis

### 2. Otimização de Queries SQL (NOT EXISTS → LEFT JOIN)
- **Arquivo**: `servicos/kpi_service.py`
- **Métodos otimizados**: `calcular_assiduidade()`, `calcular_absenteismo()`, `calcular_pontualidade()`, `calcular_kpis_geral()`, `calcular_kpis_departamento()`
- **Impacto**: Redução significativa no tempo de execução de queries analíticas

### 3. Cache de Feriados por Mês
- **Arquivos**: `servicos/kpi_service.py`, `nucleo/database.py`
- **Novos métodos**: `_feriados_mes()`, `_calcular_dias_uteis_intervalo_com_feriados()`, `_calcular_dias_uteis_referencia_com_feriados()`
- **Impacto**: Elimina consultas redundantes à tabela `feriados`

### 4. Simplificação do Connection Pool
- **Arquivo**: `nucleo/database.py`
- **Mudança**: Substituído pool complexo por conexões thread-local simples
- **Impacto**: Elimina erros de "database is locked" e melhora estabilidade

### 5. Correção de Transações
- **Arquivo**: `nucleo/database.py`
- **Mudança**: `__exit__` agora faz `commit()` em sucesso e `rollback()` em exceção
- **Impacto**: Transações funcionam corretamente

### 6. Monitoramento Otimizado
- **Arquivo**: `servicos/monitoring_service.py`
- **Método**: `_recent_samples()` - O(n) em vez de O(n²)
- **Impacto**: Melhora performance do monitoramento de rotas

### 7. SIGSEGV Corrigido
- **Arquivo**: `nucleo/database.py`
- **Correção**: Registro de conexões usa objeto Thread como chave (não `thread_id` inteiro)
- **Impacto**: Elimina travamentos do servidor

## 3. Branches / PRs no GitHub (base `main`)

| PR | Branch | Título | Estado |
|---|---|---|---|
| #2 | `cleanup/duplicate-logos` | remover uploads de logo duplicados e órfãos | aberto |
| #3 | `chore/scripts-parameterizacao` | `Configurar_Servidor_Folhaponto.ps1` parametrizado | aberto |
| #4 | `chore/developer-setup` | instalador Linux + `.env.example` | aberto |
| #5 | `feature/cobertura-100` | 16 testes de erros em `relatorios_rotas.py` | **fechado/concluído** |

## 4. Estado Atual da Branch

- **Branch atual**: `feature/ponto-self-adjust-permission`
- **Head**: `3a9bbb2` - feat: permissão para funcionário ajustar próprio ponto (admin autoriza)
- **Commits à frente de `main`**: 1 commit (seguir o PR)
- **Mudanças não commitadas**: Apenas documentação (`docs/STATUS_ATUAL.md`)

## 5. Servidor em Produção

- **Status**: ✅ Operacional
- **Health check**: `curl -s http://127.0.0.1:5000/health` → `200 {"status":"ok"}`
- **PID único proprietário**: Processo ad-hoc (não via unit systemd)
- **Unit de usuário desabilitada**: `folha-ponto.service` removida

## 6. Próximos passos

1. **Revisar e fechar PRs restantes** (#2, #3, #4, #5 está fechado)
2. **Executar merge para `main`** após revisão
3. **Atualizar correções** em `docs/CORRECOES_PERFORMANCE.md` para refletir status atual

## 7. Comandos úteis

```bash
# Testes
FOLHA_PONTO_DISABLE_REDIS=1 .venv/bin/python -m pytest -q
FOLHA_PONTO_DISABLE_REDIS=1 .venv/bin/ruff check app.py nucleo modelos servicos rotas tests
FOLHA_PONTO_DISABLE_REDIS=1 .venv/bin/python -m compileall -q app.py nucleo modelos servicos rotas tests

# Verificar saúde do servidor local
curl -s http://127.0.0.1:5000/health
```