# Termo de ciencia do espelho de ponto

**Versao rascunho:** 1.0 · **Data:** 2026-07-13  
**Status:** minuta para revisao juridica
**Empresa:** [RAZAO SOCIAL / NOME FANTASIA] · CNPJ [00.000.000/0000-00]

---

## 1. Objeto

Pelo presente, o(a) colaborador(a) declara ter **conferido o espelho de ponto**
do periodo indicado no sistema (mes/ano), incluindo horarios, totais de horas,
eventuais extras, faltas, vales e ajustes exibidos na tela.

## 2. Manifestacao de vontade

Ao confirmar a ciencia no portal (incluindo captura de foto facial quando
exigida), o(a) colaborador(a):

1. declara que os dados exibidos refletem, sob sua otica, a jornada do periodo,
   ressalvado o direito de **contestacao** pelos canais oficiais do sistema;
2. reconhece que a ciencia digital tem o mesmo valor de conferencia que a
   ciencia em papel, para fins internos de fechamento de folha;
3. autoriza o tratamento da **imagem facial** capturada no momento do aceite
   exclusivamente para comprovacao de identidade e integridade do aceite,
   nos termos da politica de privacidade e do termo de biometria vigentes.

## 3. Contestacao

Havendo divergencia, o(a) colaborador(a) deve registrar **contestacao** no
portal (ou canal indicado pelo RH) com motivo claro, **antes ou apos** a
ciencia, conforme regras operacionais da empresa. A ciencia nao impede o RH de
reabrir o periodo e solicitar nova conferencia quando houver ajuste legitimo.

## 4. Autenticacao

O aceite e vinculado a:

- sessao autenticada do usuario do colaborador;
- captura fotografica no dispositivo;
- quando configurado, **reconhecimento facial** comparando a foto com a
  biometria cadastrada no sistema.

Tentativas com rosto divergente, sem biometria cadastrada ou com motor
indisponivel serao rejeitadas.

## 5. Dados e retencao

Sao registrados, no minimo: identificacao do colaborador, periodo (mes/ano),
data/hora do aceite, metodo de autenticacao, identificadores tecnicos da
sessao e, quando houver, a foto do aceite. Prazos de retencao e descarte
seguem a politica de privacidade da empresa e a legislacao aplicavel.

## 6. Texto sugerido na tela (curto)

> Declaro que conferei o espelho de ponto do periodo exibido e estou ciente
> dos horarios e totais. Autorizo o uso da foto facial apenas para comprovar
> esta ciencia. Em caso de divergencia, usarei a contestacao no portal.

## 6.1 Integracao no sistema (implementado)

- Servico: `servicos/termo_ciencia_service.py` (versao `1.0`)
- UI: portal espelho — caixa do termo + checkbox obrigatorio antes de
  "Aceitar com foto"
- API: `GET /api/v1/relatorios/termo-ciencia` e POST de assinatura exige
  `termo_aceito=true` + `termo_versao` vigente
- Persistencia: `assinaturas_espelho_ponto.termo_versao` /
  `termo_aceito_em` + log de aceite

Ao publicar texto juridico aprovado, **atualize** o servico (bump de versao)
e este arquivo em conjunto.

## 7. Controle de versao

| Versao | Data | Autor | Observacao |
|--------|------|-------|------------|
| 1.0 rascunho | 2026-07-13 | Equipe tecnica | Em uso no portal; aguarda carimbo juridico |

**Aprovacao juridica:** _________________ Data: ___/___/______  
**Aprovacao RH/Diretoria:** _________________ Data: ___/___/______
