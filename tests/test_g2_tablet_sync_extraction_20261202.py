"""Caracterização da extração G2 do log de sincronização do tablet.

O teste fixa o contrato observável da fachada antes/depois da extração:
nomes públicos, assinatura, autoridade, retorno e efeitos persistidos.
"""

from __future__ import annotations

import ast
import inspect
import subprocess
import sys
from pathlib import Path

import pytest

from nucleo.database import get_conn, init_db, set_db_path_for_testing
from tests._partes import trocar_nas_partes

ROOT = Path(__file__).resolve().parents[1]
OLD_MODULE = "servicos.tablet_piloto_service"
NEW_MODULE = "servicos.tablet.sync"

# Nomes que a fachada precisa continuar exportando apos a extracao.
FACADE_EXPORTS = (
    "registrar_sync",
    "listar_sync_logs",
    "listar_apk_historico",
    "_registrar_historico_apk",
    "_sync_log_row_dict",
    "_required_sync_log_row_dict",
    "_apk_versao_payload",
    "_normalizar_apk_tipo",
    "_now_iso",
    "_row_dict",
    "_required_row_dict",
    "_tablet_protected_column",
)


def _create_app_and_device(tmp_path: Path, identifier: str = "dev-g2-sync"):
    """Cria app/DB/dispositivo sintéticos e devolve a credencial forte."""
    from app import create_app
    from servicos.tablet_piloto_service import criar_dispositivo, parear_dispositivo

    db_path = tmp_path / "g2-sync.db"
    set_db_path_for_testing(str(db_path))
    init_db()
    app = create_app({"TESTING": True})
    with app.app_context():
        dispositivo = criar_dispositivo(
            {
                "nome": "Tablet G2",
                "identificador_unico": identifier,
                "gps_modo": "sempre",
            }
        )
        pareado = parear_dispositivo(
            {
                "identificador_unico": identifier,
                "codigo": dispositivo["codigo_pareamento"],
            },
            ip_origem="198.51.100.20",
        )
    return app, str(pareado["credencial_dispositivo"])


def _public_names(module) -> set[str]:
    return {name for name in vars(module) if not name.startswith("_")}


def test_fachada_preserva_nomes_publicos_e_reexporta_sync():
    """A fachada antiga e o novo módulo expõem o mesmo contrato público."""
    import servicos.tablet.sync as sync
    import servicos.tablet_piloto_service as facade

    assert facade.registrar_sync is sync.registrar_sync
    assert facade.listar_sync_logs is sync.listar_sync_logs
    assert facade.listar_apk_historico is sync.listar_apk_historico
    assert {
        "registrar_sync",
        "listar_sync_logs",
        "listar_apk_historico",
    } <= _public_names(sync)
    assert {
        "registrar_sync",
        "listar_sync_logs",
        "listar_apk_historico",
    } <= _public_names(facade)


def test_fachada_continua_exportando_os_nomes_privados_usados_pela_suite():
    """Nomes privados consumidos por testes e rotas seguem disponiveis."""
    import servicos.tablet.sync as sync
    import servicos.tablet_piloto_service as facade

    for nome in FACADE_EXPORTS:
        assert hasattr(facade, nome), nome
    assert facade._registrar_historico_apk is sync._registrar_historico_apk
    assert facade._sync_log_row_dict is sync._sync_log_row_dict
    assert facade._required_sync_log_row_dict is sync._required_sync_log_row_dict


def test_assinaturas_publicas_nao_mudam():
    """A extração não altera assinatura nem valor default."""
    import servicos.tablet.sync as sync
    import servicos.tablet_piloto_service as facade

    assert str(inspect.signature(facade.registrar_sync)) == str(
        inspect.signature(sync.registrar_sync)
    )
    assert str(inspect.signature(facade.listar_sync_logs)) == str(
        inspect.signature(sync.listar_sync_logs)
    )
    assert str(inspect.signature(facade.listar_apk_historico)) == str(
        inspect.signature(sync.listar_apk_historico)
    )
    assert inspect.signature(sync.registrar_sync).parameters["ip_origem"].default == ""
    assert inspect.signature(sync.listar_sync_logs).parameters["limit"].default == 50
    assert (
        inspect.signature(sync.listar_apk_historico).parameters["dispositivo_id"].default
        is None
    )
    assert inspect.signature(sync.listar_apk_historico).parameters["limit"].default == 50


