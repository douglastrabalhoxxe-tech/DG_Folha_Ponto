"""Troca de chaves com volta atras, sobre instalacao inteiramente sintetica."""

from __future__ import annotations

import base64
import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from cryptography.fernet import Fernet

from modelos.auditoria_model import log_acao, verify_audit_chain
from modelos.funcionarios_model import add_funcionario, get_funcionario, ler_foto_funcionario, salvar_foto_funcionario
from modelos.ponto_model import upsert_registro
from nucleo import database, field_crypto, signature_photo_crypto, tablet_data_crypto
from nucleo.database import get_conn, set_current_session
from nucleo.field_crypto import blind_index, decrypt_text
from nucleo.ponto_integrity import verify_ponto_integrity
from nucleo.security_integrity import verify_user_integrity
from scripts.ops import trocar_chaves as troca

AUDITORIA = "chave-sintetica-de-auditoria-com-32-ou-mais"
VELHAS = {
    "FOLHA_PONTO_SECRET": "sessao-sintetica-antiga-com-32-caracteres",
    "FOLHA_PONTO_FIELD_KEY": "campos-sintetica-antiga-com-32-caracteres",
    "FOLHA_PONTO_AUDIT_KEY": AUDITORIA,
}
CPF = "111.444.777-35"
FOTO = b"\xff\xd8\xff\xe0rosto-sintetico\xff\xd9"


def _chaves(monkeypatch, valores):
    for nome in troca.CONFIG:
        monkeypatch.delenv(nome, raising=False)
    for nome, valor in valores.items():
        monkeypatch.setenv(nome, valor)
    for nome in ("_key_bytes_cache", "_fernet_instance", "_hmac_key_cache"):
        monkeypatch.setattr(field_crypto, nome, None)


@pytest.fixture
def instalacao(tmp_path, monkeypatch):
    from modelos import funcionarios_model
    from servicos import tablet_piloto_service as tablet

    raiz = tmp_path / "app"
    segredos = raiz / "config" / "segredos"
    _chaves(monkeypatch, VELHAS)
    monkeypatch.setattr(field_crypto, "_CONFIG_PATH", str(raiz / "config.ini"))
    monkeypatch.setattr(funcionarios_model, "FUNCIONARIO_FOTO_DIR", raiz / "dados" / "funcionarios_fotos")
    monkeypatch.setenv("FOLHA_PONTO_TABLET_DATA_KEY_FILE", str(segredos / "tablet_dados.keys.json"))
    (raiz / "dados").mkdir(parents=True)
    (raiz / ".env").write_text(
        "# comentario\n" + "".join(f"{n}={v}\n" for n, v in VELHAS.items()) + "OUTRA=fica\n", encoding="utf-8"
    )
    (raiz / "config.ini").write_text(
        f"[server]\nport=5001\nsecret_key={VELHAS['FOLHA_PONTO_SECRET']}\n"
        f"field_key={VELHAS['FOLHA_PONTO_FIELD_KEY']}\n", encoding="utf-8",
    )
    tablet_data_crypto.provision_tablet_data_keyring(segredos / "tablet_dados.keys.json")
    signature_photo_crypto.provision_signature_photo_keyring(segredos / "fotos_faciais.keys.json", photo_root=raiz / "fotos")
    anterior = database._active_db_path
    banco = raiz / "dados" / "folha_ponto.db"
    database.set_db_path_for_testing(str(banco))
    database.init_db()
    tablet.init_tablet_piloto_db()
    set_current_session("admin", "admin", None)
    fid = add_funcionario("Pessoa Ficticia", CPF, "", "", "Vigia", 20, "2025-03-10", "Ativo")
    for dia in (1, 2):
        upsert_registro(fid, f"2026-06-0{dia}", "08:00", "12:00", "", "", "", "", observacao="nota sintetica")
    salvar_foto_funcionario(fid, "data:image/jpeg;base64," + base64.b64encode(FOTO).decode())
    log_acao("admin", "TESTE", "funcionarios", fid, {"nome": "detalhe sintetico"})
    with get_conn() as conn:
        # Um registro e um elo adulterados precisam continuar acusados.
        conn.execute("UPDATE registros_ponto SET total_horas=9 WHERE data='2026-06-02'")
        colunas = {r[1] for r in conn.execute("PRAGMA table_info(tablet_dispositivos)")}
        assert "nome" in colunas
        did = conn.execute(
            "INSERT INTO tablet_dispositivos(nome, identificador_unico, chave_hash) VALUES('T','t-1','x')"
        ).lastrowid
        if "dados_sensiveis_criptografados" not in colunas:
            conn.execute("ALTER TABLE tablet_dispositivos ADD COLUMN dados_sensiveis_criptografados TEXT DEFAULT ''")
        token = tablet_data_crypto.encrypt_tablet_json(
            {"local_instalacao": "Portaria"}, table="tablet_dispositivos", record=did, field="dados_sensiveis",
        )
        conn.execute("UPDATE tablet_dispositivos SET dados_sensiveis_criptografados=? WHERE id=?", (token, did))
        conn.commit()
    yield raiz, banco, fid
    set_current_session(None, None, None)
    database._active_db_path = anterior


