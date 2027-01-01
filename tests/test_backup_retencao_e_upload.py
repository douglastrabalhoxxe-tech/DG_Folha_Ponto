"""Testes da retencao curta de backups e da restauracao por arquivo escolhido.

Tudo em dados sinteticos: bancos SQLite criados em tmp_path, pacotes de full
backup gerados com chave de teste e BASE_DIR das rotas redirecionado para a
pasta temporaria. Nenhum arquivo operacional e' lido ou modificado.
"""
from __future__ import annotations

import base64
import io
import os
import re
import sqlite3
import sys
import time
from pathlib import Path

import pytest

from tests._partes import trocar_nas_partes

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import rotas.config_rotas as config_rotas  # noqa: E402
import servicos.backup_service as backup_service  # noqa: E402
from scripts import full_backup_package as full_pkg  # noqa: E402

TEST_FULL_KEY = base64.urlsafe_b64encode(b"k" * 32).decode()


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def _mk_backup_file(directory: Path, name: str, mtime: float) -> Path:
    path = directory / name
    path.write_bytes(b"sqlite-sintetico")
    os.utime(path, (mtime, mtime))
    return path


def _new_sqlite(path: Path) -> Path:
    """Banco minimo valido com as tabelas exigidas pelo restore."""
    conn = sqlite3.connect(path)
    try:
        for table in ("usuarios", "funcionarios", "registros_ponto", "auditoria_log"):
            conn.execute(
                f"CREATE TABLE IF NOT EXISTS {table} (id INTEGER PRIMARY KEY, valor TEXT)"
            )
        # Insere o marcador apenas no banco minimo criado por este helper;
        # quando a tabela ja existe (schema real do init_db), nao ha 'valor'.
        colunas = {row[1] for row in conn.execute("PRAGMA table_info(usuarios)")}
        if "valor" in colunas:
            conn.execute("INSERT INTO usuarios(valor) VALUES ('sintetico')")
        conn.commit()
    finally:
        conn.close()
    return path


def _new_full_base(root: Path) -> Path:
    base = root / "sistema"
    (base / "dados").mkdir(parents=True)
    (base / "runtime").mkdir()
    (base / ".env").write_text("FOLHA_PONTO_SECRET=original\n", encoding="utf-8")
    (base / "app.py").write_text("# versao original\n", encoding="utf-8")
    conn = sqlite3.connect(base / "dados" / "folha_ponto.db")
    conn.execute("CREATE TABLE marcador (valor TEXT)")
    conn.execute("INSERT INTO marcador VALUES ('estado-original')")
    conn.commit()
    conn.close()
    return base


@pytest.fixture
def admin_client(base_sintetica):
    """App de teste com admin autenticado de verdade e CSRF valido.

    O banco ativo fica DENTRO do BASE_DIR sintetico (base_sintetica), para que
    a regra active_db_is_default seja verdadeira e o pacote completo possa ser
    gerado sem tocar arquivos de producao.
    """
    from app import create_app
    from nucleo.database import get_conn, init_db, set_db_path_for_testing
    from nucleo.security_integrity import sign_user

    (base_sintetica / "dados").mkdir(exist_ok=True)
    set_db_path_for_testing(str(base_sintetica / "dados" / "folha_ponto.db"))
    init_db()
    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    with app.app_context(), get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0])
        sign_user(conn, uid)
        conn.commit()

    client = app.test_client()
    page = client.get("/login").get_data(as_text=True)
    token = re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)
    client.post(
        "/login",
        data={
            "username": "admin",
            "password": os.environ.get("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", os.environ["FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD"]),
            "csrf_token": token,
        },
        headers={"Referer": "https://localhost/login"},
    )
    page = client.get("/configuracoes").get_data(as_text=True)
    match = re.search(r'name="csrf_token" value="([^"]+)"', page)
    headers = {
        "X-CSRFToken": match.group(1) if match else token,
        "Referer": "https://localhost/configuracoes",
    }
    return app, client, headers


@pytest.fixture
def base_sintetica(tmp_path, monkeypatch):
    base = tmp_path / "base_rotas"
    (base / "runtime").mkdir(parents=True)
    trocar_nas_partes(monkeypatch, config_rotas, "BASE_DIR", base)
    monkeypatch.setenv("FOLHA_PONTO_HOME", str(base))
    return base


