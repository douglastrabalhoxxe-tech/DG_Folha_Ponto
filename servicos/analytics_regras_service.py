from datetime import datetime

from nucleo import jornada_legal
from nucleo.database import get_db


def _as_float(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


class AnalyticsRegrasService:
    def obter_regras_trabalhistas(self, data_referencia=None, aplicar_vigencia=True):
        """Regras parametrizadas com o limite legal vigente na data informada.

        A data e opcional para preservar chamadores antigos. Relatorios de
        periodos anteriores devem informar a data do periodo: assim o limite
        volta a 44h/220 antes de 16/12/2026, passa a 42h/210 e depois 40h/200.
        Nada e recalculado no banco; apenas a leitura e contextualizada.
        """
        db = get_db()
        row = db.execute("SELECT * FROM analytics_regras_trabalhistas WHERE id = 1").fetchone()
        dia = data_referencia
        if not row:
            return {
                "limite_diario_horas": 10,
                "limite_extra_diaria_horas": 2,
                "limite_semanal_horas": jornada_legal.limite_semanal_horas(dia),
                "cenario_semanal_horas": 40,
                "adicional_extra_50": 1.5,
                "adicional_domingo_feriado": 2.0,
                "intervalo_min_maior_6h": 60,
                "intervalo_min_4h_6h": 15,
                "interjornada_min_horas": 11,
                "dsr_max_dias_consecutivos": 6,
                "tolerancia_atraso_min": 5,
                "divisor_salario_hora": jornada_legal.divisor_salario_hora(dia),
                "exige_dois_reposos": jornada_legal.exige_dois_reposos(dia),
                "periodo_saldo_banco_horas": jornada_legal.periodo_saldo_banco_horas(dia),
                "inicio_vigencia_42h": jornada_legal.VIGENCIA_42H.isoformat(),
                "inicio_vigencia_40h": jornada_legal.VIGENCIA_40H.isoformat(),
            }
        resultado = dict(row)
        if aplicar_vigencia:
            # Configuracao gravada so pode ser mais favoravel (limite menor) que a lei.
            legal = jornada_legal.limite_semanal_horas(dia)
            configurado = _as_float(resultado.get("limite_semanal_horas"), legal)
            resultado["limite_semanal_horas"] = (
                min(legal, configurado) if configurado > 0 else legal
            )
        resultado.setdefault("divisor_salario_hora", jornada_legal.divisor_salario_hora(dia))
        resultado.setdefault("exige_dois_reposos", jornada_legal.exige_dois_reposos(dia))
        resultado.setdefault(
            "periodo_saldo_banco_horas", jornada_legal.periodo_saldo_banco_horas(dia)
        )
        resultado.setdefault("inicio_vigencia_42h", jornada_legal.VIGENCIA_42H.isoformat())
        resultado.setdefault("inicio_vigencia_40h", jornada_legal.VIGENCIA_40H.isoformat())
        return resultado

    def salvar_regras_trabalhistas(self, payload, usuario="system"):
        # Leitura sem vigencia: nao persistir como configuracao o limite apenas
        # informativo de uma data corrente (evita reescrever o passado).
        regras = self.obter_regras_trabalhistas(aplicar_vigencia=False)
        campos = [
            "limite_diario_horas",
            "limite_extra_diaria_horas",
            "limite_semanal_horas",
            "cenario_semanal_horas",
            "adicional_extra_50",
            "adicional_domingo_feriado",
            "intervalo_min_maior_6h",
            "intervalo_min_4h_6h",
            "interjornada_min_horas",
            "dsr_max_dias_consecutivos",
            "tolerancia_atraso_min",
        ]
        atualizadas = {campo: payload.get(campo, regras.get(campo)) for campo in campos}
        db = get_db()
        db.execute(
            """
            INSERT INTO analytics_regras_trabalhistas (
                id, limite_diario_horas, limite_extra_diaria_horas, limite_semanal_horas,
                cenario_semanal_horas, adicional_extra_50, adicional_domingo_feriado,
                intervalo_min_maior_6h, intervalo_min_4h_6h, interjornada_min_horas,
                dsr_max_dias_consecutivos, tolerancia_atraso_min, atualizado_em, atualizado_por
            )
            VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                limite_diario_horas=excluded.limite_diario_horas,
                limite_extra_diaria_horas=excluded.limite_extra_diaria_horas,
                limite_semanal_horas=excluded.limite_semanal_horas,
                cenario_semanal_horas=excluded.cenario_semanal_horas,
                adicional_extra_50=excluded.adicional_extra_50,
                adicional_domingo_feriado=excluded.adicional_domingo_feriado,
                intervalo_min_maior_6h=excluded.intervalo_min_maior_6h,
                intervalo_min_4h_6h=excluded.intervalo_min_4h_6h,
                interjornada_min_horas=excluded.interjornada_min_horas,
                dsr_max_dias_consecutivos=excluded.dsr_max_dias_consecutivos,
                tolerancia_atraso_min=excluded.tolerancia_atraso_min,
                atualizado_em=excluded.atualizado_em,
                atualizado_por=excluded.atualizado_por
            """,
            [
                atualizadas["limite_diario_horas"],
                atualizadas["limite_extra_diaria_horas"],
                atualizadas["limite_semanal_horas"],
                atualizadas["cenario_semanal_horas"],
                atualizadas["adicional_extra_50"],
                atualizadas["adicional_domingo_feriado"],
                atualizadas["intervalo_min_maior_6h"],
                atualizadas["intervalo_min_4h_6h"],
                atualizadas["interjornada_min_horas"],
                atualizadas["dsr_max_dias_consecutivos"],
                atualizadas["tolerancia_atraso_min"],
                datetime.now().isoformat(),
                usuario,
            ],
        )
        db.commit()
        return self.obter_regras_trabalhistas()