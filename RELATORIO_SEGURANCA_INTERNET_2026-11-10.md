# Relatório de segurança — ataques pela internet ao Folha Ponto

Data: 10/11/2026  
Escopo: Portal do Funcionário, painel, APIs, autenticação, pareamento de dispositivos e publicação pública.  
Situação: análise de código e simulações sintéticas isoladas. Não foi realizado pentest contra o endereço público nem verificada a configuração real do Cloudflare, firewall, sessões ou permissões de usuários. Não se afirma invasão real.

## Resumo executivo

Três comportamentos foram reproduzidos em funções reais extraídas do código: associação e download de anexo pertencente a outro funcionário; login que continua após falha ao registrar sessão; e tratamento inconsistente do cabeçalho CF-Visitor. Uma quarta simulação confirmou que a limitação de pareamento é local ao processo. Cada prova possui pré-requisitos e limitações descritos abaixo. Não há evidência nesta avaliação de acesso anônimo a dados ou de comprometimento do serviço público.

O endereço público e o Cloudflare Tunnel estão documentados em `README.md:14-18`; isso não comprova o estado atual da borda. O usuário priorizou ataques pela internet, de modo que riscos exclusivamente locais não foram priorizados. A exposição de uma rota na internet, a existência de perfis restritos com Analytics e as políticas reais do proxy ainda precisam ser verificadas.

## Ambiente e método

- Ambiente original de análise: pasta temporária local criada especificamente para a auditoria. Contém cópia selecionada do código e pasta `dados` vazia, sem `.env`, `config.ini` ou banco operacional. É um espaço de análise, não uma instalação completa ou servidor de homologação pronto para uso.
- As provas foram executadas em pastas temporárias separadas, com Flask test client ou funções extraídas por AST, memória e dados sintéticos. Os scripts dos especialistas leram os arquivos de código de `X:` somente para extrair as funções; não importaram nem iniciaram a aplicação operacional.
- Nenhuma solicitação foi enviada ao domínio público ou ao servidor operacional. Não houve teste de rede, varredura externa, exploração em produção, alteração de ACL, reinício de serviço ou modificação da base real.
- A cópia local não contém interpretador independente. Os testes originais usaram o Python portátil do projeto; a tentativa de usar o ambiente virtual existente falhou porque apontava para um caminho de Python ausente. No outro computador, configure dependências próprias da cópia isolada.
- As provas isoladas não substituem teste integrado em homologação nem verificação da infraestrutura de publicação.

## R-01 — Anexo de outro funcionário pode ser vinculado a uma justificativa acessível

**Prioridade:** alta, condicionada à existência de usuário com acesso restrito ao Analytics.  
**Estado:** reproduzido em teste sintético de funções reais; autenticação e escopo foram simulados.

**Evidência:** `rotas/analytics_rotas.py:1454-1479` aceita JSON na criação; `servicos/analytics_service.py:2011-2023` persiste `anexo_path` recebido; `servicos/analytics_service.py:2050-2075` também o aceita na edição. `rotas/analytics_rotas.py:122-136` resolve qualquer arquivo dentro da raiz geral, e `rotas/analytics_rotas.py:1533-1559` verifica o funcionário da justificativa, sem demonstrar associação do arquivo ao mesmo funcionário.

**Cenário de ataque:** usuário autenticado com acesso ao Analytics e autorização para um funcionário informa na justificativa um caminho conhecido para o anexo de outro funcionário. Ao solicitar o anexo da própria justificativa, pode obter o documento de terceiro. O caminho precisa ser conhecido ou descoberto; a avaliação não provou acesso anônimo ou fuga da raiz de documentos.

**Resultado da prova:** com dois funcionários fictícios, SQLite em memória e escopo simulado que permite apenas o primeiro, a criação retornou HTTP 200 e o download retornou HTTP 200 com o conteúdo sintético do segundo. Decoradores de autenticação e middleware reais não foram executados. Prova portátil completa: apêndice R-01 deste documento.

**Recomendação:** impedir que JSON ou formulário determinem diretamente um caminho de arquivo; armazenar vínculo controlado pelo servidor entre anexo, funcionário e justificativa; conferir a autorização sobre o anexo real na leitura. Tratar registros existentes com plano de compatibilidade e recusar vínculos que não possam ser demonstrados, sem apagar documentos. Preservar a passagem interna confiável do Portal em `rotas/funcionarios_rotas.py` e revisar o download do Portal em `rotas/api_v1_portal_rotas.py`: bloquear indistintamente o campo no serviço pode quebrar o envio legítimo. Um caminho já gravado não comprova a propriedade histórica. Revisar também se o perfil `analytics.view` deve poder editar justificativas.

