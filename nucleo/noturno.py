"""Trabalho noturno urbano (CLT art. 73) e turno que passa da meia-noite.

Funcoes puras: recebem os pares (entrada, saida) do dia em que a jornada
comecou e devolvem minutos. Quem tem direito e decidido por quem chama.
"""

from collections.abc import Iterable

from nucleo.utils import calc_turn_min, time_to_min

DIA = 1440
INICIO_NOTURNO = 22 * 60
FIM_NOTURNO = 5 * 60
# shortcut: hora reduzida fixa de 52min30s; revisar se houver categoria com outra hora.
FATOR_HORA_REDUZIDA = 60 / 52.5
# Jornada que comeca entre 18h e 22h05 cumpre o periodo noturno por inteiro e,
# se passar das 5h, a prorrogacao continua noturna (TST, Sumula 60, II).
INICIO_JORNADA_NOTURNA = 18 * 60
_PRORROGA_ATE = INICIO_NOTURNO + 5


def _sobreposicao(inicio: int, fim: int, a: int, b: int) -> int:
    return max(0, min(fim, b) - max(inicio, a))


def segmentos(pares: Iterable[tuple[object, object]]) -> list[tuple[int, int]]:
    """Divide a jornada em trechos (minutos, noturno 0/1) na ordem trabalhada."""
    trechos: list[tuple[int, int]] = []
    primeira: int | None = None
    for entrada, saida in pares:
        duracao = calc_turn_min(entrada, saida)
        if duracao <= 0:
            continue
        inicio = time_to_min(entrada)
        if primeira is None:
            primeira = inicio
        elif inicio < primeira and primeira >= INICIO_JORNADA_NOTURNA:
            inicio += DIA
        fim = inicio + duracao
        if INICIO_JORNADA_NOTURNA <= primeira <= _PRORROGA_ATE:
            janelas = [(INICIO_NOTURNO, 3 * DIA)]
        else:
            janelas = [
                (0, FIM_NOTURNO),
                (INICIO_NOTURNO, DIA + FIM_NOTURNO),
                (DIA + INICIO_NOTURNO, 2 * DIA),
            ]
        cortes = sorted({inicio, fim, *(p for j in janelas for p in j if inicio < p < fim)})
        for a, b in zip(cortes, cortes[1:], strict=False):
            noturno = any(_sobreposicao(a, b, x, y) for x, y in janelas)
            trechos.append((b - a, int(noturno)))
    return trechos


def noturnos_fictos(trechos: list[tuple[int, int]]) -> int:
    """Minutos noturnos ja com a hora reduzida."""
    return round(sum(m for m, noturno in trechos if noturno) * FATOR_HORA_REDUZIDA)


def reducao_min(trechos: list[tuple[int, int]]) -> int:
    """Minutos que a hora reduzida acrescenta a jornada."""
    return noturnos_fictos(trechos) - sum(m for m, noturno in trechos if noturno)


def noturnos_no_fim(trechos: list[tuple[int, int]], minutos: int) -> int:
    """Quantos dos ultimos ``minutos`` (fictos) da jornada sao noturnos."""
    resto = float(max(0, minutos))
    total = 0.0
    for duracao, noturno in reversed(trechos):
        ficto = duracao * (FATOR_HORA_REDUZIDA if noturno else 1.0)
        usado = min(resto, ficto)
        if noturno:
            total += usado
        resto -= usado
    return round(total)


# Intervalo maximo entre duas marcacoes de uma mesma jornada noturna.
_PAUSA_MAX = 4 * 60
_JORNADA_MAX = 14 * 60


def slot_jornada_anterior(slots: list[str], minuto: int) -> int | None:
    """Slot do dia anterior que recebe a batida feita depois da meia-noite.

    ``slots`` sao os seis horarios do dia anterior e ``minuto`` e a hora da
    nova batida. None quando ela pertence ao proprio dia.
    """
    usados = [i for i, valor in enumerate(slots) if valor and valor != "FALTA"]
    if not usados or usados[-1] >= 5:
        return None
    primeira = time_to_min(slots[usados[0]])
    ultima = time_to_min(slots[usados[-1]])
    agora = minuto + DIA
    if ultima < primeira:
        ultima += DIA
    if 0 <= agora - ultima <= 3:  # mesma batida repetida
        return usados[-1]
    if agora - primeira > _JORNADA_MAX or agora < ultima:
        return None
    aberta = usados[-1] % 2 == 0
    noturna = primeira >= INICIO_JORNADA_NOTURNA
    pausa_curta = agora - ultima <= _PAUSA_MAX
    cabe = (noturna or minuto <= FIM_NOTURNO) if aberta else (noturna and pausa_curta)
    return usados[-1] + 1 if cabe else None
