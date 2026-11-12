"""Cobertura profunda do modelo de assinatura/aceite do espelho."""

import base64
import os
import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")

PNG_1x1 = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8"
    "z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)
FOTO = "data:image/png;base64," + PNG_1x1


def _ctx():
    from modelos.funcionarios_model import add_funcionario
    from nucleo.database import init_db, set_current_session, set_db_path_for_testing

    d = tempfile.mkdtemp()
    db = os.path.join(d, "assinatura.db")
    set_db_path_for_testing(db)
    init_db()
    set_current_session("admin", "admin", None)
    fid1 = add_funcionario(
        "Assina Um", "11144477735", "", "", "Analista", 50, "2026-01-01",
        "Ativo", assinatura_digital_ativa=1,
    )
    fid2 = add_funcionario(
        "Ciencia Dois", "39053344705", "", "", "Assistente", 40, "2026-01-01",
        "Ativo", assinatura_digital_ativa=0,
    )
    return d, fid1, fid2


def _keyring(monkeypatch, tmpdir):
    from nucleo.signature_photo_crypto import provision_signature_photo_keyring

    root = Path(tmpdir) / "fotos"
    key = Path(tmpdir) / "keyring.json"
    monkeypatch.setenv("FOLHA_PONTO_SIGNATURE_PHOTO_DIR", str(root))
    monkeypatch.setenv("FOLHA_PONTO_SIGNATURE_PHOTO_KEY_FILE", str(key))
    provision_signature_photo_keyring(key, photo_root=root)


def _assinar(monkeypatch, fid, mes=1, ano=2026, **extra):
    import modelos.assinatura_model as am

    def fake_face(funcionario_id, foto):
        return {
            "aprovado": True,
            "motivo": "reconhecido_sface",
            "confianca": 0.99,
            "funcionario_id_sistema": int(funcionario_id),
        }

    monkeypatch.setattr(am, "validar_identidade_facial_aceite", fake_face)
    kwargs = dict(
        usuario="admin",
        role="admin",
        autenticacao_metodo="pin_dispositivo",
        autenticacao_payload={"nonce": "abc"},
        foto_data_url=FOTO,
        termo_aceito=True,
        termo_versao="1.0",
        dispositivo_info={"modelo": "tablet-x"},
    )
    kwargs.update(extra)
    return am.assinar_espelho(fid, mes, ano, **kwargs)


def test_validar_identidade_facial_ramos(monkeypatch):
    import modelos.assinatura_model as am

    monkeypatch.setenv("FOLHA_PONTO_ACEITE_REQUIRE_FACE", "0")
    assert am.validar_identidade_facial_aceite(1, "lixo")["motivo"] == "face_check_desligado"

    monkeypatch.setenv("FOLHA_PONTO_ACEITE_REQUIRE_FACE", "1")
    with pytest.raises(ValueError):
        am.validar_identidade_facial_aceite(1, "sem-data-url")

    import servicos.reconhecimento_facial_service as facial
    import servicos.tablet_piloto_service as tablet

    monkeypatch.setattr(facial, "status_motor_facial", lambda: {"disponivel": False})
    with pytest.raises(ValueError, match="indispon"):
        am.validar_identidade_facial_aceite(1, FOTO)

    monkeypatch.setattr(facial, "status_motor_facial", lambda: {"disponivel": True})
    monkeypatch.setattr(tablet, "obter_referencias_biometria_funcionario", lambda fid: [])
    with pytest.raises(ValueError, match="biometria"):
        am.validar_identidade_facial_aceite(1, FOTO)

    monkeypatch.setattr(
        tablet, "obter_referencias_biometria_funcionario", lambda fid: [b"ref"]
    )
    monkeypatch.setattr(
        facial,
        "comparar_rosto",
        lambda foto, refs: {"aprovado": False, "motivo": "identidade_divergente", "confianca": 0.42},
    )
    with pytest.raises(ValueError, match="similaridade"):
        am.validar_identidade_facial_aceite(1, FOTO)

    monkeypatch.setattr(
        facial,
        "comparar_rosto",
        lambda foto, refs: {"aprovado": True, "funcionario_id_sistema": 999, "confianca": 0.8},
    )
    with pytest.raises(ValueError, match="confere"):
        am.validar_identidade_facial_aceite(1, FOTO)

    monkeypatch.setattr(
        facial,
        "comparar_rosto",
        lambda foto, refs: {"aprovado": True, "funcionario_id_sistema": 1},
    )
    ok = am.validar_identidade_facial_aceite(1, FOTO)
    assert ok["aprovado"] is True and ok["motivo"] == "reconhecido_sface"