**Aceite:** com contas e anexos sintéticos, permitir envio e leitura do próprio documento, negar anexos de outro funcionário mesmo com caminho conhecido, preservar acesso autorizado aos registros legítimos e verificar criação e edição.

**Prompt para correção:**

> Corrija somente o achado R-01 do relatório `docs/RELATORIO_SEGURANCA_INTERNET_2026-11-10.md`. Antes de modificar, leia o backlog persistente de segurança e o relatório de origem indicados nas instruções do projeto, e interrompa a correção se algum deles não estiver disponível. Faça o servidor controlar o vínculo entre arquivo, justificativa e funcionário, sem aceitar caminho arbitrário do cliente, preservando anexos legítimos existentes e o envio interno confiável do Portal; revise também o download do Portal e não apague vínculos históricos ambíguos. Implemente testes sintéticos que comprovem a recusa de acesso cruzado na criação, edição e download. Não implante, não reinicie serviços e não altere dados reais. Documente as limitações e o resultado.

## R-02 — Login continua quando a sessão persistida não é criada

**Prioridade:** média a alta, dependendo da frequência e controlabilidade da falha.  
**Estado:** reproduzido com falha injetada; não foi demonstrado que um atacante possa provocá-la remotamente.

**Evidência:** `rotas/auth_rotas.py:117-143` marca o usuário como autenticado antes de criar a sessão persistida e registra a exceção sem cancelar o login. `nucleo/auth.py:222-227` permite cookie sem `sid`, e `nucleo/auth.py:282-290` chama essa verificação no fluxo geral de login.

**Cenário de ataque:** após obter credenciais válidas, uma pessoa entra justamente quando a criação da sessão falha. O cookie pode continuar autenticado sem um registro central de sessão. O cenário não elimina a necessidade de senha e não prova que a falha possa ser causada pela internet. A inspeção também encontrou padrão semelhante no login do Portal em `rotas/funcionarios_rotas.py:1776-1804`; a prova dinâmica aqui executada cobriu somente o login administrativo. A política de expiração do cookie e as verificações específicas de cada rota continuam relevantes; a proteção específica de TEC-01 exige sessão persistida.

**Resultado da prova:** em Flask test client com dependências sintéticas e falha injetada em `create_session`, login retornou 302 e um endpoint protegido respondeu 200 duas vezes com cookie autenticado sem `sid`. Uma sessão registrada foi bloqueada após revogação simulada; a sessão sem sid permaneceu aceita. Não foi executada revogação em banco real nem integração completa. Prova portátil completa: apêndice R-02 deste documento.

**Recomendação:** só concluir login depois de criar e confirmar a sessão persistida; ao falhar, limpar estado e retornar erro seguro. Planejar encerramento da compatibilidade de cookies sem `sid`, com novo login e análise dos impactos em Portal e Kiosque. Revisar separadamente login administrativo e login do Portal, cobrindo ambos com testes sintéticos.

**Aceite:** falha sintética do repositório de sessões não deve produzir cookie autenticado; sessões válidas devem funcionar e ser revogadas; cookie sem `sid` deve ser recusado nas rotas sujeitas à política, sem afetar credenciais legítimas de dispositivos.

**Prompt para correção:**

> Corrija somente o achado R-02 em `docs/RELATORIO_SEGURANCA_INTERNET_2026-11-10.md`. Consulte primeiro o backlog persistente e o relatório de origem conforme AGENTS.md, e interrompa a correção se algum deles não estiver disponível. Faça os logins administrativo e do Portal falharem de forma segura se a sessão persistida não for criada e planeje a rejeição de cookies sem `sid`. Preserve os fluxos de dispositivo do Kiosque e do Portal. Use dados sintéticos para testar falha de criação, autenticação normal, revogação e cookie sem `sid`. Não faça implantação, reinício ou alteração de dados reais; registre o ponto de retomada.

## R-03 — Cabeçalho CF-Visitor tratado sem a mesma verificação de proxy

**Prioridade:** média e condicionada à topologia.  
**Estado:** inconsistência reproduzida em funções isoladas; explorabilidade externa não demonstrada.

**Evidência:** `app.py:485-501` verifica endereço do proxy quando `_request_has_forwarded_headers()` detecta cabeçalhos encaminhados; a lista em `app.py:916-925` não inclui `CF-Visitor`. Entretanto, `app.py:858-878` usa esse cabeçalho para decidir se a requisição é HTTPS quando a confiança no proxy está ativa. `app.py:548-554` usa essa decisão no redirecionamento.

