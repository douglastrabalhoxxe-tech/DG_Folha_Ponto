# Desenvolvimento e publicação

As regras obrigatórias estão em [AGENTS.md](../AGENTS.md). Este guia explica o dia a dia.

## Branches

| Branch | Papel | Porta |
|---|---|---|
| `main` | Produção | 5001 |
| `teste` | Conferência antes da produção | 5002 |

**Só essas duas são permanentes.** Cada trabalho usa uma branch temporária, criada a partir de `teste` e apagada depois do merge. Não há envio direto, envio forçado nem mudança de histórico em `main` e `teste`.

## Caminho de uma mudança

1. Veja o [registro de tarefas](RASTREAMENTO_TAREFAS_2026-12-03.md).
2. Crie a branch a partir da `teste` atualizada.
3. Faça uma mudança por vez, com testes.
4. Atualize a documentação do assunto.
5. Abra o pull request para `teste` e preencha o modelo.
6. Com as verificações aprovadas, junte na `teste` e apague a branch.
7. O responsável confere na porta 5002.
8. Com a autorização dele, a `teste` vai para a `main`.
9. A atualização da 5001 é outra etapa e exige outro pedido, com cópia de segurança antes.

Juntar o código na `main` **não** atualiza o servidor.

### Mudança só de documentação

Não precisa passar pela conferência da `teste` nem esperar a suíte completa. Continua usando branch temporária e pull request. Publicar direto na `main` depende da autorização do responsável.

## Preparar o computador

```bash
git clone https://github.com/douglastrabalhoxxe-tech/DG_Folha_Ponto.git
cd DG_Folha_Ponto
bash scripts/linux/setup_developer.sh
npm ci
```

Use Python 3.12 e Node 22. Para ver o sistema com pessoas inventadas, ligue o modo de demonstração com banco próprio. Nunca use cópia de banco real.

## Verificações

| Verificação | Comando local |
|---|---|
| Estilo do Python | `python -m ruff check .` |
| JavaScript | `npm run lint:js:errors` |
| Testes | `FOLHA_PONTO_DISABLE_REDIS=1 python -m pytest -q` |
| Catálogo da API | `python scripts/auditar_apis.py --check` |

No GitHub rodam Ruff, Security (pip-audit e Bandit), JavaScript e pytest, com **100% de linhas e ramos cobertos**.

- Os testes rodam em paralelo e precisam passar em qualquer ordem, sem internet.
- Os modelos faciais precisam estar em `dados/modelos_face`.
- Durante o trabalho, rode só os testes do assunto. A suíte completa fica para o fim.
- Pull request com apenas `.md`, imagens ou arquivos apagados em `docs/` pula o pytest. A regra está em `scripts/ci_so_imagem.py`. Depois do merge, tudo roda.
- Não pule teste, não diminua a cobertura e não esconda erro.

## Estilos e tela do ponto

Edite as partes em `telas/` e rode `python scripts/montar_telas.py`. Não edite à mão os arquivos montados em `static/`.

## Versão

Cada pull request ganha uma versão. O fluxo `version-bump.yml` atualiza `VERSION`, `CHANGELOG.md`, `README.md` e `k8s/deployment.yaml`. Se ele não puder rodar:

```bash
python scripts/bump_version.py --part patch --pr NUMERO --title "Título"
```

O commit feito pelo robô não dispara as verificações. Se o pull request ficar parado por isso, envie um commit real, como a atualização do registro de tarefas.

## Publicar na 5002 ou na 5001

1. Confirme a autorização. Ela vale só para aquele ambiente e aquela atualização.
2. Liste as migrações entre a versão atual e a nova.
3. Ensaie em uma cópia e compare meses fechados.
4. Faça e confira a cópia de segurança.
5. Escolha um horário sem batidas.
6. Siga [Atualizar](INSTALACAO_E_OPERACAO.md#atualizar) e confira a versão no login.
7. Registre versão, horário, resultado e onde está a cópia, fora do repositório público.

## Documentação

- Escreva em português simples e confira no código o que afirmar.
- Use telas do modo de demonstração, sem pessoas reais.
- Não cite outros aplicativos ou produtos usados como referência.
- Não escreva endereço do servidor, caminho de computador, senha, chave ou dado pessoal.
- Mantenha um documento por assunto. Relatório com data vai para `docs/arquivo/`.
- Não mude de lugar sem ajustar o código: `PROCEDIMENTO_ATUALIZACAO_ROLLBACK_APK.md`, `juridico/TERMO_CIENCIA_ESPELHO.md` e `API_CATALOGO_ATUAL.md`.
