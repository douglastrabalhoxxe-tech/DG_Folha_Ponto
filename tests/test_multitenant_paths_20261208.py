"""Regressao multi-tenant (2026-12-08): fotos/biometria por empresa.

Cada tenant tem sua propria raiz (``FOLHA_PONTO_HOME``) com ``dados/`` e
``config.ini``. Caminhos persistidos de fotos e biometria devem ser gravados e
resolvidos relativos ao diretorio do tenant, sem ancorar na raiz do projeto
(``BASE_DIR``). Registros antigos da instalacao original (relativos a raiz do
projeto) continuam resolvendo via ``legacy_root``.

Cobre ``nucleo.paths.resolve_stored_path`` (todos os ramos), o modelo de
funcionarios (``salvar_foto_funcionario``/``ler_foto_funcionario`` em tenant
fora do projeto e legado) e o servico do tablet (``caminho_foto_biometria`` em
tenant fora do projeto).
"""

import base64
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")

from nucleo import paths  # noqa: E402
from nucleo.database import get_conn, init_db, set_db_path_for_testing  # noqa: E402
from nucleo.security_integrity import sign_user  # noqa: E402


def _db():
    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0")
        for row in conn.execute("SELECT id FROM usuarios").fetchall():
            sign_user(conn, int(row["id"]))
        conn.commit()
    return d, db


def _data_url(payload=b"synthetic-photo-bytes"):
    return "data:image/png;base64," + base64.b64encode(payload).decode("ascii")


def _add_funcionario():
    from modelos.funcionarios_model import add_funcionario

    return add_funcionario(
        nome="Tenant Foto",
        cpf="52998224725",
        cnpj_terc="",
        pix="",
        cargo="Analista",
        valor_hora=50,
        data_admissao="2025-01-01",
        status="Ativo",
        tipo_pagamento="mensal",
        salario_mensal=5000.0,
        carga_horaria_mensal=220,
        carga_horaria=8,
        departamento="Operacao",
    )


# ------------------------- resolve_stored_path -------------------------


def test_resolve_stored_path_vazio_ou_none_retorna_none(tmp_path):
    assert paths.resolve_stored_path("", root=tmp_path) is None
    assert paths.resolve_stored_path("   ", root=tmp_path) is None
    assert paths.resolve_stored_path(None, root=tmp_path) is None


def test_resolve_stored_path_absoluto_dentro_da_raiz(tmp_path):
    root = tmp_path / "bio"
    root.mkdir()
    alvo = root / "a.enc"
    alvo.write_text("x", encoding="utf-8")
    assert paths.resolve_stored_path(str(alvo), root=root) == alvo.resolve()


def test_resolve_stored_path_absoluto_fora_da_raiz_retorna_none(tmp_path):
    root = tmp_path / "bio"
    root.mkdir()
    fora = tmp_path / "fora.enc"
    fora.write_text("x", encoding="utf-8")
    assert paths.resolve_stored_path(str(fora), root=root) is None


def test_resolve_stored_path_relativo_existente_na_raiz(tmp_path):
    root = tmp_path / "bio"
    root.mkdir()
    alvo = root / "a.enc"
    alvo.write_text("x", encoding="utf-8")
    assert paths.resolve_stored_path("a.enc", root=root) == alvo.resolve()


def test_resolve_stored_path_relativo_inexistente_sem_legado_devolve_fallback(tmp_path):
    root = tmp_path / "bio"
    root.mkdir()
    res = paths.resolve_stored_path("a.enc", root=root)
    assert res == (root / "a.enc").resolve()


def test_resolve_stored_path_relativo_fora_da_raiz_retorna_none(tmp_path):
    root = tmp_path / "bio"
    root.mkdir()
    assert paths.resolve_stored_path("../fora.enc", root=root) is None


def test_resolve_stored_path_legado_existente_resolve_via_legacy_root(tmp_path):
    legacy = tmp_path / "projeto"
    root = legacy / "dados" / "bio"
    root.mkdir(parents=True)
    alvo = root / "legado.enc"
    alvo.write_text("x", encoding="utf-8")
    res = paths.resolve_stored_path(
        "dados/bio/legado.enc", root=root, legacy_root=legacy
    )
    assert res == alvo.resolve()


