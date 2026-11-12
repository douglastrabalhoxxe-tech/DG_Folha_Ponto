"""
Termo de ciencia do espelho.

Versao controlada no codigo. O texto completo de referencia esta em
docs/juridico/TERMO_CIENCIA_ESPELHO.md — manter alinhado ao publicar nova versao.
"""
from __future__ import annotations

from typing import Any

# Bump ao alterar o texto legal exibido ao colaborador.
TERMO_CIENCIA_VERSAO = "1.0"
TERMO_CIENCIA_DATA = "2026-07-13"
TERMO_CIENCIA_TITULO = "Termo de ciência do espelho de ponto"


def get_termo_ciencia() -> dict[str, Any]:
    """Payload para UI e APIs de aceite."""
    return {
        "versao": TERMO_CIENCIA_VERSAO,
        "data": TERMO_CIENCIA_DATA,
        "titulo": TERMO_CIENCIA_TITULO,
        "obrigatorio": True,
        "checkbox_label": (
            "Li e concordo com o termo de ciência do espelho "
            f"(versão {TERMO_CIENCIA_VERSAO})."
        ),
        # Texto curto exibido na tela (legivel no celular)
        "texto_curto": (
            "Declaro que conferei o espelho de ponto do período exibido e estou "
            "ciente dos horários e totais. Autorizo o uso da foto facial apenas "
            "para comprovar esta ciência. Em caso de divergência, usarei a "
            "contestação no portal."
        ),
        "texto_completo": (
            "1. Objeto — Declaro ter conferido o espelho de ponto do período "
            "indicado no sistema (mês/ano), incluindo horários, totais de horas, "
            "eventuais extras, faltas, vales e ajustes exibidos.\n\n"
            "2. Manifestação — Ao confirmar a ciência (incluindo captura de foto "
            "facial quando exigida), reconheço a conferência dos dados sob minha "
            "ótica, ressalvado o direito de contestação pelos canais oficiais; "
            "reconheço que a ciência digital serve à conferência interna de "
            "fechamento de folha; autorizo o tratamento da "
            "imagem facial capturada exclusivamente para comprovação de "
            "identidade e integridade do aceite.\n\n"
            "3. Contestação — Havendo divergência, registrarei contestação no "
            "portal (ou canal do RH) com motivo claro.\n\n"
            "4. Autenticação — O aceite vincula-se à sessão autenticada, à foto "
            "e, quando configurado, ao reconhecimento facial com a biometria "
            "cadastrada.\n\n"
            "5. Dados — Ficam registrados identificação, período, data/hora, "
            "método de autenticação, sessão e, quando houver, a foto do aceite, "
            "conforme política de privacidade da empresa e a LGPD.\n\n"
            f"Versão {TERMO_CIENCIA_VERSAO} · {TERMO_CIENCIA_DATA}. "
            "Documento-base: docs/juridico/TERMO_CIENCIA_ESPELHO.md."
        ),
        "referencia_doc": "docs/juridico/TERMO_CIENCIA_ESPELHO.md",
    }


def validar_aceite_termo(
    *,
    termo_aceito: bool,
    termo_versao: str = "",
) -> dict[str, str]:
    """
    Valida aceite do termo. Levanta ValueError se invalido.
    Retorna dict com versao/titulo/data para gravacao.
    """
    termo = get_termo_ciencia()
    if not termo_aceito:
        raise ValueError(
            "É necessário ler e marcar o termo de ciência do espelho antes de aceitar."
        )
    versao = str(termo_versao or "").strip()
    if versao != termo["versao"]:
        raise ValueError(
            "O termo exibido está desatualizado. Atualize a página e tente novamente."
        )
    return {
        "versao": termo["versao"],
        "titulo": termo["titulo"],
        "data": termo["data"],
    }
