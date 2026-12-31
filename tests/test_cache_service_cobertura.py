"""Cobertura direta de servicos/cache_service.py — caminhos de erro e fallback."""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "0")
os.environ.setdefault("REDIS_URL", "redis://fake:6379/0")
os.environ.setdefault("FOLHA_PONTO_LOCAL_CACHE", "1")
os.environ.setdefault("FOLHA_PONTO_LOCAL_CACHE_MAX_ENTRIES", "4")
os.environ.setdefault("REDIS_RECONNECT_INTERVAL_SECONDS", "0")


def _client():
    class FakeRedis:
        def ping(self):
            return True

        def get(self, key):
            return None

        def setex(self, key, ttl, value):
            return True

        def delete(self, *keys):
            return len(keys)

        def keys(self, pattern):
            return []

        def flushdb(self):
            return True

        def info(self, section=None):
            return {"total_commands_processed": 1, "total_connections_received": 1}

        def dbsize(self):
            return 0

    return FakeRedis()


def _manager(monkeypatch, *, redis_client=None, enabled=True, redis_disabled=False):
    import servicos.cache_service as cs

    manager = cs.CacheManager.__new__(cs.CacheManager)
    manager.redis_url = "redis://fake:6379/0"
    manager.db = 0
    manager.redis = redis_client if redis_client is not None else _client()
    manager.enabled = enabled
    manager.disabled = redis_disabled
    manager.explicitly_configured = not redis_disabled
    manager.reconnect_interval_seconds = 0
    manager.local_cache_enabled = True
    manager.local_cache_max_entries = 4
    manager.local_cache_evictions = 0
    manager.last_connect_attempt_at = None
    manager.last_success_at = None
    manager.last_error = None
    manager.last_error_at = None
    manager.connection_failures = 0
    manager.fallback_activations = 0
    manager.cache_hits = 0
    manager.cache_misses = 0
    manager.read_errors = 0
    manager.write_errors = 0
    manager.set_operations = 0
    manager.delete_operations = 0
    manager.invalidate_operations = 0
    manager.clear_operations = 0
    from collections import OrderedDict

    manager._local_cache = OrderedDict()
    manager._local_lock = __import__("threading").RLock()
    return manager


# ============================================================================
# A) _clone e local cache
# ============================================================================

def test_clone_objeto_nao_deepcopiavel():
    from servicos.cache_service import CacheManager

    class _NaoDeepcopy:
        def __deepcopy__(self, memo):
            raise TypeError("no deepcopy")

    original = _NaoDeepcopy()
    assert CacheManager._clone(original) is original


def test_local_get_sem_cache_local(monkeypatch):
    manager = _manager(monkeypatch, redis_client=None, enabled=False, redis_disabled=True)
    manager.local_cache_enabled = False
    assert manager._local_get("k") is None
    assert manager.cache_misses == 1


def test_local_get_expira_e_some(monkeypatch):
    manager = _manager(monkeypatch)
    past = time.time() - 10
    manager._local_cache["k"] = (past, "valor")
    assert manager._local_get("k") is None
    assert "k" not in manager._local_cache


def test_local_set_e_eviction(monkeypatch):
    manager = _manager(monkeypatch)
    manager.local_cache_max_entries = 1
    assert manager._local_set("a", "A", ttl=60) is True
    assert manager._local_set("b", "B", ttl=60) is True
    assert "a" not in manager._local_cache
    assert "b" in manager._local_cache


def test_local_set_sem_cache_local(monkeypatch):
    manager = _manager(monkeypatch)
    manager.local_cache_enabled = False
    assert manager._local_set("a", "A", ttl=60) is False


def test_local_delete_pattern_remove(monkeypatch):
    manager = _manager(monkeypatch)
    manager._local_set("user:1:perfil", "a", ttl=60)
    manager._local_set("user:2:perfil", "b", ttl=60)
    manager._local_set("outro", "c", ttl=60)
    deleted = manager._local_delete_pattern("user:*")
    assert deleted == 2
    assert "user:1:perfil" not in manager._local_cache
    assert "outro" in manager._local_cache


