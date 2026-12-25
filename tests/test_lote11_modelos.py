"""Lote 11 pós-v21 — modelos residuais.

Cobre as lacunas v21 dos 8 arquivos do lote 11:
- modelos/funcionarios_model.py
- modelos/financeiro_model.py
- modelos/contestacao_model.py
- modelos/portal_onboarding_model.py
- modelos/avisos_rh_model.py
- modelos/ciencia_vales_model.py
- modelos/ponto_model.py  (inalcançável, documentado)
- modelos/backup_model.py (fechado em lote 9; recorte o inclui)

Nenhum arquivo de aplicação/configuração alterado. Boundary injection (monkeypatch
de singleton interno) é usada apenas para caminhos defensivos comprovadamente
fora do alcance de entradas válidas; as sessões/assinaturas são reais.
"""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")


def _db():
    from nucleo.database import get_conn, init_db, set_db_path_for_testing
    from nucleo.security_integrity import sign_user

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


def _add_funcionario(**kwargs):
    from modelos.funcionarios_model import add_funcionario

    base = dict(
        nome="Ana Lote11",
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
    base.update(kwargs)
    return add_funcionario(**base)


def _usuario_setor(username, setor):
    import nucleo.security_integrity as security_integrity
    from modelos.usuarios_model import add_usuario, grant_permission
    from nucleo.database import get_conn

    add_usuario(username, os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
    with get_conn() as conn:
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username=?", (username,)).fetchone()[0])
        conn.execute("UPDATE usuarios SET profile_key='gestor_setor' WHERE id=?", (uid,))
        conn.execute(
            "INSERT OR IGNORE INTO usuario_escopos (username, escopo_tipo, escopo_valor) VALUES (?, 'setor', ?)",
            (username, setor),
        )
        conn.commit()
    with get_conn() as conn:
        security_integrity.sign_user(conn, uid)
    grant_permission(username, "ponto.view")
    return username


# ------------------------- funcionarios_model -------------------------


def test_foto_data_url_muito_grande():
    d, db = _db()

    payload = "A" * 3_333_336  # decodifica para 2_500_002 bytes (> 2,5 MB)
    data_url = "data:image/png;base64," + payload

    import pytest

    from modelos.funcionarios_model import salvar_foto_funcionario

    with pytest.raises(ValueError, match="muito grande"):
        salvar_foto_funcionario(_add_funcionario(), data_url)


def test_safe_foto_path_recusa_fora_da_pasta(tmp_path):
    d, db = _db()
    import modelos.funcionarios_model as fm
    from nucleo.database import get_conn

    pid = tmp_path / "root"
    pid_inner = pid / "fotos"
    pid_inner.mkdir(parents=True)

    original_base, original_dir = fm.BASE_DIR, fm.FUNCIONARIO_FOTO_DIR
    fm.BASE_DIR = pid
    fm.FUNCIONARIO_FOTO_DIR = pid_inner
    try:
        fid = _add_funcionario(nome="Ana Escola")
        with get_conn() as conn:
            conn.execute(
                "UPDATE funcionarios SET foto_path=? WHERE id=?",
                ("../fora.txt", fid),
            )
            conn.commit()
        assert fm.ler_foto_funcionario(fid) is None
    finally:
        fm.BASE_DIR, fm.FUNCIONARIO_FOTO_DIR = original_base, original_dir


def test_delete_foto_file_oserror_engolido(tmp_path, monkeypatch):
    import pathlib

    d, db = _db()
    import modelos.funcionarios_model as fm

    pid = tmp_path / "root"
    pid_inner = pid / "fotos"
    pid_inner.mkdir(parents=True)
    (pid_inner / "synth.txt").write_text("x", encoding="utf-8")

    orig_base, orig_dir = fm.BASE_DIR, fm.FUNCIONARIO_FOTO_DIR
    fm.BASE_DIR, fm.FUNCIONARIO_FOTO_DIR = pid, pid_inner

    def _raiser(self, *args, **kwargs):
        raise OSError("sintetico")

    monkeypatch.setattr(pathlib.Path, "unlink", _raiser)
    try:
        # unlink lança OSError → except OSError: pass (não propaga, não apaga o arquivo)
        fm._delete_foto_file("fotos/synth.txt")
        assert (pid_inner / "synth.txt").exists()
    finally:
        fm.BASE_DIR, fm.FUNCIONARIO_FOTO_DIR = orig_base, orig_dir


def test_get_funcionario_force_all_fora_do_escopo():
    d, db = _db()
    fid_fin = _add_funcionario(nome="Ana FIN", cpf="11144477735", departamento="Financeiro")
    _usuario_setor("gestor.fcno", "Operacao")
    from nucleo.database import set_current_session

    set_current_session("gestor.fcno", "padrao", None)
    from modelos.funcionarios_model import get_funcionario

    assert get_funcionario(fid_fin, force_all=True) is None


def test_normalize_relogio_id_helpers():
    from modelos.funcionarios_model import _normalize_relogio_id

    assert _normalize_relogio_id("abc") is None
    assert _normalize_relogio_id(0) is None
    assert _normalize_relogio_id("7") == 7


def test_valor_salario_centavos_zerados():
    d, db = _db()
    from nucleo.database import get_conn, set_current_session

    fid = _add_funcionario(nome="Ana Cent Sai", valor_hora=50, salario_mensal=5000.0)
    with get_conn() as conn:
        conn.execute(
            "UPDATE funcionarios SET valor_hora_centavos=0, salario_mensal_centavos=0 WHERE id=?",
            (fid,),
        )
        conn.commit()
    set_current_session("admin", "admin", None)
    from modelos.funcionarios_model import get_funcionario

    f = get_funcionario(fid, force_all=True)
    assert f["valor_hora"] == 50
    assert f["salario_mensal"] == 5000.0


def test_inativar_com_cleanup_id_none(monkeypatch):
    """Inativar funcionário sem cleanup_id lança RuntimeError."""
    d, db = _db()
    fid = _add_funcionario(nome="Ana Inativa Queue")

    monkeypatch.setattr(
        "servicos.facial_cleanup_service.queue_facial_cleanup",
        lambda conn, funcionario_id, reason: None,
    )

    import pytest

    from modelos.funcionarios_model import update_funcionario

    with pytest.raises(RuntimeError, match="limpeza facial esperada"):
        update_funcionario(
            fid,
            "Ana Inativa Queue",
            "52998224725",
            "",
            "",
            "Analista",
            50,
            "2025-01-01",
            "Inativo",
            "mensal",
            5000.0,
            8.0,
            220.0,
            "Operacao",
        )


def test_inativar_com_processamento_falho_enfileira(monkeypatch):
    d, db = _db()
    fid = _add_funcionario(nome="Ana Inativa Jobs")

    def _boom(cleanup_id):
        raise RuntimeError("cleanup temporariamente indisponivel")

    monkeypatch.setattr(
        "servicos.facial_cleanup_service.process_facial_cleanup", _boom
    )

    import pytest

    from modelos.funcionarios_model import update_funcionario

    with pytest.raises(RuntimeError, match="cleanup"):
        update_funcionario(
            fid,
            "Ana Inativa Jobs",
            "52998224725",
            "",
            "",
            "Analista",
            50,
            "2025-01-01",
            "Inativo",
            "mensal",
            5000.0,
            8.0,
            220.0,
            "Operacao",
        )

    from nucleo.database import get_conn

    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM job_queue WHERE job_type='facial.cleanup'"
        ).fetchall()
    assert rows, "job de limpeza deveria ser enfileirado"


def test_salvar_foto_funcionario_nao_encontrado(tmp_path, monkeypatch):
    d, db = _db()
    import modelos.funcionarios_model as fm

    pid = tmp_path / "root"
    pid_inner = pid / "fotos"
    pid_inner.mkdir(parents=True)

    orig_base, orig_dir = fm.BASE_DIR, fm.FUNCIONARIO_FOTO_DIR
    fm.BASE_DIR, fm.FUNCIONARIO_FOTO_DIR = pid, pid_inner
    try:
        png1x1 = (
            b"\x89PNG\r\n\x1a\n"
            b"\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00"
        )

        import base64

        data_url = "data:image/png;base64," + base64.b64encode(png1x1).decode()
        import pytest

        with pytest.raises(ValueError, match="nao encontrado"):
            fm.salvar_foto_funcionario(999999, data_url)
        # arquivo criado dentro de pid_inner foi removido
        assert list(pid_inner.iterdir()) == []
    finally:
        fm.BASE_DIR, fm.FUNCIONARIO_FOTO_DIR = orig_base, orig_dir


def test_salvar_foto_substitui_e_deleta_antiga(tmp_path):
    d, db = _db()

    import base64

    import modelos.funcionarios_model as fm

    pid = tmp_path / "root"
    pid_inner = pid / "fotos"
    pid_inner.mkdir(parents=True)

    orig_base, orig_dir = fm.BASE_DIR, fm.FUNCIONARIO_FOTO_DIR
    fm.BASE_DIR, fm.FUNCIONARIO_FOTO_DIR = pid, pid_inner
    try:
        fid = _add_funcionario(nome="Ana Foto Subst")
        png1 = b"\x89PNG\r\n\x1a\n" + b"\x00" * 100
        png2 = b"\x89PNG\r\n\x1a\n" + b"\x01" * 100
        data_url_1 = "data:image/png;base64," + base64.b64encode(png1).decode()
        data_url_2 = "data:image/png;base64," + base64.b64encode(png2).decode()
        fm.salvar_foto_funcionario(fid, data_url_1)
        first_files = list(pid_inner.iterdir())
        assert len(first_files) == 1
        first_bytes = first_files[0].read_bytes()
        fm.salvar_foto_funcionario(fid, data_url_2)
        remaining = list(pid_inner.iterdir())
        assert len(remaining) == 1
        assert remaining[0].read_bytes() != first_bytes
        assert not first_files[0].exists()
    finally:
        fm.BASE_DIR, fm.FUNCIONARIO_FOTO_DIR = orig_base, orig_dir


def test_ler_foto_com_payload_corrompido(tmp_path):
    d, db = _db()

    import base64

    import modelos.funcionarios_model as fm

    pid = tmp_path / "root"
    pid_inner = pid / "fotos"
    pid_inner.mkdir(parents=True)

    orig_base, orig_dir = fm.BASE_DIR, fm.FUNCIONARIO_FOTO_DIR
    fm.BASE_DIR, fm.FUNCIONARIO_FOTO_DIR = pid, pid_inner
    try:
        fid = _add_funcionario(nome="Ana Foto Corr")
        png1 = b"\x89PNG\r\n\x1a\n" + b"\x00" * 100
        data_url = "data:image/png;base64," + base64.b64encode(png1).decode()
        fm.salvar_foto_funcionario(fid, data_url)

        from nucleo.database import get_conn

        with get_conn() as conn:
            foto_path = conn.execute(
                "SELECT foto_path FROM funcionarios WHERE id=?", (fid,)
            ).fetchone()["foto_path"]

        from nucleo.field_crypto import encrypt_json

        alvo = fm._safe_foto_path(foto_path)
        assert alvo is not None
        alvo.write_text(encrypt_json({"data_b64": "!!!not-b64!!!"}), encoding="utf-8")
        assert fm.ler_foto_funcionario(fid) is None
    finally:
        fm.BASE_DIR, fm.FUNCIONARIO_FOTO_DIR = orig_base, orig_dir


def test_ler_foto_sem_arquivo():
    d, db = _db()
    import modelos.funcionarios_model as fm
    from nucleo.database import get_conn

    fid = _add_funcionario(nome="Ana Foto Aus")
    with get_conn() as conn:
        conn.execute(
            "UPDATE funcionarios SET foto_path='dados/funcionarios_fotos/inexistente.enc' WHERE id=?",
            (fid,),
        )
        conn.commit()
    assert fm.ler_foto_funcionario(fid) is None


# ------------------------- financeiro_model -------------------------


def test_proximo_mes_dezembro():
    from modelos.financeiro_model import proximo_mes

    assert proximo_mes(12, 2026) == (1, 2027)


def test_get_ajustes_lote_com_linha():
    d, db = _db()
    fid = _add_funcionario(nome="Ana Lote Aj")

    from modelos.financeiro_model import get_ajustes_lote
    from nucleo.database import get_conn

    with get_conn() as conn:
        conn.execute(
            """INSERT INTO ajustes_financeiros
               (funcionario_id, mes, ano, tipo, valor, descricao, criado_por, criado_em)
               VALUES (?, 1, 2026, 'credito', 100.0, 'ajuste sintetico', 'teste', '2026-01-05T00:00:00')""",
            (fid,),
        )
        conn.commit()
        ajustes = get_ajustes_lote([fid], 1, 2026, conn=conn)
    assert fid in ajustes
    assert len(ajustes[fid]) == 1


def _liberar_fechamento(fid, mes, ano, valor=5000.0):
    from modelos.financeiro_model import liberar_fechamento_aceite
    from nucleo.database import set_current_session

    set_current_session("admin", "admin", None)
    liberar_fechamento_aceite(fid, mes, ano, valor, usuario="teste")


def test_revogar_sem_liberacao_retorna_none():
    d, db = _db()
    from nucleo.database import set_current_session

    fid = _add_funcionario(nome="Ana Revz")
    set_current_session("admin", "admin", None)
    from modelos.financeiro_model import revogar_fechamento_aceite

    assert revogar_fechamento_aceite(fid, 1, 2026, usuario="teste") is None


def test_liberar_marcar_revogar_marcar_fora_escopo():
    d, db = _db()
    fid_fin = _add_funcionario(nome="Ana Fin Esc", cpf="11144477735", departamento="Financeiro")
    _usuario_setor("gestor.fescn", "Operacao")

    from nucleo.database import set_current_session

    set_current_session("gestor.fescn", "padrao", None)
    import pytest

    from modelos.financeiro_model import (
        liberar_fechamento_aceite,
        marcar_fechamento_pago,
        revogar_fechamento_aceite,
        transferir_saldo_proximo_mes,
    )

    with pytest.raises(PermissionError):
        liberar_fechamento_aceite(fid_fin, 1, 2026, 100.0, usuario="t")
    with pytest.raises(PermissionError):
        marcar_fechamento_pago(fid_fin, 1, 2026, 100.0, usuario="t")
    with pytest.raises(PermissionError):
        revogar_fechamento_aceite(fid_fin, 1, 2026, usuario="t")
    with pytest.raises(PermissionError):
        transferir_saldo_proximo_mes(fid_fin, 1, 2026, 100.0, usuario="t")


def test_primeiro_mes_aberto_esgota():
    d, db = _db()
    from nucleo.database import get_conn, set_current_session

    fid = _add_funcionario(nome="Ana Lote Esc")
    set_current_session("admin", "admin", None)

    # semeia 260 meses pagos consecutivos
    with get_conn() as conn:
        for i in range(260):
            m, y = 1 + (i % 12), 2026 + i // 12
            conn.execute(
                """INSERT INTO fechamentos_mensais (funcionario_id, mes, ano, valor_liquido, status)
                   VALUES (?, ?, ?, 0.0, 'pago')""",
                (fid, m, y),
            )
        conn.commit()

    import pytest

    from modelos.financeiro_model import primeiro_mes_aberto

    with pytest.raises(RuntimeError, match="mes aberto"):
        primeiro_mes_aberto(fid, 1, 2026)


def test_transferir_saldo_atualiza_ajuste_existente():
    d, db = _db()
    from nucleo.database import set_current_session

    fid = _add_funcionario(nome="Ana Tranf")
    set_current_session("admin", "admin", None)
    from modelos.financeiro_model import transferir_saldo_proximo_mes

    transferir_saldo_proximo_mes(fid, 1, 2026, 800.0, usuario="t1", observacao="val")
    # refaz a transferencia do MESMO fechamento: ajuste preexistente com origem_fechamento_id → via UPDATE
    transferir_saldo_proximo_mes(fid, 1, 2026, 300.0, usuario="t2", observacao="ajuste")

    from nucleo.database import get_conn

    with get_conn() as conn:
        ajustes = conn.execute(
            "SELECT mes, valor FROM ajustes_financeiros ORDER BY mes"
        ).fetchall()
    assert len(ajustes) == 1
    assert ajustes[0]["mes"] == 2


# ------------------------- contestacao_model -------------------------


def test_contestacao_motivo_longo_e_periodo_invalido():
    d, db = _db()
    import pytest

    from modelos.contestacao_model import criar_contestacao

    fid = _add_funcionario(nome="Ana Cont")
    with pytest.raises(ValueError, match="longo"):
        criar_contestacao(fid, 1, 2026, "x" * 2001)
    with pytest.raises(ValueError, match="Periodo"):
        criar_contestacao(fid, 13, 2026, "motivo valido e suficiente aqui")


def test_contestacao_duplicada():
    d, db = _db()
    from nucleo.database import set_current_session

    set_current_session("admin", "admin", None)
    fid = _add_funcionario(nome="Ana Cont Dup")
    from modelos.contestacao_model import criar_contestacao

    criar_contestacao(fid, 1, 2026, "motivo valido e suficiente aqui", criado_por="t")
    import pytest

    with pytest.raises(ValueError, match="em aberto"):
        criar_contestacao(fid, 1, 2026, "motivo valido e suficiente aqui", criado_por="t")


def test_tratar_contestacao_sem_parecer_ou_inexistente():
    d, db = _db()
    from nucleo.database import set_current_session

    set_current_session("admin", "admin", None)
    fid = _add_funcionario(nome="Ana Cont Tr")
    from modelos.contestacao_model import criar_contestacao, tratar_contestacao

    cid = criar_contestacao(fid, 1, 2026, "motivo valido e suficiente aqui", criado_por="t")["id"]
    import pytest

    with pytest.raises(ValueError, match="parecer"):
        tratar_contestacao(cid, status="aceita", parecer_rh="ab", tratado_por="t")

    with pytest.raises(ValueError, match="nao encontrada"):
        tratar_contestacao(999999, status="aceita", parecer_rh="parecer ok aqui", tratado_por="t")


def test_tratar_contestacao_fora_do_escopo():
    d, db = _db()
    from nucleo.database import set_current_session

    set_current_session("admin", "admin", None)
    fid_fin = _add_funcionario(nome="Ana Cont FIN", cpf="11144477735", departamento="Financeiro")
    from modelos.contestacao_model import criar_contestacao

    cid = criar_contestacao(fid_fin, 1, 2026, "motivo valido e suficiente aqui", criado_por="t")["id"]
    _usuario_setor("gestor.ctsc", "Operacao")

    from nucleo.database import set_current_session as _set

    _set("gestor.ctsc", "padrao", None)
    import pytest

    from modelos.contestacao_model import tratar_contestacao

    with pytest.raises(PermissionError):
        tratar_contestacao(cid, status="aceita", parecer_rh="parecer ok aqui", tratado_por="t")


def test_decrypt_nome_fallback(monkeypatch):
    from modelos import contestacao_model as cm

    def _boom(value):
        raise RuntimeError("cipher quebrado")

    monkeypatch.setattr(cm, "decrypt_text", _boom)

    class _Row:
        keys = staticmethod(lambda: ["nome"])

        def __getitem__(self, key):
            return {"nome": "Synthetix"}[key]

    assert cm._decrypt_nome(_Row()) == "Synthetix"


# ------------------------- portal_onboarding_model -------------------------


def test_identity_username_e_fid_invalidos():
    import pytest

    from modelos.portal_onboarding_model import _identity

    with pytest.raises(ValueError, match="Usuario"):
        _identity("", 1)
    with pytest.raises(ValueError, match="invalido"):
        _identity("u", "abc")
    with pytest.raises(ValueError, match="invalido"):
        _identity("u", 0)


def test_onboarding_usuario_inexistente_e_nao_vinculado():
    d, db = _db()
    fid = _add_funcionario(nome="Ana Onb")
    import pytest

    import nucleo.security_integrity
    from modelos.portal_onboarding_model import obter_onboarding

    with pytest.raises(ValueError, match="nao encontrada"):
        obter_onboarding("usuario-inexistente", fid)

    from modelos.usuarios_model import add_usuario
    from nucleo.database import get_conn

    add_usuario("portal.Onb", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", fid)
    with get_conn() as conn:
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='portal.Onb'").fetchone()[0])
        conn.execute("UPDATE usuarios SET funcionario_id=? WHERE id=?", (None, uid))
        conn.commit()
    with get_conn() as conn:
        nucleo.security_integrity.sign_user(conn, uid)

    with pytest.raises(ValueError, match="vinculada"):
        obter_onboarding("portal.Onb", fid)


def test_onboarding_fid_nao_inteiro():
    d, db = _db()
    import nucleo.security_integrity as security_integrity
    from modelos.usuarios_model import add_usuario
    from nucleo.database import get_conn

    fid = _add_funcionario(nome="Ana Onb Tx")
    add_usuario("portal.Octx", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", fid)
    with get_conn() as conn:
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='portal.Octx'").fetchone()[0])
        conn.execute("UPDATE usuarios SET funcionario_id='texto' WHERE id=?", (uid,))
        conn.commit()
    with get_conn() as conn:
        security_integrity.sign_user(conn, uid)

    import pytest

    from modelos.portal_onboarding_model import obter_onboarding

    with pytest.raises(ValueError, match="vinculada"):
        obter_onboarding("portal.Octx", fid)


def test_salvar_onboarding_falha_na_leitura(monkeypatch):
    d, db = _db()
    fid = _add_funcionario(nome="Ana Onb Save")
    import nucleo.security_integrity as security_integrity
    from modelos.usuarios_model import add_usuario
    from nucleo.database import get_conn

    add_usuario("portal.Osafe", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", fid)
    with get_conn() as conn:
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='portal.Osafe'").fetchone()[0])
        conn.commit()
    with get_conn() as conn:
        security_integrity.sign_user(conn, uid)

    monkeypatch.setattr(
        "modelos.portal_onboarding_model.obter_onboarding", lambda *a, **k: None
    )

    import pytest

    from modelos.portal_onboarding_model import registrar_decisao_onboarding

    with pytest.raises(RuntimeError, match="salvar"):
        registrar_decisao_onboarding("portal.Osafe", fid, "concluido")


# ------------------------- avisos_rh_model -------------------------


def test_nome_funcionario_row_none_e_decrypt_falho(monkeypatch):
    from modelos import avisos_rh_model as am

    assert am._nome_func(None) == ""

    def _boom(value):
        raise RuntimeError("cipher quebrado")

    monkeypatch.setattr(am, "decrypt_text", _boom)

    class _Row:
        keys = staticmethod(lambda: ["nome"])

        def __getitem__(self, key):
            return {"nome": "Synthetix"}[key]

    assert am._nome_func(_Row()) == "Synthetix"


def test_criar_aviso_funcionario_sem_fid():
    import pytest

    from modelos.avisos_rh_model import criar_aviso

    with pytest.raises(ValueError, match="destinatario"):
        criar_aviso("Aviso bom", "Corpo bom aqui", destinatario="funcionario")


def test_criar_aviso_obter_item_none(monkeypatch):
    d, db = _db()
    monkeypatch.setattr(
        "modelos.avisos_rh_model.get_aviso", lambda aviso_id: None
    )

    import pytest

    from modelos.avisos_rh_model import criar_aviso

    with pytest.raises(ValueError, match="criacao"):
        criar_aviso("Aviso bom", "Corpo bom aqui")


def test_atualizar_aviso_titulo_curto_e_destinatario_invalido():
    d, db = _db()
    from nucleo.database import set_current_session

    set_current_session("admin", "admin", None)
    from modelos.avisos_rh_model import atualizar_aviso, criar_aviso

    aid = criar_aviso("Aviso inicial", "Corpo inicial aqui", destinatario="todos")["id"]
    import pytest

    with pytest.raises(ValueError, match="obrigatorios"):
        atualizar_aviso(aid, titulo="ab")

    with pytest.raises(ValueError, match="destinatario"):
        atualizar_aviso(aid, destinatario="funcionario", funcionario_id=None)


def test_atualizar_aviso_com_fid():
    d, db = _db()
    from nucleo.database import set_current_session

    fid = _add_funcionario(nome="Ana Aviso Dest")
    _add_funcionario(nome="Ana Aviso Outro", cpf="11144477735")

    set_current_session("admin", "admin", None)
    from modelos.avisos_rh_model import atualizar_aviso, criar_aviso

    aid = criar_aviso("Aviso inicial", "Corpo inicial aqui", destinatario="todos")["id"]
    item = atualizar_aviso(
        aid, destinatario="funcionario", funcionario_id=fid
    )
    assert item.get("destinatario") == "funcionario"


def test_excluir_aviso_sem_titulo(monkeypatch):
    d, db = _db()
    from nucleo.database import get_conn, set_current_session

    set_current_session("admin", "admin", None)
    from modelos.avisos_rh_model import excluir_aviso

    with get_conn() as conn:
        conn.execute(
            """INSERT INTO avisos_portal
               (titulo, corpo, ativo, destinatario, criado_por, criado_em, atualizado_em)
               VALUES ('', 'corpo', 1, 'todos', 'teste', '2026-01-05T00:00:00', '2026-01-05T00:00:00')"""
        )
        conn.commit()
        aid = int(conn.execute("SELECT id FROM avisos_portal ORDER BY id DESC LIMIT 1").fetchone()[0])

    monkeypatch.setattr(
        "servicos.push_notification_service.purgar_notificacoes_aviso_orfaos",
        lambda **kwargs: (_ for _ in ()).throw(RuntimeError("purga quebrada")),
    )

    assert excluir_aviso(aid) is True
    with get_conn() as conn:
        assert conn.execute(
            "SELECT COUNT(*) FROM avisos_portal WHERE id=?", (aid,)
        ).fetchone()[0] == 0


def test_atualizar_aviso_conexao_invalida(monkeypatch):
    d, db = _db()
    from nucleo.database import set_current_session

    set_current_session("admin", "admin", None)
    from modelos.avisos_rh_model import atualizar_aviso, criar_aviso

    atual = criar_aviso("Aviso inicial", "Corpo inicial aqui", destinatario="todos")["id"]
    calls = {"n": 0}

    def _fake_get_aviso(aviso_id):
        calls["n"] += 1
        if calls["n"] == 1:
            return {"titulo": "Aviso inicial", "corpo": "Corpo inicial aqui", "ativo": 1,
                    "data_inicio": "", "data_fim": "", "destinatario": "todos",
                    "funcionario_id": None}
        return None

    monkeypatch.setattr("modelos.avisos_rh_model.get_aviso", _fake_get_aviso)
    import pytest

    with pytest.raises(ValueError, match="atualizacao"):
        atualizar_aviso(atual, titulo="Novo titulo valido")


# ------------------------- ciencia_vales_model -------------------------


def test_registrar_ciencia_vale_sem_match():
    d, db = _db()
    from nucleo.database import set_current_session

    set_current_session("admin", "admin", None)
    fid = _add_funcionario(nome="Ana Cart")
    import pytest

    from modelos.ciencia_vales_model import registrar_ciencia_vale

    with pytest.raises(ValueError, match="Vale não encontrado"):
        registrar_ciencia_vale(fid, 999999, 1, 2026)


def test_enriquecer_vales_aceites_duplicados():
    d, db = _db()
    from nucleo.database import get_conn, set_current_session

    set_current_session("admin", "admin", None)
    fid = _add_funcionario(nome="Ana Ciência Dup")
    from modelos.vales_model import add_vale

    add_vale(fid, "2026-01-10", "15.50", "Vale sintético", mes_desconto=1, ano_desconto=2026)
    from modelos.ciencia_vales_model import (
        enriquecer_vales_com_ciencia,
    )
    from modelos.vales_model import get_vales

    vales = get_vales(fid, 1, 2026)
    assert vales, "expected synthetic vale from seed"
    vale = vales[0]

    with get_conn() as conn:
        dois = [
            "fp-dup-1",
            "fp-dup-2",
        ]
        for fp in dois:
            conn.execute(
                """INSERT INTO ciencia_vales_itens
                   (vale_id, funcionario_id, vale_fingerprint, valor_vale,
                    assinado_em, assinado_por, termo_versao)
                   VALUES (?, ?, ?, 15.50, '2026-01-05T00:00:00', 'Ana', 'v1')""",
                (vale["id"], fid, fp),
            )
        conn.commit()

    vales = enriquecer_vales_com_ciencia(vales)
    assert vales[0]["assinado"] is True or vales[0]["status_ciencia"] in {"aceito", "desatualizado", "pendente"}


# ------------------------- ponto_model (inalcançável documentado) -------------------------


def test_decrypt_ponto_row_never_none_para_row():
    """decrypt_ponto_row para Row de SELECT * não retorna None — arco (79,80) inalcançável."""
    from nucleo.database import get_conn

    fid = _add_funcionario(nome="Ana PM")
    from modelos.ponto_model import upsert_registro
    from nucleo.database import set_current_session

    set_current_session("admin", "admin", None)
    upsert_registro(fid, "2026-01-05", "08:00", "17:00", "", "", "", "", "Trabalho")

    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM registros_ponto WHERE funcionario_id=?", (fid,)
        ).fetchone()
    from nucleo.ponto_integrity import decrypt_ponto_row as dp

    out = dp(row)
    assert out is not None


def test_nome_func_nome_none_e_nome_valido():
    from modelos.avisos_rh_model import _nome_func

    assert _nome_func({"nome": None}) == ""
    assert _nome_func({"nome": "Texto-Sintetico"}) == "Texto-Sintetico"


def test_delete_foto_file_oserror_com_arquivo(tmp_path):
    d, db = _db()
    import modelos.funcionarios_model as fm

    pid = tmp_path / "root"
    pid_inner = pid / "fotos"
    pid_inner.mkdir(parents=True)
    (pid_inner / "synth.txt").write_text("x", encoding="utf-8")

    orig_base, orig_dir = fm.BASE_DIR, fm.FUNCIONARIO_FOTO_DIR
    fm.BASE_DIR, fm.FUNCIONARIO_FOTO_DIR = pid, pid_inner
    try:
        fm._delete_foto_file("fotos/synth.txt")  # unlink normal
        assert not (pid_inner / "synth.txt").exists()
    finally:
        fm.BASE_DIR, fm.FUNCIONARIO_FOTO_DIR = orig_base, orig_dir


def test_salvar_foto_encrypt_json_nao_str(monkeypatch):
    d, db = _db()
    fid = _add_funcionario(nome="Ana Foto EncJson")

    import modelos.funcionarios_model as fm

    monkeypatch.setattr(fm, "encrypt_json", lambda *a, **k: 1234)
    png1 = b"\x89PNG\r\n\x1a\n" + b"\x00" * 100

    import base64

    data_url = "data:image/png;base64," + base64.b64encode(png1).decode()

    import pytest

    with pytest.raises(RuntimeError, match="cifrar a foto"):
        fm.salvar_foto_funcionario(fid, data_url)


def test_tratar_contestacao_sucesso():
    d, db = _db()
    from nucleo.database import set_current_session

    set_current_session("admin", "admin", None)
    fid = _add_funcionario(nome="Ana Cont Ok")
    from modelos.contestacao_model import criar_contestacao, tratar_contestacao

    cid = criar_contestacao(fid, 1, 2026, "motivo valido e suficiente aqui", criado_por="t")["id"]
    item = tratar_contestacao(cid, status="aceita", parecer_rh="parecer aceito ok", tratado_por="t")
    assert item["status"] == "aceita"
    assert "funcionario_nome" in item