**Cenário de ataque:** se um cliente alcançar diretamente o serviço e atender às demais condições de configuração, pode apresentar `CF-Visitor` para a requisição ser tratada como HTTPS sem que esse cabeçalho, isoladamente, acione a verificação de origem. Isso não demonstra que a proteção do Cloudflare ou o firewall sejam contornáveis na instalação real.

**Resultado da prova:** requisição sintética HTTP com endereço fictício não confiável e somente `CF-Visitor` obteve `verificacao_de_proxy_acionada=False` e `requisicao_considerada_https=True`. O teste das duas funções não exercitou o middleware completo. Prova portátil completa: apêndice R-03 deste documento.

**Recomendação:** só consumir cabeçalhos de protocolo quando a origem do proxy tiver sido validada; verificar a combinação com ProxyFix e assegurar que o acesso LAN legítimo continue funcionando. A mesma decisão também aparece no tratamento de HSTS; conferir os usos antes de alterá-la. Conferir exposição real do serviço e política da borda, sem supor que o host esteja diretamente acessível pela internet.

**Aceite:** origem não confiável com cada cabeçalho isolado e em combinação não deve ser tratada como proxy confiável; fluxo legítimo do Cloudflare e acesso LAN permitido devem permanecer operacionais em homologação.

**Prompt para correção:**

> Corrija somente o achado R-03 do relatório `docs/RELATORIO_SEGURANCA_INTERNET_2026-11-10.md`, consultando antes o backlog e o relatório de origem exigidos em AGENTS.md, e interrompa a correção se algum deles não estiver disponível. Valide a origem antes de confiar em `CF-Visitor` e demais cabeçalhos de proxy. Faça testes sintéticos cobrindo proxy confiável e não confiável, cabeçalhos isolados, HTTPS público e exceções LAN legítimas. Não altere firewall, Cloudflare, serviço ou configuração operacional e não reinicie nada; documente os riscos de compatibilidade.

## R-04 — Limite de pareamento é mantido na memória de cada processo

**Prioridade:** média, condicionada à exposição da rota e à capacidade de um atacante distribuir requisições.  
**Estado:** comportamento reproduzido em memória; não se comprovou negação de serviço.

**Evidência:** `servicos/tablet_piloto_service.py:321-324` define um dicionário por processo; `:541-573` controla falhas por IP, dispositivo e combinação. `rotas/tablet_rotas.py:603-638` expõe o fluxo de pareamento, que também exige identificador e código.

**Resultado da prova:** cinco falhas sintéticas foram admitidas e a sexta bloqueada, inclusive com variação de IP ou dispositivo quando a outra chave coincidiu. Uma instância independente começou sem histórico. Isso não demonstra quantos processos existem em produção nem que Cloudflare não imponha outros limites. A análise estática aponta ainda que chaves sem nova visita podem permanecer no dicionário e que identificadores distintos podem ampliar o estado em memória.

**Recomendação:** considerar limite compartilhado, atômico e com expiração, limites de tamanho de identificador e controle proporcional na borda. Preservar os controles existentes por IP, dispositivo e par, definir comportamento quando o armazenamento compartilhado falhar e não afetar fila nem credenciais do Kiosque. Preservar pareamentos legítimos e evitar bloqueio global abusável ou falha de ponto por indisponibilidade do mecanismo de limite.

**Aceite:** provar comportamento com múltiplas instâncias sintéticas, expiração e limites de tamanho; validar pareamento legítimo e falhas do armazenamento compartilhado em ambiente isolado.

**Prompt para correção:**

> Trate somente o achado R-04 do relatório `docs/RELATORIO_SEGURANCA_INTERNET_2026-11-10.md`. Consulte o backlog persistente e seu relatório de origem conforme AGENTS.md, e interrompa a correção se algum deles não estiver disponível. Projete e implemente limitação compartilhada e com expiração para pareamento, além de validação de tamanho, sem quebrar o Kiosque Fixo ou criar bloqueio global trivial. Teste com múltiplas instâncias e dispositivos sintéticos, incluindo indisponibilidade do armazenamento. Não altere Redis, Cloudflare ou serviços reais nem reinicie a aplicação.

## R-05 — Anexos aceitos por extensão e nomes sujeitos a colisão

**Prioridade:** média.  
**Estado:** inspeção estática; exploração e colisão não testadas.

**Evidência:** `rotas/funcionarios_rotas.py:2208-2250` permite extensões como documentos e imagens, verifica extensão e salva com nome baseado em segundo e nome original. `rotas/analytics_rotas.py:91-115` apresenta padrão semelhante. O aplicativo define limite global de tamanho em `app.py:327`.

**Cenário de ataque:** funcionário autenticado envia documento cujo conteúdo não corresponde à extensão ou que seja malicioso para o aplicativo de quem o abrir; também pode haver sobrescrita quando nomes e instante de gravação coincidirem. Não foi demonstrada execução, sobrescrita ou ausência de antivírus externo.

