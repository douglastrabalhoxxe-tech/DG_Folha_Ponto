"""Pareamento e verificação de quais aparelhos e funcionários podem usar o quiosque."""

import json
import secrets
from collections.abc import Mapping

from nucleo.field_crypto import ordem_nome
from servicos.tablet.comum import (
    _codigo_pareamento_expirado,
    _dispositivo_aplica_direto,
    _funcionario_principal_ativo,
    _hash_codigo_pareamento,
    _hydrate_funcionario_identity,
    _normalizar_gps_modo,
    _pairing_rate_check,
    _pairing_rate_failure,
    _pairing_rate_success,
    _required_dispositivo_row_dict,
    _sha256,
)
from servicos.tablet.tipos import (
    Record,
    _now_iso,
    _required_row_dict,
    _row_dict,
    get_funcionario,
    get_tablet_conn,
    init_tablet_piloto_db,
    obter_foto_funcionario_meta,
)


def listar_funcionarios_terminal() -> list[Record]:
    init_tablet_piloto_db()
    with get_tablet_conn() as conn:
        rows = conn.execute("""
            SELECT f.*, b.foto_cadastro_path, b.foto_cadastro_hash,
                   CASE WHEN b.id IS NULL OR b.status != 'ativo' THEN 0 ELSE 1 END AS tem_biometria
            FROM tablet_funcionarios f
            LEFT JOIN tablet_biometrias b
              ON b.funcionario_id_sistema = f.funcionario_id_sistema
            WHERE f.autorizado_piloto=1 AND f.status='Ativo'
            ORDER BY f.funcionario_id_sistema
            """).fetchall()
    funcionarios: list[Record] = []
    for row in rows:
        item = _hydrate_funcionario_identity(_required_row_dict(row))
        principal = _row_dict(
            get_funcionario(
                int(str(item["funcionario_id_sistema"])),
                force_all=True,
                system_access=True,
            )
        )
        if not _funcionario_principal_ativo(principal):
            continue
        foto_oficial = obter_foto_funcionario_meta(
            int(str(item["funcionario_id_sistema"]))
        )
        tem_foto_oficial = bool(foto_oficial.get("tem_foto"))
        item["tem_foto_oficial"] = 1 if tem_foto_oficial else 0
        item["foto_url"] = ""
        if tem_foto_oficial:
            item["foto_url"] = (
                f"/api/v1/dispositivos/funcionarios/"
                f"{item['funcionario_id_sistema']}/foto"
            )
        elif item.get("tem_biometria"):
            item["foto_url"] = (
                f"/api/v1/dispositivos/biometrias/"
                f"{item['funcionario_id_sistema']}/foto"
            )
        item.pop("foto_cadastro_path", None)
        item.pop("foto_cadastro_hash", None)
        funcionarios.append(item)
    return sorted(funcionarios, key=lambda item: ordem_nome(item.get("nome")))


def funcionario_autorizado_piloto(funcionario_id: int | str | None):
    init_tablet_piloto_db()
    funcionario_id = int(str(funcionario_id))
    principal = _row_dict(
        get_funcionario(funcionario_id, force_all=True, system_access=True)
    )
    if not _funcionario_principal_ativo(principal):
        return False
    with get_tablet_conn() as conn:
        row = conn.execute(
            """
            SELECT 1
            FROM tablet_funcionarios
            WHERE funcionario_id_sistema=? AND autorizado_piloto=1 AND status='Ativo'
            """,
            (funcionario_id,),
        ).fetchone()
    return bool(row)


