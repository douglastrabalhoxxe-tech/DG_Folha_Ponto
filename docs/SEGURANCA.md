# Segurança

Como o sistema se protege e o que o administrador precisa fazer. Para relatar uma falha, siga a [política de segurança](../SECURITY.md).

## Login

- Senha com pelo menos 8 caracteres, letra e número, guardada só como resumo irreversível.
- Bloqueio de 30 minutos depois de 5 erros em 15 minutos.
- Limite de 8 tentativas de login por minuto.
- Cada sessão é conferida no banco. Encerrar um aparelho corta o acesso na hora.
- Inatividade de 10 minutos no painel e 7 dias no portal, por padrão.

## Permissões

O servidor confere a permissão em cada pedido. Esconder um botão não é a proteção.

Duas coisas são conferidas:

1. **O que a pessoa pode fazer**, pela permissão.
2. **Sobre quem**, pelo escopo: todos, alguns setores ou alguns funcionários. Gestor sem setor não vê ninguém.

| Permissão | Libera |
|---|---|
| `ponto.view`, `ponto.import` | Ver o ponto e importar o relógio |
| `ponto.self_adjust` | Mudar o próprio ponto sem aprovação. Evite |
| `portal.ponto.register` | Bater ponto pelo portal |
| `portal.month_value.hide` | Esconde da pessoa o valor do mês |
| `funcionarios.manage` | Cadastro, férias, documentos e equipamentos |
| `vales.manage` | Vales |
| `contingencia.manage` | Contingências |
| `relatorios.view`, `.close`, `.sign`, `.aceite_foto.view` | Ver, encerrar, liberar ciência e ver a foto do aceite |
| `fechamento.manage` | Conferência, fechamento e reabertura |
| `folha.manage`, `folha.approve` | Calcular e aprovar a folha CLT |
| `analytics.view` | Painéis |
| `tablet.manage` | Aparelhos, biometria e batidas |
| `config.manage`, `permissions.manage`, `jobs.manage` | Configuração, permissões e tarefas |
| `logs.view`, `.export`, `.stats`, `system.metrics` | Registros e saúde do sistema |

## Dados protegidos

- CPF, PIX, salário, valor da hora, folha e textos de justificativas ficam cifrados no banco.
- Fotos de aceite, biometria e documentos ficam em arquivos cifrados.
- Cada registro de ponto tem um código de integridade que revela alteração feita por fora.
- A auditoria é encadeada: apagar ou mudar uma linha quebra a sequência.
- Cada finalidade usa uma chave separada. Ver [Configuração](CONFIGURACAO.md#chaves-obrigatórias).

## Navegador e arquivos

- Formulários têm proteção contra envio forjado (CSRF).
- A política de conteúdo bloqueia scripts que não são do sistema.
- Anexos têm tipo e tamanho conferidos e só abrem para quem tem permissão.
- A página pública de um comprovante mostra só protocolo, situação e data.

## Aparelhos

- O código de pareamento vale 5 minutos e uma vez. Depois dele, o aparelho recebe uma credencial própria.
- Há limite de 5 erros por minuto no pareamento.
- As batidas sem internet ficam cifradas no aparelho, e cada uma tem um número único que impede repetição.
- Revogar um aparelho corta o acesso e mantém o histórico.

## O que o administrador deve fazer

- Publicar só com HTTPS e com `FOLHA_PONTO_TRUSTED_HOSTS` preenchido.
- Atender só o próprio servidor quando houver proxy.
- Dar a cada pessoa o acesso mínimo e rever a lista quando alguém sair.
- Restringir as pastas de dados, chaves e cópias à conta do serviço.
- Olhar **Saúde técnica** e **Auditoria** com frequência.
- Aplicar atualizações e manter uma cópia fora do servidor.

## Nunca coloque no Git

`.env`, `config.ini`, banco, fotos, biometria, anexos, cópias, chaves, endereços internos ou telas com pessoas reais. O repositório é público. Se uma chave for publicada, **troque a chave**: apagar o arquivo não resolve.