**Recomendação:** gerar nomes aleatórios e usar criação exclusiva; validar formato real e limites de conteúdo, restringir formatos conforme a necessidade e avaliar proteção antimalware e abertura segura. Preservar formatos necessários ao usuário.

**Aceite:** arquivos sintéticos com mesmo nome não se sobrescrevem; conteúdo incompatível é recusado; tipos válidos continuam funcionando.

**Prompt para correção:**

> Corrija apenas o achado R-05 do relatório `docs/RELATORIO_SEGURANCA_INTERNET_2026-11-10.md`, após consultar o backlog e relatório de origem exigidos por AGENTS.md, e interrompa a correção se algum deles não estiver disponível. Elimine colisões e valide os formatos de anexos necessários ao Portal e Analytics sem confiar apenas na extensão. Use testes sintéticos para formatos válidos, conteúdo incompatível e envios simultâneos. Não processe documentos reais nem altere a operação ou serviços.

## R-06 — Logout de API aceita cookie sem CSRF

**Prioridade:** baixa a média, dependente do contexto de origem e navegador.  
**Estado:** inspeção estática; ataque não reproduzido.

**Evidência:** `app.py:826-843` isenta a rota de logout de CSRF; `rotas/auth_rotas.py:386-418` aceita e revoga sessão por cookie. `app.py:322-324` define `HttpOnly`, `SameSite=Lax` e atributo Secure condicionado à configuração.

**Cenário de ataque:** em um contexto de origem que faça o navegador enviar o cookie, um site hostil poderia tentar encerrar a sessão da vítima. SameSite reduz cenários entre sites. Não se demonstrou roubo de dados ou alteração de batida por esse mecanismo.

**Recomendação:** exigir CSRF quando o logout atuar sobre cookie e manter o fluxo Bearer adequado a clientes de API; testar compatibilidade e possíveis origens relacionadas. Testar explicitamente a requisição que contém Bearer e cookie ao mesmo tempo: a isenção de CSRF do Bearer não pode revogar também a sessão por cookie sem proteção.

**Aceite:** logout por cookie sem proteção adequada é recusado, logout legítimo funciona e cliente Bearer continua funcionando sem depender de cookie.

**Prompt para correção:**

> Corrija somente o achado R-06 de `docs/RELATORIO_SEGURANCA_INTERNET_2026-11-10.md`, após consultar o backlog e o relatório de origem previstos em AGENTS.md, e interrompa a correção se algum deles não estiver disponível. Diferencie logout por cookie de logout por Bearer e aplique CSRF ao fluxo de cookie sem quebrar clientes autorizados; cubra também requisições com Bearer e cookie simultaneamente, sem permitir a revogação indevida do cookie. Teste origens e credenciais sintéticas. Não implante nem reinicie o serviço.

## Recomendações complementares de borda

1. Verificar se a publicação e o firewall correspondem à arquitetura documentada, quais rotas estão efetivamente expostas, como o Cloudflare trata cabeçalhos e quais políticas de mitigação de abuso estão ativas. Não se conclui a ausência dessas proteções apenas por não estarem no código.
2. Confirmar o endereço do cliente visto pela aplicação e o funcionamento dos limites de login. Há limite padrão no código para login e Portal (`rotas/auth_rotas.py:85-95`; `rotas/funcionarios_rotas.py:50-54`) e controle adicional em `modelos/usuarios_model.py:294-315`. Avaliar ataques distribuídos e alertas com cuidado para não bloquear funcionários legítimos.
3. Avaliar MFA para contas administrativas, especialmente acesso remoto, com recuperação controlada e sem interferir nas batidas de dispositivos.
4. Definir homologação realmente isolada com dependências próprias, configuração sintética, banco criado exclusivamente para testes e sem acesso ao ambiente operacional; a pasta de análise desta auditoria ainda não é essa instalação completa.
5. Fazer pentest externo autorizado e limitado em homologação ou durante janela combinada, incluindo autenticação, autorização por objeto, APIs, sessões, anexos e disponibilidade. Registrar respostas e impacto sem dados pessoais ou segredos.

**Prompt para validação da borda:**

> Avalie a publicação pela internet descrita no relatório `docs/RELATORIO_SEGURANCA_INTERNET_2026-11-10.md`, começando por consultas somente leitura à configuração autorizada do Cloudflare, túnel, firewall e serviço. Confirme rotas expostas, origem confiável, TLS, limites e alertas. Prepare um plano de testes externos com dados sintéticos, limites de carga e critérios de interrupção, preservando Portal e Kiosque. Não altere Cloudflare, firewall ou serviços sem autorização específica para cada etapa operacional.