def test_registrar_sync_preserva_retorno_autoridade_e_efeitos(tmp_path: Path):
    """Sucesso grava log/dispositivo/auditoria; recusa não grava nada."""
    from servicos.tablet_piloto_service import registrar_sync

    app, credencial = _create_app_and_device(tmp_path)
    with app.app_context():
        with pytest.raises(PermissionError, match="nao autorizado"):
            registrar_sync(
                {"identificador_unico": "dev-g2-sync", "chave": "credencial-invalida"}
            )

        with get_conn() as conn:
            assert conn.execute("SELECT COUNT(*) FROM tablet_sync_log").fetchone()[0] == 0

        item = registrar_sync(
            {
                "identificador_unico": "dev-g2-sync",
                "chave": credencial,
                "total_enviado": 3,
                "total_aceito": 2,
                "total_rejeitado": 1,
            },
            ip_origem="198.51.100.21",
        )

        assert item["dispositivo_id"] > 0
        assert item["total_enviado"] == 3
        assert item["total_aceito"] == 2
        assert item["total_rejeitado"] == 1
        assert item["erro"] == ""
        assert item["ip_origem"] == "198.51.100.21"

        with get_conn() as conn:
            log = conn.execute(
                "SELECT * FROM tablet_sync_log WHERE id=?", (item["id"],)
            ).fetchone()
            dispositivo = conn.execute(
                "SELECT * FROM tablet_dispositivos WHERE id=?",
                (item["dispositivo_id"],),
            ).fetchone()
            auditoria = conn.execute(
                "SELECT * FROM tablet_auditoria WHERE entidade='sync' AND acao='registrar'"
            ).fetchone()

        assert log["total_enviado"] == 3
        assert log["total_aceito"] == 2
        assert log["total_rejeitado"] == 1
        assert log["ip_origem"] == "198.51.100.21"
        assert dispositivo["ultimo_sync_em"] == item["fim_em"]
        assert auditoria["entidade_id"] == str(item["id"])


def test_listagens_preservam_ordenamento_filtro_e_limite(tmp_path: Path):
    """Listagens mantêm o contrato observável de ordem, filtro e clamp."""
    from servicos.tablet_piloto_service import listar_apk_historico, listar_sync_logs

    app, _ = _create_app_and_device(tmp_path, identifier="dev-g2-listas")
    with app.app_context():
        with get_conn() as conn:
            dispositivo_id = conn.execute(
                "SELECT id FROM tablet_dispositivos WHERE identificador_unico=?",
                ("dev-g2-listas",),
            ).fetchone()[0]
            for total in (1, 2, 3):
                conn.execute(
                    """
                    INSERT INTO tablet_sync_log (
                        dispositivo_id, total_enviado, total_aceito,
                        total_rejeitado, erro, ip_origem
                    ) VALUES (?, ?, ?, ?, '', '198.51.100.30')
                    """,
                    (dispositivo_id, total, total, 0),
                )
            conn.execute(
                """
                INSERT INTO tablet_apk_historico (
                    dispositivo_id, apk_tipo, versao_anterior, versao_nova,
                    versao_publicada, responsavel, status, origem
                ) VALUES (?, 'ponto', '1.0', '2.0', '2.0', 'synthetic', 'atualizado', 'sync')
                """,
                (dispositivo_id,),
            )

        logs = listar_sync_logs()
        assert [row["total_enviado"] for row in logs] == [3, 2, 1]
        # ``limit or 50`` mantem 0 como "default"; negativo e clampado em 1.
        assert len(listar_sync_logs(1)) == 1
        assert len(listar_sync_logs(0)) == 3
        assert len(listar_sync_logs(-5)) == 1
        assert len(listar_sync_logs(999)) == 3

        historico = listar_apk_historico()
        assert len(historico) == 1
        assert historico[0]["dispositivo_id"] == dispositivo_id
        assert historico[0]["versao_nova"] == "2.0"
        assert listar_apk_historico(999999) == []


