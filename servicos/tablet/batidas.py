"""Registro das batidas, uma a uma ou em lote, sem duplicar."""

import secrets
import sqlite3
from collections.abc import Mapping
from typing import cast

from servicos.tablet.acesso import (
    _aplicacao_principal_habilitada,
    _buscar_dispositivo_autorizado,
    _validar_autoridade_dispositivo,
    funcionario_autorizado_piloto,
)
from servicos.tablet.aplicacao import _destino_batida, _ponto_do_dia, _sincronizar_batida_facial_principal
from servicos.tablet.comum import (
    _batida_exige_obra_local,
    _batida_pode_aplicar_principal,
    _batida_recente_funcionario,
    _dispositivo_aplica_direto,
    _exigir_recibo_oficial_portal,
    _horario_suspeito,
    _join_unique_notes,
    _localizacao_fixa_dispositivo,
    _log_auditoria,
    _mapping_or_empty,
    _normalizar_gps_modo,
    _normalizar_localizacao,
    _normalizar_obra_local,
    _parse_iso,
    _protect_batida_sensitive,
    _protect_device_sensitive,
    _required_tablet_batida_row_dict,
    _sha256,
    _sqlite_esta_ocupado,
    _validacao_facial_aprovada,
    _validar_token_reconhecimento,
)
from servicos.tablet.conferencia_batidas import _resolver_batida_idempotente
from servicos.tablet.tipos import (
    BATIDA_MIN_INTERVAL_MINUTES,
    SAIDA_CEDO_MINUTES,
    SLOTS_PONTO,
    AplicacaoPontoPrincipalError,
    BatidaFilaBloqueadaError,
    BatidaIdempotenciaConflitoError,
    BatidaRecenteError,
    ConfirmarSaidaError,
    OfflineValidation,
    Record,
    SincronizacaoTemporariamenteIndisponivelError,
    _now_iso,
    _time_to_seconds,
    encrypt_json,
    get_tablet_conn,
    init_tablet_piloto_db,
    logger,
    reservar_nonce_offline,
    validar_batida_kiosk_offline,
)


def _pergunta_de_saida_cedo(funcionario_id: int, data_hora_local: str) -> str:
    """Pergunta a fazer quando a batida viraria saida logo depois da entrada."""
    batida = _parse_iso(data_hora_local)
    if not batida:
        return ""
    registro = _ponto_do_dia(funcionario_id, _destino_batida(funcionario_id, batida)[0])
    usados = [i for i, slot in enumerate(SLOTS_PONTO) if str(registro.get(slot) or "").strip()]
    if not usados or usados[-1] % 2:  # dia vazio ou ultima marcacao ja e saida
        return ""
    entrada = str(registro[SLOTS_PONTO[usados[-1]]])
    inicio = _time_to_seconds(entrada)
    fim = _time_to_seconds(batida.strftime("%H:%M:%S"))
    if inicio is None or fim is None or (fim - inicio) % 86400 >= SAIDA_CEDO_MINUTES * 60:
        return ""
    return f"Você já registrou a entrada às {entrada[:5]}. Deseja registrar a saída agora?"