def _candidatos_reconhecimento() -> list[Record]:
    init_tablet_piloto_db()
    with get_tablet_conn() as conn:
        rows = conn.execute("""
            SELECT f.*, b.foto_cadastro_hash, b.versao_modelo,
                   b.embedding_criptografado,
                   CASE WHEN b.id IS NULL OR b.status != 'ativo' THEN 0 ELSE 1 END AS tem_biometria
            FROM tablet_funcionarios f
            LEFT JOIN tablet_biometrias b
              ON b.funcionario_id_sistema = f.funcionario_id_sistema
            WHERE f.autorizado_piloto=1 AND f.status='Ativo'
            ORDER BY f.funcionario_id_sistema
            """).fetchall()
    candidatos: list[Record] = []
    for row in rows:
        item = _hydrate_funcionario_identity(_required_row_dict(row))
        if not funcionario_autorizado_piloto(item["funcionario_id_sistema"]):
            continue
        foto_oficial = obter_foto_funcionario_meta(
            int(str(item["funcionario_id_sistema"]))
        )
        item["tem_foto_oficial"] = 1 if foto_oficial.get("tem_foto") else 0
        item["foto_oficial_hash"] = foto_oficial.get("foto_hash") or ""
        if item.get("tem_biometria") or item.get("tem_foto_oficial"):
            candidatos.append(item)
    return candidatos


def _funcionario_terminal(funcionario_id: int | str | None) -> Record | None:
    for item in listar_funcionarios_terminal():
        if int(str(item.get("funcionario_id_sistema") or 0)) == int(str(funcionario_id)):
            return item
    return None


def parear_dispositivo(payload: Mapping[str, object] | None, ip_origem: object="") -> Record:
    init_tablet_piloto_db()
    payload = payload or {}
    identificador = str(payload.get("identificador_unico") or "").strip()
    codigo = str(payload.get("codigo") or payload.get("chave") or "").strip()
    if not identificador or not codigo:
        raise ValueError("Identificador e codigo de pareamento sao obrigatorios.")
    _pairing_rate_check(identificador, ip_origem)
    with get_tablet_conn() as conn:
        row = conn.execute(
            """
            SELECT * FROM tablet_dispositivos
            WHERE identificador_unico=? AND status='ativo'
            """,
            (identificador,),
        ).fetchone()
    # F-04: verifica HMAC em tempo constante + expiracao do codigo.
    if row is None:
        _pairing_rate_failure(identificador, ip_origem)
        raise PermissionError("Dispositivo esperado nao foi encontrado.")
    import hmac
    if _codigo_pareamento_expirado(row["pareamento_expira_em"]):
        _pairing_rate_failure(identificador, ip_origem)
        raise PermissionError("Codigo de pareamento expirado. Gere um novo codigo.")
    if not hmac.compare_digest(_hash_codigo_pareamento(codigo), row["chave_hash"]):
        _pairing_rate_failure(identificador, ip_origem)
        raise PermissionError("Codigo de pareamento invalido.")
    _pairing_rate_success(identificador, ip_origem)

    dispositivo = _required_dispositivo_row_dict(row)
    credencial_dispositivo = ""
    # O serializador publico remove este hash; a decisao de emitir uma nova
    # credencial deve usar a linha interna lida antes da serializacao.
    if not str(row["credencial_forte_hash"] or ""):
        credencial_dispositivo = secrets.token_urlsafe(32)
        credencial_hash = _sha256(credencial_dispositivo)
        emitida_em = _now_iso()
        with get_tablet_conn() as conn:
            updated = conn.execute(
                """
                UPDATE tablet_dispositivos
                SET chave_hash=?, credencial_forte_hash=?,
                    credencial_forte_emitida_em=?, codigo_pareamento='',
                    pareamento_expira_em=''
                WHERE id=? AND chave_hash=?
                  AND COALESCE(credencial_forte_hash, '')=''
                """,
                (
                    credencial_hash,
                    credencial_hash,
                    emitida_em,
                    int(str(dispositivo["id"])),
                    row["chave_hash"],
                ),
            )
            if not updated.rowcount:
                raise PermissionError(
                    "O codigo de pareamento ja foi utilizado. Atualize os dados do terminal."
                )
            conn.execute(
                """
                INSERT INTO tablet_auditoria (
                    entidade, entidade_id, acao, detalhes_json, origem
                ) VALUES ('dispositivo', ?, 'ativar_credencial_forte', ?, 'pareamento')
                """,
                (
                    str(dispositivo["id"]),
                    json.dumps(
                        {"emitida_em": emitida_em},
                        ensure_ascii=False,
                        separators=(",", ":"),
                    ),
                ),
            )
            dispositivo = _required_row_dict(
                conn.execute(
                    "SELECT * FROM tablet_dispositivos WHERE id=?",
                    (int(str(dispositivo["id"])),),
                ).fetchone()
            )
    return {
        "dispositivo": {
            "id": dispositivo["id"],
            "nome": dispositivo["nome"],
            "identificador_unico": dispositivo["identificador_unico"],
            "status": dispositivo["status"],
            "local_instalacao": dispositivo.get("local_instalacao") or "",
            "gps_modo": _normalizar_gps_modo(dispositivo.get("gps_modo")),
            "gps_latitude_fixa": dispositivo.get("gps_latitude_fixa"),
            "gps_longitude_fixa": dispositivo.get("gps_longitude_fixa"),
            "gps_precisao_fixa": dispositivo.get("gps_precisao_fixa"),
            "gps_localizacao_fixa_em": dispositivo.get("gps_localizacao_fixa_em") or "",
            "modo_kiosk": bool(dispositivo.get("modo_kiosk")),
        },
        "funcionarios": listar_funcionarios_terminal(),
        "servidor_hora": _now_iso(),
        "credencial_dispositivo": credencial_dispositivo,
    }


