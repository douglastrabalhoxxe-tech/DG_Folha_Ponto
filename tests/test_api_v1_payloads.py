import os
import sys
import re
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")


def _app():
    from nucleo.database import set_db_path_for_testing, init_db
    from modelos.funcionarios_model import add_funcionario
    from app import create_app

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    add_funcionario("Ana Souza", "11144477735", "", "", "Analista", 50, "2026-01-01", "Ativo")
    return create_app({"TESTING": True})


def _login(c):
    page = c.get("/login")
    m = re.search(r'name="csrf_token" value="([^"]+)"', page.get_data(as_text=True))
    token = m.group(1) if m else ""
    c.post("/login", data={"username": "admin", "password": "TempTest-2026-A9!", "csrf_token": token})
    return token


def _payload(rule):
    p = {
        "csrf_token": "",
        "mes": 1,
        "ano": 2026,
        "funcionario_id": 1,
        "fid": 1,
        "id": 1,
        "nome": "Teste",
        "cpf": "11144477735",
        "cargo": "Analista",
        "valor_hora": 10,
        "data": "2026-01-05",
        "descricao": "Descricao valida",
        "tipo": "atestado",
        "titulo": "Aviso",
        "mensagem": "Mensagem do aviso",
        "status": "pendente",
        "motivo": "Motivo",
        "data_inicio": "2026-01-01",
        "data_fim": "2026-01-31",
        "valor": 10,
        "quantidade": 1,
        "chave": "abc",
        "identificador_unico": "abc",
        "browser_id": "abc",
        "email": "teste@example.com",
        "senha": "SenhaForte1",
        "username": "novo",
        "permissao": "ponto.view",
        "titulo_2": "x",
        "telefone": "11999999999",
        "endereco": "Rua A",
        "cidade": "Sao Paulo",
        "estado": "SP",
        "cep": "01001000",
        "cnpj": "",
        "pix": "",
        "observacao": "obs",
        "turno": "08:00",
        "entrada1": "08:00",
        "saida1": "17:00",
        "justificativa": "Motivo valido",
        "motivo_2": "x",
        "motivo_3": "x",
        "cancelar": False,
        "confirmar": True,
        "aceite": True,
        "versao": 1,
        "lat": -23.5,
        "lng": -46.6,
        "precisao": 10,
        "uuid_batida": "",
        "data_hora_local": "",
        "b64": "",
        "foto": "",
    }
    return {k: v for k, v in p.items() if v != ""}


def test_todas_rotas_api_v1_post_sem_500():
    app = _app()
    c = app.test_client()
    token = _login(c)
    rotas = sorted(
        {
            str(r.rule)
            for r in app.url_map.iter_rules()
            if "POST" in r.methods and str(r.rule).startswith("/api/v1/")
        }
    )
    falhas = []
    for rule in rotas:
        path = re.sub(r"<[^>]+>", "1", rule)
        data = _payload(rule)
        data["csrf_token"] = token
        try:
            r = c.post(path, json=data, headers={"X-CSRFToken": token})
            if r.status_code == 500:
                falhas.append(path)
        except Exception as e:
            falhas.append(f"{path}: {type(e).__name__}")
    assert not falhas, f"POST /api/v1 com 500: {falhas}"


def test_todas_rotas_api_v1_get_sem_500():
    app = _app()
    c = app.test_client()
    _login(c)
    rotas = sorted(
        {
            str(r.rule)
            for r in app.url_map.iter_rules()
            if "GET" in r.methods and str(r.rule).startswith("/api/v1/")
        }
    )
    falhas = []
    for rule in rotas:
        path = re.sub(r"<[^>]+>", "1", rule)
        try:
            r = c.get(path, follow_redirects=False)
            if r.status_code == 500:
                falhas.append(path)
        except Exception as e:
            falhas.append(f"{path}: {type(e).__name__}")
    assert not falhas, f"GET /api/v1 com 500: {falhas}"


def test_todas_rotas_api_v1_put_patch_delete_sem_500():
    app = _app()
    c = app.test_client()
    token = _login(c)
    falhas = []
    for metodo in ("PUT", "PATCH", "DELETE"):
        rotas = sorted(
            {
                str(r.rule)
                for r in app.url_map.iter_rules()
                if metodo in r.methods and str(r.rule).startswith("/api/v1/")
            }
        )
        for rule in rotas:
            path = re.sub(r"<[^>]+>", "1", rule)
            data = _payload(rule)
            data["csrf_token"] = token
            try:
                r = c.open(path, method=metodo, json=data, headers={"X-CSRFToken": token})
                if r.status_code == 500:
                    falhas.append(f"{metodo} {path}")
            except Exception as e:
                falhas.append(f"{metodo} {path}: {type(e).__name__}")
    assert not falhas, f"Mutacoes /api/v1 com 500: {falhas}"