def test_local_delete_pattern_expirados(monkeypatch):
    manager = _manager(monkeypatch)
    past = time.time() - 10
    manager._local_cache["exp"] = (past, "gone")
    manager._local_cache["keep"] = (time.time() + 100, "keep")
    deleted = manager._local_delete_pattern("exp*")
    assert "keep" in manager._local_cache
    assert "exp" not in manager._local_cache
    assert deleted == 0  # expirado remove sem contabilizar


def test_local_delete_pattern_contabiliza_live(monkeypatch):
    manager = _manager(monkeypatch)
    manager._local_cache["user:live"] = (time.time() + 100, "keep")
    deleted = manager._local_delete_pattern("user:*")
    assert deleted == 1
    assert "user:live" not in manager._local_cache


# ============================================================================
# B) get com fallback e respostas invalidas
# ============================================================================

def test_get_redis_resposta_nao_dict_invalida(monkeypatch):
    class _ResponseBad:
        def get(self, key):
            return b"123"  # json 123 -> valid json float? 123 is valid JSON

    manager = _manager(monkeypatch, redis_client=_ResponseBad(), enabled=True)
    # 123 is valid JSON so returns value 123; test bytes decode path
    assert manager.get("k") == 123


def test_get_redis_resposta_tipo_invalido(monkeypatch):
    class _ResponseBadType:
        def get(self, key):
            return 12345

    manager = _manager(monkeypatch, redis_client=_ResponseBadType(), enabled=True)
    # not bytes/str/bytearray -> TypeError -> fallback to local_get -> None
    assert manager.get("k") is None
    assert manager.read_errors == 1
    assert manager.fallback_activations == 1


def test_get_redis_erro_redis(monkeypatch):
    import redis

    class _ResponseErr:
        def get(self, key):
            raise redis.RedisError("boom")

    manager = _manager(monkeypatch, redis_client=_ResponseErr(), enabled=True)
    assert manager.get("k") is None
    assert manager.read_errors == 1


def test_get_redis_indisponivel(monkeypatch):
    manager = _manager(monkeypatch, redis_client=None, enabled=False)
    assert manager.get("k") is None


def test_get_redis_recupera_apos_erro(monkeypatch):
    import servicos.cache_service as cs

    class _Client:
        def ping(self):
            return True

    monkeypatch.setattr(
        cs.redis.Redis,
        "from_url",
        classmethod(lambda cls, url, **kw: _Client()),
    )
    manager = _manager(monkeypatch, enabled=False)
    manager.last_error = "erro anterior"
    manager.last_error_at = "ontem"
    manager._connect()
    assert manager.enabled is True
    assert manager.last_error is None


def test_ensure_connection_desabilitado(monkeypatch):
    manager = _manager(monkeypatch, enabled=False, redis_disabled=True)
    assert manager._ensure_connection() is False


# ============================================================================
# C) set/delete com fallback e respostas invalidas
# ============================================================================

def test_set_redis_serializa_e_grava(monkeypatch):
    class _Store:
        def __init__(self):
            self.store = {}

        def setex(self, key, ttl, value):
            self.store[key] = value
            return True

    client = _Store()
    manager = _manager(monkeypatch, redis_client=client, enabled=True)
    assert manager.set("k", {"n": 1}, ttl=30) is True
    assert "k" in client.store
    assert manager.last_success_at is not None


def test_set_redis_erro(monkeypatch):
    import redis

    class _StoreErr:
        def setex(self, key, ttl, value):
            raise redis.RedisError("boom")

    manager = _manager(monkeypatch, redis_client=_StoreErr(), enabled=True)
    assert manager.set("k", "v", ttl=60) is True  # fallback local_set funciona
    assert manager.write_errors >= 1