## Referências

- OWASP API Security Top 10 2023, especialmente autorização por objeto e por função: https://api-security.owasp.org/editions/2023/en/0x11-t10/
- OWASP API1:2023, autorização no nível do objeto: https://api-security.owasp.org/editions/2023/en/0xa1-broken-object-level-authorization/
- OWASP Session Management Cheat Sheet: https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html

Nenhuma correção foi aplicada nesta auditoria. A implantação, ajustes de infraestrutura e reinício são etapas separadas.



# Guia para usar este relatório em outro computador

Este único arquivo contém as descrições, referências, prompts e provas sintéticas. Copie-o para o computador de destino e informe seu caminho ao agente responsável. Ele deve considerar os caminhos de código como relativos à raiz da cópia do sistema encontrada naquela máquina, não como caminhos absolutos. Os números de linha são da versão analisada em 10/11/2026 e podem ter mudado; localizar as funções pelo nome e confirmar a lógica antes de qualquer diagnóstico ou edição. Se o sistema já estiver corrigido ou for diferente, não aplicar mudanças por presunção.

## Condição obrigatória antes de qualquer correção

As instruções fornecidas para esta cópia exigem consultar `docs/CENTRAL_CONFORMIDADE_E_DESENVOLVIMENTO.md`, seção **Backlog persistente de segurança**, e o relatório de origem ali identificado; realizar apenas uma tarefa do backlog por vez e registrar aceite antes de concluir. **A central e o relatório de auditoria de 30/10/2026 não foram encontrados neste checkout durante a auditoria.** Isso não demonstra sua ausência no outro PC. Se as instruções aplicáveis naquela instalação também exigirem esses documentos e eles estiverem ausentes, interromper a correção e solicitar sua localização ou recuperação; não inventar backlog nem declarar aceites cumpridos. A autorização dada nesta conversa para testes e relatório não substitui as regras e autorizações aplicáveis no outro computador.

## Prompt inicial para o agente do outro computador

> Leia integralmente este relatório e o `AGENTS.md` aplicável à instalação atual. Identifique a raiz e a versão do sistema e confirme as referências pelo nome das funções, pois linhas e caminhos podem diferir. Consulte a seção Backlog persistente de segurança e o relatório de origem exigidos pelas instruções; se estiverem obrigatoriamente requeridos e indisponíveis, pare e informe exatamente o que falta. Preserve alterações existentes, mantenha o modo demonstração e os fluxos do Portal e Kiosque, e não inicie, pare, reinicie ou publique serviços automaticamente. Compare cada achado R-01 a R-06 com o código atual e informe se ainda existe, já foi corrigido ou precisa de teste. Use uma cópia isolada e dados sintéticos, sem bancos, configurações, credenciais ou biometria reais. Execute somente os testes autorizados nessa instalação. Depois trabalhe em uma única tarefa do backlog por vez, usando o prompt correspondente deste relatório; registre implementação, testes, pendências e impacto antes de avançar. Não aplique todos os prompts em conjunto nem trate uma inspeção estática como teste funcional.

## Preparação das provas sintéticas no outro PC

1. Verifique as regras e autorizações locais para criar arquivos, instalar dependências e executar testes. Faça uma cópia isolada do código necessária para a prova. Exclua `.env`, `config.ini`, certificados, chaves, bancos, backups e quaisquer dados pessoais ou biométricos; não inclua nem utilize o diretório de dados operacional. Não inicie o aplicativo original ou seus serviços.
2. Use um Python e dependências próprias dessa cópia, incluindo Flask compatível com a versão do projeto para R-01 a R-03; R-04 usa apenas biblioteca padrão. As provas **executam funções extraídas por AST**: inspecione e use somente fonte confiável de uma cópia sanitizada. Elas não abrem portas, não enviam requisições à rede e não executam `create_app` do projeto. Usam Flask test client, mocks e, em R-01, SQLite em memória e pasta temporária sintética.
3. Copie cada bloco Python abaixo para arquivo com o nome indicado em uma pasta de testes isolada. Escolha o caminho da cópia de código sanitizada ao executar. Exemplos PowerShell, ajustando os caminhos para o outro PC e usando o Python do ambiente isolado:

```powershell
$fonteSintetica = 'C:\auditoria-isolada\codigo'
$pythonSintetico = 'C:\auditoria-isolada\.venv\Scripts\python.exe'
& $pythonSintetico -I .\r01_anexo.py --source $fonteSintetica
& $pythonSintetico -I .\r02_auth.py --source $fonteSintetica
& $pythonSintetico -I .\r03_proxy.py --source $fonteSintetica
& $pythonSintetico -I .\r04_pareamento.py --source $fonteSintetica
```

