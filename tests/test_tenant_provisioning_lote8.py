"""Cobertura lote 8 — tenant provisioning (serviço + rotas)."""

import io
import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "synthetic-pytest-audit-key-32-characters")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")
# O arquivo faz varios logins no mesmo IP dentro de um minuto; o limite padrao
# de producao (8/min) nao deve alterar este contrato de provisioning.
os.environ.setdefault("FOLHA_PONTO_LOGIN_RATE", "1000 per minute")
os.environ.setdefault("FOLHA_PONTO_API_LOGIN_RATE", "1000 per minute")


def _db():
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    return d, db


def _csrf(page: str) -> str:
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    assert m, "csrf_token não encontrado"
    return m.group(1)


def _login_admin(c):
    c.get("/login")
    with c.application.app_context():
        from modelos import usuarios_model as um

        um.add_usuario("qa.admin", "SenhaForte1", "admin")
    page = c.get("/login").get_data(as_text=True)
    c.post(
        "/login",
        data={"username": "qa.admin", "password": "SenhaForte1", "csrf_token": _csrf(page)},
    )


def test_validate_tenant_domain_port_empresa():
    import pytest

    from servicos import tenant_provisioning_service as svc

    with pytest.raises(ValueError):
        svc._validate("Maiuscula", "app.example.com", 8080, "Empresa")
    with pytest.raises(ValueError):
        svc._validate("ok-tenant", "dominio invalido!", 8080, "Empresa")
    with pytest.raises(ValueError):
        svc._validate("ok-tenant", "app.example.com", 80, "Empresa")
    with pytest.raises(ValueError):
        svc._validate("ok-tenant", "app.example.com", 70000, "Empresa")
    with pytest.raises(ValueError):
        svc._validate("ok-tenant", "app.example.com", 5000, "Empresa")
    with pytest.raises(ValueError):
        svc._validate("ok-tenant", "app.example.com", 8080, "   ")
    # caso válido não levanta
    assert svc._validate("ok-tenant", "app.example.com", 8080, "Empresa") is None


def test_empresa_values_defaults():
    from servicos import tenant_provisioning_service as svc

    v = svc._empresa_values(None, "minha-empresa")
    assert v["empresa_nome"] == "minha-empresa"
    v = svc._empresa_values(
        {"empresa_nome": "  Minha Corp  ", "empresa_cnpj": "123", "empresa_estado": "SP"},
        "t",
    )
    assert v["empresa_nome"] == "Minha Corp"
    assert v["empresa_cnpj"] == "123"
    assert v["empresa_estado"] == "SP"


def test_create_request_ciclo_completo():
    from servicos import tenant_provisioning_service as svc

    d, db = _db()
    request_id = svc.create_request(
        "tenant-teste",
        "app.example.com",
        8080,
        emitir_https=True,
        created_by="admin",
        empresa={"empresa_nome": "Empresa Teste", "empresa_cnpj": "11.222.333/0001-44"},
        logo_filename="logo.png",
        admin_username="admin",
        admin_password_enc="enc:123",
        usar_redis=True,
    )
    assert request_id > 0

    row = svc.get_request(request_id)
    assert row["tenant"] == "tenant-teste"
    assert row["domain"] == "app.example.com"
    assert row["empresa_nome"] == "Empresa Teste"
    assert row["usar_redis"] == 1

    ports = svc.used_ports()
    assert 8080 in ports

    rows = svc.list_requests()
    assert any(r["tenant"] == "tenant-teste" for r in rows)


def test_create_request_duplicado_e_dominio_duplicado():
    from servicos import tenant_provisioning_service as svc

    d, db = _db()
    svc.create_request("tenant-dup", "dup.example.com", 8080)

    import pytest

    with pytest.raises(ValueError, match="tenant"):
        svc.create_request("tenant-dup", "outro.example.com", 8081)

    with pytest.raises(ValueError, match="dominio"):
        svc.create_request("outro-tenant", "dup.example.com", 8082)


def test_create_request_reenfileira_falha_atualiza():
    from nucleo.database import get_conn
    from servicos import tenant_provisioning_service as svc

    d, db = _db()
    request_id = svc.create_request("tenant-re", "re.example.com", 8080)
    with get_conn() as conn:
        conn.execute(
            "UPDATE tenant_provisioning_requests SET status='falha' WHERE id=?",
            (request_id,),
        )
        conn.commit()
    request_id_2 = svc.create_request("tenant-re", "re2.example.com", 8088)
    assert request_id == request_id_2
    row = svc.get_request(request_id)
    assert row["domain"] == "re2.example.com"
    assert row["port"] == 8088
    assert row["status"] == "pendente"


