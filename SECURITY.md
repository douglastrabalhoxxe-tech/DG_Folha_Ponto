# Segurança do DG Folha Ponto

## Ambientes e limites

A empresa de produção usa a porta 5001. Qualquer acesso ou intervenção exige autorização explícita prévia do responsável. As verificações locais do serviço usam a empresa Teste na porta 5002. A suíte automatizada usa bancos temporários e dados sintéticos.

O escopo inclui aplicação Flask, API, portal do funcionário, quiosque, sincronização, banco, cópias de segurança e clientes Android. Avalie cada fluxo no contexto da empresa, da identidade autenticada e das permissões concedidas.

## Propriedades esperadas

- Cada empresa mantém seus próprios caminhos, banco e arquivos. Uma operação deve respeitar a empresa ativa e os limites do perfil do usuário.
- Documentos e dados pessoais do portal exigem vínculo com o funcionário autorizado. A revogação da sessão deve encerrar o acesso. Operações autenticadas por cookie devem respeitar a proteção CSRF.
- Registros de ponto e suas alterações devem preservar autoria e rastreabilidade. A sincronização deve preservar a atribuição ao dispositivo e à empresa.
- Fotos, biometria, credenciais, chaves, backups e registros pessoais ficam fora dos relatórios, repositórios e ambientes externos de teste. Uma falha de autenticação de dados cifrados deve interromper a leitura.

## Evidências e comunicação

Registre em canal privado a versão, o ambiente, o controle esperado, o resultado observado e o impacto. Use exemplos sintéticos. Separe resultados de testes executados, observações por leitura e hipóteses pendentes. A resposta de prontidão do serviço não atesta integridade dos registros nem isolamento entre empresas.

O repositório é público. Nunca versione dados reais, credenciais, chaves, certificados, fotos pessoais ou backups. Segredos de CI ficam apenas nos segredos do GitHub Actions. Nenhuma exceção de risco ou exclusão de componente foi aprovada neste documento.
