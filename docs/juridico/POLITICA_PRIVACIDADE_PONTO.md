# Política de privacidade — sistema de ponto e portal

**Versão rascunho:** 1.0 · **Data:** 2026-07-13  
**Status:** minuta para revisão jurídica · **Controlador:** [RAZÃO SOCIAL / CNPJ]

Documento resumido para colaboradores e operadores. Complementa o
[TERMO_BIOMETRIA_E_IMAGEM.md](TERMO_BIOMETRIA_E_IMAGEM.md) e o
[TERMO_CIENCIA_ESPELHO.md](TERMO_CIENCIA_ESPELHO.md).

---

## 1. Quais dados são tratados

| Categoria | Exemplos |
|-----------|----------|
| Identificação | nome, CPF (quando cadastro), cargo, departamento |
| Credenciais | usuário de acesso, sessões, logs de login |
| Jornada | batidas, espelho, faltas, extras, ajustes |
| Pagamento | salário, PIX, vales, descontos, dependentes e holerites, quando a folha é usada |
| Documentos e saúde | anexos, justificativas e atestados |
| Biometria / imagem | foto de cadastro, modelo do rosto, fotos da batida e do aceite |
| Dispositivo | user-agent, IP aproximado, canal web/API |
| Localização | GPS da batida, se habilitado |
| Comunicação | avisos RH, push (endpoint de notificação) |

## 2. Finalidades

- gestão de jornada e fechamento de ponto;
- portal do colaborador (consulta, ciência, contestação);
- segurança (sessões multi-dispositivo, revogação, auditoria);
- cumprimento de políticas internas de RH e, quando cabível, obrigações legais.

## 3. Bases legais

A definir formalmente pelo jurídico (contrato de trabalho, obrigação legal,
legítimo interesse documentado ou consentimento). Rosto e dados de saúde são
sensíveis e precisam de base própria (LGPD, art. 11).

## 4. Cookies e sessões

O portal e o painel usam **sessão autenticada** (cookie e/ou token de API).
O administrador pode encerrar as sessões de uma conta.

## 5. Retenção (sugestão operacional — validar)

| Dado | Sugestão |
|------|----------|
| Registros de ponto / espelho | conforme política trabalhista da empresa |
| Logs de auditoria | mínimo necessário à investigação e compliance |
| Fotos de aceite | período do vínculo + prazo de defesa definido |
| Biometria | enquanto houver necessidade de ponto facial; apagar no desligamento após prazo |
| Sessões revogadas ou vencidas | limpeza automática periódica |

## 6. Segurança

Controle de acesso por perfil, HTTPS recomendado em produção, backup,
integridade de credenciais, limitação de tentativas de login, revogação de
sessões e, na API, rotação de refresh tokens.

## 7. Direitos e contato

Exercício de direitos LGPD: [e-mail do encarregado/RH].  
Reclamações: Autoridade Nacional de Proteção de Dados (ANPD).

## 8. Atualizações

Esta política pode ser atualizada; versões relevantes serão comunicadas pelo
RH. A versão vigente deve constar com data no documento assinado.

---

**Aprovação jurídica:** _________________ Data: ___/___/______
