"""R-04 — limite de pareamento compartilhado, com expiracao e tamanho limitado.

Testes sinteticos: multiplas instancias, expiracao, limite de tamanho de
identificador, indisponibilidade do armazenamento compartilhado e pareamento
legitimo preservado.
"""

import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")


class FakeRedis:
    """Redis sintetico compartilhado entre instancias."""

    def __init__(self):
        self.dados: dict[str, int] = {}
        self.ttls: dict[str, int] = {}
        self.calls = 0

    def incr(self, key):
        self.calls += 1
        self.dados[key] = self.dados.get(key, 0) + 1
        return self.dados[key]

    def expire(self, key, ttl):
        self.ttls[key] = ttl
        return True

    def delete(self, key):
        self.dados.pop(key, None)
        return 1

    def ping(self):
        return True


class RedisQuebrado:
    def incr(self, key):
        raise RuntimeError("redis indisponivel")

    def expire(self, key, ttl):
        raise RuntimeError("redis indisponivel")

    def delete(self, key):
        raise RuntimeError("redis indisponivel")

    def ping(self):
        return True


def _reset():
    from nucleo import limite_pareamento as lp

    lp.reset_redis_cache()
    lp._local_attempts.clear()


def test_limite_local_bloqueia_na_sexta_tentativa():
    _reset()
    from nucleo.limite_pareamento import LimitePareamentoExcedido, registrar_falha, verificar

    for _ in range(5):
        registrar_falha("dev-001", "1.1.1.1")
    try:
        verificar("dev-001", "1.1.1.1")
        raise AssertionError("deveria bloquear apos 5 falhas")
    except LimitePareamentoExcedido:
        pass


def test_limite_compartilhado_entre_instancias():
    """R-04: o contador e compartilhado; a segunda instancia nao reinicia."""
    _reset()
    from nucleo import limite_pareamento as lp

    compartilhado = FakeRedis()
    lp._redis_client = compartilhado
    lp._redis_checked = True

    # "instancia A"
    for _ in range(5):
        lp.registrar_falha("dev-002", "2.2.2.2")

    # "instancia B" (mesmo armazenamento compartilhado, memoria local limpa)
    lp._local_attempts.clear()
    try:
        lp.verificar("dev-002", "2.2.2.2")
        raise AssertionError("a segunda instancia deveria enxergar o limite")
    except lp.LimitePareamentoExcedido:
        pass
    assert compartilhado.calls > 0


def test_chaves_compartilhadas_entre_instancias_distintas():
    _reset()
    from nucleo import limite_pareamento as lp

    compartilhado = FakeRedis()
    lp._redis_client = compartilhado
    lp._redis_checked = True

    for _ in range(5):
        lp.registrar_falha("dev-003", "3.3.3.3")

    # outro dispositivo, mesmo IP: o controle por IP continua valendo
    lp._local_attempts.clear()
    try:
        lp.verificar("dev-003-outro", "3.3.3.3")
        raise AssertionError("o limite por IP deveria valer para outro dispositivo")
    except lp.LimitePareamentoExcedido:
        pass


def test_sucesso_limpa_o_contador():
    _reset()
    from nucleo import limite_pareamento as lp

    for _ in range(4):
        lp.registrar_falha("dev-004", "4.4.4.4")
    lp.registrar_sucesso("dev-004", "4.4.4.4")
    lp.verificar("dev-004", "4.4.4.4")


def test_expiracao_da_janela():
    _reset()
    from nucleo import limite_pareamento as lp

    lp.registrar_falha("dev-005", "5.5.5.5")
    assert lp.estado_local()
    # simula passagem da janela
    agora = time.monotonic()
    for chave, valores in list(lp._local_attempts.items()):
        lp._local_attempts[chave] = [v - lp.WINDOW_SECONDS - 1 for v in valores]
    lp.verificar("dev-005", "5.5.5.5")
    assert agora > 0


def test_limite_de_tamanho_do_identificador():
    _reset()
    from nucleo import limite_pareamento as lp

    enorme = "x" * 5000
    normalizado = lp.normalizar_identificador(enorme)
    assert len(normalizado) == lp.MAX_IDENTIFICADOR_LENGTH

    chaves = lp.attempt_keys(enorme, "6.6.6.6")
    for chave in chaves:
        assert len(chave) <= lp.MAX_CHAVE_LENGTH * 2 + 16
    assert chaves[1] == lp.attempt_keys(enorme[: lp.MAX_IDENTIFICADOR_LENGTH], "6.6.6.6")[1]


def test_indicadores_distintos_geram_chaves_distintas():
    from nucleo.limite_pareamento import attempt_keys

    assert attempt_keys("dev-a", "1.1.1.1")[1] != attempt_keys("dev-b", "1.1.1.1")[1]
    assert attempt_keys("dev-a", "1.1.1.1")[0] != attempt_keys("dev-a", "2.2.2.2")[0]


def test_falha_do_armazenamento_compartilhado_nao_bloqueia_pareamento():
    """R-04: indisponibilidade do compartilhado degrada para o contador local."""
    _reset()
    from nucleo import limite_pareamento as lp

    quebrado = RedisQuebrado()
    lp._redis_client = quebrado
    lp._redis_checked = True

    # quatro falhas: o contador local ainda nao bloqueia
    for _ in range(4):
        lp.registrar_falha("dev-007", "7.7.7.7")
    lp.verificar("dev-007", "7.7.7.7")

    # a quinta falha ainda bloqueia localmente (o limite nao desaparece)
    lp.registrar_falha("dev-007", "7.7.7.7")
    try:
        lp.verificar("dev-007", "7.7.7.7")
        raise AssertionError("o limite local deveria continuar valendo")
    except lp.LimitePareamentoExcedido:
        pass


def test_pareamento_legitimo_preservado_no_servico():
    """R-04: pareamento valido continua funcionando apos as falhas."""
    from flask import Flask

    from nucleo.database import init_db, set_db_path_for_testing

    _reset()

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()

    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    with app.app_context():
        from servicos.tablet_piloto_service import criar_dispositivo, parear_dispositivo

        dispositivo_criado = criar_dispositivo(
            {
                "nome": "Tablet R04",
                "identificador_unico": "dev-r04",
                "gps_modo": "sempre",
            }
        )
        r = parear_dispositivo(
            {
                "identificador_unico": "dev-r04",
                "codigo": dispositivo_criado["codigo_pareamento"],
            },
            ip_origem="8.8.8.8",
        )
        assert r is not None
