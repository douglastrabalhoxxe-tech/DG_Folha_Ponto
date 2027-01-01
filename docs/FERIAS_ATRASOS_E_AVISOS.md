# Férias, atrasos e avisos de jornada

## Férias

Valem só para CLT mensalista com data de admissão preenchida. Esta tela controla saldo e datas. O valor do recibo é calculado pela [Folha CLT](FOLHA_CLT.md), quando o módulo estiver ligado.

| Faltas no período aquisitivo | Dias de direito |
|---|---|
| Até 5 | 30 |
| 6 a 14 | 24 |
| 15 a 23 | 18 |
| 24 a 32 | 12 |
| Mais de 32 | 0 |

Só entram nessa conta os dias marcados com a situação Falta.

**O pedido é recusado quando:**

- faltar saldo ou as datas coincidirem com outras férias;
- o início já passou ou é anterior ao fim do período aquisitivo;
- o início cai nos dois dias antes de domingo ou feriado;
- a divisão passa de três períodos, nenhum tem 14 dias ou mais, ou algum tem menos de 5;
- o abono passa de um terço dos dias de direito;
- o funcionário pede o abono a menos de 15 dias do fim do período aquisitivo. O gestor pode lançar fora desse prazo e recebe um aviso.

**O sistema só avisa quando** faltam menos de 30 dias para o início ou quando o prazo de concessão está perto ou já venceu.

**Aprovação**

- Ninguém decide as próprias férias.
- Ao aprovar, os dias livres são marcados como Férias. Dias com lançamento ou de mês fechado ficam como estão e são informados.
- Ao cancelar, só voltam ao normal os dias que a aprovação marcou.
- Recusar ou cancelar exige motivo.
- O gestor pode registrar férias antigas como histórico, sem alterar o ponto.

## Atrasos e saídas antecipadas

O relatório vale só para CLT mensalista. Ele usa o horário da pessoa. Sem esse cadastro, usa a jornada da empresa, de segunda a sexta.

Ficam fora o dia de hoje, feriados, dias incompletos e dias com turno de falta. A tolerância é a mesma do cálculo do ponto. O relatório aponta quem tem carga diferente da jornada configurada e não tem horário próprio, porque esses casos precisam de conferência.

## Avisos de jornada

Valem para todos e **nunca bloqueiam a batida**:

- mais de 6 horas seguidas sem intervalo;
- mais de 2 horas além da carga do dia;
- entrada com mais de 2 horas de diferença do horário configurado;
- batida faltando;
- saída antes da entrada;
- batida fora do local permitido.

A pessoa confirma que está certo ou pede correção. Se as batidas mudarem depois, a confirmação deixa de valer.