def test_set_redis_indisponivel(monkeypatch):
    manager = _manager(monkeypatch, redis_client=None, enabled=False)
    assert manager.set("k", "v", ttl=60) is True  # local_set


def test_delete_redis_funciona(monkeypatch):
    class _Store:
        def delete(self, *keys):
            return 1

    manager = _manager(monkeypatch, redis_client=_Store(), enabled=True)
    assert manager.delete("k") is True
    assert manager.delete_operations >= 1


def test_delete_redis_erro(monkeypatch):
    import redis

    class _StoreErr:
        def delete(self, *keys):
            raise redis.RedisError("boom")

    manager = _manager(monkeypatch, redis_client=_StoreErr(), enabled=True)
    assert manager.delete("k") is False
    assert manager.write_errors >= 1


def test_delete_redis_indisponivel(monkeypatch):
    manager = _manager(monkeypatch, redis_client=None, enabled=False)
    assert manager.delete("k") is False


# ============================================================================
# D) invalidate / clear_all / stats com Redis fake
# ============================================================================

def test_invalidate_pattern_redis(monkeypatch):
    class _Store:
        def scan_iter(self, match=None, count=None):
            yield from ["user:1:perfil", "user:2:perfil"]

        def unlink(self, *keys):
            return len(keys)

    manager = _manager(monkeypatch, redis_client=_Store(), enabled=True)
    assert manager.invalidate_pattern("user:*") == 2


def test_invalidate_pattern_keys_invalidas(monkeypatch):
    class _Store:
        def scan_iter(self, match=None, count=None):
            return "notalist"

    manager = _manager(monkeypatch, redis_client=_Store(), enabled=True)
    try:
        manager.invalidate_pattern("user:*")
        raise AssertionError()
    except TypeError as exc:
        assert "chaves" in str(exc)


def test_invalidate_pattern_delete_invalido(monkeypatch):
    class _Store:
        def scan_iter(self, match=None, count=None):
            yield "user:1:perfil"

        def delete(self, *keys):
            return "notanint"

    manager = _manager(monkeypatch, redis_client=_Store(), enabled=True)
    try:
        manager.invalidate_pattern("user:*")
        raise AssertionError()
    except TypeError as exc:
        assert "exclusao" in str(exc)


def test_invalidate_pattern_erro(monkeypatch):
    import redis

    class _StoreErr:
        def scan_iter(self, match=None, count=None):
            raise redis.RedisError("boom")

    manager = _manager(monkeypatch, redis_client=_StoreErr(), enabled=True)
    manager._local_set("user:1:perfil", "x", ttl=60)
    assert manager.invalidate_pattern("user:*") == 1  # fallback local


def test_invalidate_pattern_redis_indisponivel(monkeypatch):
    manager = _manager(monkeypatch, redis_client=None, enabled=False)
    assert manager.invalidate_pattern("user:*") == 0


def test_clear_all_redis(monkeypatch):
    class _Store:
        def flushdb(self):
            return True

    manager = _manager(monkeypatch, redis_client=_Store(), enabled=True)
    assert manager.clear_all() is True
    assert manager.clear_operations == 1


def test_clear_all_redis_erro(monkeypatch):
    import redis

    class _StoreErr:
        def flushdb(self):
            raise redis.RedisError("boom")

    manager = _manager(monkeypatch, redis_client=_StoreErr(), enabled=True)
    assert manager.clear_all() is True  # fallback local_clear


def test_clear_all_redis_indisponivel(monkeypatch):
    manager = _manager(monkeypatch, redis_client=None, enabled=False)
    assert manager.clear_all() is True


def test_get_stats_com_redis(monkeypatch):
    class _Store:
        def info(self, section=None):
            return {"total_commands_processed": 42, "total_connections_received": 3}

        def dbsize(self):
            return 7

    manager = _manager(monkeypatch, redis_client=_Store(), enabled=True)
    stats = manager.get_stats()
    assert stats["backend_mode"] == "redis"
    assert stats["keyspace_size"] == 7
    assert stats["total_commands_processed"] == 42


