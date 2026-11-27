"""Regras legais de jornada — EC 141/2026, Decreto 13.173/2026 e Portaria MTE 2.041/2026.

Modulo puro (sem banco, sem Flask, sem I/O). Todas as funcoes recebem a data de
referencia do periodo calculado: assim a regra aplicavel e sempre a vigente na
data do fato, sem recalcular lancamentos anteriores a 16/12/2026.

Nao altera regra de ponto, nao persiste dados e nao substitui acordo coletivo:
quando a lei determina a condicao "mais favoravel", a funcao correspondente
escolhe o menor divisor (maior valor-hora).
"""

from __future__ import annotations

from datetime import date, datetime

VIGENCIA_42H = date(2026, 12, 16)
VIGENCIA_40H = date(2027, 12, 16)

LIMITE_44H = 44.0
LIMITE_42H = 42.0
LIMITE_40H = 40.0

DIVISOR_44H = 220
DIVISOR_42H = 210
DIVISOR_40H = 200

LIMITE_DIARIO_NORMAL = 8.0
LIMITE_DIARIO_TURNO = 6.0

REGIME_NORMAL = "normal"
REGIME_TURNO_ININTERRUPTO = "turno_ininterrupto"
REGIME_12X36 = "12x36"
REGIME_ALTA_RENDA = "alta_renda"
REGIMES = (
    REGIME_NORMAL,
    REGIME_TURNO_ININTERRUPTO,
    REGIME_12X36,
    REGIME_ALTA_RENDA,
)

# Portaria MTE 2.041/2026: incorporacao dos 2 repousos no valor-hora do horista.
ACRECIMO_REPOUSOS_HORISTA = 0.16667
MULTIPLICADOR_ALTA_RENDA = 2.5


def _as_date(valor: object | None) -> date:
    """Aceita date, datetime, ISO 'YYYY-MM-DD' ou None (hoje)."""
    if valor is None:
        return date.today()
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    return date.fromisoformat(str(valor)[:10])


def limite_semanal_horas(data: object | None = None) -> float:
    """Limite semanal constitucional vigente na data."""
    dia = _as_date(data)
    if dia >= VIGENCIA_40H:
        return LIMITE_40H
    if dia >= VIGENCIA_42H:
        return LIMITE_42H
    return LIMITE_44H


def divisor_salario_hora(data: object | None = None) -> int:
    """Divisor legal do salario-hora vigente na data."""
    dia = _as_date(data)
    if dia >= VIGENCIA_40H:
        return DIVISOR_40H
    if dia >= VIGENCIA_42H:
        return DIVISOR_42H
    return DIVISOR_44H


def divisor_efetivo(
    data: object | None = None, carga_horaria_mensal: object | None = None
) -> float:
    """Aplica o divisor legal ou o convencional, o que for mais favoravel.

    Menor divisor significa maior valor-hora. Valores invalidos ou <= 0 sao
    ignorados e nao podem reduzir o beneficio legal.
    """
    legal = divisor_salario_hora(data)
    try:
        convencional = float(carga_horaria_mensal)
    except (TypeError, ValueError):
        return float(legal)
    if convencional <= 0:
        return float(legal)
    return float(min(legal, convencional))


def exige_dois_reposos(data: object | None = None) -> bool:
    """A partir de 16/12/2026 sao devidos 2 repousos semanais remunerados."""
    return _as_date(data) >= VIGENCIA_42H


def limite_diario_horas(regime: str = REGIME_NORMAL) -> float:
    """8 h/dia no regime normal; 6 h/dia em turnos ininterruptos de revezamento."""
    if regime == REGIME_TURNO_ININTERRUPTO:
        return LIMITE_DIARIO_TURNO
    return LIMITE_DIARIO_NORMAL


def limite_semanal_regime(
    data: object | None = None, regime: str = REGIME_NORMAL
) -> float:
    """Limite semanal ajustado ao regime (turnos: 6 h/dia x 5 dias)."""
    limite = limite_semanal_horas(data)
    if regime == REGIME_TURNO_ININTERRUPTO:
        return min(limite, LIMITE_DIARIO_TURNO * 5)
    return limite


def regime_valido(regime: object) -> bool:
    return str(regime or "") in REGIMES


def alta_renda_isenta_controle_jornada(
    escolaridade_superior: bool, renda_mensal: object, teto_inss: object
) -> bool:
    """EC 141/2026 art. 8º: diploma superior + remuneracao >= 2,5 x teto INSS.

    Nao isenta dos repousos semanais (art. 7º, XV e § 2º).
    """
    if not bool(escolaridade_superior):
        return False
    try:
        renda = float(renda_mensal)
        teto = float(teto_inss)
    except (TypeError, ValueError):
        return False
    if teto <= 0:
        return False
    return renda >= MULTIPLICADOR_ALTA_RENDA * teto


def preserva_repousos(isento_de_jornada: bool = True) -> bool:
    """A isencao do art. 8º nunca afasta o direito aos 2 repousos."""
    return True


def periodo_saldo_banco_horas(data: object | None = None) -> str:
    """Saldo anterior a vigencia segue o acordo; apos 16/12 segue novos limites."""
    return "vigente" if _as_date(data) >= VIGENCIA_42H else "anterior"


def frequencia_minima_domingo(atividade: str = "demais", feminino: bool = False) -> int:
    """Folga dominical minima: 15 dias (mulheres), 3 semanas (comercio), 4 (demais)."""
    if feminino:
        return 2
    if str(atividade or "").strip().lower() == "comercio":
        return 3
    return 4


def valor_hora_com_repousos(valor_hora: object, horista: bool = False) -> float:
    """Horista pode incorporar os 2 repousos com acrescimo de 16,667%."""
    try:
        base = float(valor_hora)
    except (TypeError, ValueError):
        base = 0.0
    if horista:
        return base * (1 + ACRECIMO_REPOUSOS_HORISTA)
    return base
