# Banco de dados

O sistema usa SQLite, em um arquivo por empresa: `dados/folha_ponto.db`. As tabelas dos aparelhos ficam no mesmo arquivo, salvo se `FOLHA_PONTO_TABLET_DB` apontar outro.

## Tabelas por assunto

| Assunto | Tabelas |
|---|---|
| Empresa e calendário | `empresa`, `feriados` |
| Pessoas | `funcionarios`, `funcionario_dados_cadastrais`, `portal_solicitacoes_cadastrais`, `portal_onboarding` |
| Acesso | `usuarios`, `usuario_permissoes`, `usuario_escopos`, `sessoes_ativas`, `sessoes_refresh`, `login_failure_buckets` |
| Ponto | `registros_ponto`, `ponto_marcacao_origens`, `ponto_marcacao_historico`, `ponto_integridade_log`, `ponto_ajuste_aceites`, `ponto_avisos_confirmados` |
| Jornada | `escalas_funcionarios`, `jornada_regime_funcionario`, `locais_permitidos` |
| Justificativas | `justificativas_ponto`, `justificativa_anexos`, `contingencia_operacional` |
| Registro oficial | `rep_registros`, `portal_comprovantes` |
| Banco de horas | `banco_horas_config`, `banco_horas_ajustes`, `banco_horas_fechamento` |
| Fechamento | `fechamentos_mensais`, `fechamento_mensal_guiado`, `fechamento_mensal_etapas`, `fechamento_reaberturas` |
| Espelho | `assinaturas_espelho_ponto`, `assinaturas_espelho_log`, `contestacoes_espelho` |
| Vales e ajustes | `vales`, `ciencia_vales`, `ciencia_vales_itens`, `ajustes_financeiros` |
| RH | `ferias`, `documentos_solicitados`, `documentos_conferencias`, `equipamentos`, `equipamento_entregas`, `avisos_portal` |
| Folha CLT | `folha_config`, `folha_tabelas`, `folha_fichas`, `folha_salarios`, `folha_dependentes`, `folha_lancamentos`, `folha_classificacoes`, `folha_calculos` |
| Aparelhos | `tablet_dispositivos`, `tablet_funcionarios`, `tablet_biometrias`, `tablet_batidas`, `tablet_sync_log`, `tablet_offline_*` e demais `tablet_*` |
| Notificações | `push_subscriptions`, `notificacoes_portal`, `notificacao_dispensada` |
| Privacidade | `privacidade_ciencias` |
| Painéis | `analytics_*`, `fato_*`, `resumo_mensal_*`, `alertas_analytics`, `alerta_decisoes`, `kpi_cache_diario` |
| Trabalho e tarefas | `central_trabalho_itens`, `dominio_outbox`, `job_queue`, `facial_cleanup_outbox` |
| Auditoria e saúde | `auditoria_log`, `logs_auditoria`, `system_events`, `security_alerts`, `telemetria_snapshots`, `backup_eventos` |
| Controle do banco | `schema_migrations` |

## O registro do dia

`registros_ponto` tem uma linha por funcionário e dia, com três pares de entrada e saída. `ponto_marcacao_origens` diz de onde veio cada horário e `ponto_marcacao_historico` guarda o que mudou.

A linha tem um código de integridade. Se alguém alterar o arquivo por fora, a conferência acusa. Uma gravação também é recusada se o registro tiver mudado desde a leitura, para duas batidas ao mesmo tempo não se apagarem.

## Campos cifrados

Salário, valor da hora, CPF, PIX, dados da folha e textos de justificativas e ajustes são cifrados com a `FOLHA_PONTO_FIELD_KEY`. Não leia nem altere esses campos direto no SQLite.

Dinheiro tem um campo em centavos ou valor decimal. Colunas antigas de número quebrado existem só para compatibilidade.

## Migrações

Cada mudança do banco tem número e roda uma vez, ao ligar o sistema. As aplicadas ficam em `schema_migrations`. A versão 3.3.52 vai até a 37; o número 12 não existe.

| Número | Mudança recente |
|---|---|
| 27 | Adicional noturno |
| 28 e 29 | Pedidos de ajuste, avisos e aceite |
| 30 | Registro oficial e comprovantes |
| 31 | Férias, locais, documentos e equipamentos |
| 32 | Regra de cálculo gravada no fechamento |
| 33 | Ciência do aviso de privacidade |
| 34 | Banco de horas que não paga em dobro |
| 35 | Turnos por funcionário |
| 36 | Cifra de salários e textos |
| 37 | Folha CLT |

**Não há volta automática.** Para usar uma versão anterior, restaure a cópia feita antes da atualização.

### Criar uma migração

- Use o próximo número livre em `nucleo/migrations.py`. Nunca mude uma já publicada.
- Não apague dados para simplificar.
- Teste em banco vazio e em cópia sintética da versão anterior.
- Meses fechados precisam ficar iguais antes e depois. `scripts/ops/foto_dos_calculos.py` ajuda a comparar.

## Cuidados

- Não copie o arquivo `.db` com o sistema ligado. Use a [cópia do sistema](BACKUP_E_RESTAURACAO.md).
- Não abra o mesmo banco com dois servidores.
- Não altere ponto, fechamento ou auditoria por SQL.
- A cópia de um banco real também é dado pessoal.