def test_registrar_sync_com_apk_preserva_historico_e_dispositivo(tmp_path: Path):
    """APK informado continua atualizando dispositivo e histórico."""
    from servicos.tablet_piloto_service import registrar_sync

    app, credencial = _create_app_and_device(tmp_path, identifier="dev-g2-apk")
    with app.app_context():
        item = registrar_sync(
            {
                "identificador_unico": "dev-g2-apk",
                "chave": credencial,
                "apk_version": "2.0.0",
                "apk_tipo": "portal",
                "origem": "sync",
            }
        )
        assert item["dispositivo_id"] > 0

        with get_conn() as conn:
            dispositivo = conn.execute(
                "SELECT apk_tipo, apk_versao FROM tablet_dispositivos WHERE id=?",
                (item["dispositivo_id"],),
            ).fetchone()
            historico = conn.execute(
                "SELECT * FROM tablet_apk_historico WHERE dispositivo_id=?",
                (item["dispositivo_id"],),
            ).fetchone()

        assert dispositivo["apk_tipo"] == "portal"
        assert dispositivo["apk_versao"] == "2.0.0"
        assert historico["versao_nova"] == "2.0.0"
        assert historico["origem"] == "sync"


def test_seam_tardio_preserva_o_monkeypatch_da_autoridade(tmp_path: Path, monkeypatch):
    """A autoridade continua sendo resolvida na fachada em tempo de chamada."""
    import servicos.tablet_piloto_service as facade

    app, credencial = _create_app_and_device(tmp_path, identifier="dev-g2-seam")
    with app.app_context():
        trocar_nas_partes(
            monkeypatch, facade, "_buscar_dispositivo_autorizado", lambda *args, **kwargs: None
        )
        with pytest.raises(PermissionError, match="nao autorizado"):
            facade.registrar_sync(
                {"identificador_unico": "dev-g2-seam", "chave": credencial}
            )


def test_seam_tardio_preserva_o_monkeypatch_do_catalogo_apk(
    tmp_path: Path, monkeypatch
):
    """O catalogo de APK continua sendo resolvido na fachada em tempo de chamada."""
    import servicos.tablet_piloto_service as facade

    app, credencial = _create_app_and_device(tmp_path, identifier="dev-g2-apk-seam")
    with app.app_context():
        trocar_nas_partes(
            monkeypatch, facade,
            "android_apk_info",
            lambda tipo: {
                "version": "9.9.9",
                "available": True,
                "sha256": "synthetic-sha",
                "responsavel": "synthetic",
            },
        )
        item = facade.registrar_sync(
            {
                "identificador_unico": "dev-g2-apk-seam",
                "chave": credencial,
                "apk_version": "9.9.9",
                "apk_tipo": "portal",
            }
        )
        with get_conn() as conn:
            historico = conn.execute(
                "SELECT * FROM tablet_apk_historico WHERE dispositivo_id=?",
                (item["dispositivo_id"],),
            ).fetchone()

        assert historico["versao_publicada"] == "9.9.9"
        assert historico["sha256_publicado"] == "synthetic-sha"
        assert historico["status"] == "atualizado"


def test_novo_modulo_nao_importa_a_fachada_e_tem_dependencias_limitadas():
    """O pacote novo não cria ciclo de import com a fachada antiga."""
    tree = ast.parse((ROOT / "servicos" / "tablet" / "sync.py").read_text(encoding="utf-8"))
    imports: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.add(node.module)

    # Nenhuma importacao estatica da fachada: o acesso e tardio, em tempo de
    # chamada, para nao criar ciclo entre os dois modulos.
    assert OLD_MODULE not in imports
    assert NEW_MODULE not in imports
    assert imports <= {
        "collections.abc",
        "importlib",
        "nucleo.tablet_data_crypto",
        "servicos.tablet._shared",
        "sqlite3",
    }


def test_import_do_modulo_novo_nao_arrasta_a_fachada():
    """Importar a unidade nova nao importa a fachada (evita ciclo)."""
    codigo = (
        "import sys\n"
        "import servicos.tablet.sync\n"
        "assert 'servicos.tablet_piloto_service' not in sys.modules\n"
        "print('ok')\n"
    )
    resultado = subprocess.run(
        [sys.executable, "-c", codigo],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    assert resultado.returncode == 0, resultado.stderr
    assert "ok" in resultado.stdout