# ---------------------------------------------------------------------------
# retencao
# ---------------------------------------------------------------------------
def test_clean_old_backups_limita_quantidade_e_idade(tmp_path, monkeypatch):
    monkeypatch.setattr(backup_service, "_current_backup_dir", lambda: str(tmp_path))
    agora = time.time()
    nomes = []
    for indice in range(5):
        nome = f"backup_folha_2026010{indice}_000000.db"
        nomes.append(nome)
        _mk_backup_file(tmp_path, nome, agora - indice * 3600)
        _mk_backup_file(tmp_path, f"{nome}.manifest.json", agora - indice * 3600)
    # Um arquivo muito antigo, mesmo estando entre os 3 mais novos nao poderia ficar
    antigo = "backup_folha_20200101_000000.db"
    _mk_backup_file(tmp_path, antigo, agora - 40 * 86400)

    removidos = backup_service.clean_old_backups(days=3, keep=3)

    restantes = sorted(p.name for p in tmp_path.glob("backup_*.db"))
    assert len(restantes) == 3
    assert restantes == sorted(nomes[:3])
    assert antigo in removidos
    assert not (tmp_path / f"{nomes[4]}.manifest.json").exists()
    # Manifesto dos preservados continua
    assert (tmp_path / f"{nomes[0]}.manifest.json").exists()


def test_clean_old_backups_nunca_apaga_o_ultimo(tmp_path, monkeypatch):
    monkeypatch.setattr(backup_service, "_current_backup_dir", lambda: str(tmp_path))
    unico = _mk_backup_file(tmp_path, "backup_folha_20200101_000000.db", time.time() - 90 * 86400)
    # Na politica do agendamento, a copia mais recente sobrevive mesmo vencida.
    backup_service.clean_old_backups(days=1, keep=1, preserve_latest=True)
    assert unico.exists()
    # Sem a protecao (comportamento historico da funcao), ela sai por idade.
    backup_service.clean_old_backups(days=1, keep=1)
    assert not unico.exists()


def test_enforce_retention_full_backup(tmp_path, monkeypatch):
    monkeypatch.setattr(full_pkg, "FULL_BACKUP_RETENTION_COUNT", 3)
    monkeypatch.setattr(full_pkg, "FULL_BACKUP_RETENTION_DAYS", 3)
    agora = time.time()
    for indice in range(5):
        _mk_backup_file(
            tmp_path,
            f"backup_sistema_2026010{indice}_000000_x.tar.gz.aesgcm",
            agora - indice * 3600,
        )
    # Arquivo enviado pelo operador nao tem o prefixo padrao e deve ficar
    enviado = _mk_backup_file(tmp_path, "2026_manual.tar.gz.aesgcm", agora - 50 * 86400)

    removidos = full_pkg.enforce_retention(tmp_path)

    restantes = list(tmp_path.glob("backup_sistema_*.tar.gz.aesgcm"))
    assert len(restantes) == 3
    assert len(removidos) == 2
    assert enviado.exists()
    assert full_pkg.enforce_retention(tmp_path / "inexistente") == []


# ---------------------------------------------------------------------------
# registro de backup externo
# ---------------------------------------------------------------------------
def test_register_external_backup_emite_manifesto(tmp_path):
    banco = _new_sqlite(tmp_path / "externo.db")
    resultado = backup_service.register_external_backup(str(banco))
    assert resultado["validation"]["ok"] is True
    manifesto = backup_service.validate_backup_manifest(str(banco))
    assert manifesto["filename"] == "externo.db"
    assert manifesto["sha256"]


def test_register_external_backup_rejeita_arquivo_invalido(tmp_path):
    invalido = tmp_path / "externo.db"
    invalido.write_text("isso nao e sqlite", encoding="utf-8")
    with pytest.raises(sqlite3.DatabaseError):
        backup_service.register_external_backup(str(invalido))


# ---------------------------------------------------------------------------
# fluxo de restauracao preparada (staging -> apply/discard)
# ---------------------------------------------------------------------------
def test_stage_apply_restore_preserva_codigo_e_cria_safety(tmp_path, monkeypatch):
    monkeypatch.setenv("FOLHA_PONTO_FULL_BACKUP_KEY", TEST_FULL_KEY)
    base = _new_full_base(tmp_path)
    pacote = full_pkg.create(base, base / "runtime" / "full_backups")

    conn = sqlite3.connect(base / "dados" / "folha_ponto.db")
    conn.execute("UPDATE marcador SET valor='estado-modificado'")
    conn.commit()
    conn.close()
    (base / ".env").write_text("FOLHA_PONTO_SECRET=modificado\n", encoding="utf-8")
    (base / "app.py").write_text("# versao modificada\n", encoding="utf-8")

    pendente = full_pkg.stage_restore(pacote, base)
    info = full_pkg.pending_restore_info(base)
    assert pendente.is_dir()
    assert info is not None and info["env"] is True
    assert "dados/folha_ponto.db" in info["databases"]

    safety = full_pkg.apply_pending_restore(base)
    assert safety is not None and safety.is_dir()
    conn = sqlite3.connect(base / "dados" / "folha_ponto.db")
    valor = conn.execute("SELECT valor FROM marcador").fetchone()[0]
    conn.close()
    assert valor == "estado-original"
    assert (base / ".env").read_text(encoding="utf-8") == "FOLHA_PONTO_SECRET=original\n"
    # codigo NAO volta no tempo
    assert (base / "app.py").read_text(encoding="utf-8") == "# versao modificada\n"
    assert full_pkg.pending_restore_info(base) is None
    assert full_pkg.apply_pending_restore(base) is None


