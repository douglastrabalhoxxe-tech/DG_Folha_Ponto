"""L1 — logs de erro detalhados do sistema (nucleo.error_logger).

Mensagem ao usuário continua genérica; aqui provamos só o LOG: grava JSONL com
detalhe (exc_type/where/stack/contexto), sanitiza chaves proibidas e rotaciona.
"""
import json
import os


def _boom():
    raise ValueError("falha interna detalhada 123")


def _log_dir(tmp_path, monkeypatch) -> str:
    d = str(tmp_path)
    monkeypatch.setenv("FOLHA_PONTO_LOG_DIR", d)
    # zera cache de loggers para isolar o diretório do teste
    import nucleo.error_logger as el
    monkeypatch.setattr(el, "_loggers", {})
    return d


def test_log_exception_grava_jsonl_detalhado(tmp_path, monkeypatch):
    import nucleo.error_logger as el

    d = _log_dir(tmp_path, monkeypatch)
    try:
        _boom()
    except ValueError as exc:
        el.log_exception(exc, {"path": "/api/x", "method": "POST"})
    path = os.path.join(d, "erros.jsonl")
    assert os.path.exists(path)
    with open(path, encoding="utf-8") as handle:
        lines = [ln for ln in handle.read().splitlines() if ln.strip()]
    assert len(lines) == 1
    rec = json.loads(lines[0])
    assert rec["exc_type"] == "ValueError"
    assert "falha interna detalhada 123" in rec["message"]
    assert rec["where"].endswith(":_boom")          # arquivo:linha:função
    assert "Traceback" in rec["stack"]
    assert rec["contexto"]["path"] == "/api/x"
    assert rec["contexto"]["method"] == "POST"


def test_log_exception_sanitiza_segredos(tmp_path, monkeypatch):
    import nucleo.error_logger as el

    d = _log_dir(tmp_path, monkeypatch)
    try:
        _boom()
    except ValueError as exc:
        el.log_exception(exc, {
            "path": "/api/login", "senha": "segredo123", "token": "abc",
            "chave": "k", "foto_data_url": "data:image/png;base64,ZZZ",
            "chave_publica_jwk": {"x": "1"}, "extra": {"nested": "ok"},
        })
    with open(os.path.join(d, "erros.jsonl"), encoding="utf-8") as handle:
        content = handle.read()
    for secret in ("segredo123", "abc", "data:image/png", '"x": "1"'):
        assert secret not in content
    assert "/api/login" in content
    assert "nested" in content                          # contexto não-proibido permanece


def test_log_exception_rotaciona(tmp_path, monkeypatch):
    import nucleo.error_logger as el

    d = _log_dir(tmp_path, monkeypatch)
    monkeypatch.setattr(el, "_MAX_BYTES", 300)          # força rotação rápida
    for _ in range(20):
        try:
            _boom()
        except ValueError as exc:
            el.log_exception(exc, {"path": "/api/x" * 40})
    assert os.path.exists(os.path.join(d, "erros.jsonl"))
    assert os.path.exists(os.path.join(d, "erros.jsonl.1"))   # backup rotacionado


def test_sem_disco_nao_levanta(tmp_path, monkeypatch):
    import nucleo.error_logger as el

    # Diretório sob um ARQUIVO levanta OSError no makedirs: não deve quebrar o fluxo.
    arquivo = tmp_path / "sou-arquivo"
    arquivo.write_text("x", encoding="utf-8")
    monkeypatch.setenv("FOLHA_PONTO_LOG_DIR", str(arquivo / "logs"))
    monkeypatch.setattr(el, "_loggers", {})
    try:
        _boom()
    except ValueError as exc:
        el.log_exception(exc, None)   # não deve levantar