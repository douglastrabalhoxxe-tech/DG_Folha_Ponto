# Manual da gestão

Para RH, gestores, financeiro e administradores. As imagens usam dados inventados. Cada pessoa vê só os menus que a permissão dela libera.

**Ir para:** [Entrar](#entrar) · [Início](#início-e-trabalho) · [Funcionários](#funcionários) · [Ponto](#ponto) · [Terminal](#ponto-facial-e-batidas) · [Vales](#vales-e-avisos) · [RH](#férias-documentos-e-equipamentos) · [Fechar o mês](#relatórios-e-fechamento) · [Painéis](#painéis-analytics) · [Administração](#administração) · [Problemas comuns](#problemas-comuns)

## Entrar

Informe usuário e senha. Quem tem acesso de funcionário vai para o portal; os demais vão para o painel.

- A senha precisa de pelo menos 8 caracteres, com letra e número.
- Depois de 5 tentativas erradas, o acesso fica bloqueado por 30 minutos.
- A sessão do painel termina após 10 minutos sem uso, salvo outra configuração.
- No menu do seu usuário, você troca a senha e encerra o acesso de outros aparelhos.

![Tela de entrada](imagens/login.png)

## Início e Trabalho

O **Início** mostra os pedidos que esperam por você, com **Aprovar** e **Recusar**, o resumo do mês, os atalhos e quem bateu o ponto hoje.

![Início](imagens/inicio.png)

A tela **Trabalho** junta as pendências de todas as áreas. Cada item tem prioridade, responsável, prazo e próximo passo. Clique em **Abrir tratamento** para ir direto ao assunto.

![Central de trabalho](imagens/trabalho.png)

## Funcionários

![Lista de funcionários](imagens/funcionarios.png)

### Cadastrar

1. Abra **Funcionários > Novo Funcionário**.
2. Preencha nome, cargo e setor. O ID do relógio é usado na importação do arquivo.
3. Escolha o tipo de pagamento:

| Contrato | Tipo | Preencha |
|---|---|---|
| CLT mensalista | Mensal | Salário, carga mensal, jornada diária e data de admissão |
| PJ mensalista | Mensal | CNPJ, valor mensal e carga |
| Por hora | Por Hora | Valor da hora e jornada diária |

4. Cadastre os turnos e a data em que passam a valer. Use **Outro horário em alguns dias** se a semana não for igual.
5. Ligue o banco de horas e a assinatura digital do espelho, se usar.
6. Crie o acesso ao portal.

![Cadastro do funcionário](imagens/funcionario-cadastro.png)

Confira a **Jornada Diária** de quem recebe por hora: ela define a previsão de pagamento.

### Turnos de várias pessoas

Em **Conferir turnos**, o sistema sugere o horário de cada CLT a partir das batidas. Confira, ajuste e clique em **Confirmar marcados**. Sem turnos, a falta em metade do dia é calculada pelo total do dia. Veja [Falta em um turno](../REGRAS_DE_CALCULO.md#falta-em-um-turno).

![Conferir turnos](imagens/turnos.png)

### Perfil e desligamento

O perfil reúne dados, banco de horas, projeção de pagamento, histórico do ano, vales e linha do tempo.

Para desligar, mude o status para **Inativo**. O histórico continua guardado. A exclusão definitiva é recusada quando há ponto, vale ou folha dos últimos 5 anos.

## Ponto

### Conferir e corrigir

Em **Ponto > Registro de ponto**, escolha a pessoa e o mês. Cada dia mostra situação, turnos, total, extras e faltas.

- Ao incluir ou mudar um horário, escreva a justificativa, com pelo menos 8 caracteres.
- O ícone do horário mostra de onde veio a batida e o que foi alterado.
- A mudança fica na auditoria. Mês fechado não aceita alteração.

![Registro de ponto](imagens/ponto.png)

### Pendências

Lista turnos sem entrada ou sem saída e os avisos de jornada. **Corrigir agora** abre o dia certo.

![Pendências](imagens/pendencias.png)

### Importar o arquivo do relógio

1. Abra **Ponto > Importação** e escolha o arquivo `.txt`.
2. Clique em **Pré-visualizar arquivo**.
3. Confira os nomes reconhecidos e os pendentes.
4. Clique em **Aplicar reconhecidos**.

Dia com lançamento anterior ou de mês fechado pode ser mantido como está. O resultado diz o que conferir à mão.

![Importação](imagens/importacao.png)

### Atrasos, locais e contingência

- **Atrasos:** entradas tarde e saídas antes da hora dos CLT, com arquivo CSV. Veja as [regras](../FERIAS_ATRASOS_E_AVISOS.md).
- **Locais permitidos:** cadastre nome, latitude, longitude e raio de 10 m a 100 km. Batida fora do local **não é bloqueada**; o sistema só avisa. Sem local ativo, não há conferência.
- **Contingência:** registre falhas de internet, aparelho, câmera ou energia, com pelo menos 10 caracteres de descrição. Ocorrência aberta impede o fechamento.

![Atrasos](imagens/atrasos.png)
![Locais permitidos](imagens/locais.png)
![Contingência](imagens/contingencia.png)

## Ponto Facial e Batidas

| Aba | Para quê |
|---|---|
| Resumo | Movimento do dia, pendências e aparelhos sem contato |
| Funcionários | Autorizar quem pode usar o terminal |
| Biometria facial | Cadastrar uma foto de frente ou apagar a existente |
| Dispositivos | Cadastrar, parear, fixar local e revogar aparelhos |
| Batidas | Aprovar, recusar e resolver divergências |
| APK e sincronização | Versões instaladas e pedido de envio das batidas |

Batida de **quiosque fixo** entra sozinha no ponto. Batida de aparelho móvel espera aprovação. Se não der para saber a qual entrada ou saída a batida pertence, ela vai para **Divergências de marcação**.

A preparação do aparelho está no [manual do terminal](TERMINAL.md).

![Ponto Facial](imagens/ponto-facial.png)

## Vales e avisos

Em **Vales**, informe pessoa, data, valor, descrição e mês do desconto. O recibo pode ser impresso, e o funcionário dá ciência pelo portal.

Em **Avisos do RH**, publique um recado para todos ou para uma pessoa, com período opcional. Ele aparece no portal e, para quem ativou, como notificação.

![Vales](imagens/vales.png)
![Avisos do RH](imagens/avisos.png)

## Férias, documentos e equipamentos

**Férias:** a tela mostra prazos, saldos e pedidos. Aprove ou recuse com motivo. Férias tiradas antes do sistema podem ser lançadas como histórico.

![Férias](imagens/ferias.png)

**Documentos:** escolha o documento, as orientações, o prazo e as pessoas. O funcionário envia pelo portal, em PDF ou foto de até 12 MB. Depois, confira e aceite ou recuse.

![Documentos](imagens/documentos.png)

**Equipamentos e EPI:** cadastre o item, registre a entrega e depois a devolução. O funcionário confirma com foto e localização. A ficha sai em PDF.

![Equipamentos](imagens/equipamentos.png)

## Relatórios e fechamento

- **Relatórios:** espelho para imprimir ou salvar em PDF, pacote mensal e arquivos AFD e AEJ. Os dois arquivos saem só para CLT e **sem assinatura ICP-Brasil**.
- **Indicadores do mês:** ciência, extras e banco de horas.
- **Aceites eletrônicos:** quem confirmou o espelho e quem falta.
- **Folha de pagamento:** só para CLT e desligada até o contador aprovar. Veja [Folha CLT](../FOLHA_CLT.md).

### Roteiro do fim do mês

1. Resolva as pendências do ponto e da tela Trabalho.
2. Decida justificativas e pedidos de ajuste.
3. Confira vales e contingências.
4. Responda as contestações.
5. Abra **Fechamento mensal** e confira os oito itens.
6. Faça uma cópia de segurança e baixe o pacote mensal.
7. Clique em **Finalizar fechamento**.

![Fechamento mensal](imagens/fechamento.png)

Só o mês finalizado fica protegido contra mudanças de regra. Detalhes em [Fechamento e banco de horas](../FECHAMENTO_E_BANCO_DE_HORAS.md).

## Painéis (Analytics)

| Painel | Mostra |
|---|---|
| Resumo | Assiduidade, faltas, atrasos, extras e alertas |
| Operacional | Presença, turnos e horários de entrada |
| Pessoas | Faltas e atrasos por setor e por pessoa |
| Financeiro | Custo de extras, vales e projeção de pagamento |
| Executivo | Metas, tendências, riscos e comparação entre meses |
| Gestão | Regras, escalas, justificativas, contratos e exportações |

Todos aceitam filtro de período, setor, turno e funcionário. Alertas e previsões são sinais para alguém conferir. Eles não mudam o ponto nem provam irregularidade.

![Painel financeiro](imagens/painel-financeiro.png)

## Administração

### Configurações

| Aba | O que tem |
|---|---|
| Empresa | Nome, CNPJ, endereço, contatos e logo |
| Calendário | Feriados e datas especiais. **Cadastre os de cada ano** |
| Jornada | Horário padrão, adicional noturno e banco de horas |
| Ambiente | Caminhos, atalhos e início automático do servidor |
| Sistema | Cópias de segurança, restauração e verificações |

![Configurações](imagens/configuracoes.png)

### Usuários e permissões

Crie a conta, ligue ao funcionário quando for o caso e marque só o necessário.

| Perfil | Acesso inicial |
|---|---|
| RH | Funcionários, ponto, importação, contingência e relatórios |
| Gestor de setor | Ponto, importação e contingência, só dos setores dele |
| Financeiro | Vales, relatórios e fechamento |
| Suporte técnico | Saúde do sistema, tarefas e aparelhos |
| Auditoria | Registros do sistema |
| Administrador geral | Tudo |

Gestor sem setor definido não vê ninguém. Atenção a duas permissões:

- **Ajustar o próprio ponto** (`ponto.self_adjust`): a pessoa muda o próprio ponto sem aprovação. Evite conceder.
- **Bater ponto pelo portal** (`portal.ponto.register`): libera a batida no celular. Sem ela, o portal só consulta.

![Usuários](imagens/usuarios.png)

### Auditoria, logs e saúde

- **Auditoria:** quem mudou o quê e quando.
- **Logs do sistema:** eventos técnicos e falhas.
- **Saúde técnica:** banco, cópias de segurança, tarefas e lentidão.
- **Suporte:** situação dos serviços e procedimentos.

![Saúde técnica](imagens/saude.png)

## Problemas comuns

| Situação | O que fazer |
|---|---|
| Não consigo alterar um dia | Veja se o mês está fechado. Se precisar, reabra com motivo |
| O fechamento não termina | Abra a aba Conferência e resolva os itens críticos |
| Falta menor ou maior que o esperado | Confira os turnos, a carga do dia e a data em que passaram a valer |
| Um feriado contou como dia útil | Cadastre o feriado em Configurações > Calendário |
| Funcionário não vê “Bater ponto” | Conceda a permissão de bater ponto pelo portal |
| Batida não apareceu | Veja Ponto Facial > Batidas e se o aparelho tem pendências para enviar |
| Mensagem de 3 minutos | É uma batida repetida. Aguarde ou confira a anterior |
