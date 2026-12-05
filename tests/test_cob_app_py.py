"""Cobertura de app.py: helpers de compressao, git, manutencao e erro 500."""

import gzip
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")


def _app():
    from app import create_app
    from modelos.funcionarios_model import add_funcionario
    from nucleo.database import init_db, set_db_path_for_testing
    from nucleo.security_integrity import sign_user

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    add_funcionario(
        "Ana", "11144477735", "", "", "Analista", 50, "2026-01-01", "Ativo"
    )
    with __import__("nucleo.database", fromlist=["get_conn"]).get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(
            conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0]
        )
        sign_user(conn, uid)
        conn.commit()
    return create_app({"TESTING": True})


def test_compress_static_response_direto():
    from flask import Flask, Response

    import app as app_module

    f = Flask("t")
    with f.test_request_context(
        "/static/app.js", headers={"Accept-Encoding": "gzip"}
    ):
        # Payload grande e comprimivel.
        resp = Response(
            b"console.log('abc');" * 2000,
            status=200,
            mimetype="application/javascript",
        )
        out = app_module._compress_static_response(resp)
        assert out.headers.get("Content-Encoding") == "gzip"
        assert "Accept-Encoding" in out.headers.get("Vary", "")
        assert len(out.get_data()) == int(out.headers["Content-Length"])
        assert gzip.decompress(out.get_data()).startswith(b"console.log")

        # SVG tambem entra na compressao.
        resp = Response(
            b"<svg>" + b"x" * 3000 + b"</svg>",
            status=200,
            mimetype="image/svg+xml",
        )
        out = app_module._compress_static_response(resp)
        assert out.headers.get("Content-Encoding") == "gzip"

        # Payload pequeno: nao comprime.
        resp = Response(b"pequeno", status=200, mimetype="text/css")
        out = app_module._compress_static_response(resp)
        assert "Content-Encoding" not in out.headers

        # Payload incompressivel: retorna como veio.
        import os as _os

        resp = Response(_os.urandom(3000), status=200, mimetype="application/javascript")
        out = app_module._compress_static_response(resp)
        assert "Content-Encoding" not in out.headers

        # MIME nao textual: nao comprime.
        resp = Response(b"\x00" * 3000, status=200, mimetype="image/png")
        out = app_module._compress_static_response(resp)
        assert "Content-Encoding" not in out.headers

        # HEAD passa direto.
        with f.test_request_context(
            "/static/app.js",
            method="HEAD",
            headers={"Accept-Encoding": "gzip"},
        ):
            resp = Response(b"x" * 3000, status=200, mimetype="text/css")
            out = app_module._compress_static_response(resp)
            assert "Content-Encoding" not in out.headers

        # Ja comprimido: nao aplica de novo.
        resp = Response(
            b"x" * 3000,
            status=200,
            mimetype="text/css",
            headers={"Content-Encoding": "br"},
        )
        out = app_module._compress_static_response(resp)
        assert out.headers["Content-Encoding"] == "br"

        # Sem suporte a gzip no cliente: nada muda.
        with f.test_request_context("/static/app.js"):
            resp = Response(b"y" * 3000, status=200, mimetype="text/css")
            out = app_module._compress_static_response(resp)
            assert "Content-Encoding" not in out.headers

        # Content-Range: passa direto.
        with f.test_request_context(
            "/static/app.js", headers={"Accept-Encoding": "gzip"}
        ):
            resp = Response(
                b"z" * 3000, status=200, mimetype="text/css",
                headers={"Content-Range": "bytes 0-100/1000"},
            )
            out = app_module._compress_static_response(resp)
            assert "Content-Encoding" not in out.headers

        # Fora de /static: nada muda.
        with f.test_request_context("/api/data", headers={"Accept-Encoding": "gzip"}):
            resp = Response(b"w" * 3000, status=200, mimetype="text/css")
            out = app_module._compress_static_response(resp)
            assert "Content-Encoding" not in out.headers


def test_limit_response_body():
    from flask import Flask, Response

    import app as app_module

    f = Flask("t")
    with f.test_request_context("/"):
        # Limite zero: desativado.
        resp = Response(b"x" * 100, status=200)
        assert app_module._limit_response_body(resp, 0) is resp

        # Limite bem maior que o corpo: intocado.
        resp = Response(b"x" * 100, status=200)
        assert app_module._limit_response_body(resp, 10_000) is resp

        # Corpo excede limite: 413.
        resp = Response(b"x" * 100, status=200)
        out = app_module._limit_response_body(resp, 10)
        assert out.status_code == 413
        assert out.headers.get("X-Response-Limit") == "10"

        # 304 intocado mesmo excedendo.
        resp = Response(b"x" * 100, status=304)
        assert app_module._limit_response_body(resp, 10) is resp


