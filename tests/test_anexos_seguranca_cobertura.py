"""Cobertura direta de nucleo/anexos_seguranca.py — assinaturas e nomes unicos."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")

from nucleo.anexos_seguranca import (
    AnexoInvalido,
    extensao_normalizada,
    nome_unico,
    validar_conteudo,
)


def test_extensao_normalizada():
    assert extensao_normalizada("Foto.JPG") == "jpg"
    assert extensao_normalizada("arquivo") == ""
    assert extensao_normalizada("") == ""
    assert extensao_normalizada("archive.tar.gz") == "gz"


def test_validar_conteudo_ext_invalida(tmp_path):
    f = tmp_path / "f.bin"
    f.write_bytes(b"x")
    try:
        validar_conteudo(f, "exe")
        raise AssertionError()
    except AnexoInvalido:
        pass


def test_validar_conteudo_ext_vazia(tmp_path):
    f = tmp_path / "f"
    f.write_bytes(b"x")
    try:
        validar_conteudo(f, "")
        raise AssertionError()
    except AnexoInvalido:
        pass


def test_validar_conteudo_vazio(tmp_path):
    f = tmp_path / "f.txt"
    f.write_bytes(b"")
    try:
        validar_conteudo(f, "txt")
        raise AssertionError()
    except AnexoInvalido:
        pass


def test_validar_conteudo_nao_pode_ler(tmp_path, monkeypatch):
    f = tmp_path / "f.txt"
    f.write_bytes(b"conteudo legivel")
    import builtins

    monkeypatch.setattr(builtins, "open", lambda *a, **kw: (_ for _ in ()).throw(OSError("disk")))
    try:
        validar_conteudo(f, "txt")
        raise AssertionError()
    except AnexoInvalido:
        pass


def test_validar_conteudo_assinatura_incorreta(tmp_path):
    f = tmp_path / "f.png"
    f.write_bytes(b"RIFF not png")
    try:
        validar_conteudo(f, "png")
        raise AssertionError()
    except AnexoInvalido:
        pass


def test_validar_conteudo_webp_sem_marcador(tmp_path):
    f = tmp_path / "f.webp"
    f.write_bytes(b"RIFF" + b"\x00" * 4 + b"NOWE" + b"conteudo")
    try:
        validar_conteudo(f, "webp")
        raise AssertionError()
    except AnexoInvalido:
        pass


def test_validar_conteudo_webp_valido(tmp_path):
    f = tmp_path / "f.webp"
    f.write_bytes(b"RIFF" + b"\x0c\x00\x00\x00" + b"WEBP" + b"VP8X" + b"\x00" * 20)
    validar_conteudo(f, "webp")


def test_validar_conteudo_docx_invalido(tmp_path):
    f = tmp_path / "f.docx"
    f.write_bytes(b"\x89PNG\r\n\x1a\n")
    try:
        validar_conteudo(f, "docx")
        raise AssertionError()
    except AnexoInvalido:
        pass


def test_validar_conteudo_doc_invalido(tmp_path):
    f = tmp_path / "f.doc"
    f.write_bytes(b"\x89PNG")
    try:
        validar_conteudo(f, "doc")
        raise AssertionError()
    except AnexoInvalido:
        pass


def test_validar_conteudo_doc_valido(tmp_path):
    f = tmp_path / "f.doc"
    f.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 100)
    validar_conteudo(f, "doc")


def test_validar_conteudo_txt_binario_rejeitado(tmp_path):
    f = tmp_path / "f.txt"
    f.write_bytes(b"conteudo com \x00 nulo")
    try:
        validar_conteudo(f, "txt")
        raise AssertionError()
    except AnexoInvalido:
        pass


def test_validar_conteudo_arquivo_inexistente(tmp_path):
    try:
        validar_conteudo(tmp_path / "nada.txt", "txt")
        raise AssertionError()
    except AnexoInvalido:
        pass


def test_nome_unico_cria_sem_colisao(tmp_path):
    pasta = tmp_path / "anexos"
    pasta.mkdir()
    nome = nome_unico(pasta, "pdf", "documento.pdf")
    assert nome.is_file()
    assert nome.suffix == ".pdf"
    # segundo arquivo nao sobrescreve
    nome2 = nome_unico(pasta, "pdf", "documento.pdf")
    assert nome2 != nome


def test_validar_conteudo_stat_falha(tmp_path, monkeypatch):
    f = tmp_path / "f.txt"
    f.write_bytes(b"conteudo")
    from pathlib import Path as _Path

    monkeypatch.setattr(_Path, "stat", lambda self, *a, **kw: (_ for _ in ()).throw(OSError("locked")))
    try:
        validar_conteudo(f, "txt")
        raise AssertionError()
    except AnexoInvalido as exc:
        assert "lido" in str(exc)


def test_validar_conteudo_texto_invalido(tmp_path):
    f = tmp_path / "f.txt"
    f.write_bytes(b"\xff\xfe\x00invalid-utf8")
    try:
        validar_conteudo(f, "txt")
        raise AssertionError()
    except AnexoInvalido:
        pass


def test_validar_conteudo_read_falha_apos_stat(tmp_path, monkeypatch):
    f = tmp_path / "f.png"
    f.write_bytes(b"\x89PNG\r\n\x1a\n" + b"x" * 20)

    real_open = open

    def _open(path, *a, **kw):
        if str(path) == str(f):
            raise OSError("falha de leitura")
        return real_open(path, *a, **kw)

    monkeypatch.setattr("builtins.open", _open)
    try:
        validar_conteudo(f, "png")
        raise AssertionError()
    except AnexoInvalido:
        pass


def test_nome_unico_colisao_repetida(tmp_path, monkeypatch):
    pasta = tmp_path / "an"
    pasta.mkdir()
    counter = {"n": 0}

    real_token = None
    import secrets
    real_token = secrets.token_hex

    def _token(n):
        counter["n"] += 1
        return "aabbccdd" if counter["n"] <= 3 else "11223344"

    monkeypatch.setattr(secrets, "token_hex", _token)
    nome1 = nome_unico(pasta, "pdf")
    nome2 = nome_unico(pasta, "pdf")
    assert nome1 != nome2


def test_validar_conteudo_webp_sem_segundo_read(tmp_path, monkeypatch):
    f = tmp_path / "f.webp"
    f.write_bytes(b"RIFF" + b"\x00" * 4 + b"WEBP" + b"x" * 20)
    real_open = open
    counter = {"n": 0}

    def _open(path, *a, **kw):
        if str(path) == str(f):
            counter["n"] += 1
            if counter["n"] >= 2:
                raise OSError("falha na segunda leitura")
        return real_open(path, *a, **kw)

    monkeypatch.setattr("builtins.open", _open)
    try:
        validar_conteudo(f, "webp")
        raise AssertionError()
    except AnexoInvalido:
        pass