@pytest.mark.parametrize("onde", ["ambiente", "env", "padrao"])
def test_pacote_completo_leva_e_devolve_anexos(tmp_path, monkeypatch, onde):
    monkeypatch.setenv("FOLHA_PONTO_FULL_BACKUP_KEY", TEST_FULL_KEY)
    monkeypatch.delenv("FOLHA_PONTO_DOCUMENTACAO_DIR", raising=False)
    monkeypatch.delenv("FOLHA_PONTO_BRANDING_DIR", raising=False)
    base = _new_full_base(tmp_path)
    anexos = base / "documentação" if onde == "padrao" else tmp_path / "fora" / "anexos"
    if onde == "ambiente":
        monkeypatch.setenv("FOLHA_PONTO_DOCUMENTACAO_DIR", str(anexos))
    elif onde == "env":
        with (base / ".env").open("a", encoding="utf-8") as env:
            env.write(f'# comentario\nFOLHA_PONTO_DOCUMENTACAO_DIR="{anexos}"\n')
    logo = base / "branding" / "logo.png"
    atestado = anexos / "Ana_1" / "atestado.pdf"
    for arquivo in (logo, atestado):
        arquivo.parent.mkdir(parents=True)
        arquivo.write_bytes(b"original")
    pacote = full_pkg.create(base, base / "runtime" / "full_backups")

    atestado.write_bytes(b"alterado")
    novo = atestado.with_name("depois-da-copia.pdf")
    novo.write_bytes(b"novo")
    logo.unlink()
    logo.parent.rmdir()
    full_pkg.stage_restore(pacote, base)
    safety = full_pkg.apply_pending_restore(base)
    assert atestado.read_bytes() == b"original"
    assert novo.read_bytes() == b"novo"
    assert logo.read_bytes() == b"original"
    assert (safety / "documentação" / "Ana_1" / "atestado.pdf").read_bytes() == b"alterado"


def test_pacote_completo_recusa_quando_os_anexos_sumiram(tmp_path, monkeypatch):
    monkeypatch.setenv("FOLHA_PONTO_FULL_BACKUP_KEY", TEST_FULL_KEY)
    monkeypatch.setenv("FOLHA_PONTO_DOCUMENTACAO_DIR", str(tmp_path / "sumiu"))
    base = _new_full_base(tmp_path)
    (base / ".env").unlink()
    saida = tmp_path / "copias"
    with sqlite3.connect(base / "dados" / "folha_ponto.db") as conn:
        conn.execute("CREATE TABLE documentos_solicitados (arquivo TEXT)")
        conn.execute("INSERT INTO documentos_solicitados VALUES ('')")
    assert full_pkg.create(base, saida).is_file()
    with sqlite3.connect(base / "dados" / "folha_ponto.db") as conn:
        conn.execute("INSERT INTO documentos_solicitados VALUES ('documentos_rh/1/a.pdf')")
    with pytest.raises(RuntimeError, match="anexos"):
        full_pkg.create(base, saida)
    assert len(list(saida.iterdir())) == 1


def test_discard_pending_restore(tmp_path, monkeypatch):
    monkeypatch.setenv("FOLHA_PONTO_FULL_BACKUP_KEY", TEST_FULL_KEY)
    base = _new_full_base(tmp_path)
    assert full_pkg.discard_pending_restore(base) is False
    pacote = full_pkg.create(base, base / "runtime" / "full_backups")
    full_pkg.stage_restore(pacote, base)
    assert full_pkg.pending_restore_info(base) is not None
    assert full_pkg.discard_pending_restore(base) is True
    assert full_pkg.pending_restore_info(base) is None