def _buscar_dispositivo_autorizado(identificador: object, chave: object) -> Record:
    chave_hash = _sha256(chave)
    with get_tablet_conn() as conn:
        row = conn.execute(
            """
            SELECT *
            FROM tablet_dispositivos
            WHERE identificador_unico=? AND chave_hash=?
              AND (
                    credencial_forte_hash=?
                    OR COALESCE(credencial_forte_hash, '')=''
                  )
              AND status='ativo'
            """,
            (identificador, chave_hash, chave_hash),
        ).fetchone()
    if row is None:
        return {}
    dispositivo = _required_dispositivo_row_dict(row)
    # O serializador público remove fingerprints e hashes. A validação da prova
    # offline, porém, precisa do vínculo atual para distinguir uma chave ativa
    # de uma chave histórica. Restaure somente este valor no objeto interno.
    dispositivo["offline_chave_publica_fingerprint"] = str(
        row["offline_chave_publica_fingerprint"] or ""
    )
    return dispositivo


def validar_dispositivo_pareado(identificador: object, chave: object):
    """Valida a credencial ativa e admite o PIN apenas durante a migracao.

    O PIN antigo deixa de funcionar de forma atomica assim que ``parear_dispositivo``
    emite a credencial forte. O provisionamento facial offline possui validacao
    propria e nunca aceita essa compatibilidade temporaria.
    """

    return bool(_buscar_dispositivo_autorizado(identificador, chave))


def validar_dispositivo_quiosque_fixo(identificador: object, chave: object):
    """Aceita cadastro facial somente de um dispositivo ativo em modo Kiosk."""
    dispositivo = _buscar_dispositivo_autorizado(identificador, chave)
    return bool(dispositivo and _dispositivo_aplica_direto(dispositivo))


def _validar_autoridade_dispositivo(dispositivo: Mapping[str, object] | None, *, exigir_modo_kiosk: object=False):
    if exigir_modo_kiosk and not _dispositivo_aplica_direto(dispositivo):
        raise PermissionError(
            "Batidas sem sessao do portal exigem um quiosque fixo autorizado."
        )


def _aplicacao_principal_habilitada():
    with get_tablet_conn() as conn:
        row = conn.execute(
            "SELECT valor FROM tablet_configuracoes WHERE chave='aplicacao_producao_habilitada'"
        ).fetchone()
    return bool(row and str(row["valor"]) == "1")
