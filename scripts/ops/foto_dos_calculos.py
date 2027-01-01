"""Resume os calculos de uma COPIA do banco, para comparar antes e depois de uma migracao.

Rode com o codigo antigo e com o novo, cada um sobre a sua copia, e compare as saidas:

    python scripts/ops/foto_dos_calculos.py D:/copia/antes.db --meses 6 --ate 2026-12 > antes.json

As chaves vem do ambiente (FOLHA_PONTO_FIELD_KEY e, se houver, FOLHA_PONTO_HMAC_KEY).
A copia e migrada pela propria versao. A saida so tem nomes de calculos e resumos SHA-256.
"""
from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import os
import re
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

# Hora da propria execucao muda a cada rodada e nao e calculo.
AGORA = re.compile(r"\d{4}-\d\d-\d\d[T ]\d\d:\d\d(?::\d\d(?:\.\d+)?)?(?:Z|[+-]\d\d:\d\d)?")


def resumir(calculo: Callable[[], Any]) -> str:
    try:
        texto = json.dumps(calculo(), sort_keys=True, default=str, ensure_ascii=False)
    except Exception as exc:
        return f"erro: {type(exc).__name__}"
    return hashlib.sha256(AGORA.sub("", texto).encode()).hexdigest()


def meses_ate(ultimo: str, quantos: int) -> list[tuple[int, int]]:
    ano, mes = (int(parte) for parte in ultimo.split("-"))
    total = ano * 12 + mes - 1
    return [(n % 12 + 1, n // 12) for n in range(total - quantos + 1, total + 1)]


def fotografar(banco: Path, meses: list[tuple[int, int]]) -> dict[str, str]:
    # So neste modo o sistema aceita um banco fora da propria pasta.
    os.environ["FOLHA_PONTO_TESTING"] = "1"
    from modelos.funcionarios_model import get_funcionarios
    from nucleo import database
    from servicos.analytics_service import AnalyticsService
    from servicos.dashboard_service import get_resumo_mes

    database.set_db_path_for_testing(str(banco))
    if Path(database.get_current_db_path()).resolve() != banco:
        raise SystemExit("O sistema não abriu a cópia indicada.")
    database.init_db()
    database.set_current_session("admin", "admin", None)
    servico = AnalyticsService()
    saida = {"funcionarios": resumir(lambda: get_funcionarios(force_all=True, system_access=True))}
    paineis = [
        (nome, metodo) for nome, metodo in inspect.getmembers(servico, callable)
        if nome.startswith("obter_") and list(inspect.signature(metodo).parameters)[:2] == ["mes", "ano"]
    ]
    for mes, ano in meses:
        rotulo = f"{ano}-{mes:02d}"
        saida[f"{rotulo} resumo_do_mes"] = resumir(lambda m=mes, a=ano: get_resumo_mes(m, a))
        for nome, metodo in paineis:
            saida[f"{rotulo} {nome}"] = resumir(lambda f=metodo, m=mes, a=ano: f(m, a))
    return saida


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("copia", type=Path)
    parser.add_argument("--ate", required=True, help="último mês, AAAA-MM")
    parser.add_argument("--meses", type=int, default=3)
    args = parser.parse_args()
    if not args.copia.is_file():
        parser.error("cópia do banco não encontrada")
    print(json.dumps(fotografar(args.copia.resolve(), meses_ate(args.ate, args.meses)), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
