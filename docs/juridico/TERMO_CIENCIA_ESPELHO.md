# Termo de ciência do espelho de ponto

**Versão rascunho:** 1.0 · **Data:** 2026-07-13  
**Status:** minuta para revisão jurídica
**Empresa:** [RAZÃO SOCIAL / NOME FANTASIA] · CNPJ [00.000.000/0000-00]

---

## 1. Objeto

Pelo presente, o(a) colaborador(a) declara ter **conferido o espelho de ponto**
do período indicado no sistema (mês/ano), incluindo horários, totais de horas,
eventuais extras, faltas, vales e ajustes exibidos na tela.

## 2. Manifestação de vontade

Ao confirmar a ciência no portal (incluindo captura de foto facial quando
exigida), o(a) colaborador(a):

1. declara que os dados exibidos refletem, sob sua ótica, a jornada do período,
   ressalvado o direito de **contestação** pelos canais oficiais do sistema;
2. reconhece que a ciência digital tem o mesmo valor de conferência que a
   ciência em papel, para fins internos de fechamento de folha;
3. autoriza o tratamento da **imagem facial** capturada no momento do aceite
   exclusivamente para comprovação de identidade e integridade do aceite,
   nos termos da política de privacidade e do termo de biometria vigentes.

## 3. Contestação

Havendo divergência, o(a) colaborador(a) deve registrar **contestação** no
portal (ou canal indicado pelo RH) com motivo claro, **antes ou após** a
ciência, conforme regras operacionais da empresa. A ciência não impede o RH de
reabrir o período e solicitar nova conferência quando houver ajuste legítimo.

## 4. Autenticação

O aceite e vinculado a:

- sessão autenticada do usuário do colaborador;
- captura fotográfica no dispositivo;
- quando configurado, **reconhecimento facial** comparando a foto com a
  biometria cadastrada no sistema.

Tentativas com rosto divergente, sem biometria cadastrada ou com motor
indisponível serão rejeitadas.

## 5. Dados e retenção

São registrados, no mínimo: identificação do colaborador, período (mês/ano),
data/hora do aceite, método de autenticação, identificadores técnicos da
sessão e, quando houver, a foto do aceite. Prazos de retenção e descarte
seguem a política de privacidade da empresa e a legislação aplicável.

## 6. Texto sugerido na tela (curto)

> Declaro que conferei o espelho de ponto do período exibido e estou ciente
> dos horários e totais. Autorizo o uso da foto facial apenas para comprovar
> esta ciência. Em caso de divergência, usarei a contestação no portal.

## 6.1 Integração no sistema (implementado)

- Serviço: `servicos/termo_ciencia_service.py` (versão `1.0`)
- UI: portal espelho — caixa do termo + checkbox obrigatório antes de
  "Aceitar com foto"
- API: `GET /api/v1/relatorios/termo-ciencia` e POST de assinatura exige
  `termo_aceito=true` + `termo_versao` vigente
- Persistência: `assinaturas_espelho_ponto.termo_versao` /
  `termo_aceito_em` + log de aceite

Ao publicar texto jurídico aprovado, **atualize** o serviço (bump de versão)
e este arquivo em conjunto.

## 7. Controle de versão

| Versão | Data | Autor | Observação |
|--------|------|-------|------------|
| 1.0 rascunho | 2026-07-13 | Equipe técnica | Em uso no portal; aguarda carimbo jurídico |

**Aprovação jurídica:** _________________ Data: ___/___/______  
**Aprovação RH/Diretoria:** _________________ Data: ___/___/______