4. Os resultados abaixo são os observados na versão original **antes da correção**. R-02 e R-03 contêm `assert` para confirmar o comportamento vulnerável: depois de corrigir, um `AssertionError` ou outra diferença não constitui por si só teste aprovado. Mudanças de nomes, contratos ou dependências podem impedir a prova de rodar; nesses casos inspecione e adapte a prova sem assumir presença nem ausência do problema.
5. As provas R-01 e R-02 removem decoradores e substituem dependências; não demonstram a autenticação, CSRF, revogação real ou middleware completo. R-03 testa duas funções isoladas, não Cloudflare/firewall. R-04 fixa 5 falhas/60 segundos e simula instâncias independentes, sem demonstrar a configuração efetiva. Após cada correção, crie testes de regressão positivos e negativos adequados à versão atual, incluindo integração em homologação isolada, e registre o resultado. R-05 e R-06 são achados estáticos sem provas dinâmicas fornecidas aqui.

### Saídas esperadas na versão originalmente auditada

- R-01: criação HTTP 200; acesso direto ao funcionário 2 falso; download HTTP 200 e conteúdo sintético do funcionário 2 recebido verdadeiro. A resposta de arquivo é fechada antes da limpeza temporária.
- R-02: login administrativo redireciona, cookie possui `logged_in` e não possui `sid`, sessão de controle registrada é bloqueada após revogação simulada e sessão sem `sid` segue recebendo 200. Um traceback de falha de sessão sintética é proposital.
- R-03: verificação de proxy não é acionada e requisição é considerada HTTPS, para endereço e cabeçalho sintéticos.
- R-04: sexta falha bloqueada; mesmo IP ou mesmo dispositivo bloqueados; nova instância independente inicia sem histórico. A ausência de histórico por instância não confirma quantidade de processos na instalação real.

## Apêndices — provas portáteis completas

### R-01 — r01_anexo.py

```python
import argparse
from pathlib import Path as AuditPath
_audit_parser = argparse.ArgumentParser()
_audit_parser.add_argument('--source', required=True)
_audit_source = AuditPath(_audit_parser.parse_args().source).resolve(strict=True)
import ast
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any, cast
from flask import Flask, request, session, jsonify, send_file

import tempfile
_temp_dir = tempfile.TemporaryDirectory(prefix='fp_anexo_sintetico_')
root = Path(_temp_dir.name)
base_dir = root / 'project'
docroot = base_dir / 'documentacao'
(docroot / 'funcionario_2').mkdir(parents=True)
victim = docroot / 'funcionario_2' / 'atestato_sintetico.txt'
victim.write_text('DOCUMENTO SINTETICO FUNCIONARIO 2', encoding='utf-8')
conn = sqlite3.connect(':memory:')
conn.row_factory = sqlite3.Row
conn.executescript('''CREATE TABLE funcionarios (id INTEGER, tipo_pagamento TEXT, cnpj_terceirizado_hash TEXT, ativo INTEGER);
CREATE TABLE justificativas_ponto (id INTEGER PRIMARY KEY, funcionario_id INTEGER, data TEXT, tipo TEXT, descricao TEXT, status TEXT, anexo_path TEXT, criado_por TEXT, criado_em TEXT, atualizado_em TEXT);
INSERT INTO funcionarios VALUES (1,'mensal','',1),(2,'mensal','',1);''')

def can_access_employee(db, fid): return fid == 1

def load_func(path, name):
    source = Path(path).read_text(encoding='utf-8')
    tree = ast.parse(source)
    node = next(n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == name)
    node.decorator_list = []
    node.returns = None
    for a in node.args.posonlyargs + node.args.args + node.args.kwonlyargs:
        a.annotation = None
    if node.args.vararg: node.args.vararg.annotation = None
    if node.args.kwarg: node.args.kwarg.annotation = None
    module = ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[]))
    exec(compile(module, str(path), 'exec'), globals())
    return globals()[name]

get_db = lambda: conn
get_conn = lambda: conn
_as_int = int
_documentacao_root = lambda: docroot.resolve()
app = Flask(__name__)
app.secret_key = 'segredo-sintetico'
service_source = _audit_source / "servicos" / "analytics_service.py"
routes_source = _audit_source / "rotas" / "analytics_rotas.py"
class Service:
    criar_justificativa = load_func(service_source, 'criar_justificativa')
    def _is_pj_row(self, row): return False
    def invalidar_cache_analytics(self): pass
    def listar_justificativas(self, mes, ano, filtro): return []
analytics_service = Service()
_resolve_anexo_justificativa = load_func(routes_source, '_resolve_anexo_justificativa')
create = load_func(routes_source, 'api_analytics_justificativas')
download = load_func(routes_source, 'api_analytics_download_justificativa_anexo')
app.add_url_rule('/api/analytics/justificativas', view_func=create, methods=['POST'])
app.add_url_rule('/api/analytics/justificativas/<int:justificativa_id>/anexo', view_func=download, methods=['GET'])
client = app.test_client()
res = client.post('/api/analytics/justificativas', json={'funcionario_id': 1, 'data': '2026-11-10', 'anexo_path': str(victim)})
record = conn.execute('SELECT id, funcionario_id FROM justificativas_ponto').fetchone()
print('CRIACAO_HTTP', res.status_code)
print('ACESSO_DIRETO_FUNCIONARIO_2', can_access_employee(conn, 2))
if record:
    response = client.get('/api/analytics/justificativas/%d/anexo' % record['id'])
    print('DOWNLOAD_HTTP', response.status_code)
    print('DOCUMENTO_DO_OUTRO_FUNCIONARIO_RECEBIDO', response.data == b'DOCUMENTO SINTETICO FUNCIONARIO 2')
    print('CONTENT_DISPOSITION_ATTACHMENT', 'attachment' in response.headers.get('Content-Disposition', ''))
    response.close()
else:
    print('REGISTRO_NAO_CRIADO', res.get_data(as_text=True))
```