def test_get_stats_redis_info_invalida(monkeypatch):
    class _Store:
        def info(self, section=None):
            return "notadict"

    manager = _manager(monkeypatch, redis_client=_Store(), enabled=True)
    try:
        manager.get_stats()
        raise AssertionError()
    except TypeError as exc:
        assert "invalida" in str(exc)


def test_get_stats_redis_erro(monkeypatch):
    import redis

    class _StoreErr:
        def info(self, section=None):
            raise redis.RedisError("boom")

    manager = _manager(monkeypatch, redis_client=_StoreErr(), enabled=True)
    stats = manager.get_stats()
    assert stats["enabled"] is False
    assert stats["fallback_active"] is True


def test_get_stats_sem_redis(monkeypatch):
    manager = _manager(monkeypatch, redis_client=None, enabled=False, redis_disabled=True)
    stats = manager.get_stats()
    assert stats["backend_mode"] in {"memory", "memory_fallback", "disabled"}
    assert "local_cache_enabled" in stats


# ============================================================================
# E) consts de fallback de conexão
# ============================================================================

def test_connect_recover_apos_falha(monkeypatch):
    import servicos.cache_service as cs

    attempts = {"n": 0}

    class _Client:
        def ping(self):
            return True

    def fake_from_url(url, **kwargs):
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise cs.redis.ConnectionError("primeira falha")
        return _Client()

    monkeypatch.setattr(cs.redis.Redis, "from_url", fake_from_url)
    monkeypatch.setenv("REDIS_URL", "redis://fake/0")
    monkeypatch.setenv("FOLHA_PONTO_DISABLE_REDIS", "0")
    manager = cs.CacheManager("redis://fake/0")
    assert manager.enabled is False
    manager._connect()
    assert manager.enabled is True


# ============================================================================
# F) Restantes de comportamento defensivo
# ============================================================================

def test_local_cache_max_entries_invalida(monkeypatch):
    import servicos.cache_service as cs

    monkeypatch.setenv("FOLHA_PONTO_LOCAL_CACHE_MAX_ENTRIES", "notanint")
    monkeypatch.setenv("FOLHA_PONTO_DISABLE_REDIS", "1")
    manager = cs.CacheManager()
    assert manager.local_cache_max_entries == 256


def test_local_cache_attribute_reinicializado(monkeypatch):
    manager = _manager(monkeypatch)
    del manager._local_cache
    assert manager._local_get("k") is None
    manager._local_set("k", "v", ttl=60)
    del manager._local_cache
    manager._local_delete_pattern("*")
    del manager._local_cache
    manager._local_clear()
    del manager._local_cache
    manager._local_keyspace_size()


def test_safe_url_exception_retorna_mascarado(monkeypatch):
    manager = _manager(monkeypatch)

    class _Boom:
        def __str__(self):
            raise ValueError("boom")

    assert manager._safe_url(_Boom()) == "redis://***"


def test_connect_url_indisponivel_log_fallback(monkeypatch):
    import servicos.cache_service as cs

    monkeypatch.delenv("REDIS_URL", raising=False)
    monkeypatch.setenv("FOLHA_PONTO_DISABLE_REDIS", "0")
    monkeypatch.setenv("FOLHA_PONTO_LOCAL_CACHE", "1")

    def fake_from_url(*a, **kw):
        raise cs.redis.ConnectionError("sem redis")

    monkeypatch.setattr(cs.redis.Redis, "from_url", fake_from_url)
    manager = cs.CacheManager()
    assert manager.enabled is False


def test_connect_disabled_retorna_cedo(monkeypatch):
    import servicos.cache_service as cs

    monkeypatch.setenv("FOLHA_PONTO_DISABLE_REDIS", "1")
    manager = cs.CacheManager()
    assert manager.disabled is True
    # disabled -> _connect retorna imediatamente
    assert manager._connect() is None