def test_find_free_port_e_erro_sem_porta(monkeypatch):
    d, db = _db()
    import rotas.tenant_provisioning_rotas as rotas

    # portas livres em uma faixa estreita
    port = rotas._find_free_port(65530)
    assert 65530 <= port <= 65535

    # toda porta indisponível → erro
    monkeypatch.setattr(
        rotas,
        "used_ports",
        lambda: set(range(1, 65536)),
    )
    import pytest

    with pytest.raises(ValueError, match="porta"):
        rotas._find_free_port(1)


def test_find_free_port_pulando_reservadas(monkeypatch):
    d, db = _db()
    import rotas.tenant_provisioning_rotas as rotas
    from nucleo.database import get_conn

    # semeia portas ocupadas na tabela → puladas no scan
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO tenant_provisioning_requests (tenant, domain, port, emitir_https, usar_redis, status, created_at, updated_at, empresa_nome) VALUES (?, ?, ?, 1, 0, 'pendente', '2026-01-01', '2026-01-01', 'Reserva')",
            ("reserva-x", "reserva.example.com", 65532),
        )
        conn.commit()
    port = rotas._find_free_port(65530)
    assert port != 65532


def test_save_logo_ok_e_erros(tmp_path, monkeypatch):
    import rotas.tenant_provisioning_rotas as rotas

    rotas.UPLOAD_ROOT = tmp_path / "uploads"

    class _UploadOk:
        filename = "logo.png"
        stream = io.BytesIO(b"\x89PNG\r\n\x1a\n" + b"conteudo-sintetico")

        def save(self, path):
            with open(path, "wb") as fh:
                fh.write(self.stream.getvalue())

    stored = rotas._save_logo("tenant-x", _UploadOk())
    assert stored.endswith("_logo.png")

    class _UploadExe:
        filename = "x.exe"
        stream = io.BytesIO(b"x")

    import pytest

    with pytest.raises(ValueError, match="Logo invalida"):
        rotas._save_logo("tenant-x", _UploadExe())

    class _UploadGrande:
        filename = "grande.png"
        stream = io.BytesIO(b"0" * (3 * 1024 * 1024))

    with pytest.raises(ValueError, match="2 MB"):
        rotas._save_logo("tenant-x", _UploadGrande())


def test_admin_tenants_get_200():
    from app import create_app
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "t.db"))
    init_db()
    app = create_app({"TESTING": True})
    c = app.test_client()
    _login_admin(c)
    r = c.get("/admin/tenants")
    assert r.status_code == 200


def test_admin_tenants_post_ok():
    from app import create_app
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "t.db"))
    init_db()
    app = create_app({"TESTING": True})
    c = app.test_client()
    _login_admin(c)
    page = c.get("/admin/tenants").get_data(as_text=True)
    token = _csrf(page)
    r = c.post(
        "/admin/tenants",
        data={
            "csrf_token": token,
            "empresa_nome": "Empresa Teste",
            "empresa_cnpj": "11.222.333/0001-44",
            "empresa_estado": "SP",
            "domain": "empresa.example.com",
            "port": "8092",
            "emitir_https": "1",
            "usar_redis": "1",
            "admin_password": "SenhaForte1",
            "created_by": "admin",
        },
        follow_redirects=False,
    )
    assert r.status_code == 302
    from servicos.tenant_provisioning_service import list_requests

    rows = list_requests()
    assert any(row["tenant"] == "empresa-teste" for row in rows)


def test_admin_tenants_post_sem_dominio():
    from app import create_app
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "t.db"))
    init_db()
    app = create_app({"TESTING": True})
    c = app.test_client()
    _login_admin(c)
    page = c.get("/admin/tenants").get_data(as_text=True)
    token = _csrf(page)
    r = c.post(
        "/admin/tenants",
        data={
            "csrf_token": token,
            "empresa_nome": "Empresa Sem Dominio",
            "domain": "",
            "admin_password": "SenhaForte1",
        },
        follow_redirects=False,
    )
    assert r.status_code == 302
    from servicos.tenant_provisioning_service import list_requests

    assert list_requests() == []


def test_admin_tenants_post_senha_com_quebra_linha():
    from app import create_app
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "t.db"))
    init_db()
    app = create_app({"TESTING": True})
    c = app.test_client()
    _login_admin(c)
    page = c.get("/admin/tenants").get_data(as_text=True)
    token = _csrf(page)
    r = c.post(
        "/admin/tenants",
        data={
            "csrf_token": token,
            "empresa_nome": "Empresa Quebra",
            "domain": "quebra.example.com",
            "admin_password": "Senha\nForte1",
        },
        follow_redirects=False,
    )
    assert r.status_code == 302
    from servicos.tenant_provisioning_service import list_requests

    assert list_requests() == []


