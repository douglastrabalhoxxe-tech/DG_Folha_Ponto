"""
servicos/cache_service.py — Sistema de Cache com Redis

Fornece caching automático com fallback para modo sem-cache se Redis estiver indisponível.
Usado para cachear queries repetidas, relatórios e dados de funcionários.
"""

import copy
import fnmatch
import json
import logging
import os
import threading
import time
from collections import OrderedDict
from datetime import datetime
from functools import wraps
from typing import Any, cast
from urllib.parse import urlsplit, urlunsplit

import redis

logger = logging.getLogger(__name__)


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _unlink(client: Any, keys: list[Any]) -> int:
    """Remove um lote sem bloquear; DELETE só para servidores antigos."""
    try:
        deleted = client.unlink(*keys)
    except (AttributeError, redis.RedisError):
        deleted = client.delete(*keys)
    if not isinstance(deleted, int):
        raise TypeError("Resposta Redis invalida para exclusao de chaves.")
    return deleted


def invalidate_pattern(
    client: Any, pattern: str, *, scan_count: int = 500, batch_size: int = 500
) -> int:
    """Remove chaves por padrão com SCAN incremental e UNLINK em lotes."""
    keys_iter = client.scan_iter(match=pattern, count=scan_count)
    if isinstance(keys_iter, (str, bytes)) or not hasattr(keys_iter, "__iter__"):
        raise TypeError("Resposta Redis invalida para busca de chaves.")
    removed = 0
    batch: list[Any] = []
    for key in keys_iter:
        batch.append(key)
        if len(batch) >= batch_size:
            removed += _unlink(client, batch)
            batch = []
    if batch:
        removed += _unlink(client, batch)
    return removed