### R-02 — r02_auth.py

```python
import argparse
from pathlib import Path as AuditPath
_audit_parser = argparse.ArgumentParser()
_audit_parser.add_argument('--source', required=True)
_audit_source = AuditPath(_audit_parser.parse_args().source).resolve(strict=True)
import ast, sys, types, logging
from datetime import datetime, timedelta
from functools import wraps
from typing import Callable
from flask import Flask, request, session, redirect, url_for, jsonify, current_app, g

ROOT = str(_audit_source) + __import__("os").sep
def load_function(path, name, scope):
    with open(ROOT + path, encoding='utf-8') as f:
        tree = ast.parse(f.read(), filename=path)
    nodes = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == name]
    assert len(nodes) == 1, (path, name, len(nodes))
    node = nodes[0]
    node.decorator_list = []
    node.returns = None
    for a in node.args.args + node.args.kwonlyargs:
        a.annotation = None
    if node.args.vararg: node.args.vararg.annotation = None
    if node.args.kwarg: node.args.kwarg.annotation = None
    module = ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[]))
    exec(compile(module, path, 'exec'), scope)
    return scope[name]

# Synthetic isolated substitutes. No operational package is imported.
modelos = types.ModuleType('modelos'); modelos.__path__ = []
sessoes = types.ModuleType('modelos.sessoes_model')
state = {'fail': True, 'active': set()}
def create_session(*args, **kwargs):
    if state['fail']: raise RuntimeError('synthetic session store failure')
    state['active'].add('synthetic-sid')
    return 'synthetic-sid'
sessoes.create_session = create_session
sessoes.is_session_active = lambda token: token in state['active']
sessoes.touch_session = lambda token: token in state['active']
sys.modules['modelos'] = modelos
sys.modules['modelos.sessoes_model'] = sessoes
class LoginBlockedError(Exception): pass
class SecurityIntegrityError(Exception): pass
app = Flask(__name__)
app.config.update(SECRET_KEY='synthetic-only', TESTING=True, SESSION_TIMEOUT_MINUTES=10)
ns = dict(request=request, session=session, redirect=redirect, url_for=url_for, datetime=datetime, timedelta=timedelta,
          current_app=current_app, g=g, wraps=wraps, Callable=Callable,
          LoginBlockedError=LoginBlockedError, SecurityIntegrityError=SecurityIntegrityError,
          logger=logging.getLogger('synthetic'),
          verificar_login=lambda u,p,origin='': {'role':'admin','funcionario_id':None,'permissions':['synthetic.read']} if (u,p)==('synthetic','synthetic-pass') else False,
          log_acao=lambda *a,**k:None, redirect_after_login=lambda:redirect('/protected'),
          extract_bearer_token=lambda:None, _enforce_password_change=lambda:None,
          _api_unauthorized=lambda *a,**k:('unauthorized',401),
          is_admin=lambda:True, cast=lambda t,v:v, Mapping=dict)
load_function('nucleo/auth.py', '_invalidate_revoked_session', ns)
load_function('nucleo/auth.py', 'login_required', ns)
login = load_function('rotas/auth_rotas.py', 'login', ns)
app.add_url_rule('/login', 'login', login, methods=['POST'])
@app.route('/protected')
@ns['login_required']
def protected(): return jsonify(ok=True, username=session.get('username'), has_sid=bool(session.get('sid')))
with app.test_client() as client:
    response = client.post('/login', data={'username':'synthetic','password':'synthetic-pass'})
    assert response.status_code == 302, response.status_code
    with client.session_transaction() as s:
        assert s.get('logged_in') is True and not s.get('sid')
    first = client.get('/protected')
    assert first.status_code == 200 and first.json == {'ok':True,'username':'synthetic','has_sid':False}
    # Synthetic second client has a registered session, used as a control.
    state['fail'] = False
    with app.test_client() as control:
        assert control.post('/login', data={'username':'synthetic','password':'synthetic-pass'}).status_code == 302
        assert control.get('/protected').status_code == 200
        state['active'].clear()  # Simulated revocation of all registered sessions.
        assert control.get('/protected').status_code == 302
    second = client.get('/protected')
    assert second.status_code == 200 and not second.json['has_sid']
    print('PASS: login returns 302 after synthetic create_session failure')
    print('PASS: signed cookie has logged_in=true and no sid')
    print('PASS: synthetic central revocation blocks registered control session')
    print('PASS: sid-less session still returns 200 after same synthetic central revocation')
    print('LIMIT: extracted production functions + Flask test client + mocked dependencies; no full app, proxy, DB, CSRF, or real server.')
```