# ---------------------------------------------------------------------------
# rotas: upload, download, cancelamento e reinicio
# ---------------------------------------------------------------------------
def test_upload_db_multipart_lista_e_download(admin_client, base_sintetica, tmp_path):
    _, client, headers = admin_client
    banco = _new_sqlite(tmp_path / "manual.db")
    resposta = client.post(
        "/api/v1/configuracao/backup/upload",
        data={"file": (io.BytesIO(banco.read_bytes()), "manual.db")},
        headers=headers,
        content_type="multipart/form-data",
    )
    assert resposta.status_code == 200, resposta.get_data(as_text=True)
    nome = resposta.get_json()["data"]["filename"]
    assert nome.endswith("manual.db")

    lista = client.get("/api/v1/configuracao/backups").get_json()["data"]
    assert any(item.get("uploaded") and item["filename"] == nome for item in lista)

    download = client.get(f"/api/v1/configuracao/backups/{nome}/download")
    assert download.status_code == 200
    assert len(download.data) == banco.stat().st_size


def test_upload_db_recusa_formato_e_conteudo(admin_client, base_sintetica):
    _, client, headers = admin_client
    resposta = client.post(
        "/api/v1/configuracao/backup/upload",
        data={"file": (io.BytesIO(b"texto"), "notas.txt")},
        headers=headers,
        content_type="multipart/form-data",
    )
    assert resposta.status_code == 400
    assert resposta.get_json()["error"]["code"] == "backup_upload_invalid"

    resposta = client.post(
        "/api/v1/configuracao/backup/upload",
        data={"file": (io.BytesIO(b"nao e sqlite"), "manual.db")},
        headers=headers,
        content_type="multipart/form-data",
    )
    assert resposta.status_code == 400
    assert resposta.get_json()["error"]["code"] == "backup_upload_rejected"


def test_upload_sem_arquivo_e_caminho_inexistente(admin_client, base_sintetica):
    _, client, headers = admin_client
    resposta = client.post("/api/v1/configuracao/backup/upload", data={}, headers=headers)
    assert resposta.status_code == 400

    resposta = client.post(
        "/api/v1/configuracao/full-backup/upload",
        data={"server_path": str(base_sintetica / "nao_existe.aesgcm")},
        headers=headers,
    )
    assert resposta.status_code == 400
    assert resposta.get_json()["error"]["code"] == "full_backup_upload_invalid"


def test_upload_full_valida_magic_e_aparece_na_lista(admin_client, base_sintetica):
    _, client, headers = admin_client
    pacote = b"FPFULL1\0" + b"0" * 64
    resposta = client.post(
        "/api/v1/configuracao/full-backup/upload",
        data={"file": (io.BytesIO(pacote), "pacote.tar.gz.aesgcm")},
        headers=headers,
        content_type="multipart/form-data",
    )
    assert resposta.status_code == 200
    nome = resposta.get_json()["data"]["filename"]

    lista = client.get("/api/v1/configuracao/full-backup/list").get_json()
    assert any(item.get("uploaded") and item["filename"] == nome for item in lista["data"])
    assert lista["meta"]["pending"] is None

    download = client.get(f"/api/v1/configuracao/full-backup/download/{nome}")
    assert download.status_code == 200

    resposta = client.post(
        "/api/v1/configuracao/full-backup/upload",
        data={"file": (io.BytesIO(b"lixo"), "pacote.tar.gz.aesgcm")},
        headers=headers,
        content_type="multipart/form-data",
    )
    assert resposta.status_code == 400
    assert resposta.get_json()["error"]["code"] == "full_backup_upload_rejected"


def test_restore_full_com_arquivo_enviado_prepara_e_cancela(
    admin_client, base_sintetica, tmp_path, monkeypatch
):
    monkeypatch.setenv("FOLHA_PONTO_FULL_BACKUP_KEY", TEST_FULL_KEY)
    _, client, headers = admin_client
    origem = _new_full_base(tmp_path / "origem")
    pacote = full_pkg.create(origem, origem / "runtime" / "full_backups")

    enviado = client.post(
        "/api/v1/configuracao/full-backup/upload",
        data={"server_path": str(pacote)},
        headers=headers,
    )
    assert enviado.status_code == 200
    nome = enviado.get_json()["data"]["filename"]

    resposta = client.post(
        "/api/v1/configuracao/full-backup/restore", json={"filename": nome}, headers=headers
    )
    assert resposta.status_code == 200, resposta.get_data(as_text=True)
    assert resposta.get_json()["data"]["pending"]

    lista = client.get("/api/v1/configuracao/full-backup/list").get_json()
    assert lista["meta"]["pending"] is not None

    cancel = client.post("/api/v1/configuracao/full-backup/restore/cancel", headers=headers)
    assert cancel.status_code == 200
    assert cancel.get_json()["data"]["discarded"] is True
    # segunda chamada: nada pendente
    cancel = client.post("/api/v1/configuracao/full-backup/restore/cancel", headers=headers)
    assert cancel.get_json()["data"]["discarded"] is False


