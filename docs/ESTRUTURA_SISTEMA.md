# Estrutura do sistema

Como o código está organizado, por onde passa uma ação e o que não pode quebrar em uma mudança.

```text
Painel de gestão ─┐
Portal ───────────┼─> Waitress + Flask ─> rotas ─> serviços ─> modelos ─> SQLite
Quiosque/APK ─────┤                         │          └─> fotos, documentos, modelos faciais
Outros sistemas ──┘                         └─> templates + static
```

## Tecnologias

| Parte | Uso |
|---|---|
| Python 3.12, Flask e Waitress | Servidor |
| SQLite | Banco de dados |
| Jinja, JavaScript e CSS sem framework | Telas |
| OpenCV com YuNet e SFace | Encontrar e comparar rostos |
| ONNX no aparelho | Reconhecimento no quiosque sem internet |
| ReportLab | PDFs |
| Redis (opcional) | Cache e limite de tentativas entre processos |
| Prometheus client | Medições técnicas |

As versões exatas estão em [requirements.txt](../requirements.txt) e [package.json](../package.json).

## Pastas

| Pasta | Conteúdo | Cuidado |
|---|---|---|
| `app.py` | Cria o servidor, segurança do navegador e início | Não colocar regra de negócio |
| `nucleo/` | Banco, login, permissões, cifra, integridade e tempo | Não conhece telas |
| `modelos/` | Leitura e gravação no banco | Não devolve resposta HTTP |
| `servicos/` | Regras de negócio | Lugar das regras novas |
| `rotas/` | Páginas e API | Valida entrada e permissão |
| `templates/`, `static/` | Telas | Sem script ou evento dentro do HTML |
| `telas/` | Partes que formam o estilo e a tela do ponto | Editar aqui, não no arquivo montado |
| `android/` | Os dois aplicativos | Chaves de assinatura ficam fora do Git |
| `scripts/` | Instalação, operação e manutenção | |
| `deploy/`, `k8s/` | Modelos de publicação | Sem valores reais |
| `tests/` | Testes automáticos | Só dados inventados |
| `dados/`, `runtime/`, `config/segredos/`, `documentação/` | Dados da instalação | Nunca vão para o Git |

## Onde fica cada parte

Cinco arquivos grandes viraram pontos de entrada. Quem os importa não muda; o
código fica em um pacote com um arquivo por assunto:

| Ponto de entrada | Partes | Assuntos |
| --- | --- | --- |
| `servicos/analytics_service.py` | `servicos/analytics/` | painéis, previsões, jornada, documentos, justificativas, alertas, rankings, inteligência, estratégico, comercial, receitas, dossiê, exportações |
| `rotas/analytics_rotas.py` | `rotas/analytics/` | páginas, dados, alertas, comercial, documentos, exportações |
| `rotas/funcionarios_rotas.py` | `rotas/funcionarios/` | cadastro, perfil, páginas, API e avisos do portal |
| `rotas/config_rotas.py` | `rotas/config/` | empresa, backup, sistema |
| `servicos/tablet_piloto_service.py` | `servicos/tablet/` | dispositivos, acesso, autorizações, batidas, conferência, aplicação no ponto, consultas, revisão, biometria |

Em cada pacote, `comum.py`, `base.py` e `tipos.py` guardam o que as partes
compartilham. As partes não importam o ponto de entrada; a exceção é
`servicos/tablet/sync.py`, que o consulta em tempo de execução.

Nos testes, para trocar um nome usado pelas partes, use `trocar_nas_partes`, de
`tests/_partes.py`: trocar só no ponto de entrada não tem efeito.

A folha de pagamento CLT fica em pacotes próprios: `servicos/folha/` (cadastro,
tabelas legais, uma conta por arquivo, registro e documentos), `rotas/folha/` e
`templates/folha/`. Tabelas `folha_*`, da migração 37. O módulo nasce desligado.

O estilo geral e a tela do ponto são editados em `telas/style/` e
`telas/tablet_ponto/`. Depois de editar, rode `python scripts/montar_telas.py`,
que junta as partes em `static/style.css` e
`static/js/pages/tablet_ponto__context1_v26.js`. O navegador, o modo offline e o
aplicativo Android continuam usando esses arquivos únicos; não os edite à mão.

## Serviços por assunto

