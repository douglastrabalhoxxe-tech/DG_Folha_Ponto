"""Prova que catálogo APK/Asset Links padrão não aponta para a origem operacional."""

import hashlib
import importlib
import json
import os
from pathlib import Path

import pytest

from servicos import android_apk_service as apk

_COLLECTION_BASE = apk.BASE_DIR
_COLLECTION_ASSETLINKS = apk.DEFAULT_ANDROID_ASSETLINKS_PATH
_COLLECTION_ENV = {
    name: os.getenv(name, "")
    for name in (
        "FOLHA_PONTO_ANDROID_ASSETLINKS_FILE",
        "FOLHA_PONTO_ANDROID_APK_PATH",
        "FOLHA_PONTO_ANDROID_APK_PATH_PONTO",
    )
}
_SYNTHETIC_FINGERPRINT = "AA:" * 31 + "BB"


def test_pinagem_pre_coleta_nao_aponta_para_origem(tmp_path):
    project = Path(__file__).resolve().parents[1]
    assert _COLLECTION_BASE.name.startswith("folha-pytest-")
    assert not _COLLECTION_BASE.is_relative_to(project)
    assert _COLLECTION_ASSETLINKS.is_relative_to(_COLLECTION_BASE)
    assert Path(_COLLECTION_ENV["FOLHA_PONTO_ANDROID_ASSETLINKS_FILE"]).is_relative_to(
        _COLLECTION_BASE
    )
    assert Path(_COLLECTION_ENV["FOLHA_PONTO_ANDROID_APK_PATH"]).is_relative_to(
        _COLLECTION_BASE
    )
    assert Path(_COLLECTION_ENV["FOLHA_PONTO_ANDROID_APK_PATH_PONTO"]).is_relative_to(
        _COLLECTION_BASE
    )

    # A fixture autouse troca os mesmos destinos para o tmp_path do teste.
    assert tmp_path == apk.BASE_DIR
    assert tmp_path / "config" / "android_assetlinks.json" == apk.DEFAULT_ANDROID_ASSETLINKS_PATH
    assert Path(apk.ANDROID_APK_DEFINITIONS["portal"]["fallback"]).is_relative_to(tmp_path)
    assert Path(apk.ANDROID_APK_DEFINITIONS["ponto"]["fallback"]).is_relative_to(tmp_path)


def test_apk_portal_vem_do_catalogo_sintetico(tmp_path):
    info = apk.android_apk_info("portal")
    path = Path(str(info["path_text"]))
    content = path.read_bytes()

    assert info["available"] is True
    assert info["exists"] is True
    assert info["is_file"] is True
    assert path.is_relative_to(tmp_path)
    assert path.parent == tmp_path / "runtime" / "apk"
    assert path.name == "Portal-do-Funcionario-9.9.9-interno.99.apk"
    assert info["version"] == "9.9.9-interno.99"
    assert info["version_code"] == 99
    assert info["size_bytes"] == len(content)
    assert content.startswith(b"PK\x03\x04")
    assert info["sha256"] == hashlib.sha256(content).hexdigest().upper()


def test_apk_ponto_usa_env_sintetico_e_nao_fallback_operacional(tmp_path):
    info = apk.android_apk_info("ponto")
    path = Path(str(info["path_text"]))

    assert info["available"] is True
    assert path.is_relative_to(tmp_path)
    assert path.name == "Kiosque-Fixo-9.9.9-interno.99.apk"
    assert info["version"] == "9.9.9-interno.99"
    assert info["version_code"] == 99
    assert info["package_id"] == "br.com.dgfolha.synthetic.ponto"
    assert info["responsavel"] == "synthetic-pytest"


def test_portal_mais_recente_e_escolhido_dentro_do_catalogo_tmp(tmp_path):
    newer = tmp_path / "runtime" / "apk" / "Portal-do-Funcionario-10.0.0-interno.100.apk"
    newer.write_bytes(b"PK\x03\x04synthetic-newer-portal")

    info = apk.android_apk_info("portal")
    path = Path(str(info["path_text"]))

    assert path == newer
    assert path.is_relative_to(tmp_path)
    assert info["version"] == "10.0.0-interno.100"
    assert info["version_code"] == 100