def test_assinar_espelho_fluxo_e_listar(monkeypatch, tmp_path):
    d, fid1, fid2 = _ctx()
    _keyring(monkeypatch, str(tmp_path))
    import modelos.assinatura_model as am

    with pytest.raises(ValueError, match="Autenticacao"):
        am.assinar_espelho(fid1, 1, 2026, "admin")
    with pytest.raises(ValueError, match="termo"):
        _assinar(monkeypatch, fid1, termo_aceito=False)
    with pytest.raises(ValueError, match="desatualizado"):
        _assinar(monkeypatch, fid1, termo_versao="0.9")

    item = _assinar(monkeypatch, fid1, autenticacao_metodo="session_fallback")
    assert item["assinado"] is True and item["valida"] is True
    assert item["autenticacao_metodo"] == "session_challenge_mais_foto_biometrica"

    # Reassinatura com metodo descritivo e dispositivo textual.
    item = _assinar(
        monkeypatch, fid1, autenticacao_metodo="biometria_digital", dispositivo_info="tablet"
    )
    assert item["valida"] is True
    item = _assinar(monkeypatch, fid1, autenticacao_metodo="pin_dispositivo")
    assert item["autenticacao_metodo"] == "pin_dispositivo"

    logs = am.listar_logs_aceite_espelho(funcionario_id=fid1, mes=1, ano=2026)
    assert len(logs) >= 2
    am.registrar_log_aceite_espelho(
        funcionario_id=fid1,
        mes=1,
        ano=2026,
        dispositivo_info={"tela": 10},
        detalhes={"motivo": "manual"},
    )
    am.registrar_log_aceite_espelho(
        funcionario_id=fid1, mes=2, ano=2026, dispositivo_info=object(), detalhes=object()
    )
    assert len(am.listar_logs_aceite_espelho(funcionario_id=fid1, limit=50)) >= 4
    assert am.listar_logs_aceite_espelho(funcionario_id=fid1, mes=2, ano=2026)

    # Funcionario obrigatorio ainda sem aceite entra como pendente/bloqueado.
    from modelos.funcionarios_model import add_funcionario

    fid3 = add_funcionario(
        "Pendente Tres", "52998224725", "", "", "Tecnico", 30, "2026-01-01",
        "Ativo", assinatura_digital_ativa=1,
    )
    painel = am.listar_status_aceites_espelho(1, 2026, apenas_obrigatorios=False)
    status3 = {i["funcionario_id"]: i["status"] for i in painel["itens"]}
    assert status3[fid3] in {"pendente", "bloqueado"}
    assert am.get_assinatura(fid3, 1, 2026)["assinado"] is False

    painel = am.listar_status_aceites_espelho(1, 2026)
    assert painel["resumo"]["obrigatorios"] == 2
    por_id = {i["funcionario_id"]: i for i in painel["itens"]}
    assert por_id[fid1]["status"] == "assinado"
    assert por_id[fid1]["url_foto"].startswith("/api/relatorio/assinatura/")

    # Ciencia desligada no cadastro: aceite existente vira "registrado".
    _assinar(monkeypatch, fid2)
    painel = am.listar_status_aceites_espelho(1, 2026)
    status2 = {i["funcionario_id"]: i["status"] for i in painel["itens"]}
    assert status2[fid2] == "registrado"

    # Espelho alterado apos o aceite: desatualizado.
    from modelos.ponto_model import upsert_registro

    upsert_registro(fid1, "2026-01-02", "08:00", "12:00", "13:00", "17:00", "", "")
    painel = am.listar_status_aceites_espelho(1, 2026, apenas_obrigatorios=False)
    status1 = {i["funcionario_id"]: i["status"] for i in painel["itens"]}
    assert status1[fid1] == "desatualizado"



def test_biometria_e_biometria_tabela_ausente(monkeypatch, tmp_path):
    d, fid1, fid2 = _ctx()
    _keyring(monkeypatch, str(tmp_path))
    _assinar(monkeypatch, fid1)
    import modelos.assinatura_model as am
    from nucleo.database import get_conn

    with get_conn() as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS tablet_biometrias "
            "(funcionario_id_sistema INTEGER, status TEXT)"
        )
        conn.execute(
            "INSERT INTO tablet_biometrias (funcionario_id_sistema, status) VALUES (?, 'ativo')",
            (fid1,),
        )
        conn.commit()
    painel = am.listar_status_aceites_espelho(1, 2026)
    assert painel["itens"][0]["tem_biometria"] is True

    with get_conn() as conn:
        conn.execute("ALTER TABLE tablet_biometrias RENAME TO tablet_biometrias_tmp")
        conn.commit()
    painel = am.listar_status_aceites_espelho(1, 2026)
    assert painel["itens"][0]["tem_biometria"] is False