### R-03 — r03_proxy.py

```python
import argparse
from pathlib import Path as AuditPath
_audit_parser = argparse.ArgumentParser()
_audit_parser.add_argument('--source', required=True)
_audit_source = AuditPath(_audit_parser.parse_args().source).resolve(strict=True)
import ast, json
from pathlib import Path
from flask import Flask, request

source = (_audit_source / 'app.py').read_text(encoding='utf-8')
tree = ast.parse(source)
names = {'_request_is_secure', '_request_has_forwarded_headers'}
functions = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names]
namespace = {'request': request, 'json': json, '_env_bool': lambda name, default: True, 'cast': lambda typ, value: value, 'Mapping': dict}
exec(compile(ast.Module(body=functions, type_ignores=[]), 'app.py', 'exec'), namespace)
app = Flask('synthetic_proxy_check')
with app.test_request_context('/', base_url='http://example.invalid', headers={'CF-Visitor':'{"scheme":"https"}'}, environ_base={'REMOTE_ADDR':'203.0.113.9'}):
    forwarded = namespace['_request_has_forwarded_headers']()
    secure = namespace['_request_is_secure']()
    print('Endereco sintetico nao confiavel; somente CF-Visitor:')
    print('verificacao_de_proxy_acionada=', forwarded)
    print('requisicao_considerada_https=', secure)
    assert forwarded is False and secure is True
print('Resultado: inconsistencia reproduzida em funcoes isoladas; publicacao e firewall nao foram testados.')
```


### R-04 — r04_pareamento.py

```python
import argparse
from pathlib import Path as AuditPath
_audit_parser = argparse.ArgumentParser()
_audit_parser.add_argument('--source', required=True)
_audit_source = AuditPath(_audit_parser.parse_args().source).resolve(strict=True)
import ast
import pathlib
import threading
import time

source = (_audit_source / "servicos" / "tablet_piloto_service.py").read_text(encoding="utf-8")
tree = ast.parse(source)
wanted = {'_pairing_attempt_keys', '_pairing_rate_check', '_pairing_rate_failure', '_pairing_rate_success'}
nodes = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in wanted]
assert {node.name for node in nodes} == wanted
code = compile(ast.Module(body=nodes, type_ignores=[]), '<isolated-pairing-functions>', 'exec')
def fresh():
    state = {'time': time, 'threading': threading, 'PAIRING_MAX_FAILURES': 5, 'PAIRING_WINDOW_SECONDS': 60, '_PAIRING_ATTEMPTS': {}, '_PAIRING_ATTEMPTS_LOCK': threading.Lock()}
    exec(code, state)
    return state

def denied(state, device, ip):
    try:
        state['_pairing_rate_check'](device, ip)
    except PermissionError:
        return True
    return False
s = fresh()
for _ in range(5):
    assert not denied(s, 'synthetic-device', '192.0.2.42')
    s['_pairing_rate_failure']('synthetic-device', '192.0.2.42')
print('five failures accepted; sixth denied:', denied(s, 'synthetic-device', '192.0.2.42'))
print('same source / different device denied:', denied(s, 'synthetic-device-2', '192.0.2.42'))
print('different source / same device denied:', denied(s, 'synthetic-device', '192.0.2.43'))
print('fresh independent process state denied:', denied(fresh(), 'synthetic-device', '192.0.2.42'))
```


