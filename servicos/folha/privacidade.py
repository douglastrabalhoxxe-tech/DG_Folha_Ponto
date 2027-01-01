"""Dados da folha que a propria pessoa pode copiar (LGPD, arts. 18 e 19)."""

from __future__ import annotations

from typing import Any

from servicos.folha import cadastro, configuracao
from servicos.folha.contexto import calculos_ativos


def copia_da_folha(funcionario_id: int) -> dict[str, Any]:
    """Inclui o que ainda esta em conferencia, com a situacao escrita."""
    return {
        "ficha": cadastro.ficha(funcionario_id),
        "salarios": [
            {"vigencia": s["vigencia"], "valor": str(s["valor"]), "motivo": s["motivo"]}
            for s in cadastro.salarios(funcionario_id)
        ],
        "dependentes": [
            {campo: d[campo] for campo in ("nome", "nascimento", "irrf", "salario_familia", "inicio", "fim")}
            for d in cadastro.dependentes(funcionario_id)
        ],
        "lancamentos": [
            {campo: i[campo] for campo in ("nome", "valor", "descricao", "inicio", "fim", "cancelado")}
            for i in cadastro.lancamentos(funcionario_id)
        ],
        "calculos": [
            {"tipo": configuracao.TIPOS[c["tipo"]], "situacao": c["status"], "competencia": c["competencia"],
             "data_pagamento": c["data_pagamento"], "linhas": c["resultado"]["linhas"],
             "liquido": c["resultado"]["liquido"]}
            for c in calculos_ativos(funcionario_id)
        ],
    }