def test_admin_tenants_post_senha_fraca():
    from app import create_app
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "t.db"))
    init_db()
    app = create_app({"TESTING": True})
    c = app.test_client()
    _login_admin(c)
    page = c.get("/admin/tenants").get_data(as_text=True)
    token = _csrf(page)
    r = c.post(
        "/admin/tenants",
        data={
            "csrf_token": token,
            "empresa_nome": "Empresa Fraca",
            "domain": "fraca.example.com",
            "admin_password": "123",
        },
        follow_redirects=False,
    )
    assert r.status_code == 302
    from servicos.tenant_provisioning_service import list_requests

    assert list_requests() == []


def test_admin_tenants_post_tenant_duplicado():
    from app import create_app
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "t.db"))
    init_db()
    app = create_app({"TESTING": True})
    c = app.test_client()
    _login_admin(c)
    page = c.get("/admin/tenants").get_data(as_text=True)
    token = _csrf(page)
    base = {
        "csrf_token": token,
        "empresa_nome": "Empresa Dup",
        "tenant": "empresa-dup",
        "domain": "dup.example.com",
        "port": "8093",
        "admin_password": "SenhaForte1",
    }
    c.post("/admin/tenants", data=base, follow_redirects=False)
    page = c.get("/admin/tenants").get_data(as_text=True)
    token = _csrf(page)
    base["csrf_token"] = token
    base["domain"] = "dup2.example.com"
    base["port"] = "8094"
    r = c.post("/admin/tenants", data=base, follow_redirects=False)
    assert r.status_code == 302
    from servicos.tenant_provisioning_service import list_requests

    assert len(list_requests()) == 1


def test_admin_tenants_viewer_403():
    from app import create_app
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "t.db"))
    init_db()
    app = create_app({"TESTING": True})
    with app.app_context():
        from modelos import usuarios_model as um

        um.add_usuario("viewer", "SenhaForte1", "padrao")
        um.grant_permission("viewer", "portal.view")

    c = app.test_client()
    page = c.get("/login").get_data(as_text=True)
    c.post(
        "/login",
        data={"username": "viewer", "password": "SenhaForte1", "csrf_token": _csrf(page)},
    )
    r = c.get("/admin/tenants")
    assert r.status_code == 403


def test_find_free_port_pulando_ocupadas(monkeypatch):
    import rotas.tenant_provisioning_rotas as rotas

    ocupadas = {65530, 65531}

    class _Sock:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def bind(self, address):
            if address[1] in ocupadas:
                raise OSError("ocupada")

    monkeypatch.setattr(rotas.socket, "socket", lambda *args, **kwargs: _Sock())
    port = rotas._find_free_port(65530)
    assert port == 65532


def test_admin_tenants_flash_integrity_error():
    import sqlite3

    from app import create_app
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "t.db"))
    init_db()
    app = create_app({"TESTING": True})

    import rotas.tenant_provisioning_rotas as rotas

    def _boom(*args, **kwargs):
        raise sqlite3.IntegrityError("UNIQUE constraint failed")

    original = rotas.create_request
    rotas.create_request = _boom
    try:
        c = app.test_client()
        _login_admin(c)
        page = c.get("/admin/tenants").get_data(as_text=True)
        m = re.search(r'name="csrf_token" value="([^"]+)"', page)
        r = c.post(
            "/admin/tenants",
            data={
                "csrf_token": m.group(1),
                "empresa_nome": "Empresa Integrity",
                "domain": "integrity.example.com",
                "port": "8096",
                "admin_password": "SenhaForte1",
            },
            follow_redirects=False,
        )
        assert r.status_code == 302
    finally:
        rotas.create_request = original


def test_admin_tenants_post_com_logo_ok():
    from app import create_app
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "t.db"))
    init_db()
    app = create_app({"TESTING": True})
    from pathlib import Path

    import rotas.tenant_provisioning_rotas as rotas

    rotas.UPLOAD_ROOT = Path(d) / "uploads"

    c = app.test_client()
    _login_admin(c)
    page = c.get("/admin/tenants").get_data(as_text=True)
    token = _csrf(page)

    logo = io.BytesIO(b"\x89PNG\r\n\x1a\n" + b"0" * 100)
    logo.name = "logo.png"
    r = c.post(
        "/admin/tenants",
        data={
            "csrf_token": token,
            "empresa_nome": "Empresa Logo",
            "domain": "logo.example.com",
            "port": "8095",
            "admin_password": "SenhaForte1",
            "logo": (logo, "logo.png"),
        },
        content_type="multipart/form-data",
        follow_redirects=False,
    )
    assert r.status_code == 302
    from servicos.tenant_provisioning_service import list_requests

    rows = list_requests()
    assert any(row["tenant"] == "empresa-logo" for row in rows)
    assert any(row["logo_filename"] for row in rows)