def test_restore_full_pacote_inexistente_404(admin_client, base_sintetica):
    _, client, headers = admin_client
    resposta = client.post(
        "/api/v1/configuracao/full-backup/restore",
        json={"filename": "backup_sistema_inexistente.tar.gz.aesgcm"},
        headers=headers,
    )
    assert resposta.status_code == 404


def test_reinicio_servico_registra_flag(admin_client, base_sintetica):
    _, client, headers = admin_client
    resposta = client.post("/api/v1/configuracao/servico/reiniciar", headers=headers)
    assert resposta.status_code == 200
    assert (base_sintetica / "runtime" / "restart_requested").is_file()


def test_clean_old_backups_stat_com_erro_nao_interrompe(tmp_path, monkeypatch):
    monkeypatch.setattr(backup_service, "_current_backup_dir", lambda: str(tmp_path))
    alvo = _mk_backup_file(tmp_path, "backup_folha_20260101_000000.db", time.time())
    original = os.stat

    def _stat(path, *args, **kwargs):
        if str(path) == str(alvo):
            raise OSError("arquivo travado")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(backup_service.os, "stat", _stat)
    assert backup_service.clean_old_backups(days=3, keep=3) == []


def test_job_backup_generate_com_retencao_e_full(tmp_path, monkeypatch):
    """Executa o handler real de backup.generate sobre base sintetica."""
    from app import create_app
    from nucleo.database import init_db, set_db_path_for_testing
    from servicos import jobs_service as js

    base = tmp_path / "base_job"
    (base / "dados").mkdir(parents=True)
    (base / "runtime").mkdir()
    monkeypatch.setattr(js, "BASE_DIR", base)
    monkeypatch.setenv("FOLHA_PONTO_HOME", str(base))
    monkeypatch.setenv("FOLHA_PONTO_BACKUP_DIR", str(tmp_path / "backups"))
    monkeypatch.setenv("FOLHA_PONTO_FULL_BACKUP_KEY", TEST_FULL_KEY)

    # O banco ativo fica DENTRO da base sintetica: e' o cenario em que o
    # pacote completo pode ser gerado sem tocar arquivos de producao.
    set_db_path_for_testing(str(base / "dados" / "folha_ponto.db"))
    init_db()
    app = create_app({"TESTING": True})

    with app.app_context():
        svc = js.JobsService()
        # retention_days invalido cai no padrao de 3 dias
        resultado = svc._execute_job("backup.generate", {"retention_days": "abc"})
        assert resultado["backup_file"]
        pacotes = list((base / "dados" / "full_backups").glob("backup_sistema_*.aesgcm"))
        assert pacotes, "full backup deveria ter sido gerado"

        # Sem a chave do pacote, a falha e' registrada sem derrubar o job
        monkeypatch.delenv("FOLHA_PONTO_FULL_BACKUP_KEY")
        resultado = svc._execute_job("backup.generate", {"retention_days": 1})
        assert resultado["backup_file"]


def test_store_restore_file_validacoes(tmp_path, monkeypatch):
    base = tmp_path / "base"
    (base / "runtime").mkdir(parents=True)
    trocar_nas_partes(monkeypatch, config_rotas, "BASE_DIR", base)

    class _SemNome:
        filename = ""

        def save(self, target):
            raise AssertionError("nao deveria salvar")

    with pytest.raises(ValueError, match="Selecione um arquivo"):
        config_rotas._store_restore_file(_SemNome(), config_rotas.DB_BACKUP_SUFFIXES)
    with pytest.raises(ValueError, match="Informe o caminho"):
        config_rotas._store_restore_file("   ", config_rotas.DB_BACKUP_SUFFIXES)
    with pytest.raises(ValueError, match="nao encontrado"):
        config_rotas._store_restore_file(
            str(tmp_path / "ausente.db"), config_rotas.DB_BACKUP_SUFFIXES
        )
    origem = tmp_path / "origem.txt"
    origem.write_text("x", encoding="utf-8")
    with pytest.raises(ValueError, match="Formato nao aceito"):
        config_rotas._store_restore_file(str(origem), config_rotas.DB_BACKUP_SUFFIXES)


def test_upload_e_acoes_exigem_permissao(base_sintetica):
    """Usuario comum (sem config.manage) nao envia nem restaura backups."""
    import test_config_rotas_cobertura as helpers

    _, client = helpers._padrao_web()
    headers = {"Referer": "https://localhost/conta/seguranca"}
    for url in (
        "/api/v1/configuracao/backup/upload",
        "/api/v1/configuracao/full-backup/upload",
        "/api/v1/configuracao/full-backup/restore/cancel",
        "/api/v1/configuracao/servico/reiniciar",
    ):
        resposta = client.post(url, data={}, headers=headers)
        assert resposta.status_code == 403, (
            url,
            resposta.status_code,
            resposta.get_data(as_text=True)[:300],
        )


