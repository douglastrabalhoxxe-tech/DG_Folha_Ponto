# Folha de pagamento CLT

> **O módulo vem desligado e em conferência.** Ele só pode ser usado para pagar depois que o contador aprovar cada tipo de cálculo na tela.

O sistema calcula e gera o demonstrativo. O contador confere e envia ao governo. Nada é pago nem enviado por aqui.

Vale só para CLT com salário mensal. PJ e quem recebe por hora ficam de fora.

## O que calcula

| Tipo | Conteúdo |
|---|---|
| Folha mensal | Salário, extras, faltas, adicional noturno, vales, INSS, imposto de renda, salário-família e FGTS |
| 13º salário | Primeira parcela, segunda parcela e diferença |
| Férias | Recibo das férias já aprovadas, com 1/3 e abono |
| Rescisão | Saldo, aviso, 13º, férias, banco de horas e estimativa da multa do FGTS |

Insalubridade (10%, 20% ou 40%) e periculosidade (30%) entram quando marcadas na ficha.

## Quem pode usar

- **Administrar a folha** (`folha.manage`): preencher fichas, calcular e gravar.
- **Aprovar a folha** (`folha.approve`): conferir tabelas, registrar a aprovação do contador e liberar cálculos.

Ninguém decide a própria folha.

## Antes do primeiro cálculo

1. Em **Relatórios > Folha de pagamento > Configuração**, ligue o módulo.
2. Combine com o contador cada regra da tabela abaixo.
3. Compare as tabelas legais com a publicação oficial e clique em **Conferi**.
4. Complete a ficha de cada pessoa: contrato CLT, categoria, CBO, salário com data de início, dependentes e vale-transporte.
5. Registre a aprovação do contador para cada tipo de cálculo.

Recomenda-se calcular dois meses em paralelo com o contador antes de usar para valer.

![Configuração da folha](manual/imagens/folha-configuracao.png)

### Regras que o contador precisa confirmar

A primeira opção é a usada enquanto ninguém mudar. Mudar qualquer regra derruba as aprovações, porque a conta aprovada era outra.

| Regra | Opções |
|---|---|
| Falta de dia inteiro | Pelas horas da jornada, ou 1/30 do salário |
| Descanso da semana com falta sem justificativa | Não descontar, ou descontar |
| Descanso semanal sobre extras e adicional noturno | Pagar, ou não pagar |
| Hora extra no sábado | 50%, ou 100% |
| Mês de entrada ou saída | Salário ÷ 30, ou ÷ dias do mês |
| Média das extras em férias, 13º e rescisão | Pela hora atual, ou pelos valores da época |
| Dia de pagamento | Quinto dia útil do mês seguinte, ou último dia útil do mês |

### Tabelas legais

| Tabela | Cadastrada até |
|---|---|
| INSS e salário-família | Dezembro de 2026 |
| Imposto de renda | De janeiro de 2026 em diante, até haver outra |
| Salário mínimo | Dezembro de 2027 |

**Mês sem tabela válida não é calculado.** A tabela do INSS de 2027 precisa ser cadastrada na tela quando for publicada.

O INSS segue o mês trabalhado. O imposto de renda segue a data do pagamento.

## Calcular o mês

1. Abra **Folha de pagamento**, escolha o mês e veja quem está com pendência.
2. Classifique cada vale: adiantamento, plano de saúde, refeição, empréstimo, pensão, sindicato ou outro desconto autorizado.
3. Lance o que não vem do ponto, como comissão, prêmio ou reembolso. Um lançamento pode se repetir todo mês.
4. Confira o resultado e a memória de cálculo e grave.
5. Baixe a **Planilha do contador**.
6. Depois da conferência, aprove. Aprovar exige tipo autorizado pelo contador, tabelas conferidas e, na folha mensal, o ponto do mês finalizado.
7. Registre a data do pagamento.

O demonstrativo só aparece no portal do funcionário depois de aprovado.

![Folha do mês](manual/imagens/folha.png)

### Situações

| Situação | Significado |
|---|---|
| Em conferência | Gravado, ainda sem aprovação |
| Aprovado | Conferido e liberado para a pessoa |
| Pago | Com data de pagamento registrada |
| Cancelado | Retirado antes do pagamento |

Cada gravação é um retrato completo, com número de versão. Uma correção cria outra versão, com motivo, e a anterior continua guardada. Se batidas, salário ou regras mudarem depois do cálculo, a aprovação é recusada até gravar de novo.

## Férias e 13º

- O recibo de férias exige as férias aprovadas em **Funcionários > Férias** e deve ser pago até 2 dias antes do início.
- A folha de um mês com férias só fecha depois que o recibo delas estiver gravado.
- No 13º, conta o mês com 15 dias ou mais de trabalho.

## Rescisão

| Motivo | Aviso possível | Multa estimada do FGTS |
|---|---|---|
| Dispensa sem justa causa | Indenizado ou trabalhado | 40% |
| Acordo entre as partes | Indenizado ou trabalhado | 20% |
| Pedido de demissão | Trabalhado, não cumprido ou dispensado | Não há |
| Justa causa | Não se aplica | Não há |
| Fim de contrato por prazo determinado | Não se aplica | Não há |

- O aviso é de 30 dias mais 3 por ano completo, até 90.
- O prazo para pagar é de 10 dias.
- O saldo do banco de horas entra no cálculo.
- Informe o saldo do FGTS consultado no FGTS Digital. A multa é estimativa.

## Casos que o sistema não calcula

O cálculo para e explica o motivo quando:

- falta salário, data de admissão ou ficha completa;
- falta a tabela legal do mês;
- há vale sem classificação;
- os descontos passam do que há a receber;
- as férias passam do prazo de concessão (pagamento em dobro);
- há mais de 15 dias de atestado em 60 dias, porque pode existir afastamento pelo INSS;
- o salário mudou no meio do mês. O cadastro só aceita salário novo a partir do dia 1º; trate a diferença com o contador.

Ficam fora do módulo: eSocial, DCTFWeb, guia do FGTS Digital, pagamento bancário, afastamento pelo INSS, pensão em percentual e fim antecipado de contrato por prazo determinado.

## Dados pessoais

Os valores da folha são gravados cifrados. O holerite em PDF só abre para quem tem permissão ou para o próprio funcionário, e cada download fica na auditoria.