def _rodar(acao, raiz, area, *extra):
    return troca.main([acao, "--raiz", str(raiz), "--area", str(area), *extra])


def _estado(raiz):
    return {
        str(a.relative_to(raiz)): a.read_bytes() for a in raiz.rglob("*") if a.is_file() and not a.name.endswith(("-wal", "-shm"))
    }


def _parar(banco):
    database.close_all_connections()
    with closing(sqlite3.connect(banco)) as conn:
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")


def test_ensaio_nao_altera_nada_nem_deixa_copia(instalacao, tmp_path, capsys):
    raiz, banco, _fid = instalacao
    _parar(banco)
    (raiz / "dados" / "copia.db").write_bytes(banco.read_bytes())
    antes = _estado(raiz)
    assert _rodar("ensaiar", raiz, tmp_path / "cofre") == 0
    saida = capsys.readouterr().out
    resultado = json.loads(saida)
    assert resultado["ok"] and resultado["celulas"] > 5 and resultado["arquivos"] == 1
    assert resultado["dependem_da_chave_antiga"] == ["dados/copia.db"]
    assert resultado["dados_do_tablet"] == 1 and resultado["conferido"]["ponto"] == 2
    assert not any(valor in saida for valor in VELHAS.values())
    assert _estado(raiz) == antes
    assert not (tmp_path / "cofre" / "ensaio").exists()


def test_aplicar_mantem_dados_e_voltar_devolve_os_originais(instalacao, tmp_path, monkeypatch, capsys):
    raiz, banco, fid = instalacao
    _parar(banco)
    antes = _estado(raiz)
    area = tmp_path / "cofre"
    assert _rodar("aplicar", raiz, area) == 0
    backup = _estado(area / "backup" / "raiz")
    assert backup == {k: v for k, v in antes.items() if k != ".env"}
    assert (area / "backup" / "env").read_bytes() == antes[".env"] and not (area / "backup" / "prova").exists()
    novas = troca.ler_env(raiz / ".env")
    assert novas["OUTRA"] == "fica" and novas["FOLHA_PONTO_AUDIT_KEY"] == AUDITORIA
    assert novas["FOLHA_PONTO_SECRET_ANTERIOR"] == VELHAS["FOLHA_PONTO_SECRET"]
    assert all(novas[nome] not in VELHAS.values() for nome in troca.CONFIG)
    config = (raiz / "config.ini").read_text(encoding="utf-8")
    assert "port=5001" in config and "_key" not in config

    with closing(sqlite3.connect(banco)) as conn, pytest.raises(RuntimeError):
        decrypt_text(conn.execute("SELECT nome FROM funcionarios").fetchone()[0])
    _chaves(monkeypatch, novas)
    assert get_funcionario(fid)["nome"] == "Pessoa Ficticia"
    assert ler_foto_funcionario(fid)["data"] == FOTO
    with get_conn() as conn:
        assert conn.execute("SELECT id FROM funcionarios WHERE cpf_hash=?", (blind_index(CPF, "cpf"),)).fetchone()[0] == fid
        situacoes = [verify_ponto_integrity(r)["status"] for r in conn.execute("SELECT * FROM registros_ponto ORDER BY data")]
        assert situacoes == ["ok", "tampered"]
        assert all(verify_user_integrity(r)["ok"] for r in conn.execute("SELECT * FROM usuarios"))
        dispositivo = conn.execute("SELECT * FROM tablet_dispositivos WHERE identificador_unico='t-1'").fetchone()
    assert verify_audit_chain(full=True)["ok"]
    aberto = tablet_data_crypto.decrypt_tablet_json(
        dispositivo["dados_sensiveis_criptografados"], table="tablet_dispositivos",
        record=dispositivo["id"], field="dados_sensiveis",
    )
    assert aberto == {"local_instalacao": "Portaria"}
    for nome in ("tablet_dados", "fotos_faciais"):
        assert len(json.loads((raiz / f"config/segredos/{nome}.keys.json").read_text())["keys"]) == 1

    assert _rodar("aplicar", raiz, area) == 1
    assert "troca anterior" in capsys.readouterr().out
    upsert_registro(fid, "2026-06-03", "08:00", "12:00", "", "", "", "")
    _parar(banco)
    assert _rodar("voltar", raiz, area) == 0
    (desfeito,) = area.glob("desfeito-*")
    with closing(sqlite3.connect(desfeito / "raiz" / "dados" / "folha_ponto.db")) as conn:
        assert conn.execute("SELECT count(*) FROM registros_ponto").fetchone()[0] == 3
    assert troca.ler_env(desfeito / "env") == novas
    depois = _estado(raiz)
    assert set(depois) == set(antes)
    assert {k: v for k, v in depois.items() if not k.endswith(".db")} == {k: v for k, v in antes.items() if not k.endswith(".db")}
    _chaves(monkeypatch, VELHAS)
    assert get_funcionario(fid)["nome"] == "Pessoa Ficticia"


