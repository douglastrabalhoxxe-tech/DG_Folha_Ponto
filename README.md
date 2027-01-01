# DG Folha Ponto

Sistema de ponto e gestão da jornada. O funcionário registra os horários no aparelho da empresa ou no portal. A empresa confere, fecha o mês, emite relatórios e prepara o pagamento.

![Tela inicial do painel, com dados inventados](docs/manual/imagens/inicio.png)

## Por onde começar

| Quero… | Leia |
| --- | --- |
| Saber o que o sistema faz | [Visão geral](docs/VISAO_GERAL.md) |
| Usar o painel da empresa | [Manual da gestão](docs/manual/GESTAO.md) |
| Usar o portal no celular | [Manual do funcionário](docs/manual/FUNCIONARIO.md) |
| Preparar o aparelho de ponto | [Manual do terminal](docs/manual/TERMINAL.md) |
| Entender um cálculo | [Regras de cálculo](docs/REGRAS_DE_CALCULO.md) |
| Instalar ou atualizar | [Instalação e operação](docs/INSTALACAO_E_OPERACAO.md) |
| Fazer e testar cópias | [Cópias de segurança](docs/BACKUP_E_RESTAURACAO.md) |
| Integrar outro sistema | [Guia da API](docs/API_GUIA.md) |
| Mudar o código | [Desenvolvimento e publicação](docs/DESENVOLVIMENTO_E_PUBLICACAO.md) |

Tudo o que existe está no [índice da documentação](docs/README.md).

## O que tem

- Ponto por reconhecimento facial, com ou sem internet, e importação de relógio.
- Turnos, extras, faltas, adicional noturno e banco de horas.
- Portal com espelho, ajustes, férias, documentos e avisos.
- Fechamento mensal guiado, ciência eletrônica e arquivos AFD e AEJ.
- Projeção de pagamento e folha CLT. A folha vem **desligada** e depende da aprovação do contador.
- Painéis de gestão, permissões, auditoria e cópias cifradas.
- Painel separado para criar várias empresas.

AFD, AEJ e comprovantes ainda não têm assinatura ICP-Brasil. O sistema não envia eSocial nem faz pagamentos. Veja as [pendências](docs/PENDENCIAS.md).

## Ver o código funcionando

Precisa de Python 3.12.

```bash
bash scripts/linux/setup_developer.sh
# preencha as chaves no .env
source .venv/bin/activate
python app.py
```

Use só dados inventados. No Windows e em servidores, siga o [guia de instalação](docs/INSTALACAO_E_OPERACAO.md).

## Cuidado com os dados

Este repositório é público. Nunca envie `.env`, `config.ini`, bancos, fotos, biometria, documentos, cópias ou chaves. Leia a [política de segurança](SECURITY.md) e a [página de privacidade](docs/PRIVACIDADE.md).

## Referências

- Versão: arquivo `VERSION` (3.3.54)

[Regras para agentes](AGENTS.md) · [Histórico de versões](CHANGELOG.md) · [Estrutura do código](docs/ESTRUTURA_SISTEMA.md)
