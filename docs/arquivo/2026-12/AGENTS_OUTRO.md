# Orientações dos agentes deste repositório

## Escopo técnico

- Backend principal: Python 3, Flask, SQLite, Jinja e JavaScript nativo.
- O projeto separado de folha de pagamento foi cancelado pelo usuário em
  30/10/2026 e retirado do código ativo. Não retomá-lo sem nova solicitação.
  Seu código e planos estão em `runtime/projetos_cancelados/folha_pagamento_2026-10-30/`;
  os dados e a chave permanecem preservados em `folha_pagamento_app/dados/`.
- Android usa Java/Gradle apenas na camada TWA; não existe backend Java.
- O ponto facial usa somente uma foto facial cadastrada do funcionário, sem
  etapas adicionais no cadastro ou na batida; referências existentes e novas
  devem funcionar pelo mesmo fluxo.
- O modo demonstração permanece disponível e isolado da base operacional; não o
  remover sem uma solicitação explícita futura.
- No Kiosque Fixo, não exibir nem exigir obra/local. Manter um único acesso
  nativo às configurações. Os controles nativos devem ocupar uma faixa própria
  e nunca sobrepor relógio ou conteúdo do WebView.
- As referências faciais do Kiosque Fixo ficam gravadas no aparelho. A ação
  manual de atualização deve consultar no servidor os funcionários com
  biometria cadastrada e sempre informar conclusão com quantidade ou erro; não
  apresentar a simples escolha de LAN/internet como se fosse a atualização.
- A atualização das referências não deve inicializar ONNX/YuNet/SFace. Validar,
  persistir e reler o pacote primeiro; carregar o motor somente na captura e
  reutilizá-lo pelo fingerprint dos modelos, não pelo ID do provisionamento.
- Toda operação nativa de atualização facial deve ter `operation_id`; iniciar o
  timeout somente após a seleção do servidor, impedir cliques concorrentes e
  ignorar callbacks tardios ou cancelados.
- O mapa da localização fixa do Kiosque Fixo deve reutilizar coordenadas e cache,
  sem recarregar o Google Maps quando o ponto salvo não mudou.
- A consulta e o download de atualização do APK Kiosque Fixo usam sempre
  `https://example.com`, independentemente dos destinos LAN e
  internet habilitados para ponto e referências faciais.
- Uma batida do Kiosque Fixo ou do Portal do Funcionário nunca pode ser tratada
  como entregue somente porque a requisição respondeu. A conclusão exige recibo
  oficial com `status_aplicacao=aplicado`, `registro_ponto_id` e `campo_ponto`,
  e a marcação correspondente em `registros_ponto`.
- A fila do Kiosque Fixo é persistente, cifrada por AES-GCM v2, idempotente por
  UUID e sem TTL de descarte. Fechamento do app, falta de rede, passagem do tempo
  ou rotação de credencial não autorizam remover pendências. A credencial nova
  só pode substituir a atual depois de migrar, reler e conferir toda a fila.
- Tokens faciais v2 do portal vinculam funcionário, dispositivo, UUID e horário
  original para permitir entrega posterior da mesma batida, nunca a criação de
  outro evento com o token antigo. A validade deve ser conferida contra a
  captura/horário originais, não contra o instante posterior da entrega.
- O schema 14 preserva snapshot biométrico histórico e imutável por
  provisionamento. Revogação bloqueia novos usos sem apagar batidas e provas
  antigas; exclusão física de dispositivo com histórico protegido deve falhar.
- Baseline operacional conferido em 14/08/2026: Kiosque Fixo
  `1.0.0-interno.24` (`versionCode 24`), instalado sem limpar dados; layout e
  download público validados; uma batida real sincronizada e aplicada no
  registro oficial. Preserve essa evidência sem registrar nome, UUID ou outros
  identificadores pessoais na documentação.

## Trabalho colaborativo

- Antes de editar, criar ou excluir arquivos, compilar, executar testes, reiniciar serviços, instalar, publicar ou realizar qualquer ação que altere o estado do projeto ou do ambiente, explique objetivamente ao usuário o que será feito e aguarde sua autorização explícita. Inspeções e consultas estritamente somente leitura podem ser realizadas sem autorização prévia.
- Use o máximo de agentes disponível para subtarefas independentes, respeitando o limite de concorrência da sessão; não crie paralelismo quando a tarefa exigir dependência direta entre etapas.
- Quando o usuário pedir agentes ou paralelização, use os perfis de projeto em `.codex/agents/*.toml` disponíveis na sessão e distribua somente tarefas independentes.
- Respeite o limite de concorrência da sessão; não prometa executar todos os perfis simultaneamente.
- Um único agente escritor por arquivo em cada etapa paralela.
- O agente principal consolida resultados e é o único que comunica a entrega final.
- Preserve alterações preexistentes do usuário e não amplie o escopo sem autorização.

## Validação e segurança

- Antes de qualquer alteração que exija privilégios elevados no Windows, solicite ao usuário a elevação administrativa (UAC) e execute somente após sua autorização.
- Não execute testes sem pedido explícito do usuário.
- Verificações estáticas não substituem os testes e devem ser descritas como tal.
- Nunca exponha segredos de `config.ini`, `.env`, bancos ou certificados.
- Use dados sintéticos em exemplos; não copie CPF, PIX, biometria ou documentos reais.
- Regras legais, contábeis e fiscais exigem fonte, vigência e validação humana antes do uso oficial.
- Não transmita eSocial, DCTFWeb ou FGTS Digital nem efetue pagamentos sem autorização específica.

## Documentação

- Mantenha documentos coerentes com o código: diferencie claramente planejado, implementado, inspecionado e testado.
- Use `.agents/PADRAO_HANDOFF.md` nas transferências entre especialistas.

## Backlog persistente de segurança

- Antes de iniciar qualquer correção de segurança, leia a seção **Backlog
  persistente de segurança** em
  `docs/CENTRAL_CONFORMIDADE_E_DESENVOLVIMENTO.md` e o relatório de origem ali
  identificado.
- Trabalhe em somente uma tarefa do backlog por vez. Não inicie a próxima antes
  de concluir ou reverter integralmente a tarefa atual.
- Marque uma tarefa como concluída somente depois de cumprir e registrar seus
  critérios de aceite e validações. Se a sessão terminar antes disso, mantenha a
  tarefa aberta e registre o ponto seguro de retomada, sem declarar correção.
- Alterações de código, implantação, reinício, migração de dados, mudança de ACL
  e rotação de segredos são etapas separadas; nunca antecipe uma etapa
  operacional apenas porque a correção local foi concluída.