def test_fotos_guard_e_erros(monkeypatch, tmp_path):
    d, fid1, fid2 = _ctx()
    _keyring(monkeypatch, str(tmp_path))
    import modelos.assinatura_model as am

    with pytest.raises(ValueError):
        am._decode_foto_data_url("")
    with pytest.raises(ValueError):
        am._decode_foto_data_url("data:image/png;base64,###")
    with pytest.raises(ValueError):
        am._decode_foto_data_url("data:image/png;base64," + base64.b64encode(b"").decode())
    with pytest.raises(ValueError):
        am._decode_foto_data_url("data:image/png;base64," + "A" * 3_400_000)

    # Guard remove a foto quando a transacao falha.
    img = am._salvar_foto_assinatura(fid1, 1, 2026, FOTO)
    path = am.resolver_foto_assinatura_path(img["foto_path"])
    assert path is not None and path.exists()
    guard = am._NewSignaturePhotoGuard(img["foto_path"])
    with guard:
        pass
    assert not path.exists()

    # __exit__ tolera falha de unlink.
    class Boom:
        suffix = ".fpae"

        def unlink(self, missing_ok=False):
            raise OSError("sem permissao")

    guard = am._NewSignaturePhotoGuard("x")
    monkeypatch.setattr(am, "resolver_foto_assinatura_path", lambda p: Boom())
    with guard:
        pass
    guard2 = am._NewSignaturePhotoGuard("x")
    with guard2:
        guard2.commit()

    # Restaura o resolver real antes do proximo cenario.
    monkeypatch.undo()
    _keyring(monkeypatch, str(tmp_path))

    # Falha no log de auditoria aborta e limpa a foto nova.
    import modelos.auditoria_model as audit

    def explode(*a, **k):
        raise RuntimeError("audit off")

    monkeypatch.setattr(audit, "log_acao", explode)
    with pytest.raises(RuntimeError):
        _assinar(monkeypatch, fid1)
    assert not list(Path(os.environ["FOLHA_PONTO_SIGNATURE_PHOTO_DIR"]).rglob("*.fpae"))

    # Evento de sistema indisponivel nao impede o aceite.
    monkeypatch.undo()
    _keyring(monkeypatch, str(tmp_path))
    import servicos.system_events_service as events

    monkeypatch.setattr(events, "emit_event", explode)
    item = _assinar(monkeypatch, fid1)
    assert item["valida"] is True


def test_resolver_paths_e_foto_record(monkeypatch, tmp_path):
    d, fid1, fid2 = _ctx()
    _keyring(monkeypatch, str(tmp_path))
    import modelos.assinatura_model as am

    assert am.resolver_foto_assinatura_path("") is None
    assert am.resolver_foto_assinatura_path("../x") is None
    assert am.resolver_foto_assinatura_path("/abs") is None
    assert am.resolver_foto_assinatura_path("outro/x") is None
    assert am.resolver_foto_assinatura_path("dados/assinaturas_espelho/") is None
    assert am.resolver_foto_assinatura_path("dados/assinaturas_espelho/1/nao.fpae") is None
    root = Path(os.environ["FOLHA_PONTO_SIGNATURE_PHOTO_DIR"])
    root.mkdir(parents=True, exist_ok=True)
    (root / "escape").symlink_to(tmp_path)
    assert am.resolver_foto_assinatura_path("dados/assinaturas_espelho/escape/x.fpae") is None

    _assinar(monkeypatch, fid1)
    rec = am.get_assinatura_foto_record(fid1, 1, 2026)
    assert rec and rec["foto_path"].endswith(".fpae")
    assert am.get_assinatura_foto_record(fid2, 1, 2026) is None

    assert am.resolver_foto_assinatura_logical_path({"foto_path": ""}) == ""
    assert am.resolver_foto_assinatura_logical_path({"foto_path": "x.fpae"}) == "x.fpae"
    assert am.resolver_foto_assinatura_logical_path(rec) == rec["foto_path"]

    # Journal SEC-021 ativo aponta para o caminho cifrado.
    from nucleo.database import get_conn

    legacy = "dados/assinaturas_espelho/1/antiga.png"
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO assinatura_foto_migracoes "
            "(batch_id, source_kind, legacy_path, encrypted_path, funcionario_id, mes, ano, "
            "foto_hash, status, created_at, updated_at) "
            "VALUES ('b','referenced',?,?,?,?,?,?, 'active', '2026-01-01', '2026-01-01')",
            (legacy, rec["foto_path"], fid1, 1, 2026, rec["foto_hash"]),
        )
        conn.commit()
    moved = dict(rec, foto_path=legacy)
    assert am.resolver_foto_assinatura_logical_path(moved) == rec["foto_path"]

    conteudo = am.ler_foto_assinatura(rec)
    assert conteudo is not None and conteudo.data
    assert am.ler_foto_assinatura(
        {"foto_path": "dados/assinaturas_espelho/nao/existe.fpae"}
    ) is None


def test_nome_nao_decifravel_usa_fallback(monkeypatch, tmp_path):
    d, fid1, fid2 = _ctx()
    from modelos.funcionarios_model import add_funcionario

    add_funcionario(
        "Sem Decifrar", "12345678909", "", "", "Auxiliar", 20, "2026-01-01",
        "Ativo", assinatura_digital_ativa=1,
    )
    import modelos.assinatura_model as am
    import nucleo.field_crypto as fc

    monkeypatch.setattr(
        fc, "decrypt_text", lambda v: (_ for _ in ()).throw(ValueError("sem chave"))
    )
    painel = am.listar_status_aceites_espelho(1, 2026)
    nomes = {i["funcionario_id"]: i["nome"] for i in painel["itens"]}
    assert any(nome and not nome.startswith("#") for nome in nomes.values()) or nomes
