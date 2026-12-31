"""Previsões, premissas, cenários projetados e tendências."""

from collections.abc import Callable
from typing import cast

import servicos.analytics_forecast_freshness as forecast_freshness
from servicos.analytics.base import AnalyticsBase
from servicos.analytics.comum import AnalyticsResult, AnalyticsRows, Filters, Payload
from servicos.analytics.paineis import AnalyticsPaineis
from servicos.analytics.sincronizacao import AnalyticsSincronizacao
from servicos.analytics_common import periodo_seguinte
from servicos.analytics_forecast_freshness import listar_premissas_cenarios

enriquecer_forecast_confiavel = cast(
    Callable[..., AnalyticsResult],
    forecast_freshness.enriquecer_forecast,
)
listar_snapshots_forecast = cast(
    Callable[..., AnalyticsRows], forecast_freshness.listar_snapshots
)
salvar_premissas_cenarios = cast(
    Callable[..., AnalyticsRows],
    forecast_freshness.salvar_premissas_cenarios,
)


class AnalyticsPrevisoes(AnalyticsPaineis, AnalyticsSincronizacao, AnalyticsBase):
    """Previsões, premissas, cenários projetados e tendências."""

    def _enriquecer_previsao(
        self,
        dados: AnalyticsResult,
        mes: int,
        ano: int,
        filters: Filters = None,
        persist: bool = True,
    ) -> AnalyticsResult:
        resultado = enriquecer_forecast_confiavel(
            dados,
            mes,
            ano,
            self._normalize_filters(filters),
            self.obter_consolidado_mensal,
            persist=persist,
        )
        resultado["frescor_dados"] = self.obter_frescor_analytics()
        resultado["premissas_cenarios"] = self.listar_premissas_forecast()
        return resultado

    def prever_absenteismo_e_custos(
        self,
        mes: int,
        ano: int,
        filters: Filters = None,
        meses_historico: int = 6,
        enriquecer: bool = True,
    ) -> AnalyticsResult:
        historico = self.obter_consolidado_mensal(
            referencia_mes=mes,
            referencia_ano=ano,
            limite_meses=meses_historico,
            filters=filters,
        )
        if not historico:
            resultado: AnalyticsResult = {
                "mes": mes,
                "ano": ano,
                "forecast_absenteismo": 0.0,
                "forecast_custo_total": 0.0,
                "forecast_custo_total_ampliado": 0.0,
                "historico": [],
                "dados_suficientes": False,
            }
            return (
                self._enriquecer_previsao(
                    resultado,
                    mes,
                    ano,
                    filters,
                    persist=enriquecer,
                )
                if enriquecer
                else resultado
            )

        base = historico[-3:] if len(historico) >= 3 else historico
        media_abs = sum(item["absenteismo"] for item in base) / len(base)
        media_custo = sum(item["custo_total"] for item in base) / len(base)
        media_custo_ampliado = sum(item["custo_total_ampliado"] for item in base) / len(
            base
        )
        tendencia_abs = 0.0
        tendencia_custo = 0.0
        tendencia_custo_ampliado = 0.0
        if len(base) > 1:
            tendencia_abs = (base[-1]["absenteismo"] - base[0]["absenteismo"]) / (
                len(base) - 1
            )
            tendencia_custo = (base[-1]["custo_total"] - base[0]["custo_total"]) / (
                len(base) - 1
            )
            tendencia_custo_ampliado = (
                base[-1]["custo_total_ampliado"] - base[0]["custo_total_ampliado"]
            ) / (len(base) - 1)

        resultado = {
            "mes": mes,
            "ano": ano,
            "forecast_absenteismo": round(max(0.0, media_abs + tendencia_abs), 2),
            "forecast_custo_total": round(max(0.0, media_custo + tendencia_custo), 2),
            "forecast_custo_total_ampliado": round(
                max(0.0, media_custo_ampliado + tendencia_custo_ampliado),
                2,
            ),
            "meses_historico": len(historico),
            "dados_suficientes": len(historico) >= 2,
            "historico": historico,
        }
        return (
            self._enriquecer_previsao(
                resultado,
                mes,
                ano,
                filters,
                persist=True,
            )
            if enriquecer
            else resultado
        )

    def prever_absenteismo_e_custos_sazonal(
        self,
        mes: int,
        ano: int,
        filters: Filters = None,
        meses_historico: int = 12,
    ) -> AnalyticsResult:
        historico = self.obter_consolidado_mensal(
            referencia_mes=mes,
            referencia_ano=ano,
            limite_meses=max(6, min(meses_historico, 24)),
            filters=filters,
        )
        base = self.prever_absenteismo_e_custos(
            mes,
            ano,
            filters,
            meses_historico=min(12, max(3, len(historico) or 6)),
            enriquecer=False,
        )
        if not historico:
            base["metodo"] = "media_recente_sem_historico"
            base["sazonalidade"] = {
                "aplicada": False,
                "fator_absenteismo": 1.0,
                "fator_custo": 1.0,
            }
            return self._enriquecer_previsao(base, mes, ano, filters)

        meses_iguais = [item for item in historico[:-1] if item["mes"] == mes]
        media_hist_abs = sum(item["absenteismo"] for item in historico) / len(historico)
        media_hist_custo = sum(item["custo_total"] for item in historico) / len(
            historico
        )
        if meses_iguais:
            media_mes_abs = sum(item["absenteismo"] for item in meses_iguais) / len(
                meses_iguais
            )
            media_mes_custo = sum(item["custo_total"] for item in meses_iguais) / len(
                meses_iguais
            )
        else:
            vizinhos = [item for item in historico if abs(item["mes"] - mes) <= 1]
            media_mes_abs = (
                sum(item["absenteismo"] for item in vizinhos) / len(vizinhos)
                if vizinhos
                else media_hist_abs
            )
            media_mes_custo = (
                sum(item["custo_total"] for item in vizinhos) / len(vizinhos)
                if vizinhos
                else media_hist_custo
            )

        fator_abs = max(
            0.7, min(1.35, (media_mes_abs / media_hist_abs) if media_hist_abs else 1.0)
        )
        fator_custo = max(
            0.75,
            min(
                1.30, (media_mes_custo / media_hist_custo) if media_hist_custo else 1.0
            ),
        )
        base["forecast_absenteismo"] = round(
            max(0.0, base["forecast_absenteismo"] * fator_abs), 2
        )
        base["forecast_custo_total"] = round(
            max(0.0, base["forecast_custo_total"] * fator_custo), 2
        )
        # prever_absenteismo_e_custos sempre define forecast_custo_total_ampliado
        base["forecast_custo_total_ampliado"] = round(
            max(0.0, base["forecast_custo_total_ampliado"] * fator_custo), 2
        )
        base["metodo"] = "media_ponderada_com_sazonalidade"
        base["sazonalidade"] = {
            "aplicada": len(historico) >= 6,
            "mes_referencia": mes,
            "meses_historico": len(historico),
            "meses_mesmo_periodo": len(meses_iguais),
            "fator_absenteismo": round(fator_abs, 3),
            "fator_custo": round(fator_custo, 3),
        }
        base["historico"] = historico
        return self._enriquecer_previsao(base, mes, ano, filters)

    def listar_premissas_forecast(self) -> AnalyticsRows:
        return listar_premissas_cenarios()

    def listar_snapshots_forecast(
        self, filters: Filters = None, limite: int = 24
    ) -> AnalyticsRows:
        return listar_snapshots_forecast(self._normalize_filters(filters), limite)

    def salvar_premissas_forecast(
        self, payload: Payload, usuario: str = "system"
    ) -> AnalyticsRows:
        premissas = salvar_premissas_cenarios(payload, usuario=usuario)
        self.cache.invalidate_pattern("dashboard_*")
        self.cache.invalidate_pattern("estrategico:*")
        return premissas

    def obter_tendencias_preditivas(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        historico = self.obter_consolidado_mensal(mes, ano, 6, filters)
        base = historico[-3:] if len(historico) >= 3 else historico
        if not base:
            return {"dados_suficientes": False, "series": [], "proximos_3_meses": []}
        media_custo = sum(item["custo_total_ampliado"] for item in base) / len(base)
        media_abs = sum(item["absenteismo"] for item in base) / len(base)
        media_he = sum(item["horas_extras"] for item in base) / len(base)
        inc_custo = (
            base[-1]["custo_total_ampliado"] - base[0]["custo_total_ampliado"]
        ) / max(1, len(base) - 1)
        inc_abs = (base[-1]["absenteismo"] - base[0]["absenteismo"]) / max(
            1, len(base) - 1
        )
        inc_he = (base[-1]["horas_extras"] - base[0]["horas_extras"]) / max(
            1, len(base) - 1
        )
        prox: AnalyticsRows = []
        pm, pa = mes, ano
        for i in range(1, 4):
            pm, pa = periodo_seguinte(pm, pa)
            prox.append(
                {
                    "mes": pm,
                    "ano": pa,
                    "periodo": f"{pa}-{pm:02d}",
                    "custo_total_ampliado_previsto": round(
                        max(0.0, media_custo + inc_custo * i), 2
                    ),
                    "absenteismo_previsto": round(max(0.0, media_abs + inc_abs * i), 2),
                    "horas_extras_previstas": round(max(0.0, media_he + inc_he * i), 2),
                }
            )
        return {
            "dados_suficientes": len(historico) >= 2,
            "series": historico,
            "proximos_3_meses": prox,
        }

    def obter_comparacao_previsoes_cenarios(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        base = self.prever_absenteismo_e_custos_sazonal(mes, ano, filters)
        configuracao = [
            item for item in self.listar_premissas_forecast() if item.get("ativo", True)
        ]
        cenarios: AnalyticsRows = []
        for item in configuracao:
            fator_abs = float(item.get("fator_absenteismo") or 1)
            fator_custo = float(item.get("fator_custo") or 1)
            fator_ampliado = float(item.get("fator_custo_ampliado") or fator_custo)
            cenarios.append(
                {
                    "chave": item["chave"],
                    "nome": item["nome"],
                    "fator": fator_custo,
                    "fatores": {
                        "absenteismo": fator_abs,
                        "custo": fator_custo,
                        "custo_ampliado": fator_ampliado,
                    },
                    "absenteismo_previsto": round(
                        float(base.get("forecast_absenteismo") or 0) * fator_abs, 2
                    ),
                    "custo_previsto": round(
                        float(base.get("forecast_custo_total") or 0) * fator_custo, 2
                    ),
                    "custo_ampliado_previsto": round(
                        float(
                            base.get("forecast_custo_total_ampliado")
                            or base.get("forecast_custo_total")
                            or 0
                        )
                        * fator_ampliado,
                        2,
                    ),
                    "leitura": item.get("descricao", ""),
                }
            )
        return {
            "metodo": base.get("metodo", "media_ponderada"),
            "sazonalidade": base.get("sazonalidade", {}),
            "confianca": base.get("confianca", {}),
            "faixas": base.get("faixas", {}),
            "validacao_historica": base.get("validacao_historica", {}),
            "desempenho_snapshots": base.get("desempenho_snapshots", {}),
            "premissas_configuraveis": configuracao,
            "cenarios": cenarios,
        }