def test_resolve_stored_path_legado_ambos_inexistentes_devolve_primeiro_valido(tmp_path):
    legacy = tmp_path / "projeto"
    root = legacy / "dados" / "bio"
    root.mkdir(parents=True)
    res = paths.resolve_stored_path(
        "dados/bio/novo.enc", root=root, legacy_root=legacy
    )
    assert res == (root / "dados" / "bio" / "novo.enc").resolve()


# ------------------------- funcionarios_model -------------------------


def test_foto_funcionario_em_tenant_fora_da_raiz_do_projeto(tmp_path, monkeypatch):
    import modelos.funcionarios_model as fm

    _db()
    projeto = tmp_path / "projeto"
    projeto.mkdir()
    tenant = tmp_path / "tenants" / "teste"
    foto_dir = tenant / "dados" / "funcionarios_fotos"
    foto_dir.mkdir(parents=True)
    monkeypatch.setattr(fm, "BASE_DIR", projeto)
    monkeypatch.setattr(fm, "FUNCIONARIO_FOTO_DIR", foto_dir)

    fid = _add_funcionario()
    payload = b"tenant-photo-payload"
    info = fm.salvar_foto_funcionario(fid, _data_url(payload))
    assert info["funcionario_id"] == fid

    with get_conn() as conn:
        stored = conn.execute(
            "SELECT foto_path FROM funcionarios WHERE id=?", (fid,)
        ).fetchone()["foto_path"]
    # gravado relativo ao diretorio do tenant: so o nome do arquivo
    assert stored and not Path(stored).is_absolute()
    assert "/" not in stored and "\\" not in stored
    assert (foto_dir / stored).is_file()

    foto = fm.ler_foto_funcionario(fid)
    assert foto is not None
    assert foto["data"] == payload


def test_foto_funcionario_legado_relativo_a_raiz_do_projeto_ainda_resolve(tmp_path, monkeypatch):
    import modelos.funcionarios_model as fm
    from nucleo.field_crypto import encrypt_json

    _db()
    projeto = tmp_path / "projeto"
    foto_dir = projeto / "dados" / "funcionarios_fotos"
    foto_dir.mkdir(parents=True)
    monkeypatch.setattr(fm, "BASE_DIR", projeto)
    monkeypatch.setattr(fm, "FUNCIONARIO_FOTO_DIR", foto_dir)

    fid = _add_funcionario()
    payload = encrypt_json(
        {
            "mime": "image/png",
            "ext": "png",
            "data_b64": base64.b64encode(b"legacy-payload").decode("ascii"),
            "hash": "h",
        }
    )
    fname = f"funcionario_{fid}_legacy.png.enc"
    (foto_dir / fname).write_text(payload, encoding="utf-8")
    legacy_rel = "dados/funcionarios_fotos/" + fname
    with get_conn() as conn:
        conn.execute(
            "UPDATE funcionarios SET foto_path=? WHERE id=?", (legacy_rel, fid)
        )
        conn.commit()

    foto = fm.ler_foto_funcionario(fid)
    assert foto is not None
    assert foto["data"] == b"legacy-payload"


# ------------------------- tablet biometria -------------------------


def test_caminho_foto_biometria_em_tenant_fora_da_raiz_do_projeto(tmp_path, monkeypatch):
    from servicos import tablet_piloto_service as tablet
    from servicos.tablet_piloto_db import get_tablet_conn, init_tablet_piloto_db

    projeto = tmp_path / "projeto"
    projeto.mkdir()
    tenant = tmp_path / "tenants" / "teste"
    bio = tenant / "dados" / "tablet_biometria"
    bio.mkdir(parents=True)
    monkeypatch.setattr(tablet, "BASE_DIR", projeto)
    monkeypatch.setattr(tablet, "BIOMETRIA_DIR", bio)
    init_tablet_piloto_db()

    alvo = bio / "funcionario_1_abc.png.enc"
    alvo.write_text("{}", encoding="utf-8")
    with get_tablet_conn() as conn:
        conn.execute(
            "INSERT INTO tablet_funcionarios(funcionario_id_sistema, nome) VALUES (1, 'Func Teste')"
        )
        conn.execute(
            "INSERT INTO tablet_biometrias(funcionario_id_sistema, versao_modelo, "
            "foto_cadastro_path, status) VALUES (1, 'sface-2021dec-v1', ?, 'ativo')",
            (alvo.name,),
        )
        conn.commit()

    caminho = tablet.caminho_foto_biometria(1)
    assert caminho == alvo.resolve()
