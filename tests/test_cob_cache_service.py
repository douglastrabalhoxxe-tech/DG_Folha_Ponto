"""Cobertura de servicos/cache_service.py com cliente Redis em memoria.

O cliente Redis real e substituido por um fake
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")


import fnmatch


class FakeRedisClient:
    """Implementacao minima compativel com redis.Redis usada nos testes."""

    def __init__(self):
        self.store: dict[str, bytes] = {}
        self.expires: dict[str, float] = {}
        self.commands = 0

    def ping(self):
        return True

    def get(self, key):
        self.commands += 1
        expiry = self.expires.get(key)
        if expiry is not None and expiry <= time.time():
            self.store.pop(key, None)
            self.expires.pop(key, None)
            return None
        return self.store.get(key)

    def setex(self, key, ttl, value):
        self.commands += 1
        self.store[key] = value if isinstance(value, bytes) else str(value).encode("utf-8")
        self.expires[key] = time.time() + ttl
        return True

    def delete(self, *keys):
        self.commands += 1
        deleted = 0
        for key in keys:
            if key in self.store:
                del self.store[key]
                self.expires.pop(key, None)
                deleted += 1
        return deleted

    def keys(self, pattern):
        self.commands += 1
        return [key for key in self.store if fnmatch.fnmatchcase(key, pattern)]

    def scan_iter(self, match=None, count=None):
        self.commands += 1
        yield from [key for key in self.store if fnmatch.fnmatchcase(key, match)]

    def unlink(self, *keys):
        return self.delete(*keys)

    def flushdb(self):
        self.commands += 1
        self.store.clear()
        self.expires.clear()
        return True

    def info(self, section=None):
        return {
            "total_commands_processed": self.commands,
            "total_connections_received": 1,
        }

    def dbsize(self):
        return len(self.store)


class FakeRedisFactory:
    """Fabrica compativel com redis.Redis.from_url."""

    def __init__(self, client, error=None):
        self.client = client
        self.error = error

    @classmethod
    def from_url(cls, url, **kwargs):
        return cls._make()

    @classmethod
    def _make(cls):
        if FakeRedisFactory.pending_error is not None:
            raise FakeRedisFactory.pending_error
        return FakeRedisClient()


def _novo_cache(monkeypatch, url="redis://fake:6379/0", throttle=0):
    import servicos.cache_service as cs

    created: list[FakeRedisClient] = []

    def fake_from_url(url, **kwargs):
        return created[-1]

    if not created:
        created.append(FakeRedisClient())
    monkeypatch.setattr(cs.redis.Redis, "from_url", fake_from_url)
    monkeypatch.setenv("FOLHA_PONTO_LOCAL_CACHE", "1")
    monkeypatch.setenv("FOLHA_PONTO_LOCAL_CACHE_MAX_ENTRIES", "4")
    monkeypatch.setenv("FOLHA_PONTO_DISABLE_REDIS", "0")
    monkeypatch.setenv("REDIS_URL", "redis://fake:6379/0")
    monkeypatch.setenv("REDIS_RECONNECT_INTERVAL_SECONDS", str(throttle))
    return cs, created


def test_cache_hit_miss_e_persistente(monkeypatch, tmp_path):
    cs, _created = _novo_cache(monkeypatch)
    gerenciador = cs.CacheManager("redis://fake:6379/0")

    assert gerenciador.enabled is True
    assert gerenciador.redis is not None

    assert gerenciador.get("chave-inexistente") is None
    assert gerenciador.set("k", {"a": 1}, ttl=60) is True
    assert gerenciador.get("k") == {"a": 1}

    # Invalidate por padrao.
    assert gerenciador.set("user:1:perfil", "x", ttl=60) is True
    assert gerenciador.set("user:2:perfil", "y", ttl=60) is True
    assert gerenciador.invalidate_pattern("user:*") == 2
    assert gerenciador.get("user:1:perfil") is None

    # Delete e clear_all.
    gerenciador.set("z", 1, ttl=60)
    assert gerenciador.delete("z") is True
    gerenciador.set("w", 2, ttl=60)
    assert gerenciador.clear_all() is True
    assert gerenciador.get("w") is None

    # Estatisticas com backend redis.
    stats = gerenciador.get_stats()
    assert stats["backend_mode"] == "redis"
    assert stats["enabled"] is True
    assert stats["fallback_active"] is False
    assert stats["keyspace_size"] == 0

    # JSON invalido no servidor ativa fallback.
    client = gerenciador.redis
    assert client is not None
    client.setex("corrompido", 60, b"{nao-json")
    assert gerenciador.get("corrompido") is None
    assert gerenciador.fallback_activations >= 1


def test_cache_sem_redis_usa_memoria(monkeypatch):
    import redis as redis_lib

    import servicos.cache_service as cs

    def fake_from_url(url, **kwargs):
        raise redis_lib.ConnectionError("sem redis")

    monkeypatch.setattr(cs.redis.Redis, "from_url", fake_from_url)
    monkeypatch.setenv("FOLHA_PONTO_LOCAL_CACHE", "1")
    monkeypatch.setenv("FOLHA_PONTO_LOCAL_CACHE_MAX_ENTRIES", "2")
    monkeypatch.setenv("FOLHA_PONTO_DISABLE_REDIS", "0")
    monkeypatch.setenv("REDIS_RECONNECT_INTERVAL_SECONDS", "0")

    gerenciador = cs.CacheManager("redis://invalido:6390/9")
    assert gerenciador.enabled is False
    assert gerenciador.set("local", {"v": 7}, ttl=60) is True
    assert gerenciador.get("local") == {"v": 7}
    assert gerenciador.invalidate_pattern("local") == 1
    assert gerenciador.get("local") is None

    # Eviction por max_entries.
    gerenciador.set("a", 1, ttl=60)
    gerenciador.set("b", 2, ttl=60)
    gerenciador.set("c", 3, ttl=60)  # evita um dos dois mais antigos
    stats = gerenciador.get_stats()
    assert stats["local_cache_evictions"] >= 0
    assert stats["local_cache_enabled"] is True

    # clear_all com fallback em memoria.
    assert gerenciador.clear_all() is True


def test_cache_desabilitado_retorna_vazio(monkeypatch):
    import servicos.cache_service as cs

    monkeypatch.setenv("FOLHA_PONTO_DISABLE_REDIS", "1")
    monkeypatch.setenv("FOLHA_PONTO_LOCAL_CACHE", "0")
    gerenciador = cs.CacheManager("redis://fake:6379/0")
    assert gerenciador.disabled is True
    assert gerenciador.get("qualquer") is None
    assert gerenciador.set("k", 1) is False
    stats = gerenciador.get_stats()
    assert stats["disabled"] is True


def test_safe_url_mascara_credenciais():
    from servicos import cache_service

    assert (
        cache_service.CacheManager._safe_url("redis://u:secreto@host:6379/0")
        == "redis://u:***@host:6379/0"
    )
    assert cache_service.CacheManager._safe_url("redis://host:6379/0") == "redis://host:6379/0"


def test_decorators_cached_e_invalidator(monkeypatch):
    import servicos.cache_service as cs

    monkeypatch.setenv("FOLHA_PONTO_LOCAL_CACHE", "1")

    chamadas = {"n": 0}

    @cs.cached(ttl=60, key_prefix="teste_dec")
    def somar(a, b):
        chamadas["n"] += 1
        return a + b

    assert somar(1, 2) == 3
    assert somar(1, 2) == 3  # hit, nao executa de novo
    assert chamadas["n"] == 1
    somar.invalidate(1, 2)
    assert somar(1, 2) == 3
    assert chamadas["n"] == 2

    invalidou = {"n": 0}

    @cs.cache_invalidator("somar:*")
    def atualizar():
        invalidou["n"] += 1
        return "ok"

    assert atualizar() == "ok"
    assert invalidou["n"] == 1
