# Banco de horas — base legal (orientativa)

**Versao:** 1.0 · **Data:** 2026-07-13  
**Status:** nota tecnica para RH/juridico (nao substitui parecer)

## 1. Fundamento

O Folha Ponto implementa banco de horas com prazos parametrizados a partir da
**CLT, art. 59** (redacao da Lei 13.467/2017 — Reforma Trabalhista):

| Instrumento | Dispositivo | Prazo maximo de compensacao |
|-------------|-------------|------------------------------|
| Acordo **individual escrito** | art. 59, **§5º** | **6 meses** |
| Acordo ou convencao **coletiva** | art. 59, **§6º** | **1 ano** (12 meses) |

Outros pontos da mesma disciplina:

- Compensacao de jornada depende de acordo/convencao (art. 59, §2º e
  correlatos).
- Horas extraordinarias nao compensadas no prazo devem ser **pagas** com o
  adicional legal/convencional — o sistema marca esses saldos como
  **expiracao**.
- Limites de jornada diaria/semanal e intervalo **nao** sao derrogados pelo
  banco; o motor de ponto continua calculando extras e faltas.

## 2. Como o sistema aplica

1. **Ativacao por funcionario** (`banco_horas_ativo` no cadastro). Sem flag,
   nada aparece no portal.
2. **Politica da empresa** (`/api/v1/configuracao/time-bank-policy`):
   - `tipo_acordo`: `individual` (padrao, 6 meses) ou `coletivo` (12 meses);
   - `validade_meses`: pode ser ajustado; alertas se ultrapassar o teto tipico.
3. **Movimento mensal automatico** a partir do ponto:
   - mensalista: extras − faltas;
   - horista com banco: trabalhado − esperado (dias uteis).
4. **Ajustes manuais do RH** (compensacao formal, pagamento, correcao).
5. **FIFO**: debitos consomem creditos mais antigos primeiro.
6. **Validade**: credito do mes M expira em fim(M) + N meses; se nao
   compensado → linha de expiracao (pagar como extra).

## 3. O que a empresa ainda precisa

- Instrumento real (acordo individual escrito ou CCT/ACT) com o texto da
  politica de banco.
- Homologacao dos parametros no sistema com o juridico.
- Definir se, apos expiracao, o pagamento e lancado na folha (processo RH;
  o sistema **indica**, nao gera holerite sozinho).

## 4. APIs

| Rota | Quem |
|------|------|
| `GET /api/v1/portal/banco-horas` | Colaborador (se ativo) |
| `GET /api/v1/funcionarios/<id>/time-bank` | Admin / proprio |
| `GET/PUT /api/v1/configuracao/time-bank-policy` | Admin / config |
| `POST /api/v1/funcionarios/<id>/time-bank-adjustments` | Admin |

## 5. Aviso

Prazos e interpretacoes podem variar com **norma coletiva**, **sumulas** e
orientacoes da empresa. Validar sempre com assessoria juridica trabalhista.
