import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")


def _app_ctx():
    from flask import Flask

    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    return app


def _db():
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    return db


def test_fluxo_dispositivo_completo():
    _db()
    from servicos.tablet_piloto_service import (
        atualizar_dispositivo,
        configurar_gps_dispositivo,
        criar_dispositivo,
        listar_dispositivos,
        revogar_dispositivo,
    )

    with _app_ctx().app_context():
        d = criar_dispositivo(
            {
                "nome": "Tablet 1",
                "identificador_unico": "dev-001",
                "local_instalacao": "Obra A",
                "gps_modo": "sempre",
                "chave": "1234",
            }
        )
        assert d is not None
        assert "codigo_pareamento" in d and "qr_payload" in d
        did = (d.get("dispositivo") or {}).get("id")
        assert isinstance(listar_dispositivos(), list)
        atualizar_dispositivo(did, {"nome": "Tablet 1B"})
        configurar_gps_dispositivo(did, "fixo", redefinir=True)
        revogar_dispositivo(did)


def test_criar_dispositivo_exige_nome():
    _db()
    from servicos.tablet_piloto_service import criar_dispositivo

    with _app_ctx().app_context():
        try:
            criar_dispositivo({"identificador_unico": "x"})
            raise AssertionError("deveria exigir nome")
        except ValueError:
            pass


def test_criar_dispositivo_exige_identificador():
    _db()
    from servicos.tablet_piloto_service import criar_dispositivo

    with _app_ctx().app_context():
        try:
            criar_dispositivo({"nome": "X"})
            raise AssertionError("deveria exigir identificador")
        except ValueError:
            pass


def test_parear_dispositivo_invalido():
    _db()
    from servicos.tablet_piloto_service import parear_dispositivo

    with _app_ctx().app_context():
        try:
            parear_dispositivo({"identificador_unico": "nao-existe", "codigo": "0000"})
            raise AssertionError("deveria falhar")
        except Exception:
            pass


def test_parear_dispositivo_valido():
    _db()
    from servicos.tablet_piloto_service import criar_dispositivo, parear_dispositivo

    with _app_ctx().app_context():
        dispositivo = criar_dispositivo(
            {
                "nome": "Tablet 2",
                "identificador_unico": "dev-002",
                "gps_modo": "sempre",
            }
        )
        codigo = dispositivo["codigo_pareamento"]
        r = parear_dispositivo(
            {"identificador_unico": "dev-002", "codigo": codigo}, ip_origem="1.1.1.1"
        )
        assert r is not None


def test_autorizacao_funcionario_piloto():
    _db()
    from modelos.funcionarios_model import add_funcionario
    from servicos.tablet_piloto_service import (
        autorizar_funcionario,
        listar_funcionarios_piloto,
        revogar_funcionario_piloto,
    )

    fid = add_funcionario("Piloto", "22233344455", "", "", "Op", 10, "2026-01-01", "Ativo")
    with _app_ctx().app_context():
        r = autorizar_funcionario(fid)
        assert r is not None
        assert isinstance(listar_funcionarios_piloto(), list)
        revogar_funcionario_piloto(fid)


def test_funcionarios_terminal():
    _db()
    from servicos.tablet_piloto_service import listar_funcionarios_terminal

    with _app_ctx().app_context():
        assert isinstance(listar_funcionarios_terminal(), list)


def test_helpers_datas_horas():
    from servicos.tablet_piloto_service import (
        _date_part,
        _parse_iso,
        _slot_label,
        _slots_from_times,
        _time_part,
        _time_to_min,
    )

    assert _date_part("2026-01-05T08:00:00") == "2026-01-05"
    assert str(_time_part("2026-01-05T08:00:00")).startswith("08:00")
    assert _time_to_min("08:30") == 510
    assert _parse_iso("2026-01-05T08:00:00") is not None
    assert isinstance(_slot_label("entrada1"), str)
    assert isinstance(_slots_from_times(["08:00", "12:00", "13:00", "17:00"]), dict)


def test_normalizar_localizacao_e_obra():
    from servicos.tablet_piloto_service import (
        _batida_exige_obra_local,
        _join_unique_notes,
        _normalizar_localizacao,
        _normalizar_obra_local,
    )

    loc = _normalizar_localizacao({"lat": -23.5, "lng": -46.6, "precisao": 10})
    assert isinstance(loc, dict)
    assert isinstance(_normalizar_obra_local("Obra A"), str)
    assert isinstance(_batida_exige_obra_local({}, {}), bool)
    assert isinstance(_join_unique_notes("a", "b", "a"), str)


def test_horario_suspeito():
    from servicos.tablet_piloto_service import _horario_suspeito

    assert _horario_suspeito("2026-01-05T08:00:00", "") is not None


def test_valid_month_year():
    from servicos.tablet_piloto_service import _valid_month_year

    ok = _valid_month_year(1, 2026)
    assert ok is not None
    try:
        _valid_month_year(13, 2026)
        raise AssertionError("mes 13 deveria ser invalido")
    except ValueError:
        pass