def test_assetlinks_padrao_e_sintetico_e_arquivo_ausente_nao_cai_na_origem(
    tmp_path, monkeypatch
):
    payload = apk.carregar_android_assetlinks()
    target = payload[0]["target"]

    assert target["package_name"] == "br.com.dgfolha.synthetic"
    assert target["sha256_cert_fingerprints"] == [_SYNTHETIC_FINGERPRINT]

    missing = tmp_path / "missing-assetlinks.json"
    monkeypatch.setenv("FOLHA_PONTO_ANDROID_ASSETLINKS_FILE", str(missing))
    with pytest.raises(FileNotFoundError):
        apk.carregar_android_assetlinks()


def test_assetlinks_invalido_e_recusado_sem_fallback(tmp_path, monkeypatch):
    invalid = tmp_path / "invalid-assetlinks.json"
    invalid.write_text("{}", encoding="utf-8")
    monkeypatch.setenv("FOLHA_PONTO_ANDROID_ASSETLINKS_FILE", str(invalid))

    with pytest.raises(ValueError, match="lista nao vazia"):
        apk.carregar_android_assetlinks()


def test_mime_estrito_e_limite_sao_aplicados_no_arquivo_sintetico(tmp_path, monkeypatch):
    invalid_apk = tmp_path / "runtime" / "apk" / "Kiosque-Fixo-2.0.0-interno.2.apk"
    invalid_apk.write_bytes(b"not-a-zip")
    monkeypatch.setenv("FOLHA_PONTO_ANDROID_APK_PATH_PONTO", str(invalid_apk))
    monkeypatch.setenv("FOLHA_PONTO_STRICT_APK_MIME", "1")

    info = apk.android_apk_info("ponto")
    assert info["available"] is False
    assert info["error"] == "mime_apk_invalido"
    assert info["sha256"] == ""

    monkeypatch.setenv("FOLHA_PONTO_STRICT_APK_MIME", "0")
    monkeypatch.setenv("FOLHA_PONTO_MAX_APK_BYTES", "1")
    limited = apk.android_apk_info("ponto")
    assert limited["available"] is False
    assert limited["error"] == "apk_excede_limite"
    assert limited["size_bytes"] == len(b"not-a-zip")


def test_monitoramento_e_busca_de_rollback_ficam_no_tmp(tmp_path):
    monitoring = importlib.import_module("servicos.monitoring_service")
    release = importlib.import_module("servicos.apk_release_service")

    snapshots = monitoring._android_apk_snapshots()
    assert snapshots
    assert all(Path(str(item["path"])).is_relative_to(tmp_path) for item in snapshots)
    assert all(item["exists"] is True for item in snapshots)

    published_dir = tmp_path / "published"
    published_dir.mkdir()
    dirs = release._apk_search_dirs(
        {
            "portal": {
                "path_text": str(published_dir / "Portal-do-Funcionario-1.0.0-interno.1.apk")
            }
        }
    )
    assert tmp_path == release.BASE_DIR
    assert dirs
    assert all(directory.is_relative_to(tmp_path) for directory in dirs)


def test_publicados_lista_os_dois_tipos_sem_sair_do_tmp(tmp_path):
    publicados = apk.android_apk_publicados()

    assert sorted(publicados) == ["ponto", "portal"]
    assert all(Path(str(info["path_text"])).is_relative_to(tmp_path) for info in publicados.values())
    assert all(info["available"] is True for info in publicados.values())


def test_serializacao_remove_path_absoluto_e_preserva_path_text(tmp_path):
    serialized = apk.serializar_android_apk_info(apk.android_apk_info("portal"))

    assert "path" not in serialized
    assert Path(str(serialized["path_text"])).is_relative_to(tmp_path)


def test_limite_invalido_usa_default_sem_quebrar(monkeypatch):
    monkeypatch.setenv("FOLHA_PONTO_MAX_APK_BYTES", "nao-e-numero")

    assert apk._max_apk_bytes() == apk.DEFAULT_MAX_APK_BYTES


def test_caminho_relativo_e_resolvido_dentro_do_base_sintetico(tmp_path, monkeypatch):
    relative = "runtime/apk/Portal-do-Funcionario-9.9.9-interno.99.apk"
    monkeypatch.setenv("FOLHA_PONTO_ANDROID_APK_PATH", relative)

    info = apk.android_apk_info("portal")

    assert Path(str(info["path_text"])) == tmp_path / relative
    assert info["available"] is True