def test_connect_sem_client_inicializado(monkeypatch):
    import servicos.cache_service as cs

    def fake_from_url(*a, **kw):
        return None

    monkeypatch.setattr(cs.redis.Redis, "from_url", fake_from_url)
    monkeypatch.setenv("FOLHA_PONTO_DISABLE_REDIS", "0")
    monkeypatch.setenv("REDIS_URL", "redis://fake/0")
    manager = cs.CacheManager.__new__(cs.CacheManager)
    manager.redis_url = "redis://fake/0"
    manager.db = 0
    manager.redis = None
    manager.enabled = False
    manager.disabled = False
    manager.explicitly_configured = True
    manager.reconnect_interval_seconds = 0
    manager.local_cache_enabled = False
    manager.local_cache_max_entries = 4
    manager.local_cache_evictions = 0
    manager.last_connect_attempt_at = None
    manager.last_success_at = None
    manager.last_error = None
    manager.last_error_at = None
    manager.connection_failures = 0
    manager.fallback_activations = 0
    manager.cache_hits = 0
    manager.cache_misses = 0
    manager.read_errors = 0
    manager.write_errors = 0
    manager.set_operations = 0
    manager.delete_operations = 0
    manager.invalidate_operations = 0
    manager.clear_operations = 0
    from collections import OrderedDict

    manager._local_cache = OrderedDict()
    import threading

    manager._local_lock = threading.RLock()
    manager._connect()
    assert manager.enabled is False
    assert manager.last_error is not None


def test_get_client_none_com_redis_habilitado(monkeypatch):
    manager = _manager(monkeypatch)
    manager.enabled = True
    manager.redis = None
    assert manager.get("k") is None
    assert manager.set("k", "v") is True
    assert manager.delete("k") is True  # fallback local removeu chave existente
    assert manager.delete("k") is False  # fallback local nao encontra mais
    assert manager.invalidate_pattern("nada:*") == 0
    assert manager.clear_all() is True


def test_get_stats_sem_redis_habilitado(monkeypatch):
    manager = _manager(monkeypatch)
    manager.enabled = True
    manager.redis = None
    stats = manager.get_stats()
    assert stats["backend_mode"] == "redis"
    assert stats["enabled"] is True
    assert "total_commands_processed" not in stats


def test_invalidate_pattern_sem_chaves(monkeypatch):
    class _Store:
        def scan_iter(self, match=None, count=None):
            return iter(())

    manager = _manager(monkeypatch, redis_client=_Store(), enabled=True)
    assert manager.invalidate_pattern("nada:*") == 0


def test_local_set_com_expirados_e_cache_ausente(monkeypatch):
    manager = _manager(monkeypatch)
    del manager._local_cache
    past = time.time() - 10
    manager._local_set("k", "v", ttl=60)
    assert "k" in manager._local_cache
    manager._local_cache["velho"] = (past, "expirado")
    manager._local_set("novo", "v", ttl=60)
    assert "velho" not in manager._local_cache


def test_local_delete_pattern_com_cache_desabilitado(monkeypatch):
    manager = _manager(monkeypatch)
    manager.local_cache_enabled = False
    assert manager._local_delete_pattern("*") == 0


def test_local_clear_com_cache_desabilitado(monkeypatch):
    manager = _manager(monkeypatch)
    manager.local_cache_enabled = False
    assert manager._local_clear() is False


def test_tamanho_do_cache_local_descarta_expirados(monkeypatch):
    manager = _manager(monkeypatch)
    manager._local_cache["velho"] = (time.time() - 1, "x")
    manager._local_cache["vivo"] = (time.time() + 60, "y")
    manager._local_cache["sem_prazo"] = (None, "z")
    assert manager._local_keyspace_size() == 2
    assert "velho" not in manager._local_cache
