# Regras de cálculo

Como o sistema transforma as batidas em horas, extras, faltas e valores. Estas são as regras do programa, não um parecer legal.

## Quem segue qual regra

| | CLT mensalista | PJ mensalista | Por hora |
|---|---|---|---|
| Como recebe | Salário fixo | Valor fixo | Horas × valor da hora |
| Extras e faltas no valor | Sim | Sim | Não |
| Falta por turno | Sim | Não | Não |
| Adicional noturno e hora noturna reduzida | Sim | Nunca | Nunca |
| Férias e atrasos | Sim | Não | Não |
| Folha CLT | Sim, se ligada | Não | Não |

O PJ mensalista é reconhecido pelo CNPJ no cadastro.

## O dia

Cada dia tem até três turnos, com entrada e saída. O total é a soma deles.

- Um turno pode passar da meia-noite. As horas ficam no dia em que a jornada começou.
- Saída antes da entrada, em um turno que daria mais de 14 horas, é tratada como erro de digitação e vale zero.
- Horário inválido vale zero.
- Sem carga no cadastro, o sistema usa 8 horas.

| Situação do dia | Efeito em dia útil |
|---|---|
| Trabalho | Compara as batidas com a carga do dia |
| Falta | Total zero. A carga inteira vira falta |
| Férias ou atestado | Conta a carga normal, sem extra nem falta |
| Folga | Não gera extra nem falta |
| Feriado | O que for trabalhado é extra de 100% |

## Batidas repetidas

- Uma nova batida da mesma pessoa em menos de 3 minutos é recusada em qualquer aparelho. A mensagem pede para aguardar ou procurar o RH.
- Entre 3 minutos e 1 hora depois da entrada, a tela pergunta: “Você já registrou a entrada às HH:MM. Deseja registrar a saída agora?”. Sem resposta em 30 segundos, nada é gravado.
- Essa pergunta não aparece nas batidas guardadas sem internet nem em versões antigas do aplicativo do quiosque.

## Horas extras

| Dia | Acréscimo | O que conta |
|---|---|---|
| Segunda a sexta | 50% | O que passar da carga do dia |
| Sábado | 50% | Todas as horas trabalhadas |
| Domingo e feriado | 100% | Todas as horas trabalhadas |

Os feriados precisam estar cadastrados em **Configurações > Calendário**.

## Tolerância

Diferenças de até 5 minutos por batida, somando no máximo 10 no dia, não viram extra nem falta (CLT, art. 58, § 1º). Passou do limite, conta a diferença inteira.

A conferência batida a batida exige quatro batidas no dia e um horário previsto com a mesma carga da pessoa. Sem isso, o sistema aceita até 5 minutos no total do dia.

Exemplos com horário 07:30–11:45 e 13:30–18:00, carga de 8h45:

| Batidas | Resultado |
|---|---|
| 07:26, 11:45, 13:30, 18:04 | 8 minutos a mais, tolerados |
| 07:30, 11:45, 13:30, 18:06 | 6 minutos de extra: uma batida passou de 5 |
| 07:26, 11:49, 13:30, 18:04 | 12 minutos de extra: a soma passou de 10 |

Sem horário compatível e com carga de 8 horas, 5 minutos a mais são tolerados e 6 minutos viram 6 de extra.

## Falta em um turno

Vale para CLT mensalista, quando um turno é marcado como Falta e o outro é trabalhado.

| Cadastro | Conta | Exemplo com carga de 8 horas |
|---|---|---|
| Com turnos da pessoa | A falta é o turno perdido. O que passar no outro turno é extra, em separado | Trabalhou 5h em um turno de 4h e faltou no outro: 4h de falta e 1h de extra |
| Sem turnos | Carga menos horas trabalhadas | Trabalhou 4h10: 3h50 de falta |

Por isso vale a pena cadastrar os turnos de cada um. Em **Funcionários > Conferir turnos**, o sistema sugere horários com base nos dias completos dos últimos 60 dias. Ele precisa de pelo menos 5 dias e separa os que fogem mais de 30 minutos. Os turnos valem a partir da data informada, que não pode cair em mês já fechado.

## Adicional noturno

Somente para CLT mensalista.

- O período vai das 22h às 5h.
- Cada 52min30s nesse período valem 1 hora.
- Em jornada que entrou pela noite, o que passar das 5h continua noturno.
- O percentual é de pelo menos 20%. A empresa pode configurar um maior.
- Extra noturna soma os dois acréscimos.

Exemplo com carga de 8 horas, das 22:00 às 02:00 e das 03:00 às 06:00: são 7 horas de relógio que valem 8 horas. Não há falta. Um PJ no mesmo horário tem 7 horas e 1 hora de falta.

## Valor da hora

**CLT mensalista:** salário ÷ divisor. O divisor é a carga mensal do cadastro, limitada pelo teto da data:

| Data do dia trabalhado | Limite semanal | Divisor máximo |
|---|---|---|
| Até 15/12/2026 | 44 horas | 220 |
| De 16/12/2026 a 15/12/2027 | 42 horas | 210 |
| A partir de 16/12/2027 | 40 horas | 200 |

Um cadastro com 220 passa a usar 210 sozinho a partir de 16/12/2026. Em um mês com duas regras, cada dia usa a sua.

**PJ mensalista:** valor mensal ÷ carga do cadastro (220 se vazia).
**Por hora:** o valor cadastrado.

## Valor do mês

**Mensalista**

> salário + extras de 50% × 1,5 + extras de 100% × 2 + horas vencidas do banco − faltas + adicional noturno

**Por hora**

> horas trabalhadas × valor da hora

**A receber**

> valor acima − vales do mês + ajustes de crédito − ajustes de débito

Quem tem banco de horas ativo segue outra conta para extras e faltas, explicada em [Fechamento e banco de horas](FECHAMENTO_E_BANCO_DE_HORAS.md). O resultado não desconta INSS nem imposto de renda. Isso é feito na [Folha CLT](FOLHA_CLT.md).

## Projeção de pagamento

Mostra quanto falta a pessoa receber no mês e o valor previsto do mês seguinte.

| Contrato | Conta |
|---|---|
| Por hora | (horas trabalhadas + jornada prevista nos dias úteis que faltam) × valor da hora − vales |
| Mensalista | salário + extras − faltas já registradas − vales |

- O dia de hoje vale a jornada prevista até ser completado.
- Não usa média de meses anteriores.
- Depende da jornada de cada um e dos feriados do ano estarem cadastrados.
- Com a folha CLT ligada, a tela avisa que o valor é estimativa antes de INSS e imposto.

## Meses fechados não mudam

O mês fechado guarda a versão da regra com que foi calculado. Uma regra nova vale para meses abertos. Se um mês antigo for reaberto e fechado de novo, passa a usar a regra atual.

Mês que já foi pago, mas nunca foi finalizado no sistema, ainda está aberto e pode mudar de valor.