| Assunto | Arquivos em `servicos/` |
|---|---|
| Ponto e jornada | `ponto_service`, `jornada_service`, `turnos_funcionario_service`, `ponto_import_service`, `ponto_origem_service`, `avisos_ponto_service`, `atrasos_service` |
| Valores e banco de horas | `folha_valores_service`, `banco_horas_service`, `analytics_projecao_pagamento` |
| Fechamento | `fechamento_guiado_service`, `fechamento_pacote_service`, `ciencia_stats_service` |
| RH | `ferias_service`, `documentos_rh_service`, `equipamentos_service`, `cerca_service`, `justificativa_service`, `ajuste_aceite_service` |
| Folha CLT | pacote `folha/` |
| Terminal e rosto | pacote `tablet/`, `reconhecimento_facial_service`, `kiosk_offline_facial_service`, `facial_cleanup_service` |
| Portal | `portal_ponto_service`, `portal_solicitacoes_service`, `push_notification_service`, `privacidade_service` |
| Registro oficial | `rep_service` (comprovante, AFD e AEJ) |
| Aplicativos | `android_apk_service`, `apk_release_service` |
| Empresas | pacote `empresas/` |
| Operação | `backup_service`, `jobs_service`, `monitoring_service`, `telemetry_service`, `security_monitor`, `central_trabalho_service` |

No núcleo, `jornada_legal.py` guarda os limites da lei por data, `noturno.py` a hora reduzida, `access_scope.py` o alcance de cada usuário e `identidade_empresa.py` impede abrir o banco de outra empresa.

## Como o servidor inicia

1. Lê o `.env`, sem trocar variáveis já definidas.
2. Confere as chaves. Se faltar uma obrigatória, não liga.
3. Abre o banco e aplica as migrações que faltam, em ordem.
4. Registra as páginas, a API `/api/v1/` e a documentação interativa.
5. Liga o Waitress, as tarefas e as rotinas agendadas.

## Fluxos importantes

### Uma batida

1. O aparelho pareado, o portal ou a importação entrega pessoa e horário.
2. O servidor confere credencial, permissão, rosto (quando usado) e repetição em menos de 3 minutos.
3. Escolhe a entrada ou saída certa. Se houver dúvida, manda para conferência e **não desloca outros horários**.
4. Grava em `registros_ponto`, com origem, histórico e código de integridade.
5. Devolve o recibo.

Uma batida só é considerada entregue quando o recibo traz `status_aplicacao=aplicado`, `registro_ponto_id` e `campo_ponto`, e a linha existe em `registros_ponto`.

### Sem internet

- A fila do quiosque é cifrada (AES-GCM, versão 2), tem um identificador único por batida e não vence por tempo.
- O envio vai em lotes de até 10. Repetir o mesmo identificador não duplica.
- Uma credencial nova só substitui a antiga depois que a fila inteira é migrada e relida.
- No portal, a identificação facial fica ligada a funcionário, aparelho, identificador e horário original. Ela não serve para outra batida.

### Atualizar os rostos do quiosque

O pacote é baixado, validado, gravado e relido antes da mensagem de sucesso. Isso não liga o motor de reconhecimento, que só carrega na captura. Cada tentativa tem um `operation_id`; resposta atrasada ou cancelada é ignorada. O prazo conta depois da escolha do servidor.

### Mudança com auditoria

Acesso, funcionários, vales, contingências e fechamento gravam a mudança e a auditoria na mesma transação. Se uma falhar, a outra também é desfeita.

### Tarefas em segundo plano

Mudanças gravam um evento em `dominio_outbox`. O trabalhador passa o evento para `job_queue`, sem repetir, e refaz em caso de falha.

### Origem das batidas

O servidor define a origem pela credencial. O navegador não pode se declarar quiosque nem portal. Cada horário do dia guarda a própria origem.

## Regras que não podem quebrar

- Mês fechado não muda. Regra nova exige nova versão de cálculo.
- PJ e quem recebe por hora não têm adicional noturno.
- Permissão e escopo são conferidos no servidor.
- Requisição não cria nem muda tabelas; isso é papel das migrações.
- Horários novos são gravados em UTC e mostrados em `America/Sao_Paulo`.
- Dinheiro usa centavos inteiros ou `Decimal`, nunca número quebrado comum.
- Páginas não têm script, estilo ou evento escrito dentro do HTML.
- Aparelho com histórico é revogado, não excluído.
- O modo de demonstração nunca usa o banco real.

## Fazer uma mudança

1. Coloque a regra em `servicos/` e a gravação em `modelos/`.
2. Publique em `/api/v1/` com a resposta padrão.
3. Teste sucesso, erro e permissão.
4. Use a API na tela.
5. Gere de novo o [catálogo](API_CATALOGO_ATUAL.md) se mudou uma rota.
6. Atualize o documento do assunto.

Siga [Desenvolvimento e publicação](DESENVOLVIMENTO_E_PUBLICACAO.md).