def test_portal_configurado_fora_do_catalogo_tambem_e_candidato(tmp_path, monkeypatch):
    outside = tmp_path / "published" / "Portal-do-Funcionario-10.0.0-interno.100.apk"
    outside.parent.mkdir()
    outside.write_bytes(b"PK\x03\x04synthetic-published-portal")
    monkeypatch.setenv("FOLHA_PONTO_ANDROID_APK_PATH", str(outside))

    info = apk.android_apk_info("portal")

    assert Path(str(info["path_text"])) == outside
    assert info["sha256"]


def test_catalogo_sem_portal_retorna_fallback_configurado(tmp_path, monkeypatch):
    for candidate in (tmp_path / "runtime" / "apk").glob("Portal-do-Funcionario-*.apk"):
        candidate.unlink()
    missing = tmp_path / "ausente" / "Portal-do-Funcionario-9.9.9-interno.99.apk"
    monkeypatch.setenv("FOLHA_PONTO_ANDROID_APK_PATH", str(missing))
    fallback = Path(str(apk.ANDROID_APK_DEFINITIONS["portal"]["fallback"]))

    info = apk.android_apk_info("portal")

    assert Path(str(info["path_text"])) == fallback
    assert info["available"] is False
    assert info["exists"] is False


def test_arquivo_de_catalogo_fora_do_padrao_e_ignorado(tmp_path):
    invalid = tmp_path / "runtime" / "apk" / "Portal-do-Funcionario-alpha.apk"
    invalid.write_bytes(b"PK\x03\x04synthetic-invalid-name")

    info = apk.android_apk_info("portal")

    assert info["available"] is True
    assert Path(str(info["path_text"])).name == "Portal-do-Funcionario-9.9.9-interno.99.apk"


def test_tipo_de_apk_invalido_e_recusado():
    with pytest.raises(ValueError, match="Tipo de APK invalido"):
        apk.android_apk_info("desktop")


def test_assetlinks_com_fingerprints_nao_lista_e_recusado(tmp_path, monkeypatch):
    invalid = tmp_path / "invalid-fingerprints.json"
    invalid.write_text(
        '[{"target": {"namespace": "android_app", "package_name": "x", '
        '"sha256_cert_fingerprints": "AA:BB"}}]',
        encoding="utf-8",
    )
    monkeypatch.setenv("FOLHA_PONTO_ANDROID_ASSETLINKS_FILE", str(invalid))

    with pytest.raises(ValueError, match="Configuracao Android Asset Links invalida"):
        apk.carregar_android_assetlinks()


@pytest.mark.parametrize(
    "target",
    [
        {
            "namespace": "outro",
            "package_name": "br.com.dgfolha.synthetic",
            "sha256_cert_fingerprints": [_SYNTHETIC_FINGERPRINT],
        },
        {
            "namespace": "android_app",
            "package_name": "",
            "sha256_cert_fingerprints": [_SYNTHETIC_FINGERPRINT],
        },
        {
            "namespace": "android_app",
            "package_name": "br.com.dgfolha.synthetic",
            "sha256_cert_fingerprints": ["nao-e-fingerprint"],
        },
    ],
    ids=["namespace", "pacote-vazio", "fingerprint-invalido"],
)
def test_assetlinks_com_target_invalido_e_recusado(tmp_path, monkeypatch, target):
    invalid = tmp_path / "invalid-target.json"
    invalid.write_text(json.dumps([{"target": target}]), encoding="utf-8")
    monkeypatch.setenv("FOLHA_PONTO_ANDROID_ASSETLINKS_FILE", str(invalid))

    with pytest.raises(ValueError, match="Configuracao Android Asset Links invalida"):
        apk.carregar_android_assetlinks()


def test_version_code_invalido_de_ponto_usa_default(tmp_path, monkeypatch):
    monkeypatch.setenv("FOLHA_PONTO_ANDROID_APK_VERSION_CODE_PONTO", "nao-e-numero")

    info = apk.android_apk_info("ponto")

    assert info["available"] is True
    assert info["version_code"] == 31