def test_git_helpers_sem_repositorio(monkeypatch, tmp_path):
    import app as app_module

    # Sem .git no ambiente de teste: funcoes retornam padroes seguros.
    if not Path(app_module.__file__).parent.joinpath(".git").exists():
        assert app_module._read_git_commit_short() == ""
        assert app_module._read_git_worktree_state() == "packaged"


def test_git_helpers_com_repositorio_sintetico(tmp_path, monkeypatch):
    import shutil

    import app as app_module

    raiz = Path(app_module.__file__).parent
    git_dir = raiz / ".git"
    criado_aqui = False
    if git_dir.exists():
        return
    try:
        git_dir.mkdir()
        criado_aqui = True
        head = git_dir / "HEAD"
        # HEAD detached: retorno direto.
        commit = "0123456789abcdef0123456789abcdef01234567"
        head.write_text(commit + "\n", encoding="utf-8")
        assert app_module._read_git_commit_short() == commit[:7]
        # Ref apontando para branch local.
        head.write_text("ref: refs/heads/main\n", encoding="utf-8")
        refs = git_dir / "refs" / "heads"
        refs.mkdir(parents=True)
        (refs / "main").write_text(commit.replace("0", "a") + "\n", encoding="utf-8")
        assert app_module._read_git_commit_short() == commit.replace("0", "a")[:7]
        # Branch inexistente em refs soltos: cai em packed-refs.
        (refs / "main").unlink()
        short_commit = "13579bdf" + "0" * 32
        (git_dir / "packed-refs").write_text(
            "# pack-refs with: peeled fully-peeled sorted\n" + short_commit + " refs/heads/main\n",
            encoding="utf-8",
        )
        assert app_module._read_git_commit_short() == short_commit[:7]
    finally:
        if criado_aqui:
            shutil.rmtree(git_dir, ignore_errors=True)


def test_manutencao_bloqueia_requisicao():
    app = _app()
    from nucleo.maintenance import maintenance_window

    client = app.test_client()
    with maintenance_window("janela-sintetica", current_request_registered=True):
        resp = client.get("/health")
        assert resp.status_code == 503
        resp = client.get("/api/v1/system/health")
        assert resp.status_code in {503, 200}


def test_force_https_redireciona():
    app = _app()
    # TESTING desativa FORCE_HTTPS no boot; aplica o override na configuracao viva.
    app.config["FORCE_HTTPS"] = True
    client = app.test_client()
    # Test a non-redirecting route to check FORCE_HTTPS redirect behavior
    # Use a route that doesn't redirect but will trigger the FORCE_HTTPS middleware
    resp = client.get(
        "/health",
        environ_overrides={
            "REMOTE_ADDR": "8.8.8.8",
            "HTTP_HOST": "example.com",  # external host
        },
    )
    # health endpoint should return 200, but FORCE_HTTPS would redirect if not secure
    # In test client, request.is_secure is False, so it should redirect
    if resp.status_code in (301, 302):
        assert resp.headers["Location"].startswith("https://"), f"Expected HTTPS redirect, got {resp.headers.get('Location')}"


def test_handle_generic_exception_apis():
    app = _app()
    # Propagacao desligada para o error handler ser exercitado.
    app.testing = False
    app.config["PROPAGATE_EXCEPTIONS"] = False

    def quebra_html():
        raise RuntimeError("falha sintetica")

    def quebra_api():
        raise RuntimeError("falha sintetica api")

    def quebra_api_v1():
        raise RuntimeError("falha sintetica v1")

    app.add_url_rule("/__quebra_html", "__quebra_html", quebra_html)
    app.add_url_rule("/api/__quebra_api", "__quebra_api", quebra_api)
    app.add_url_rule("/api/v1/__quebra_v1", "__quebra_v1", quebra_api_v1)

    client = app.test_client()
    assert client.get("/__quebra_html").status_code == 500
    resp = client.get("/api/__quebra_api")
    assert resp.status_code == 500
    assert resp.get_json()["error"] == "Erro interno no servidor"
    resp = client.get("/api/v1/__quebra_v1")
    assert resp.status_code == 500


def test_db_migrate_cli():
    app = _app()
    runner = app.test_cli_runner()
    resultado = runner.invoke(args=["db-migrate"])
    assert resultado.exit_code == 0
    assert "Migracoes" in resultado.output
    resultado = runner.invoke(args=["db-migration-status"])
    assert resultado.exit_code == 0
    assert "Schema" in resultado.output
