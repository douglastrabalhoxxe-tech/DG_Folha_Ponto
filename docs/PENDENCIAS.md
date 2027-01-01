# Pendências

Situação conferida na versão 3.3.52, em 1º de janeiro de 2027. O que já foi entregue está no [registro de tarefas](RASTREAMENTO_TAREFAS_2026-12-03.md).

## Antes de publicar na produção

| Pendência | De quem depende |
|---|---|
| Conferir a versão completa na empresa Teste (5002) | Responsável pelo projeto |
| Ensaiar a atualização em cópia e comparar os meses fechados | Autorização do responsável |
| Listar meses pagos que nunca foram finalizados, porque ainda podem mudar de valor | Autorização do responsável |
| Decidir se dezembro de 2026 é finalizado antes ou depois da atualização | Responsável pelo projeto |
| Confirmar se algum PJ mensalista usa banco de horas | Responsável pelo projeto |
| Cadastrar os feriados de 2027 | RH |
| Conferir a jornada diária de quem recebe por hora e os turnos de cada CLT | RH |
| Conferir o arquivo de chaves das fotos no servidor de produção | Administrador |

## Registro de ponto oficial

- Certificado ICP-Brasil para assinar AFD, AEJ e comprovantes. A assinatura ainda precisa ser desenvolvida.
- Registro do programa no INPI, Atestado Técnico e Termo de Responsabilidade.
- Acertar o relógio do servidor pela Hora Legal Brasileira.
- Passar AFD e AEJ por um validador antes de entregar à fiscalização.

## Folha CLT

- O contador precisa confirmar as regras, as verbas e aprovar cada tipo de cálculo.
- Cadastrar a tabela do INSS e do salário-família de 2027 quando for publicada.
- Informar regime tributário, convenção coletiva, dia de pagamento e benefícios da empresa.
- Comparar dois meses em paralelo com o contador.

## Privacidade

- Revisão por advogado das minutas e da base legal para biometria, localização e saúde.
- Encarregado ou canal de contato, prazos de guarda, contratos e plano de incidentes.
- Descarte automático por prazo e regras para funcionários menores de idade, ainda não desenvolvidos.

## Empresas

- Instalar o painel de empresas. Ele ainda não foi instalado em nenhum computador.
- Registrar o site próprio e publicar os endereços.
- Cópia automática para fora do servidor.
- Atualização por etapas, começando por uma empresa piloto.
- Remoção de empresa pela tela.
- Kubernetes com várias empresas.
- Aplicativo Android por empresa.
- Troca de chaves das empresas criadas pelo painel.

O planejamento antigo está no [arquivo](arquivo/2026-12/MULTIEMPRESA_TAREFAS_2026-12-03.md).

## Aplicativos e terminal

- Confirmar em aparelho real a versão publicada do Kiosque e do Portal.
- Levar ao Kiosque, em um novo APK, a pergunta sobre saída logo depois da entrada.
- A tela de pareamento fala em código de 4 dígitos, mas o código tem 8.
- Confirmar equipamento com câmera e localização em aparelho real.

## Instalação e cópias

- O instalador dos modelos faciais chama um arquivo que não existe. Até corrigir, faça o [download manual](INSTALACAO_E_OPERACAO.md#modelos-de-reconhecimento-facial).
- O pacote completo não leva os anexos dos funcionários. [Copie a pasta à parte](BACKUP_E_RESTAURACAO.md).
- O `docker-compose.yml` precisa do seu endereço e dos arquivos de chaves em pasta permanente. Veja [Container](INSTALACAO_E_OPERACAO.md#container).

## Limites conhecidos do ponto

- Férias coletivas e antecipadas não são tratadas.
- Um pedido de documento não pode ser cancelado.
- Turno que começa à tarde e termina no mesmo dia vai para o 2º turno na importação e para o 1º no terminal.
- Batidas antigas de um turno noturno já separadas em dois dias não foram juntadas.
- Um CLT que recebe por hora não tem adicional noturno. Se houver um caso, o cadastro precisa ser revisto.
- Com o aplicativo fechado, um aviso pode não chegar se o serviço de notificações do aparelho falhar. Ele aparece ao abrir o portal.

## Dependência externa

- Alerta moderado do Pillow (GHSA-rr9w-vmjp-9cg9), sem versão corrigida até a última conferência. O sistema não usa a função afetada. A exceção na verificação automática deve ser revista até 31/01/2027.

## Como manter

Tire daqui o que for concluído e registre a entrega no registro de tarefas. Não escreva detalhes que ajudem a explorar uma falha: use um canal privado, como explica a [política de segurança](../SECURITY.md).
