from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from collections.abc import Callable, Mapping, Sequence
from contextlib import AbstractContextManager
from datetime import datetime
from pathlib import Path
from typing import cast

import servicos.android_apk_service as android_apk_service
import servicos.tablet_piloto_db as tablet_piloto_db
import servicos.tablet_piloto_service as tablet_piloto_service


BASE_DIR = Path(__file__).resolve().parent.parent
APK_VERSION_RE = re.compile(r"(\d+\.\d+\.\d+-interno\.\d+)", re.IGNORECASE)
ACEITE_AREAS = ("tecnico", "operacional", "juridico")
JsonObject = dict[str, object]

android_apk_publicados = cast(
    Callable[[], dict[str, object]],
    getattr(android_apk_service, "android_apk_publicados"),
)
serializar_android_apk_info = cast(
    Callable[[object], JsonObject],
    getattr(android_apk_service, "serializar_android_apk_info"),
)
get_tablet_conn = cast(
    Callable[[], AbstractContextManager[sqlite3.Connection]],
    getattr(tablet_piloto_db, "get_tablet_conn"),
)
init_tablet_piloto_db = cast(
    Callable[[], None],
    getattr(tablet_piloto_db, "init_tablet_piloto_db"),
)
listar_apk_historico = cast(
    Callable[..., list[JsonObject]],
    getattr(tablet_piloto_service, "listar_apk_historico"),
)
listar_dispositivos = cast(
    Callable[[], list[JsonObject]],
    getattr(tablet_piloto_service, "listar_dispositivos"),
)


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as apk_file:
        for chunk in iter(lambda: apk_file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _safe_json(value: object) -> JsonObject:
    if not isinstance(value, (str, bytes, bytearray)):
        return {}
    try:
        loaded: object = json.loads(value or "{}")
    except (TypeError, json.JSONDecodeError):
        return {}
    if not isinstance(loaded, dict):
        return {}
    raw = cast(dict[object, object], loaded)
    return {str(key): item for key, item in raw.items()}


def _normalizar_apk_tipo(value: object) -> str:
    tipo = str(value or "ponto").strip().lower()
    if tipo not in {"portal", "ponto"}:
        raise ValueError("Tipo de APK invalido.")
    return tipo


def _classificar_apk(path: str | Path) -> str:
    name = Path(path).name
    if "Kiosque-Fixo" in name or "Ponto-Tec-Corte-Ponto" in name or "-Ponto-" in name:
        return "ponto"
    if "Portal-do-Funcionario" in name or "Ponto-Tec-Corte" in name:
        return "portal"
    return ""


def _extrair_versao(path: str | Path) -> str:
    match = APK_VERSION_RE.search(Path(path).name)
    return match.group(1) if match else ""


def _apk_search_dirs(apks_publicados: Mapping[str, Mapping[str, object]]) -> list[Path]:
    dirs: set[Path] = {BASE_DIR / "runtime" / "apk"}
    for item in apks_publicados.values():
        path_text = str(item.get("path_text") or "")
        if path_text:
            dirs.add(Path(path_text).parent)
    return [path for path in dirs if path.exists()]


def _rollback_candidates(
    apk_tipo: str,
    publicado: Mapping[str, object],
    search_dirs: Sequence[Path],
) -> list[JsonObject]:
    current_sha = str(publicado.get("sha256") or "").upper()
    candidates: list[JsonObject] = []
    seen: set[str] = set()
    for directory in search_dirs:
        for path in directory.glob("*.apk"):
            if _classificar_apk(path) != apk_tipo:
                continue
            try:
                sha256 = _sha256_file(path)
            except OSError:
                continue
            if current_sha and sha256 == current_sha:
                continue
            key = str(path.resolve())
            if key in seen:
                continue
            seen.add(key)
            stat = path.stat()
            candidates.append(
                {
                    "filename": path.name,
                    "path": str(path),
                    "version": _extrair_versao(path),
                    "sha256": sha256,
                    "size_bytes": stat.st_size,
                    "modified_at": datetime.fromtimestamp(stat.st_mtime).isoformat(
                        timespec="seconds"
                    ),
                }
            )
    candidates.sort(key=lambda item: str(item["modified_at"]), reverse=True)
    return candidates


def _release_events(limit: int = 100) -> list[JsonObject]:
    init_tablet_piloto_db()
    with get_tablet_conn() as conn:
        rows = conn.execute(
            """
            SELECT *
            FROM tablet_auditoria
            WHERE entidade='apk_release'
            ORDER BY criado_em DESC, id DESC
            LIMIT ?
            """,
            (max(1, min(int(limit or 100), 200)),),
        ).fetchall()
    events: list[JsonObject] = []
    for row in rows:
        item = dict(row)
        item["detalhes"] = _safe_json(item.get("detalhes_json"))
        item.pop("detalhes_json", None)
        events.append(item)
    return events


def _latest_aceites(
    events: Sequence[Mapping[str, object]],
) -> dict[str, JsonObject]:
    result: dict[str, JsonObject] = {
        area: {
            "area": area,
            "status": "pendente",
            "responsavel": "",
            "observacao": "",
            "atualizado_em": "",
        }
        for area in ACEITE_AREAS
    }
    for event in sorted(events, key=lambda item: str(item.get("criado_em") or "")):
        if event.get("acao") != "registrar_aceite":
            continue
        detalhes_value = event.get("detalhes")
        detalhes: Mapping[str, object]
        if isinstance(detalhes_value, Mapping):
            detalhes = cast(Mapping[str, object], detalhes_value)
        else:
            detalhes = {}
        area = str(detalhes.get("area") or "").strip().lower()
        if area not in result:
            continue
        result[area] = {
            "area": area,
            "status": str(detalhes.get("status") or "pendente").strip().lower(),
            "responsavel": str(detalhes.get("responsavel") or ""),
            "observacao": str(detalhes.get("observacao") or ""),
            "atualizado_em": event.get("criado_em") or "",
        }
    return result


def _simulacoes(events: Sequence[Mapping[str, object]]) -> list[JsonObject]:
    result: list[JsonObject] = []
    for event in events:
        if event.get("acao") != "registrar_simulacao":
            continue
        item: JsonObject = {
            "id": event.get("id"),
            "criado_em": event.get("criado_em") or "",
            "origem": event.get("origem") or "",
        }
        detalhes = event.get("detalhes")
        if isinstance(detalhes, Mapping):
            detalhes_map = cast(Mapping[str, object], detalhes)
            item.update(detalhes_map)
        result.append(item)
    return result


def obter_controle_release_apk() -> JsonObject:
    publicados: dict[str, JsonObject] = {
        key: serializar_android_apk_info(value)
        for key, value in android_apk_publicados().items()
    }
    search_dirs = _apk_search_dirs(publicados)
    rollback: dict[str, list[JsonObject]] = {
        apk_tipo: _rollback_candidates(apk_tipo, publicado, search_dirs)
        for apk_tipo, publicado in publicados.items()
    }
    eventos = _release_events()
    simulacoes = _simulacoes(eventos)
    aceites = _latest_aceites(eventos)
    dispositivos = listar_dispositivos()
    historico = listar_apk_historico(limit=80)

    update_ok = any(
        item.get("acao_simulada") == "atualizacao"
        and item.get("resultado") in {"ok", "aprovado", "sucesso"}
        for item in simulacoes
    )
    rollback_ok = any(
        item.get("acao_simulada") == "rollback"
        and item.get("resultado") in {"ok", "aprovado", "sucesso"}
        for item in simulacoes
    )
    aceites_ok = all(item["status"] == "aprovado" for item in aceites.values())
    dispositivos_atualizados: list[JsonObject] = []
    for item in dispositivos:
        apk_status = item.get("apk_status")
        if (
            isinstance(apk_status, Mapping)
            and cast(Mapping[str, object], apk_status).get("status") == "atualizado"
        ):
            dispositivos_atualizados.append(item)

    criterios = {
        "distribuicao_autenticada": True,
        "rollback_preservado": any(rollback.values()),
        "versoes_publicadas": all(item.get("available") for item in publicados.values()),
        "historico_por_aparelho": bool(historico),
        "aparelhos_atualizados": bool(dispositivos_atualizados),
        "simulacao_atualizacao_ok": update_ok,
        "simulacao_rollback_ok": rollback_ok,
        "aceites_registrados": aceites_ok,
    }
    status = "ok" if all(criterios.values()) else "pendente"
    pendencias = [key for key, ok in criterios.items() if not ok]

    return {
        "status": status,
        "gerado_em": _now_iso(),
        "apks_publicados": publicados,
        "rollback": rollback,
        "dispositivos": dispositivos,
        "historico_apk": historico,
        "simulacoes": simulacoes,
        "aceites": aceites,
        "criterios": criterios,
        "pendencias": pendencias,
        "procedimento": "docs/PROCEDIMENTO_ATUALIZACAO_ROLLBACK_APK.md",
    }


def registrar_simulacao_release_apk(
    payload: Mapping[str, object] | None,
    origem: str = "admin",
) -> JsonObject:
    payload = payload or {}
    apk_tipo = _normalizar_apk_tipo(payload.get("apk_tipo"))
    acao = str(payload.get("acao_simulada") or payload.get("acao") or "").strip().lower()
    if acao not in {"atualizacao", "rollback"}:
        raise ValueError("Acao simulada invalida.")
    resultado = str(payload.get("resultado") or "").strip().lower()
    if resultado not in {"ok", "aprovado", "sucesso", "falha", "reprovado"}:
        raise ValueError("Resultado de simulacao invalido.")

    detalhes: JsonObject = {
        "apk_tipo": apk_tipo,
        "acao_simulada": acao,
        "resultado": resultado,
        "dispositivo_id": payload.get("dispositivo_id"),
        "versao_origem": str(payload.get("versao_origem") or ""),
        "versao_destino": str(payload.get("versao_destino") or ""),
        "observacao": str(payload.get("observacao") or ""),
    }
    init_tablet_piloto_db()
    with get_tablet_conn() as conn:
        conn.execute(
            """
            INSERT INTO tablet_auditoria (
                entidade, entidade_id, acao, detalhes_json, origem, criado_em
            ) VALUES ('apk_release', ?, 'registrar_simulacao', ?, ?, ?)
            """,
            (
                apk_tipo,
                json.dumps(detalhes, ensure_ascii=False, sort_keys=True),
                origem or "admin",
                _now_iso(),
            ),
        )
    return detalhes


def registrar_aceite_release_apk(
    payload: Mapping[str, object] | None,
    origem: str = "admin",
) -> JsonObject:
    payload = payload or {}
    area = str(payload.get("area") or "").strip().lower()
    if area not in ACEITE_AREAS:
        raise ValueError("Area de aceite invalida.")
    status = str(payload.get("status") or "").strip().lower()
    if status not in {"pendente", "aprovado", "reprovado"}:
        raise ValueError("Status de aceite invalido.")
    detalhes: JsonObject = {
        "area": area,
        "status": status,
        "responsavel": str(payload.get("responsavel") or ""),
        "observacao": str(payload.get("observacao") or ""),
    }
    init_tablet_piloto_db()
    with get_tablet_conn() as conn:
        conn.execute(
            """
            INSERT INTO tablet_auditoria (
                entidade, entidade_id, acao, detalhes_json, origem, criado_em
            ) VALUES ('apk_release', ?, 'registrar_aceite', ?, ?, ?)
            """,
            (
                area,
                json.dumps(detalhes, ensure_ascii=False, sort_keys=True),
                origem or "admin",
                _now_iso(),
            ),
        )
    return detalhes