class CacheManager:
    """Gerenciador de cache com suporte a Redis."""

    def __init__(self, redis_url: str | None = None, db: int = 0):
        """
        Inicializar gerenciador de cache.
        
        Args:
            redis_url: URL de conexão Redis (padrão: localhost:6379)
            db: Número do banco de dados Redis (0-15)
        """
        self.redis_url = redis_url or os.getenv('REDIS_URL') or 'redis://localhost:6379/0'
        self.db = db
        self.redis: redis.Redis | None = None
        self.enabled = False
        self.disabled = _env_bool('FOLHA_PONTO_DISABLE_REDIS', True)  # Default to disabled
        self.explicitly_configured = bool(redis_url or os.getenv('REDIS_URL')) and not self.disabled
        self.reconnect_interval_seconds = int(os.getenv('REDIS_RECONNECT_INTERVAL_SECONDS', '30'))
        self.local_cache_enabled = _env_bool('FOLHA_PONTO_LOCAL_CACHE', True)
        try:
            self.local_cache_max_entries = max(
                1, int(os.getenv('FOLHA_PONTO_LOCAL_CACHE_MAX_ENTRIES', '256'))
            )
        except ValueError:
            self.local_cache_max_entries = 256
        self.local_cache_evictions = 0
        self._local_cache: OrderedDict[str, tuple[float | None, Any]] = OrderedDict()
        self._local_lock = threading.RLock()
        self.last_connect_attempt_at = None
        self.last_success_at = None
        self.last_error = None
        self.last_error_at = None
        self.connection_failures = 0
        self.fallback_activations = 0
        self.cache_hits = 0
        self.cache_misses = 0
        self.read_errors = 0
        self.write_errors = 0
        self.set_operations = 0
        self.delete_operations = 0
        self.invalidate_operations = 0
        self.clear_operations = 0
        if self.disabled:
            return
        self._connect()

    @staticmethod
    def _clone(value: Any) -> Any:
        try:
            return copy.deepcopy(value)
        except Exception as exc:
            # L3: log detalhado do erro (mensagem ao usuario preservada).
            from nucleo.error_logger import log_exception
            log_exception(exc, {"origem": "cache", "etapa": "clone"})
            return value

    def _local_get(self, key: str) -> Any | None:
        if not getattr(self, 'local_cache_enabled', True):
            self._increment('cache_misses')
            return None

        now = time.time()
        with getattr(self, '_local_lock', threading.RLock()):
            if not hasattr(self, '_local_cache'):
                self._local_cache = OrderedDict()
            entry = self._local_cache.get(key)
            if entry is None:
                self._increment('cache_misses')
                return None
            expires_at, value = entry
            if expires_at is not None and expires_at <= now:
                self._local_cache.pop(key, None)
                self._increment('cache_misses')
                return None
            self._local_cache.move_to_end(key)
            self._increment('cache_hits')
            return self._clone(value)

    def _local_set(self, key: str, value: Any, ttl: int = 3600) -> bool:
        if not getattr(self, 'local_cache_enabled', True):
            return False

        expires_at = time.time() + max(1, int(ttl or 3600))
        with getattr(self, '_local_lock', threading.RLock()):
            if not hasattr(self, '_local_cache'):
                self._local_cache = OrderedDict()
            now = time.time()
            for expired_key, entry in list(self._local_cache.items()):
                if entry[0] is not None and entry[0] <= now:
                    self._local_cache.pop(expired_key, None)
            self._local_cache[key] = (expires_at, self._clone(value))
            self._local_cache.move_to_end(key)
            limit = max(1, int(getattr(self, 'local_cache_max_entries', 256)))
            while len(self._local_cache) > limit:
                self._local_cache.popitem(last=False)
                self._increment('local_cache_evictions')
        self._increment('set_operations')
        return True

    def _local_delete_pattern(self, pattern: str) -> int:
        if not getattr(self, 'local_cache_enabled', True):
            return 0

        now = time.time()
        deleted = 0
        with getattr(self, '_local_lock', threading.RLock()):
            if not hasattr(self, '_local_cache'):
                self._local_cache = OrderedDict()
            for key, entry in list(self._local_cache.items()):
                expires_at = entry[0]
                expired = expires_at is not None and expires_at <= now
                if expired or fnmatch.fnmatch(key, pattern):
                    self._local_cache.pop(key, None)
                    if not expired:
                        deleted += 1
        if deleted:
            self._increment('invalidate_operations')
        return deleted

    def _local_clear(self) -> bool:
        if not getattr(self, 'local_cache_enabled', True):
            return False

        with getattr(self, '_local_lock', threading.RLock()):
            if not hasattr(self, '_local_cache'):
                self._local_cache = OrderedDict()
            self._local_cache.clear()
        self._increment('clear_operations')
        return True

    def _local_keyspace_size(self) -> int:
        now = time.time()
        with getattr(self, '_local_lock', threading.RLock()):
            if not hasattr(self, '_local_cache'):
                self._local_cache = OrderedDict()
            for key, entry in list(self._local_cache.items()):
                expires_at = entry[0]
                if expires_at is not None and expires_at <= now:
                    self._local_cache.pop(key, None)
            return len(self._local_cache)

    @staticmethod
    def _iso_now() -> str:
        return datetime.now().isoformat(timespec='seconds')

    def _increment(self, attr_name: Any, amount: Any=1):
        setattr(self, attr_name, getattr(self, attr_name, 0) + amount)

    @staticmethod
    def _safe_url(url: Any) -> str:
        try:
            parts = urlsplit(str(url))
            netloc = parts.netloc
            if '@' in netloc:
                credentials, host = netloc.rsplit('@', 1)
                username = credentials.split(':', 1)[0]
                masked = f"{username}:***@{host}" if username else f"***@{host}"
                netloc = masked
            return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))
        except Exception as exc:
            # L3: log detalhado do erro (mensagem ao usuario preservada).
            from nucleo.error_logger import log_exception
            log_exception(exc, {"origem": "cache", "etapa": "mascara_url"})
            return 'redis://***'

    def _activate_fallback(self, error: Any):
        was_enabled = self.enabled
        self.enabled = False
        self.redis = None
        self.last_error = str(error)
        self.last_error_at = self._iso_now()
        self._increment('fallback_activations')
        if self.explicitly_configured or was_enabled:
            logger.warning("Redis em fallback: %s", error)
        else:
            # Silencioso quando Redis não configurado explicitamente
            logger.debug("Redis indisponivel: %s. Operando com cache local.", error)

    def _connect(self):
        """Conectar ao Redis."""
        if self.disabled:
            return

        self.last_connect_attempt_at = time.time()
        try:
            redis_factory = cast(Any, redis.Redis)
            created_client = redis_factory.from_url(
                self.redis_url,
                db=self.db,
                decode_responses=False,
                socket_connect_timeout=5,
                socket_keepalive=True,
            )
            if created_client is None:
                raise redis.ConnectionError("Cliente Redis nao inicializado.")
            client: Any = created_client
            # Testar conexão
            client.ping()
            self.redis = client
            recovered = not self.enabled and self.last_error is not None
            self.enabled = True
            self.last_success_at = self._iso_now()
            self.last_error = None
            self.last_error_at = None
            if recovered:
                logger.info("Redis recuperado e conectado novamente em %s", self._safe_url(self.redis_url))
            else:
                logger.info("Redis conectado em %s", self._safe_url(self.redis_url))
        except (redis.ConnectionError, redis.RedisError) as e:
            self._increment('connection_failures')
            self._activate_fallback(e)

    def _ensure_connection(self):
        if getattr(self, 'disabled', False):
            return False

        if self.enabled:
            return True

        if (
            self.last_connect_attempt_at is None
            or (time.time() - self.last_connect_attempt_at) >= self.reconnect_interval_seconds
        ):
            self._connect()

        return self.enabled

    def get(self, key: str) -> Any | None:
        """
        Recuperar valor do cache.
        
        Args:
            key: Chave do cache
            
        Returns:
            Valor em cache ou None se não encontrado/expirado
        """
        if not self._ensure_connection():
            return self._local_get(key)
        client: Any = self.redis
        if client is None:
            return self._local_get(key)

        try:
            data = client.get(key)
            if data is None:
                self._increment('cache_misses')
                return None

            self._increment('cache_hits')
            self.last_success_at = self._iso_now()
            if isinstance(data, bytes):
                data = data.decode('utf-8')
            if not isinstance(data, (str, bytes, bytearray)):
                raise TypeError("Resposta Redis invalida para leitura de cache.")
            return json.loads(data)
        except (json.JSONDecodeError, TypeError, UnicodeDecodeError, redis.RedisError) as e:
            self._increment('read_errors')
            logger.warning(f"Erro ao recuperar cache {key}: {e}")
            self._activate_fallback(e)
            return self._local_get(key)

    def set(self, key: str, value: Any, ttl: int = 3600) -> bool:
        """
        Armazenar valor no cache.
        
        Args:
            key: Chave do cache
            value: Valor a armazenar
            ttl: Time to live em segundos (padrão: 1 hora)
            
        Returns:
            True se sucesso, False caso contrário
        """
        if not self._ensure_connection():
            return self._local_set(key, value, ttl)
        client: Any = self.redis
        if client is None:
            return self._local_set(key, value, ttl)

        try:
            serialized = json.dumps(
                value,
                ensure_ascii=True,
                separators=(',', ':'),
            ).encode('utf-8')
            client.setex(key, ttl, serialized)
            self._increment('set_operations')
            self.last_success_at = self._iso_now()
            return True
        except (TypeError, ValueError, redis.RedisError) as e:
            self._increment('write_errors')
            logger.warning(f"Erro ao set cache {key}: {e}")
            self._activate_fallback(e)
            return self._local_set(key, value, ttl)

    def delete(self, key: str) -> bool:
        """
        Deletar chave do cache.
        
        Args:
            key: Chave a deletar
            
        Returns:
            True se deletada, False caso contrário
        """
        if not self._ensure_connection():
            deleted = self._local_delete_pattern(key)
            return deleted > 0
        client: Any = self.redis
        if client is None:
            return self._local_delete_pattern(key) > 0

        try:
            client.delete(key)
            self._increment('delete_operations')
            self.last_success_at = self._iso_now()
            return True
        except redis.RedisError as e:
            self._increment('write_errors')
            logger.warning(f"Erro ao deletar cache {key}: {e}")
            self._activate_fallback(e)
            deleted = self._local_delete_pattern(key)
            return deleted > 0

    def invalidate_pattern(self, pattern: str) -> int:
        """
        Invalidar (deletar) todas as chaves que correspondem a um padrão.
        
        Exemplo:
            cache.invalidate_pattern('build_ponto_days:1:*')
            # Deleta: build_ponto_days:1:4:2025, build_ponto_days:1:5:2025, etc
        
        Args:
            pattern: Padrão com wildcards (* para qualquer coisa)
            
        Returns:
            Número de chaves deletadas
        """
        if not self._ensure_connection():
            return self._local_delete_pattern(pattern)
        client: Any = self.redis
        if client is None:
            return self._local_delete_pattern(pattern)

        try:
            deleted = invalidate_pattern(client, pattern)
            if deleted:
                logger.debug(f"Invalidou {deleted} chaves com padrão {pattern}")
                self._increment('invalidate_operations')
                self.last_success_at = self._iso_now()
            return deleted
        except redis.RedisError as e:
            self._increment('write_errors')
            logger.warning(f"Erro ao invalidar padrão {pattern}: {e}")
            self._activate_fallback(e)
            return self._local_delete_pattern(pattern)

    def clear_all(self) -> bool:
        """
        Limpar todo o cache (cuidado!).
        
        Returns:
            True se sucesso
        """
        if not self._ensure_connection():
            return self._local_clear()
        client: Any = self.redis
        if client is None:
            return self._local_clear()

        try:
            client.flushdb()
            logger.info("Cache limpo completamente")
            self._increment('clear_operations')
            self.last_success_at = self._iso_now()
            return True
        except redis.RedisError as e:
            self._increment('write_errors')
            logger.warning(f"Erro ao limpar cache: {e}")
            self._activate_fallback(e)
            return self._local_clear()

    def get_stats(self) -> dict[str, object]:
        """Obter estatísticas do cache."""
        local_enabled = bool(getattr(self, 'local_cache_enabled', True))
        local_keyspace_size = self._local_keyspace_size() if local_enabled else 0
        redis_enabled = bool(getattr(self, 'enabled', False))
        redis_disabled = bool(getattr(self, 'disabled', False))
        redis_configured = bool(getattr(self, 'explicitly_configured', False))
        backend_mode = (
            'redis'
            if redis_enabled
            else 'memory'
            if redis_disabled and local_enabled
            else 'memory_fallback'
            if local_enabled
            else 'disabled'
            if redis_disabled
            else 'fallback'
        )
        base_stats: dict[str, object] = {
            'enabled': redis_enabled or (local_enabled and (redis_disabled or local_keyspace_size > 0)),
            'disabled': redis_disabled,
            'configured': redis_configured,
            'backend_mode': backend_mode,
            'fallback_active': (
                False
                if redis_disabled
                else not redis_enabled and redis_configured
            ),
            'redis_configured': redis_configured,
            'local_cache_enabled': local_enabled,
            'local_keyspace_size': local_keyspace_size,
            'local_cache_max_entries': int(getattr(self, 'local_cache_max_entries', 256)),
            'local_cache_evictions': int(getattr(self, 'local_cache_evictions', 0)),
            'keyspace_size': local_keyspace_size,
            'last_connect_attempt_at': getattr(self, 'last_connect_attempt_at', None),
            'last_success_at': getattr(self, 'last_success_at', None),
            'last_error': getattr(self, 'last_error', None),
            'last_error_at': getattr(self, 'last_error_at', None),
            'connection_failures': getattr(self, 'connection_failures', 0),
            'fallback_activations': getattr(self, 'fallback_activations', 0),
            'cache_hits': getattr(self, 'cache_hits', 0),
            'cache_misses': getattr(self, 'cache_misses', 0),
            'set_operations': getattr(self, 'set_operations', 0),
            'delete_operations': getattr(self, 'delete_operations', 0),
            'invalidate_operations': getattr(self, 'invalidate_operations', 0),
            'clear_operations': getattr(self, 'clear_operations', 0),
            'read_errors': getattr(self, 'read_errors', 0),
            'write_errors': getattr(self, 'write_errors', 0),
        }
        if not self.enabled:
            return base_stats
        client: Any = self.redis
        if client is None:
            return base_stats

        try:
            info = client.info('stats')
            if not isinstance(info, dict):
                raise TypeError("Resposta Redis invalida para estatisticas.")
            redis_info = cast(dict[str, Any], info)
            base_stats.update(
                {
                    'enabled': True,
                    'fallback_active': False,
                    'backend_mode': 'redis',
                    'total_commands_processed': redis_info.get('total_commands_processed', 0),
                    'total_connections_received': redis_info.get('total_connections_received', 0),
                    'keyspace_size': client.dbsize(),
                }
            )
            return base_stats
        except redis.RedisError as exc:
            self._activate_fallback(exc)
            return {
                **base_stats,
                'enabled': False,
                'fallback_active': True,
                'total_commands_processed': 0,
                'total_connections_received': 0,
                'keyspace_size': 0,
            }