def test_rotas_legadas_full_backup(admin_client, base_sintetica, monkeypatch):
    """Cobre as respostas nao-v1 (jsonify) mantidas para clientes antigos."""
    monkeypatch.setenv("FOLHA_PONTO_FULL_BACKUP_KEY", TEST_FULL_KEY)
    _, client, headers = admin_client
    (base_sintetica / "dados").mkdir(exist_ok=True)
    _new_sqlite(base_sintetica / "dados" / "folha_ponto.db")

    criado = client.post("/api/full_backup/create", headers=headers)
    assert criado.status_code == 200, criado.get_data(as_text=True)
    nome = criado.get_json()["filename"]

    listagem = client.get("/api/full_backup/list")
    assert listagem.status_code == 200
    assert any(item["filename"] == nome for item in listagem.get_json())

    restaurar = client.post("/api/full_backup/restore", json={"filename": nome}, headers=headers)
    assert restaurar.status_code == 200, restaurar.get_data(as_text=True)
    assert restaurar.get_json()["ok"] is True

    ausente = client.post(
        "/api/full_backup/restore", json={"filename": "nao.aesgcm"}, headers=headers
    )
    assert ausente.status_code == 404
    sem_nome = client.post("/api/full_backup/restore", json={}, headers=headers)
    assert sem_nome.status_code == 400


def test_resolvedores_caminho_fora_da_raiz(tmp_path, monkeypatch):
    base = tmp_path / "base"
    upload = base / "runtime" / "restore_upload"
    upload.mkdir(parents=True)
    trocar_nas_partes(monkeypatch, config_rotas, "BASE_DIR", base)
    (upload / "x.db").write_bytes(b"x")
    (upload / "x.tar.gz.aesgcm").write_bytes(b"x")

    # "." nao e' um basename valido (Path('.').name == '')
    assert config_rotas._resolve_uploaded_backup(".") is None

    original = Path.relative_to

    def _fora(self, other):
        if self.name in {"x.db", "x.tar.gz.aesgcm"}:
            raise ValueError("resolvido fora da raiz (ex.: symlink)")
        return original(self, other)

    monkeypatch.setattr(Path, "relative_to", _fora)
    assert config_rotas._resolve_uploaded_backup("x.db") is None
    # Pacote na pasta oficial: o resolvedor de uploads nao intercepta e o
    # relative_to da pasta de full backups tambem precisa falhar em seguranca.
    oficial = base / "dados" / "full_backups"
    oficial.mkdir(parents=True, exist_ok=True)
    (oficial / "x.tar.gz.aesgcm").write_bytes(b"x")
    assert config_rotas._resolve_full_backup_package("x.tar.gz.aesgcm") is None


def test_permissoes_nas_demais_rotas_de_full_backup(base_sintetica):
    import test_config_rotas_cobertura as helpers

    _, client = helpers._padrao_web()
    headers = {"Referer": "https://localhost/conta/seguranca"}
    for url in (
        "/api/v1/configuracao/full-backup/create",
        "/api/v1/configuracao/full-backup/restore",
    ):
        assert client.post(url, json={}, headers=headers).status_code == 403
    for url in (
        "/api/v1/configuracao/full-backup/list",
        "/api/v1/configuracao/full-backup/download/x.aesgcm",
    ):
        assert client.get(url, headers=headers).status_code == 403


def test_create_full_backup_v1_e_erros(admin_client, base_sintetica, monkeypatch):
    monkeypatch.setenv("FOLHA_PONTO_FULL_BACKUP_KEY", TEST_FULL_KEY)
    _, client, headers = admin_client
    (base_sintetica / "dados").mkdir(exist_ok=True)
    _new_sqlite(base_sintetica / "dados" / "folha_ponto.db")

    criado = client.post("/api/v1/configuracao/full-backup/create", headers=headers)
    assert criado.status_code == 200
    assert criado.get_json()["data"]["filename"]

    def _runtime_error(*args, **kwargs):
        raise RuntimeError("chave ausente")

    trocar_nas_partes(monkeypatch, config_rotas, "full_backup_create", _runtime_error)
    assert client.post("/api/v1/configuracao/full-backup/create", headers=headers).status_code == 500
    assert client.post("/api/full_backup/create", headers=headers).status_code == 500

    def _erro_generico(*args, **kwargs):
        raise ValueError("falha inesperada")

    trocar_nas_partes(monkeypatch, config_rotas, "full_backup_create", _erro_generico)
    assert client.post("/api/v1/configuracao/full-backup/create", headers=headers).status_code == 500
    assert client.post("/api/full_backup/create", headers=headers).status_code == 500