def test_falha_no_meio_devolve_tudo(instalacao, tmp_path, monkeypatch):
    raiz, banco, _fid = instalacao
    _parar(banco)
    antes = _estado(raiz)
    original = troca.shutil.copyfile

    def quebrar(origem, destino, **opcoes):
        if Path(destino) == raiz / ".env" and Path(origem).name == "env.novo":
            raise OSError("disco sintetico")
        return original(origem, destino, **opcoes)

    monkeypatch.setattr(troca.shutil, "copyfile", quebrar)
    with pytest.raises(OSError, match="disco"):
        _rodar("aplicar", raiz, tmp_path / "cofre")
    assert _estado(raiz) == antes


def test_recusas(instalacao, tmp_path, monkeypatch, capsys):
    raiz, banco, _fid = instalacao
    cofre = tmp_path / "cofre"
    assert _rodar("ensaiar", raiz, raiz / "dentro") == 1
    assert _rodar("ensaiar", raiz, cofre, "--banco", str(tmp_path / "nada.db")) == 1
    with closing(sqlite3.connect(banco, isolation_level=None)) as conn:
        conn.execute("BEGIN IMMEDIATE")
        assert _rodar("aplicar", raiz, cofre) == 1
        conn.execute("ROLLBACK")
        conn.execute("BEGIN")
        conn.execute("SELECT count(*) FROM usuarios").fetchone()
        assert _rodar("aplicar", raiz, cofre) == 1
    _parar(banco)
    assert _rodar("voltar", raiz, cofre) == 1
    (raiz / ".env").write_text("", encoding="utf-8")
    assert _rodar("ensaiar", raiz, cofre) == 1
    saida = capsys.readouterr().out
    for trecho in ("fora da pasta", "não encontrado", "em uso", "originais", "AUDIT_KEY não encontrada"):
        assert trecho in saida


def test_conferencia_acusa_conteudo_trocado(instalacao, tmp_path):
    raiz, banco, _fid = instalacao
    velha, nova = (VELHAS["FOLHA_PONTO_FIELD_KEY"], ""), ("n" * 40, "h" * 40)
    destino = tmp_path / "novo.db"
    troca.recifrar_banco(banco, destino, velha, nova, AUDITORIA.encode())
    troca.conferir_banco(banco, destino, velha, nova, AUDITORIA.encode())
    with closing(sqlite3.connect(destino)) as conn:
        conn.execute("UPDATE funcionarios SET cargo='outro'")
        conn.commit()
    with pytest.raises(troca.TrocaError, match="tabela funcionarios"):
        troca.conferir_banco(banco, destino, velha, nova, AUDITORIA.encode())
    with closing(sqlite3.connect(destino)) as conn:
        conn.execute("UPDATE registros_ponto SET total_horas=1")
        conn.commit()
    with pytest.raises(troca.TrocaError, match="integridade"):
        troca.conferir_banco(banco, destino, velha, nova, AUDITORIA.encode())
    assert os.environ["FOLHA_PONTO_FIELD_KEY"] == velha[0]


