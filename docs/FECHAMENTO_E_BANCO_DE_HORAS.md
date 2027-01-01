# Fechamento do mês e banco de horas

## Fechar o mês

Em **Relatórios > Fechamento mensal**, a aba Conferência mostra oito itens. Os quatro críticos impedem o fechamento enquanto houver pendência.

| Item | Impede | O que verifica |
|---|---|---|
| Ponto incompleto | Sim | Entrada sem saída ou saída sem entrada |
| Justificativas pendentes | Sim | Justificativas sem decisão |
| Contingências abertas | Sim | Ocorrências abertas ou em revisão |
| Contestações do espelho | Sim | Contestações abertas ou em análise |
| Assinaturas do espelho | Não | Quem ainda não deu ciência |
| Vales e descontos | Não | Lançamentos do mês para conferir |
| Pacote mensal | Não | Lembrete para baixar o arquivo do mês |
| Backup recente | Não | Cópia de segurança com até 72 horas |

O responsável pode marcar um item como **conferido** ou **dispensado**, com comentário. Um item crítico marcado assim deixa de impedir o fechamento. A marcação fica na auditoria.

Se o sistema não conseguir contar as contestações, o fechamento para com erro. Ele não supõe que não há nenhuma.

![Lista de conferência do fechamento](manual/imagens/fechamento.png)

## Depois de fechar

- Batidas e vales do mês não podem ser alterados.
- O valor fica gravado com a regra usada no dia.
- Quem usa ciência digital recebe o aviso de que o espelho está disponível.

## Reabrir

Só um mês fechado pode ser reaberto, e é obrigatório escrever o motivo, com pelo menos 8 caracteres. Motivo, pessoa e horário ficam no histórico. Ao fechar de novo, o mês passa a usar a regra atual de cálculo.

## Pacote mensal

Arquivo ZIP com os espelhos em PDF de quem teve movimento e as planilhas de fechamento e de contabilidade.

## Banco de horas

O banco é ligado por funcionário, no cadastro.

### A partir de dezembro de 2026

- Extras de dia útil e sábado entram só no banco. Não são pagas no mês.
- Faltas saem só do banco. Não são descontadas do salário.
- Domingo e feriado trabalhados são pagos em dobro. A empresa pode mandar essas horas para o banco em **Configurações > Jornada**, e isso exige acordo coletivo.
- Crédito que vence sem uso é pago como extra no mês do vencimento, pelo valor da hora daquele momento.

### Antes de dezembro de 2026

As extras já tinham sido pagas. O crédito desses meses só pode virar folga, para não pagar duas vezes.

### Validade

| Acordo | Prazo padrão |
|---|---|
| Individual | 6 meses |
| Coletivo | 12 meses |

A empresa pode configurar de 1 a 24 meses. O sistema avisa quando o prazo passa do limite legal do acordo.

### Uso do saldo

- O uso consome primeiro os créditos mais antigos. Dentro de cada crédito, saem antes as horas de 50%.
- Sem crédito suficiente, o que falta vira saldo devedor, abatido pelos próximos créditos.
- O sistema destaca o que vence nos próximos 30 dias.
- O RH pode lançar ajustes no perfil do funcionário. Eles ficam na auditoria e são recusados em mês fechado.

Para quem recebe por hora, o saldo do mês é a diferença entre as horas trabalhadas e as esperadas nos dias úteis.

Os prazos do art. 59 da CLT estão em [Banco de horas na CLT](juridico/BANCO_HORAS_CLT.md).