def test_restore_validacoes_e_falhas(admin_client, base_sintetica, monkeypatch):
    _, client, headers = admin_client
    # filename obrigatorio na v1
    resposta = client.post("/api/v1/configuracao/full-backup/restore", json={}, headers=headers)
    assert resposta.status_code == 400
    assert resposta.get_json()["error"]["code"] == "filename_required"

    # download inexistente (v1 e legado)
    assert client.get("/api/v1/configuracao/full-backup/download/nao.aesgcm").status_code == 404
    assert client.get("/api/full_backup/download/nao.aesgcm").status_code == 404

    def _destino_existe(*args, **kwargs):
        raise FileExistsError("destino ja existe")

    trocar_nas_partes(monkeypatch, config_rotas, "full_backup_stage_restore", _destino_existe)
    pacote = {"filename": "backup_sistema_x.tar.gz.aesgcm"}
    pasta = base_sintetica / "dados" / "full_backups"
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / pacote["filename"]).write_bytes(b"x")
    assert client.post(
        "/api/v1/configuracao/full-backup/restore", json=pacote, headers=headers
    ).status_code == 400
    assert client.post("/api/full_backup/restore", json=pacote, headers=headers).status_code == 400

    def _falha_geral(*args, **kwargs):
        raise RuntimeError("pacote corrompido")

    trocar_nas_partes(monkeypatch, config_rotas, "full_backup_stage_restore", _falha_geral)
    assert client.post(
        "/api/v1/configuracao/full-backup/restore", json=pacote, headers=headers
    ).status_code == 500
    assert client.post("/api/full_backup/restore", json=pacote, headers=headers).status_code == 500


def test_upload_full_via_json_server_path(admin_client, base_sintetica, tmp_path, monkeypatch):
    _, client, headers = admin_client
    pacote = tmp_path / "manual.tar.gz.aesgcm"
    pacote.write_bytes(b"FPFULL1\0" + b"1" * 32)
    # SA-04: fora das raizes aprovadas o caminho e recusado sem ser ecoado.
    monkeypatch.setenv("FOLHA_PONTO_ALLOWED_PATH_ROOTS", str(base_sintetica))
    resposta = client.post(
        "/api/v1/configuracao/full-backup/upload",
        json={"server_path": str(pacote)},
        headers=headers,
    )
    assert resposta.status_code == 400
    erro = resposta.get_json()["error"]
    assert erro["code"] == "full_backup_upload_invalid"
    assert str(tmp_path) not in erro["message"]
    monkeypatch.setenv("FOLHA_PONTO_ALLOWED_PATH_ROOTS", str(tmp_path))
    resposta = client.post(
        "/api/v1/configuracao/full-backup/upload",
        json={"server_path": str(pacote)},
        headers=headers,
    )
    assert resposta.status_code == 200


def test_cancel_com_erro_de_io(admin_client, base_sintetica, monkeypatch):
    _, client, headers = admin_client

    def _falha(*args, **kwargs):
        raise OSError("sem permissao para remover")

    trocar_nas_partes(monkeypatch, config_rotas, "full_backup_discard_pending", _falha)
    resposta = client.post("/api/v1/configuracao/full-backup/restore/cancel", headers=headers)
    assert resposta.status_code == 500
    assert resposta.get_json()["error"]["code"] == "full_backup_cancel_failed"


def test_reinicio_com_erro_de_io(admin_client, base_sintetica):
    _, client, headers = admin_client
    # runtime como ARQUIVO faz o mkdir falhar com OSError de verdade
    (base_sintetica / "runtime").rmdir()
    (base_sintetica / "runtime").write_text("ocupado", encoding="utf-8")
    resposta = client.post("/api/v1/configuracao/servico/reiniciar", headers=headers)
    assert resposta.status_code == 500
    assert resposta.get_json()["error"]["code"] == "reinicio_falhou"


def test_full_backup_dir_migra_pacotes_legados(tmp_path, monkeypatch):
    base = tmp_path / "base"
    legado = base / "runtime" / "full_backups"
    legado.mkdir(parents=True)
    antigo = legado / "backup_sistema_20260101_000000_x.tar.gz.aesgcm"
    antigo.write_bytes(b"pacote-antigo")
    trocar_nas_partes(monkeypatch, config_rotas, "BASE_DIR", base)
    monkeypatch.setenv("FOLHA_PONTO_HOME", str(base))

    destino = config_rotas._full_backup_dir()

    assert destino == base / "dados" / "full_backups"
    assert (destino / antigo.name).read_bytes() == b"pacote-antigo"
    # Na segunda chamada nao ha nada para migrar e o arquivo permanece
    assert config_rotas._full_backup_dir() == destino
    assert (destino / antigo.name).exists()