def test_apk_ausente_retorna_info_sem_erro(tmp_path, monkeypatch):
    missing = tmp_path / "sumido" / "Kiosque-Fixo-9.9.9-interno.99.apk"
    monkeypatch.setenv("FOLHA_PONTO_ANDROID_APK_PATH_PONTO", str(missing))

    info = apk.android_apk_info("ponto")

    assert info["available"] is False
    assert info["exists"] is False
    assert info["is_file"] is False
    assert "error" not in info


def test_apk_ilegivel_com_mime_estrito_nao_quebra(tmp_path, monkeypatch):
    target = tmp_path / "runtime" / "apk" / "Kiosque-Fixo-9.9.8-interno.98.apk"
    target.write_bytes(b"PK\x03\x04synthetic-unreadable")
    monkeypatch.setattr(apk, "_apk_mime_is_valid", lambda _path: False)
    monkeypatch.setenv("FOLHA_PONTO_ANDROID_APK_PATH_PONTO", str(target))
    monkeypatch.setenv("FOLHA_PONTO_STRICT_APK_MIME", "1")

    info = apk.android_apk_info("ponto")

    assert info["available"] is False
    assert info["error"] == "mime_apk_invalido"
    assert info["sha256"] == ""


def test_apk_ilegivel_sem_mime_estrito_nao_quebra(tmp_path, monkeypatch):
    target = tmp_path / "runtime" / "apk" / "Kiosque-Fixo-9.9.7-interno.97.apk"
    target.write_bytes(b"PK\x03\x04synthetic-unreadable-hash")
    original_open = Path.open

    def unreadable(self, *args, **kwargs):
        if self == target:
            raise OSError("apk ilegivel sintetico")
        return original_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", unreadable)
    monkeypatch.setenv("FOLHA_PONTO_ANDROID_APK_PATH_PONTO", str(target))
    monkeypatch.setenv("FOLHA_PONTO_STRICT_APK_MIME", "0")

    info = apk.android_apk_info("ponto")

    assert info["available"] is False
    assert info["exists"] is False
    assert info["sha256"] == ""
    assert "error" not in info


def test_erro_de_stat_simulado_nao_quebra(tmp_path, monkeypatch):
    # Deterministico em Python 3.12 (CI) e 3.14 (local): is_file e fixado
    # para nao depender da implementacao interna (em 3.12.16 o is_file
    # propaga OSError do stat; em 3.14 ele usa os.stat direto), e o stat
    # explicito de android_apk_info e o primeiro a falhar (ramo except OSError).
    target = tmp_path / "runtime" / "apk" / "Kiosque-Fixo-9.9.6-interno.96.apk"
    target.write_bytes(b"PK\x03\x04synthetic-stat-race")
    original_stat = Path.stat
    calls = {"target": 0}

    monkeypatch.setattr(Path, "is_file", lambda self: True)

    def flaky_stat(path, *args, **kwargs):
        if path == target:
            calls["target"] += 1
            raise OSError("corrida de stat simulada")
        return original_stat(path, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", flaky_stat)
    monkeypatch.setenv("FOLHA_PONTO_ANDROID_APK_PATH_PONTO", str(target))

    info = apk.android_apk_info("ponto")

    assert calls["target"] >= 1
    assert info["available"] is False
    assert info["exists"] is False


def test_erro_de_leitura_simulado_nao_quebra(tmp_path, monkeypatch):
    # Cobre o except OSError do _cached_apk_sha256 (leitura do APK falha
    # depois de stat OK) nos dois Pythons suportados.
    target = tmp_path / "runtime" / "apk" / "Kiosque-Fixo-9.9.6-interno.96.apk"
    target.write_bytes(b"PK\x03\x04synthetic-open-race")
    original_open = Path.open
    calls = {"open": 0}

    def unreadable(self, *args, **kwargs):
        if self == target:
            calls["open"] += 1
            raise OSError("corrida de leitura simulada")
        return original_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", unreadable)
    monkeypatch.setenv("FOLHA_PONTO_ANDROID_APK_PATH_PONTO", str(target))

    info = apk.android_apk_info("ponto")

    assert calls["open"] >= 1
    assert info["available"] is False
    assert info["exists"] is False