def registrar_batida(
    payload: Mapping[str, object] | None,
    *,
    origem_confiavel: str = "tablet",
    funcionario_id_permitido: int | str | None = None,
    exigir_modo_kiosk: bool = False,
) -> Record:
    init_tablet_piloto_db()
    payload = payload or {}
    origem_confiavel = (
        "portal"
        if str(origem_confiavel or "").strip().lower() == "portal"
        else "tablet"
    )
    identificador = str(payload.get("identificador_unico") or "").strip()
    chave = str(payload.get("chave") or "").strip()
    uuid_batida = str(payload.get("uuid_batida") or "").strip()
    data_hora_local = str(payload.get("data_hora_local") or "").strip()
    if not identificador or not chave:
        raise ValueError("Dispositivo nao informado.")
    if not uuid_batida:
        raise ValueError("UUID da batida e obrigatorio.")
    if not data_hora_local:
        raise ValueError("Data/hora local da batida e obrigatoria.")

    dispositivo = _buscar_dispositivo_autorizado(identificador, chave)
    if not dispositivo:
        raise PermissionError("Dispositivo nao autorizado.")
    _validar_autoridade_dispositivo(
        dispositivo,
        exigir_modo_kiosk=exigir_modo_kiosk,
    )

    funcionario_id = payload.get("funcionario_id_sistema")
    funcionario_id = int(str(funcionario_id)) if funcionario_id not in (None, "") else None
    if funcionario_id_permitido is not None:
        funcionario_id_permitido = int(str(funcionario_id_permitido))
        if funcionario_id is None:
            funcionario_id = funcionario_id_permitido
        elif funcionario_id != funcionario_id_permitido:
            raise PermissionError(
                "O funcionario do portal so pode registrar o proprio ponto."
            )

    existing_item = _resolver_batida_idempotente(
        payload,
        dispositivo,
        funcionario_id_permitido=funcionario_id_permitido,
    )
    if existing_item:
        return _exigir_recibo_oficial_portal(existing_item)

    if funcionario_id and not funcionario_autorizado_piloto(funcionario_id):
        raise ValueError("Funcionario nao autorizado no piloto.")

    validacao_status = str(payload.get("validacao_status") or "pendente")
    offline_validation: OfflineValidation | None = None
    reconhecimento_validation: Record | None = None
    if validacao_status == "aprovado_offline":
        offline_validation = validar_batida_kiosk_offline(
            payload,
            dispositivo,
        )
        payload = dict(payload)
        payload["confianca"] = offline_validation.get("confianca_servidor", 0.0)
    if validacao_status == "aprovado":
        reconhecimento_validation = _validar_token_reconhecimento(
            payload.get("reconhecimento_token"),
            identificador,
            funcionario_id,
            uuid_batida=uuid_batida,
            data_hora_local=data_hora_local,
        )
    data_hora_servidor = _now_iso()
    horario_suspeito = (
        0
        if origem_confiavel == "portal"
        and reconhecimento_validation
        and reconhecimento_validation.get("entrega_tardia_segura")
        else (
            _horario_suspeito(
                data_hora_local,
                payload.get("ultima_hora_servidor_conhecida") or "",
            )
            if origem_confiavel == "portal"
            else 0
        )
    )
    gps_modo = _normalizar_gps_modo(dispositivo.get("gps_modo"))
    aplica_direto = _dispositivo_aplica_direto(dispositivo) or bool(
        origem_confiavel == "portal" and _validacao_facial_aprovada(validacao_status)
    )
    contingencia_offline_aplica_direto = bool(
        offline_validation
        and aplica_direto
        and gps_modo == "fixo"
        and _aplicacao_principal_habilitada()
    )
    obra_local = _normalizar_obra_local(payload.get("obra_local"))
    if contingencia_offline_aplica_direto:
        # A prova facial e novamente validada no servidor antes desta aprovacao.
        # Quiosque fixo usa a origem confiavel do terminal e nao recebe a
        # classificacao de horario suspeito reservada ao portal.
        status_revisao = "aprovada"
    elif (
        _validacao_facial_aprovada(validacao_status)
        and aplica_direto
        and not horario_suspeito
    ):
        status_revisao = "aprovada"
    else:
        status_revisao = "horario_suspeito" if horario_suspeito else "pendente"
    localizacao = _normalizar_localizacao(payload)
    geolocalizacao_justificativa = str(
        payload.get("geolocalizacao_justificativa") or ""
    )
    localizacao_origem = str(payload.get("localizacao_origem") or "").strip()
    if localizacao_origem in {
        "portal_capturada_lease_10m",
        "portal_compartilhada_10m",
    }:
        if origem_confiavel != "portal":
            raise ValueError("GPS temporario compartilhado e exclusivo do portal.")
        capturada_em = _parse_iso(localizacao.get("capturada_em"))
        expira_em = _parse_iso(payload.get("localizacao_lease_expira_em"))
        servidor_em = _parse_iso(data_hora_servidor)
        referencia_em = (
            _parse_iso(data_hora_local)
            if reconhecimento_validation
            and reconhecimento_validation.get("entrega_tardia_segura")
            else servidor_em
        )
        if not capturada_em or not expira_em or not referencia_em:
            raise ValueError("Janela temporaria de GPS invalida.")
        duracao = (expira_em - capturada_em).total_seconds()
        idade = (referencia_em - capturada_em).total_seconds()
        if duracao <= 0 or duracao > 10 * 60 + 5:
            raise ValueError("Janela temporaria de GPS excede 10 minutos.")
        if idade < -60 or referencia_em > expira_em:
            raise ValueError("Janela temporaria de GPS expirada ou futura.")
        geolocalizacao_justificativa = _join_unique_notes(
            geolocalizacao_justificativa,
            (
                "GPS temporario do portal capturado neste aparelho; "
                f"origem={localizacao_origem}; validade maxima de 10 minutos."
            ),
        )
    elif payload.get("localizacao_lease_expira_em"):
        raise ValueError("Origem da janela temporaria de GPS nao informada.")
    if _validacao_facial_aprovada(validacao_status) and gps_modo == "fixo":
        gps_historico = bool(
            offline_validation
            and offline_validation.get("gps_provisionamento_historico")
        )
        gps_atual_recuperado = bool(
            offline_validation
            and offline_validation.get("gps_localizacao_atual_recuperada")
        )
        if gps_historico:
            if localizacao["status"] != "obtida":
                raise ValueError(
                    "Localizacao historica da batida offline nao foi informada."
                )
            geolocalizacao_justificativa = _join_unique_notes(
                geolocalizacao_justificativa,
                "Localizacao fixa historica validada pelo provisionamento offline; "
                "batida anterior a redefinicao do quiosque.",
            )
        else:
            localizacao_fixa = _localizacao_fixa_dispositivo(dispositivo)
            if localizacao_fixa:
                localizacao = localizacao_fixa
            elif localizacao["status"] == "obtida":
                with get_tablet_conn() as conn:
                    conn.execute(
                        """
                        UPDATE tablet_dispositivos
                        SET gps_latitude_fixa=?, gps_longitude_fixa=?,
                            gps_precisao_fixa=?, gps_localizacao_fixa_em=?
                        WHERE id=? AND gps_modo='fixo'
                        """,
                        (
                            localizacao["latitude"],
                            localizacao["longitude"],
                            localizacao["precisao_metros"],
                            localizacao["capturada_em"] or data_hora_servidor,
                            int(str(dispositivo["id"])),
                        ),
                    )
                    _protect_device_sensitive(
                        conn,
                        dispositivo["id"],
                        gps=localizacao,
                    )
                    _log_auditoria(
                        conn,
                        "dispositivo",
                        dispositivo["id"],
                        "gravar_localizacao_fixa",
                        {
                            "latitude": localizacao["latitude"],
                            "longitude": localizacao["longitude"],
                            "precisao_metros": localizacao["precisao_metros"],
                        },
                    )
            else:
                raise ValueError(
                    "Defina a localizacao fixa deste tablet na primeira batida."
                )
            if gps_atual_recuperado:
                geolocalizacao_justificativa = _join_unique_notes(
                    geolocalizacao_justificativa,
                    "Localizacao fixa atual validada pelo servidor; prova facial "
                    "gerada durante o reprovisionamento do quiosque.",
                )
            else:
                geolocalizacao_justificativa = (
                    "Localizacao fixa do dispositivo reutilizada; "
                    "sem rastreamento continuo."
                )
    elif (
        _validacao_facial_aprovada(validacao_status)
        and localizacao["status"] != "obtida"
    ):
        raise ValueError("Localizacao GPS obrigatoria para gravar a batida facial.")
    if _batida_exige_obra_local(dispositivo, localizacao):
        if not obra_local:
            raise ValueError("Informe a obra/local para batida fora do quiosque fixo.")
        geolocalizacao_justificativa = _join_unique_notes(
            geolocalizacao_justificativa,
            f"Obra/local informado: {obra_local}.",
        )
    observacao = str(payload.get("observacao") or "")
    if obra_local and _batida_exige_obra_local(dispositivo, localizacao):
        observacao = _join_unique_notes(observacao, f"Obra/local: {obra_local}")

    # A validacao facial pode ser mais demorada que o reenvio do cliente. Uma
    # requisicao concorrente pode ter gravado a UUID desde a primeira consulta;
    # nesse caso o retry deve receber o mesmo recibo, nao o bloqueio de batida recente.
    existing_item = _resolver_batida_idempotente(
        payload,
        dispositivo,
        funcionario_id_permitido=funcionario_id_permitido,
    )
    if existing_item:  # pragma: no branch
        return existing_item

    # So aparelhos que sabem perguntar mandam ``aceita_confirmacao``; quiosque
    # com APK antigo e fila offline continuam registrando sem a pergunta.
    pergunta = (
        _pergunta_de_saida_cedo(funcionario_id, data_hora_local)
        if funcionario_id and payload.get("aceita_confirmacao") is True
        else ""
    )

    with get_tablet_conn() as conn:
        # Conferir e gravar sob a mesma trava: quiosque e portal ao mesmo tempo
        # nao podem passar os dois pelo bloqueio de batida recente.
        conn.execute("BEGIN IMMEDIATE")
        batida_recente = _batida_recente_funcionario(
            conn,
            funcionario_id,
            data_hora_local,
        )
        if batida_recente:
            raise BatidaRecenteError(
                f"Ponto já registrado às {str(batida_recente['data_hora_local'])[11:16]}. "
                f"Aguarde {BATIDA_MIN_INTERVAL_MINUTES} minutos ou dirija-se ao RH "
                "para informar o motivo de bater novamente."
            )
        if pergunta:
            raise ConfirmarSaidaError(pergunta)

        if offline_validation:
            reservar_nonce_offline(
                conn,
                dispositivo["id"],
                uuid_batida,
                offline_validation,
            )

        conn.execute(
            """
            INSERT INTO tablet_batidas (
                uuid_batida, funcionario_id_sistema, dispositivo_id,
                data_hora_local, data_hora_servidor, timezone_dispositivo,
                ultima_hora_servidor_conhecida, tipo_sugerido,
                validacao_status, confianca, modo, status_sync,
                status_revisao, revisado_por, revisado_em, revisao_tipo,
                origem, obra_local, geolocalizacao_justificativa,
                latitude, longitude, precisao_metros, localizacao_status,
                localizacao_capturada_em, localizacao_erro,
                horario_suspeito, observacao, hash_integridade, sincronizado_em,
                status_aplicacao, offline_provision_id, offline_nonce,
                offline_assinatura, offline_pacote_hash,
                offline_prova_criptografada
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                uuid_batida,
                funcionario_id,
                int(str(dispositivo["id"])),
                data_hora_local,
                data_hora_servidor,
                str(payload.get("timezone_dispositivo") or ""),
                str(payload.get("ultima_hora_servidor_conhecida") or ""),
                str(payload.get("tipo_sugerido") or ""),
                validacao_status,
                payload.get("confianca"),
                str(payload.get("modo") or "online"),
                "sincronizado",
                status_revisao,
                "sistema:kiosque_fixo" if status_revisao == "aprovada" else "",
                data_hora_servidor if status_revisao == "aprovada" else "",
                "automatica_kiosque_fixo" if status_revisao == "aprovada" else "",
                origem_confiavel,
                obra_local,
                geolocalizacao_justificativa,
                localizacao["latitude"],
                localizacao["longitude"],
                localizacao["precisao_metros"],
                localizacao["status"],
                localizacao["capturada_em"],
                localizacao["erro"],
                horario_suspeito,
                observacao,
                _sha256(
                    f"{uuid_batida}|{funcionario_id}|{data_hora_local}|{dispositivo['id']}|"
                    f"{localizacao['latitude']}|{localizacao['longitude']}"
                ),
                data_hora_servidor,
                (
                    "pendente"
                    if _validacao_facial_aprovada(validacao_status) and aplica_direto
                    else (
                        "pendente_aprovacao"
                        if _validacao_facial_aprovada(validacao_status)
                        else "nao_aplicavel"
                    )
                ),
                offline_validation.get("provision_id", "") if offline_validation else "",
                offline_validation.get("nonce", "") if offline_validation else "",
                offline_validation.get("assinatura", "") if offline_validation else "",
                offline_validation.get("pacote_hash", "") if offline_validation else "",
                (
                    encrypt_json(_mapping_or_empty(offline_validation.get("prova_evidencia")))
                    if offline_validation
                    else ""
                ),
            ),
        )
        conn.execute(
            """
            UPDATE tablet_dispositivos
            SET ultimo_sync_em=?
            WHERE id=?
            """,
            (data_hora_servidor, int(str(dispositivo["id"]))),
        )
        row = conn.execute(
            """
            SELECT *
            FROM tablet_batidas
            WHERE uuid_batida=?
            """,
            (uuid_batida,),
        ).fetchone()
        _protect_batida_sensitive(conn, row["id"])
        row = conn.execute(
            "SELECT * FROM tablet_batidas WHERE id=?",
            (int(str(row["id"])),),
        ).fetchone()
        _log_auditoria(
            conn,
            "batida",
            uuid_batida,
            "registrar",
            {
                "funcionario_id_sistema": funcionario_id,
                "modo": str(payload.get("modo") or "online"),
                "horario_suspeito": horario_suspeito,
                "status_revisao": status_revisao,
                "localizacao_status": localizacao["status"],
                "obra_local_obrigatorio": _batida_exige_obra_local(
                    dispositivo,
                    localizacao,
                ),
                "obra_local": obra_local,
                "gps_modo": gps_modo,
                "modo_kiosk": bool(dispositivo.get("modo_kiosk")),
                "aplicacao_direta": aplica_direto,
            },
        )
    item = _required_tablet_batida_row_dict(row)
    if _batida_pode_aplicar_principal(item, dispositivo):
        item = _sincronizar_batida_facial_principal(
            item,
            usuario=(
                "sistema:portal_funcionario"
                if origem_confiavel == "portal"
                else "sistema:kiosque_fixo"
            ),
        )
    return _exigir_recibo_oficial_portal(item)


def registrar_lote_batidas(
    payload: Mapping[str, object] | None,
    *,
    origem_confiavel: str = "tablet",
    funcionario_id_permitido: int | str | None = None,
    exigir_modo_kiosk: bool = False,
) -> Record:
    """Registra ate dez batidas, isolando o resultado e a transacao de cada item."""
    try:
        init_tablet_piloto_db()
    except sqlite3.OperationalError as exc:
        if _sqlite_esta_ocupado(exc):
            raise SincronizacaoTemporariamenteIndisponivelError(
                "Persistencia temporariamente ocupada; tente sincronizar novamente."
            ) from exc
        raise
    payload = payload or {}
    identificador = str(payload.get("identificador_unico") or "").strip()
    chave = str(payload.get("chave") or "").strip()
    batidas = payload.get("batidas")
    if not identificador or not chave:
        raise ValueError("Dispositivo nao informado.")
    if not isinstance(batidas, list) or not batidas:
        raise ValueError("Informe ao menos uma batida para sincronizar.")
    batidas_items = cast(list[object], batidas)
    if len(batidas_items) > 10:
        raise ValueError("Envie no maximo 10 batidas por lote.")
    try:
        dispositivo = _buscar_dispositivo_autorizado(identificador, chave)
    except sqlite3.OperationalError as exc:
        if _sqlite_esta_ocupado(exc):
            raise SincronizacaoTemporariamenteIndisponivelError(
                "Persistencia temporariamente ocupada; tente sincronizar novamente."
            ) from exc
        raise
    if not dispositivo:
        raise PermissionError("Dispositivo nao autorizado.")
    _validar_autoridade_dispositivo(
        dispositivo,
        exigir_modo_kiosk=exigir_modo_kiosk,
    )

    resultados: list[Record] = []
    batidas_items = cast(list[object], batidas)
    for indice, raw in enumerate(batidas_items):
        raw_mapping = _mapping_or_empty(raw)
        uuid_batida = str(raw_mapping.get("uuid_batida") or "").strip()
        resultado: Record = {"indice": indice, "uuid_batida": uuid_batida}
        if not isinstance(raw, Mapping):
            resultados.append(
                {
                    **resultado,
                    "ok": False,
                    "status": 400,
                    "erro": {
                        "code": "payload_invalido",
                        "message": "Batida deve ser um objeto JSON.",
                    },
                }
            )
            continue

        identificador_item = str(raw_mapping.get("identificador_unico") or "").strip()
        chave_item = str(raw_mapping.get("chave") or "").strip()
        if (identificador_item and identificador_item != identificador) or (
            chave_item and not secrets.compare_digest(chave_item, chave)
        ):
            resultados.append(
                {
                    **resultado,
                    "ok": False,
                    "status": 400,
                    "erro": {
                        "code": "credencial_incoerente",
                        "message": "Batida nao corresponde ao dispositivo do lote.",
                    },
                }
            )
            continue

        batida_payload: Record = dict(raw_mapping)
        # A identidade do lote e soberana; um item nao pode trocar de dispositivo.
        batida_payload["identificador_unico"] = identificador
        batida_payload["chave"] = chave
        try:
            batida = registrar_batida(
                batida_payload,
                origem_confiavel=origem_confiavel,
                funcionario_id_permitido=funcionario_id_permitido,
                exigir_modo_kiosk=exigir_modo_kiosk,
            )
            resultados.append(
                {**resultado, "ok": True, "status": 200, "batida": batida}
            )
        except BatidaRecenteError as exc:
            resultados.append(
                {
                    **resultado,
                    "ok": False,
                    "status": 409,
                    "erro": {"code": "batida_recente", "message": str(exc)},
                }
            )
        except AplicacaoPontoPrincipalError as exc:
            resultados.append(
                {
                    **resultado,
                    "ok": False,
                    "status": 503,
                    "erro": {
                        "code": "ponto_principal_indisponivel",
                        "message": str(exc),
                    },
                }
            )
        except BatidaIdempotenciaConflitoError as exc:
            resultados.append(
                {
                    **resultado,
                    "ok": False,
                    "status": 409,
                    "erro": {
                        "code": getattr(exc, "code", "uuid_conflitante"),
                        "message": str(exc),
                        "retryable": getattr(exc, "retryable", False),
                        "fila_status": getattr(exc, "fila_status", ""),
                        "intervencao_requerida": isinstance(
                            exc, BatidaFilaBloqueadaError
                        ),
                    },
                }
            )
        except PermissionError as exc:
            resultados.append(
                {
                    **resultado,
                    "ok": False,
                    "status": 403,
                    "erro": {
                        "code": "dispositivo_nao_autorizado",
                        "message": str(exc),
                    },
                }
            )
        except ValueError as exc:
            resultados.append(
                {
                    **resultado,
                    "ok": False,
                    "status": 400,
                    "erro": {"code": "batida_invalida", "message": str(exc)},
                }
            )
        except sqlite3.IntegrityError as exc:
            if "tablet_batidas.uuid_batida" not in str(exc):
                raise
            try:
                batida = _resolver_batida_idempotente(
                    batida_payload,
                    dispositivo,
                    funcionario_id_permitido=funcionario_id_permitido,
                )
            except AplicacaoPontoPrincipalError as receipt_exc:
                resultados.append(
                    {
                        **resultado,
                        "ok": False,
                        "status": 503,
                        "erro": {
                            "code": "ponto_principal_indisponivel",
                            "message": str(receipt_exc),
                        },
                    }
                )
            except BatidaIdempotenciaConflitoError as conflict_exc:
                resultados.append(
                    {
                        **resultado,
                        "ok": False,
                        "status": 409,
                        "erro": {
                            "code": getattr(
                                conflict_exc, "code", "uuid_conflitante"
                            ),
                            "message": str(conflict_exc),
                            "retryable": getattr(conflict_exc, "retryable", False),
                            "fila_status": getattr(conflict_exc, "fila_status", ""),
                            "intervencao_requerida": isinstance(
                                conflict_exc, BatidaFilaBloqueadaError
                            ),
                        },
                    }
                )
            else:
                if not batida:
                    raise
                resultados.append(
                    {**resultado, "ok": True, "status": 200, "batida": batida}
                )
        except sqlite3.OperationalError as exc:
            if not _sqlite_esta_ocupado(exc):
                raise
            resultados.append(
                {
                    **resultado,
                    "ok": False,
                    "status": 503,
                    "erro": {
                        "code": "persistencia_temporariamente_ocupada",
                        "message": (
                            "Persistencia temporariamente ocupada; "
                            "a batida permanece segura para novo envio."
                        ),
                    },
                }
            )
        except Exception:
            logger.exception(
                "Falha inesperada ao registrar item %s do lote de batidas.",
                indice,
            )
            resultados.append(
                {
                    **resultado,
                    "ok": False,
                    "status": 500,
                    "erro": {
                        "code": "falha_interna",
                        "message": "Falha interna ao registrar a batida.",
                    },
                }
            )

    total_aceito = sum(1 for item in resultados if item["ok"])
    return {
        "resultados": resultados,
        "total_enviado": len(resultados),
        "total_aceito": total_aceito,
        "total_rejeitado": len(resultados) - total_aceito,
    }