def test_restore_upload_max_bytes_limites(monkeypatch):
    from app import restore_upload_max_bytes

    monkeypatch.delenv("FOLHA_PONTO_RESTORE_UPLOAD_MAX_BYTES", raising=False)
    assert restore_upload_max_bytes() == 2 * 1024 * 1024 * 1024
    monkeypatch.setenv("FOLHA_PONTO_RESTORE_UPLOAD_MAX_BYTES", "abc")
    assert restore_upload_max_bytes() == 2 * 1024 * 1024 * 1024
    monkeypatch.setenv("FOLHA_PONTO_RESTORE_UPLOAD_MAX_BYTES", "1024")
    assert restore_upload_max_bytes() == 16 * 1024 * 1024
    monkeypatch.setenv("FOLHA_PONTO_RESTORE_UPLOAD_MAX_BYTES", str(10 * 1024**3))
    assert restore_upload_max_bytes() == 4 * 1024**3


def test_upload_acima_do_limite_global_nao_retorna_413(admin_client, base_sintetica):
    """17 MB > MAX_CONTENT_LENGTH global (16 MB): o hook libera so' esta rota."""
    _, client, headers = admin_client
    pacote = b"FPFULL1\0" + b"0" * (17 * 1024 * 1024)
    resposta = client.post(
        "/api/v1/configuracao/full-backup/upload",
        data={"file": (io.BytesIO(pacote), "grande.tar.gz.aesgcm")},
        headers=headers,
        content_type="multipart/form-data",
    )
    assert resposta.status_code == 200, resposta.get_data(as_text=True)[:200]


def test_waitress_serve_kwargs(monkeypatch):
    from app import waitress_serve_kwargs

    monkeypatch.setenv("FOLHA_PONTO_TRUST_PROXY", "0")
    kwargs = waitress_serve_kwargs()
    assert kwargs["max_request_body_size"] == 2 * 1024**3
    assert "clear_untrusted_proxy_headers" not in kwargs

    monkeypatch.setenv("FOLHA_PONTO_TRUST_PROXY", "1")
    assert waitress_serve_kwargs()["clear_untrusted_proxy_headers"] is False


def test_apidocs_exige_permissao(admin_client):
    """O guard de documentacao responde 403 para quem nao tem system.docs."""
    from app import create_app

    app = create_app({"TESTING": True})
    anonimo = app.test_client().get("/apidocs")
    assert anonimo.status_code == 403

    _, client, _ = admin_client
    permitido = client.get("/apidocs")
    assert permitido.status_code != 403


def test_job_full_backup_e_pulado_quando_banco_ativo_nao_e_o_padrao(tmp_path, monkeypatch):
    """Com banco ativo fora do padrao (teste/dev), o pacote NAO le producao."""
    from app import create_app
    from nucleo.database import init_db, set_db_path_for_testing
    from servicos import jobs_service as js

    base = tmp_path / "base_job2"
    (base / "dados").mkdir(parents=True)
    (base / "runtime").mkdir()
    monkeypatch.setattr(js, "BASE_DIR", base)
    monkeypatch.setenv("FOLHA_PONTO_BACKUP_DIR", str(tmp_path / "backups"))
    monkeypatch.setenv("FOLHA_PONTO_FULL_BACKUP_KEY", TEST_FULL_KEY)

    set_db_path_for_testing(str(tmp_path / "fora_do_padrao.db"))
    init_db()
    app = create_app({"TESTING": True})
    with app.app_context():
        resultado = js.JobsService()._execute_job("backup.generate", {})
    assert resultado["full_backup"] == "skipped_non_default_db"
    assert resultado["backup_file"]
    assert not (base / "dados" / "full_backups").exists()


def test_resolvedores_rejeitam_traversal(tmp_path, monkeypatch):
    base = tmp_path / "base"
    (base / "runtime").mkdir(parents=True)
    trocar_nas_partes(monkeypatch, config_rotas, "BASE_DIR", base)
    assert config_rotas._resolve_full_backup_package("../etc/passwd") is None
    assert config_rotas._resolve_full_backup_package("pasta/arquivo.aesgcm") is None
    assert config_rotas._resolve_backup_restore_path("../folha_ponto.db") is None
    assert config_rotas._resolve_backup_restore_path("") is None
