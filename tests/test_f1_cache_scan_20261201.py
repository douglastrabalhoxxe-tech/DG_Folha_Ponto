"""F1 — PE-02: invalidação Redis incremental, sem KEYS bloqueante."""

from __future__ import annotations

import fnmatch

from servicos.cache_service import invalidate_pattern


class FakeRedis:
    def __init__(self, keys, *, supports_unlink=True):
        self.keys_ = set(keys)
        self.supports_unlink = supports_unlink
        self.keys_called = False
        self.unlink_sizes: list[int] = []
        self.delete_sizes: list[int] = []
        self.scan_calls: list[tuple[str, int]] = []

    def keys(self, pattern):
        self.keys_called = True
        return [key for key in self.keys_ if fnmatch.fnmatch(key, pattern)]

    def scan_iter(self, match=None, count=None):
        self.scan_calls.append((match, count))
        yield from [key for key in sorted(self.keys_) if fnmatch.fnmatch(key, match)]

    def unlink(self, *keys):
        if not self.supports_unlink:
            raise AttributeError("UNLINK indisponível neste servidor")
        self.unlink_sizes.append(len(keys))
        for key in keys:
            self.keys_.discard(key)
        return len(keys)

    def delete(self, *keys):
        self.delete_sizes.append(len(keys))
        for key in keys:
            self.keys_.discard(key)
        return len(keys)


def _keys_1200():
    return [f"analytics:t1:{index}" for index in range(1200)] + ["outro:x"]


def test_invalida_em_lotes_sem_usar_keys():
    redis = FakeRedis(_keys_1200())
    assert invalidate_pattern(redis, "analytics:t1:*") == 1200
    assert redis.keys_ == {"outro:x"}
    assert redis.keys_called is False
    assert redis.unlink_sizes == [500, 500, 200]
    assert redis.delete_sizes == []
    assert redis.scan_calls == [("analytics:t1:*", 500)]


def test_fallback_delete_para_servidor_sem_unlink():
    redis = FakeRedis(_keys_1200(), supports_unlink=False)
    assert invalidate_pattern(redis, "analytics:t1:*") == 1200
    assert redis.keys_ == {"outro:x"}
    assert redis.keys_called is False
    assert redis.unlink_sizes == []
    assert redis.delete_sizes == [500, 500, 200]
