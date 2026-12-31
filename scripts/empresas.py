"""Empresas criadas pelo painel.

    python scripts/empresas.py servir     liga o supervisor (é o que o serviço roda)
    python scripts/empresas.py listar     mostra as empresas e a situação de cada uma
    python scripts/empresas.py restaurar ARQUIVO.dados ARQUIVO.chaves
                                          devolve uma empresa a partir do backup
    python scripts/empresas.py preparar   uso interno do supervisor
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import signal
import socket
import sys
import time
from getpass import getpass
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

INTERVALO = 3
PORTA_DA_TRAVA = 5099


def _carregar_env_do_painel() -> None:
    """Mesma regra do app.py: o ambiente já definido vence o arquivo."""
    try:
        linhas = (RAIZ / ".env").read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    for linha in linhas:
        linha = linha.strip()
        if linha and not linha.startswith("#") and "=" in linha:
            nome, valor = linha.split("=", 1)
            os.environ.setdefault(nome.strip(), valor.strip().strip('"').strip("'"))


def _encerrar(_sinal: int, _quadro: object) -> None:
    raise KeyboardInterrupt


def servir() -> int:
    from nucleo.database import init_db
    from servicos.empresas.supervisor import Supervisor

    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    # A porta aberta é a trava: dois supervisores disputariam as mesmas empresas.
    trava = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        trava.bind(("127.0.0.1", PORTA_DA_TRAVA))
        trava.listen(1)
    except OSError:
        print("Já existe um supervisor de empresas ligado neste servidor.", file=sys.stderr)
        return 1
    signal.signal(signal.SIGTERM, _encerrar)
    init_db()
    supervisor = Supervisor()
    try:
        while True:
            try:
                supervisor.ciclo()
            except Exception:
                logging.exception("Falha no ciclo do supervisor; nova tentativa em seguida.")
            time.sleep(INTERVALO)
    except KeyboardInterrupt:
        return 0
    finally:
        supervisor.parar()
        trava.close()


def listar() -> int:
    from servicos.empresas import configuracao, pedidos

    for empresa in pedidos.listar():
        endereco = configuracao.endereco(empresa["tenant"], empresa["port"])
        print(f"{empresa['id']:>4}  {empresa['status']:<12} {empresa['empresa_nome']}  {endereco}")
    return 0


def restaurar(dados: Path, chaves: Path) -> int:
    from cryptography.exceptions import InvalidTag

    from nucleo.database import init_db
    from servicos.empresas import backup, instalacao, pedidos
    from servicos.empresas.supervisor import porta_ocupada

    init_db()
    # Digitado sem aparecer na tela; por programa, vem pela entrada padrão.
    codigo = getpass("Código de recuperação: ") if sys.stdin.isatty() else sys.stdin.readline()
    try:
        lida = backup.restaurar(dados, chaves, codigo)
        try:
            empresa = pedidos.reservar_restaurada(lida["tenant"], lida["nome"])
            if porta_ocupada(empresa["port"]):
                raise ValueError("A empresa ainda está ligada. Espere alguns segundos e tente de novo.")
            anterior = instalacao.recolocar(empresa, lida["home"])
        finally:
            shutil.rmtree(lida["home"], ignore_errors=True)
    except (InvalidTag, OSError, RuntimeError, ValueError) as exc:
        print(f"Nada foi alterado. {exc}", file=sys.stderr)
        return 1
    print(f"{lida['nome']} foi restaurada e está suspensa. Clique em Reativar na tela Empresas.")
    if anterior is not None:
        print(f"A pasta que existia foi guardada em {anterior}")
    return 0


def preparar() -> int:
    from servicos.empresas.preparo import executar

    try:
        executar(json.load(sys.stdin))
    except Exception as exc:
        print(f"{type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    return 0


def main() -> int:
    comando = sys.argv[1] if len(sys.argv) == 2 else ""
    restauracao = len(sys.argv) == 4 and sys.argv[1] == "restaurar"
    if comando == "preparar":
        return preparar()
    if comando not in {"servir", "listar"} and not restauracao:
        print(__doc__)
        return 2
    _carregar_env_do_painel()
    if restauracao:
        return restaurar(Path(sys.argv[2]), Path(sys.argv[3]))
    return servir() if comando == "servir" else listar()


if __name__ == "__main__":
    raise SystemExit(main())