def test_foto_de_assinatura_mantem_a_chave_antiga_para_leitura(instalacao, tmp_path):
    raiz, _banco, _fid = instalacao
    (raiz / "dados" / "x.fpae").write_bytes(b"envelope")
    novo = tmp_path / "trabalho" / "novo"
    resumo = troca.preparar(raiz, raiz / ".env", raiz / "dados" / "folha_ponto.db", novo)
    assert resumo["chaves_de_fotos"] == 2
    assert Path(novo.parent / "env.novo").is_file()


def test_dado_de_chave_mais_antiga_fica_como_esta(instalacao, tmp_path, monkeypatch, capsys):
    raiz, banco, fid = instalacao
    alheio = "enc:v1:" + Fernet(Fernet.generate_key()).encrypt(b"{}").decode()
    token_alheio = "tablet:enc:v1:" + base64.urlsafe_b64encode(b"{}").decode()
    with get_conn() as conn:
        conn.execute("UPDATE ponto_integridade_log SET payload_novo=? WHERE id=1", (alheio,))
        conn.execute("UPDATE registros_ponto SET observacao=? WHERE data='2026-06-02'", (alheio,))
        conn.execute("UPDATE tablet_dispositivos SET dados_sensiveis_criptografados=?", (token_alheio,))
        conn.commit()
    (raiz / "dados" / "velha.jpg.enc").write_text(alheio, encoding="ascii")
    _parar(banco)
    antes, area = _estado(raiz), tmp_path / "cofre"
    assert _rodar("aplicar", raiz, area) == 1
    saida = capsys.readouterr().out
    assert "--preservar-ilegiveis" in saida and "ponto_integridade_log.payload_novo" in saida
    assert _estado(raiz) == antes and not (area / "aplicacao").exists() and not (area / "backup").exists()

    assert _rodar("aplicar", raiz, area, "--preservar-ilegiveis") == 0
    ilegiveis = json.loads(capsys.readouterr().out)["ilegiveis"]
    assert ilegiveis == {
        "ponto_integridade_log.payload_novo": 1, "registros_ponto.observacao": 1,
        "tablet_dispositivos.dados_sensiveis_criptografados": 1, "arquivos": 1,
    }
    lista = json.loads((area / "ilegiveis.json").read_text(encoding="utf-8"))
    assert lista["ponto_integridade_log.payload_novo"]["ids"] == [1]
    assert lista["arquivos"]["ids"] == ["dados/velha.jpg.enc"]
    assert (raiz / "dados" / "velha.jpg.enc").read_text(encoding="ascii") == alheio
    novas = troca.ler_env(raiz / ".env")
    assert novas["FOLHA_PONTO_PAIRING_KEY"]
    _chaves(monkeypatch, novas)
    with get_conn() as conn:
        assert conn.execute("SELECT payload_novo FROM ponto_integridade_log WHERE id=1").fetchone()[0] == alheio
    assert get_funcionario(fid)["nome"] == "Pessoa Ficticia"


def test_formato_cifrado_nao_previsto_para_tudo(instalacao, tmp_path, capsys):
    raiz, banco, _fid = instalacao
    with get_conn() as conn:
        conn.execute("UPDATE funcionarios SET cargo=?", (b"enc:v1:abc",))
        conn.commit()
    _parar(banco)
    antes = _estado(raiz)
    assert _rodar("aplicar", raiz, tmp_path / "cofre") == 1
    assert "funcionarios.cargo" in capsys.readouterr().out and _estado(raiz) == antes


def test_arquivo_gravado_diferente_devolve_tudo(instalacao, tmp_path, monkeypatch, capsys):
    raiz, banco, _fid = instalacao
    _parar(banco)
    antes = _estado(raiz)
    original = troca.shutil.copyfile

    def corromper(origem, destino, **opcoes):
        original(origem, destino, **opcoes)
        if Path(destino) == banco and "aplicacao" in str(origem):
            with banco.open("ab") as aberto:
                aberto.write(b"x")

    monkeypatch.setattr(troca.shutil, "copyfile", corromper)
    assert _rodar("aplicar", raiz, tmp_path / "cofre") == 1
    assert "devolvido" in capsys.readouterr().out and _estado(raiz) == antes