# Instância global
cache = CacheManager()


# ── Decorators para uso fácil ──

def cached(ttl: int = 3600, key_prefix: str = ''):
    """
    Decorator para cachear resultado de função automaticamente.
    
    Uso:
        @cached(ttl=300)  # Cache 5 minutos
        def get_relatorio_funcionario(fid, mes, ano):
            return ...
    
    Args:
        ttl: Time to live em segundos
        key_prefix: Prefixo customizado para a chave
        
    Returns:
        Decorator function
    """
    def decorator(func: Any):
        @wraps(func)
        def wrapper(*args: Any, **kwargs: Any):
            # Gerar chave de cache
            prefix = key_prefix or func.__name__
            cache_key = f"{prefix}:{args}:{kwargs}"

            # Tentar recuperar do cache
            cached_result = cache.get(cache_key)
            if cached_result is not None:
                logger.debug(f"Cache hit: {cache_key}")
                return cached_result

            # Executar função e cachear resultado
            result = func(*args, **kwargs)
            cache.set(cache_key, result, ttl)
            logger.debug(f"Cache set: {cache_key} (ttl={ttl}s)")
            return result

        # Anexar função para invalidar cache manualmente
        def invalidate(*args: Any, **kwargs: Any):
            prefix = key_prefix or func.__name__
            cache_key = f"{prefix}:{args}:{kwargs}"
            cache.delete(cache_key)

        wrapper.invalidate = invalidate
        return wrapper

    return decorator


def cache_invalidator(pattern: str):
    """
    Decorator para invalidar cache de um padrão após executar função.
    
    Uso:
        @cache_invalidator('get_funcionarios:*')
        def atualizar_funcionario(fid, ...):
            # ... código ...
            # Ao terminar, invalida cache que matcheia padrão
    
    Args:
        pattern: Padrão de chaves a invalidar
        
    Returns:
        Decorator function
    """
    def decorator(func: Any):
        @wraps(func)
        def wrapper(*args: Any, **kwargs: Any):
            result = func(*args, **kwargs)
            cache.invalidate_pattern(pattern)
            logger.debug(f"Invalidou cache pattern: {pattern}")
            return result

        return wrapper

    return decorator
