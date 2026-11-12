"""Contratos do release de APK com APKs, SQLite e eventos sintéticos."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

import pytest

import servicos.android_apk_service as android_apk
import servicos.apk_release_service as release
import servicos.tablet_piloto_service as tablet


@pytest.fixture(autouse=True)
def _fresh_db(tmp_path: Path):
    """Cada teste recebe sua própria base sintética, sem vazamento entre si."""
    from nucleo.database import init_db, set_db_path_for_testing

    set_db_path_for_testing(str(tmp_path / "tablet.db"))
    init_db()


def _apk_dir(tmp_path: Path) -> Path:
    path = tmp_path / "runtime" / "apk"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _write_apk(tmp_path: Path, name: str, marker: bytes) -> Path:
    path = _apk_dir(tmp_path) / name
    path.write_bytes(b"PK\x03\x04" + marker)
    return path


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def _insert_event(detalhes_json: str, *, action: str = "registrar_simulacao") -> None:
    tablet.init_tablet_piloto_db()
    with tablet.get_tablet_conn() as conn:
        conn.execute(
            """
            INSERT INTO tablet_auditoria (
                entidade, entidade_id, acao, detalhes_json, origem, criado_em
            ) VALUES ('apk_release', 'portal', ?, ?, 'test', '2026-01-01T00:00:00')
            """,
            (action, detalhes_json),
        )


def test_helpers_hash_json_tipo_classificacao_versao(tmp_path: Path) -> None:
    apk = _write_apk(tmp_path, "Portal-do-Funcionario-1.2.3-interno.45.apk", b"hash")

    assert release._sha256_file(apk) == _sha256(apk)
    assert release._safe_json(None) == {}
    assert release._safe_json({"x": 1}) == {}
    assert release._safe_json(b'{"a": 1}') == {"a": 1}
    assert release._safe_json(bytearray(b'{"a": 2}')) == {"a": 2}
    assert release._safe_json("[]") == {}
    assert release._safe_json("nao-json") == {}
    assert release._safe_json('{"a": {"b": 1}}') == {"a": {"b": 1}}

    assert release._normalizar_apk_tipo(None) == "ponto"
    assert release._normalizar_apk_tipo(" PORTAL ") == "portal"
    assert release._normalizar_apk_tipo("ponto") == "ponto"
    with pytest.raises(ValueError, match="Tipo de APK invalido"):
        release._normalizar_apk_tipo("desconhecido")

    assert release._classificar_apk("Kiosque-Fixo-1.0.0-interno.8.apk") == "ponto"
    assert release._classificar_apk("Ponto-Tec-Corte-Ponto-1.0.0.apk") == "ponto"
    assert release._classificar_apk("Portal-do-Funcionario-1.0.0-interno.8.apk") == "portal"
    assert release._classificar_apk("Ponto-Tec-Corte-1.0.0.apk") == "portal"
    assert release._classificar_apk("arquivo.apk") == ""
    assert (
        release._extrair_versao("Portal-do-Funcionario-1.2.3-interno.45.apk")
        == "1.2.3-interno.45"
    )
    assert release._extrair_versao("sem-versao.apk") == ""


def test_apk_search_dirs_e_rollback_com_arquivos_reais(tmp_path: Path) -> None:
    apk_dir = _apk_dir(tmp_path)
    current = apk_dir / "Portal-do-Funcionario-9.9.9-interno.99.apk"
    current.write_bytes(b"PK\x03\x04current")
    old_a = _write_apk(tmp_path, "Portal-do-Funcionario-9.9.7-interno.97.apk", b"old-a")
    old_b = _write_apk(tmp_path, "Portal-do-Funcionario-9.9.8-interno.98.apk", b"old-b")
    ponto = _write_apk(tmp_path, "Kiosque-Fixo-9.9.8-interno.98.apk", b"ponto-old")
    broken = _apk_dir(tmp_path) / "Portal-do-Funcionario-9.9.6-interno.96.apk"
    broken.mkdir()
    os.utime(old_a, (1000, 1000))
    os.utime(old_b, (2000, 2000))

    missing = tmp_path / "ausente" / "Portal-do-Funcionario-9.9.0-interno.90.apk"
    dirs = release._apk_search_dirs(
        {
            "portal": {"path_text": str(current)},
            "ponto": {"path_text": str(missing)},
            "sem_path": {},
        }
    )
    assert set(dirs) == {apk_dir, current.parent}

    candidates = release._rollback_candidates(
        "portal",
        {"sha256": _sha256(current)},
        [apk_dir, apk_dir],
    )
    assert [item["filename"] for item in candidates] == [old_b.name, old_a.name]
    assert candidates[0]["version"] == "9.9.8-interno.98"
    assert candidates[0]["sha256"] == _sha256(old_b)
    assert candidates[0]["sha256"] == candidates[0]["sha256"].upper()
    assert candidates[0]["size_bytes"] == old_b.stat().st_size
    assert candidates[0]["modified_at"]
    assert all(item["filename"] != current.name for item in candidates)
    assert all(item["filename"] != ponto.name for item in candidates)

    sem_sha = release._rollback_candidates("portal", {}, [apk_dir])
    assert current.name in {item["filename"] for item in sem_sha}
    assert len({item["filename"] for item in sem_sha}) == len(sem_sha)


def test_release_events_limite_e_json_invalido() -> None:
    _insert_event('{"apk_tipo": "portal"}')
    _insert_event("nao-json", action="registrar_aceite")
    _insert_event("[]", action="registrar_aceite")

    latest = release._release_events(limit=-5)
    assert len(latest) == 1
    assert latest[0]["detalhes"] == {}

    events = release._release_events(limit=999)
    assert len(events) == 3
    assert all("detalhes" in item and "detalhes_json" not in item for item in events)
    assert any(item["detalhes"] == {"apk_tipo": "portal"} for item in events)


def test_latest_aceites_ultimo_status_e_areas_invalidas() -> None:
    events = [
        {
            "acao": "registrar_aceite",
            "criado_em": "2026-01-01T00:00:00",
            "detalhes": {"area": "tecnico", "status": "reprovado", "responsavel": "A"},
        },
        {
            "acao": "registrar_aceite",
            "criado_em": "2026-01-02T00:00:00",
            "detalhes": {
                "area": "tecnico",
                "status": "aprovado",
                "responsavel": "B",
                "observacao": "ok",
            },
        },
        {
            "acao": "registrar_aceite",
            "criado_em": "2026-01-03T00:00:00",
            "detalhes": [],
        },
        {
            "acao": "registrar_aceite",
            "criado_em": "2026-01-04T00:00:00",
            "detalhes": {"area": "inexistente", "status": "aprovado"},
        },
        {
            "acao": "registrar_aceite",
            "criado_em": "2026-01-05T00:00:00",
            "detalhes": {"area": "operacional"},
        },
        {"acao": "outra", "criado_em": "2026-01-06T00:00:00", "detalhes": {}},
    ]
    result = release._latest_aceites(events)
    assert set(result) == {"tecnico", "operacional", "juridico"}
    assert result["tecnico"]["status"] == "aprovado"
    assert result["tecnico"]["responsavel"] == "B"
    assert result["tecnico"]["observacao"] == "ok"
    assert result["tecnico"]["atualizado_em"] == "2026-01-02T00:00:00"
    assert result["operacional"] == {
        "area": "operacional",
        "status": "pendente",
        "responsavel": "",
        "observacao": "",
        "atualizado_em": "2026-01-05T00:00:00",
    }
    assert result["juridico"]["status"] == "pendente"
    assert result["juridico"]["atualizado_em"] == ""


def test_simulacoes_filtra_e_mescla_detalhes() -> None:
    events = [
        {
            "acao": "registrar_simulacao",
            "id": 1,
            "criado_em": "2026-01-01T00:00:00",
            "origem": "admin",
            "detalhes": {"apk_tipo": "portal", "resultado": "ok"},
        },
        {"acao": "outra", "id": 2, "detalhes": {}},
        {
            "acao": "registrar_simulacao",
            "id": 3,
            "criado_em": "",
            "origem": "",
            "detalhes": "invalido",
        },
    ]
    result = release._simulacoes(events)
    assert len(result) == 2
    assert result[0]["apk_tipo"] == "portal"
    assert result[0]["resultado"] == "ok"
    assert set(result[1]) == {"id", "criado_em", "origem"}


def test_registrar_simulacao_persiste_e_recusa_sem_efeito() -> None:
    with pytest.raises(ValueError, match="Acao simulada invalida"):
        release.registrar_simulacao_release_apk(None)
    with pytest.raises(ValueError, match="Tipo de APK invalido"):
        release.registrar_simulacao_release_apk(
            {"apk_tipo": "x", "acao_simulada": "atualizacao", "resultado": "ok"}
        )
    with pytest.raises(ValueError, match="Acao simulada invalida"):
        release.registrar_simulacao_release_apk(
            {"apk_tipo": "portal", "acao_simulada": "x", "resultado": "ok"}
        )
    with pytest.raises(ValueError, match="Resultado de simulacao invalido"):
        release.registrar_simulacao_release_apk(
            {"apk_tipo": "portal", "acao_simulada": "atualizacao", "resultado": "x"}
        )
    assert release._release_events() == []

    detalhes = release.registrar_simulacao_release_apk(
        {
            "apk_tipo": " PORTAL ",
            "acao": "atualizacao",
            "resultado": "SUCESSO",
            "dispositivo_id": 7,
            "versao_origem": "1.0.0",
            "versao_destino": "1.1.0",
            "observacao": "simulada",
        },
        origem="",
    )
    assert detalhes == {
        "apk_tipo": "portal",
        "acao_simulada": "atualizacao",
        "resultado": "sucesso",
        "dispositivo_id": 7,
        "versao_origem": "1.0.0",
        "versao_destino": "1.1.0",
        "observacao": "simulada",
    }
    events = release._release_events()
    assert len(events) == 1
    assert events[0]["origem"] == "admin"
    assert events[0]["detalhes"] == detalhes


def test_registrar_aceite_persiste_e_recusa_sem_efeito() -> None:
    with pytest.raises(ValueError, match="Area de aceite invalida"):
        release.registrar_aceite_release_apk(None)
    with pytest.raises(ValueError, match="Area de aceite invalida"):
        release.registrar_aceite_release_apk({"area": "x", "status": "aprovado"})
    with pytest.raises(ValueError, match="Status de aceite invalido"):
        release.registrar_aceite_release_apk({"area": "tecnico", "status": "x"})
    assert release._release_events() == []

    detalhes = release.registrar_aceite_release_apk(
        {"area": " TECNICO ", "status": "APROVADO", "responsavel": "R", "observacao": "ok"},
        origem="",
    )
    assert detalhes == {
        "area": "tecnico",
        "status": "aprovado",
        "responsavel": "R",
        "observacao": "ok",
    }
    events = release._release_events()
    assert len(events) == 1
    assert events[0]["acao"] == "registrar_aceite"
    assert events[0]["origem"] == "admin"
    assert events[0]["detalhes"] == detalhes


def _seed_control_ok(tmp_path: Path) -> None:
    apk_dir = _apk_dir(tmp_path)
    _write_apk(tmp_path, "Portal-do-Funcionario-9.9.8-interno.98.apk", b"rollback-portal")
    _write_apk(tmp_path, "Kiosque-Fixo-9.9.8-interno.98.apk", b"rollback-ponto")
    versao = str(android_apk.android_apk_publicados()["portal"]["version"])

    release.registrar_simulacao_release_apk(
        {"apk_tipo": "portal", "acao_simulada": "atualizacao", "resultado": "ok"}
    )
    release.registrar_simulacao_release_apk(
        {"apk_tipo": "ponto", "acao_simulada": "rollback", "resultado": "aprovado"}
    )
    for area in ("tecnico", "operacional", "juridico"):
        release.registrar_aceite_release_apk(
            {"area": area, "status": "aprovado", "responsavel": "QA"}
        )

    tablet.init_tablet_piloto_db()
    with tablet.get_tablet_conn() as conn:
        cursor = conn.execute(
            """
            INSERT INTO tablet_dispositivos (
                nome, identificador_unico, chave_hash, status, apk_tipo, apk_versao
            ) VALUES ('Tablet sintetico', 'device-apk-1', 'hash', 'ativo', 'portal', ?)
            """,
            (versao,),
        )
        device_id = cursor.lastrowid
        conn.execute(
            """
            INSERT INTO tablet_apk_historico (
                dispositivo_id, apk_tipo, versao_anterior, versao_nova, status
            ) VALUES (?, 'portal', '9.9.8-interno.98', ?, 'ok')
            """,
            (device_id, versao),
        )
    assert apk_dir.exists() and versao


def test_obter_controle_release_completo(tmp_path: Path) -> None:
    _seed_control_ok(tmp_path)
    control = release.obter_controle_release_apk()

    assert control["status"] == "ok"
    assert control["pendencias"] == []
    assert control["procedimento"] == "docs/PROCEDIMENTO_ATUALIZACAO_ROLLBACK_APK.md"
    assert control["criterios"] == {
        "distribuicao_autenticada": True,
        "rollback_preservado": True,
        "versoes_publicadas": True,
        "historico_por_aparelho": True,
        "aparelhos_atualizados": True,
        "simulacao_atualizacao_ok": True,
        "simulacao_rollback_ok": True,
        "aceites_registrados": True,
    }
    assert control["apks_publicados"]["portal"]["available"] is True
    assert "path" not in control["apks_publicados"]["portal"]
    assert control["apks_publicados"]["portal"]["path_text"]
    assert control["rollback"]["portal"][0]["filename"].startswith("Portal-do-Funcionario-9.9.8")
    assert control["rollback"]["ponto"][0]["filename"].startswith("Kiosque-Fixo-9.9.8")
    assert control["dispositivos"][0]["apk_status"]["status"] == "atualizado"
    assert control["historico_apk"][0]["status"] == "ok"
    assert {item["area"] for item in control["aceites"].values()} == {
        "tecnico",
        "operacional",
        "juridico",
    }
    assert len(control["simulacoes"]) == 2
    assert control["gerado_em"]


def test_obter_controle_release_pendente_sem_eventos() -> None:
    control = release.obter_controle_release_apk()
    assert control["status"] == "pendente"
    assert set(control["pendencias"]) == {
        "rollback_preservado",
        "historico_por_aparelho",
        "aparelhos_atualizados",
        "simulacao_atualizacao_ok",
        "simulacao_rollback_ok",
        "aceites_registrados",
    }
    assert control["rollback"] == {"portal": [], "ponto": []}
    assert control["dispositivos"] == []
    assert control["historico_apk"] == []
    assert control["simulacoes"] == []


def test_obter_controle_ignora_apk_status_nao_mapeado(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        release,
        "listar_dispositivos",
        lambda: [
            {"id": 1, "apk_status": "nao-mapeado"},
            {"id": 2, "apk_status": {"status": "atualizado"}},
        ],
    )
    control = release.obter_controle_release_apk()
    assert control["criterios"]["aparelhos_atualizados"] is True
    assert len(control["dispositivos"]) == 2
