# Politica de privacidade — sistema de ponto e portal

**Versao rascunho:** 1.0 · **Data:** 2026-07-13  
**Status:** minuta para revisao juridica · **Controlador:** [RAZAO SOCIAL / CNPJ]

Documento resumido para colaboradores e operadores. Complementa o
[TERMO_BIOMETRIA_E_IMAGEM.md](TERMO_BIOMETRIA_E_IMAGEM.md) e o
[TERMO_CIENCIA_ESPELHO.md](TERMO_CIENCIA_ESPELHO.md).

---

## 1. Quais dados sao tratados

| Categoria | Exemplos |
|-----------|----------|
| Identificacao | nome, CPF (quando cadastro), cargo, departamento |
| Credenciais | usuario de acesso, sessoes, logs de login |
| Jornada | batidas, espelho, faltas, extras, ajustes |
| Financeiro operacional | vales, valores calculados de folha no sistema |
| Biometria / imagem | template facial, foto de aceite |
| Dispositivo | user-agent, IP aproximado, canal web/API |
| Localizacao | GPS da batida, se habilitado |
| Comunicacao | avisos RH, push (endpoint de notificacao) |

## 2. Finalidades

- gestao de jornada e fechamento de ponto;
- portal do colaborador (consulta, ciencia, contestacao);
- seguranca (sessoes multi-dispositivo, revogacao, auditoria);
- cumprimento de politicas internas de RH e, quando cabivel, obrigacoes legais.

## 3. Bases legais

A definir formalmente pelo juridico (contrato de trabalho, obrigacao legal,
legitimo interesse documentado e/ou consentimento para biometria).

## 4. Cookies e sessoes

O portal e o painel usam **sessao autenticada** (cookie e/ou token de API).
O colaborador pode revogar sessoes ativas quando a tela estiver disponivel
no portal (preferencias) ou o administrador nas sessoes da conta.

## 5. Retencao (sugestao operacional — validar)

| Dado | Sugestao |
|------|----------|
| Registros de ponto / espelho | conforme politica trabalhista da empresa |
| Logs de auditoria | minimo necessario a investigacao e compliance |
| Fotos de aceite | periodo do vinculo + prazo de defesa definido |
| Biometria | enquanto houver necessidade de ponto facial; apagar no desligamento apos prazo |
| Tokens de sessao revogados/expirados | limpeza automatica periodica |

## 6. Seguranca

Controle de acesso por perfil, HTTPS recomendado em producao, backup,
integridade de credenciais, limitacao de tentativas de login, revogacao de
sessoes e, na API, rotacao de refresh tokens.

## 7. Direitos e contato

Exercicio de direitos LGPD: [e-mail do encarregado/RH].  
Reclamacoes: Autoridade Nacional de Protecao de Dados (ANPD).

## 8. Atualizacoes

Esta politica pode ser atualizada; versoes relevantes serao comunicadas pelo
RH. A versao vigente deve constar com data no documento assinado.

---

**Aprovacao juridica:** _________________ Data: ___/___/______
