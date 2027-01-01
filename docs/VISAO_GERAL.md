# Visão geral

O DG Folha Ponto registra a jornada dos funcionários e ajuda a empresa a conferir, fechar e pagar o mês.

## As partes

| Parte | Quem usa | Para quê |
|---|---|---|
| Painel de gestão | RH, gestores, financeiro e administradores | Cadastros, conferência do ponto, fechamento, relatórios e configurações |
| Portal do Funcionário | Cada funcionário, no celular ou no computador | Ver o próprio ponto, pedir ajustes, férias e documentos |
| Terminal de ponto | Todos, em um aparelho da empresa | Bater o ponto pelo rosto, mesmo sem internet |
| API | Outros sistemas e os aplicativos | Trocar dados com o sistema |
| Painel de empresas | Dono do sistema | Criar e manter empresas separadas. Ver [Empresas](EMPRESAS.md) |

## O caminho de um mês

1. O RH cadastra a pessoa, o tipo de contrato e os turnos.
2. O funcionário bate o ponto no terminal, no portal (com permissão) ou no relógio cujo arquivo é importado.
3. O sistema soma as horas, aponta o que está incompleto e avisa sobre jornadas fora do comum.
4. O funcionário pede ajustes e envia justificativas. O RH aprova ou recusa.
5. O responsável confere a lista de fechamento e encerra o mês. As batidas ficam travadas.
6. O funcionário dá ciência do espelho ou contesta.
7. A empresa baixa o pacote mensal e, se usar o módulo, calcula a folha CLT para o contador conferir.

## O que o sistema faz

- **Ponto:** reconhecimento facial, funcionamento sem internet, importação de relógio, locais permitidos, comprovante e registro de contingências.
- **Jornada:** turnos por pessoa, tolerância, extras, faltas, adicional noturno e banco de horas.
- **RH:** férias, pedidos de documentos, equipamentos e EPI, avisos, vales e solicitações de mudança de cadastro.
- **Fechamento:** conferência guiada, ciência eletrônica, contestação, pacote mensal e arquivos AFD e AEJ.
- **Pagamento:** valor do mês, projeção do que falta receber e folha CLT, que vem desligada.
- **Gestão:** painéis de presença, custos, atrasos e metas.
- **Administração:** usuários, permissões, auditoria, cópias de segurança e saúde do sistema.

## O que ele não faz

- Não envia eSocial, DCTFWeb nem FGTS Digital.
- Não faz pagamentos.
- Não assina AFD, AEJ nem comprovantes com certificado ICP-Brasil.
- Não substitui o contador nem o advogado da empresa.

O que ainda falta está em [Pendências](PENDENCIAS.md).

## Tipos de contrato

O cálculo muda conforme o cadastro:

- **CLT mensalista:** salário fixo, extras, faltas, adicional noturno, férias e folha CLT.
- **PJ mensalista:** valor fixo por mês. É reconhecido pelo CNPJ no cadastro.
- **Por hora:** horas trabalhadas vezes o valor da hora.

Os detalhes estão em [Regras de cálculo](REGRAS_DE_CALCULO.md).
