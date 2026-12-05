"""Gera a tabela da Etapa 0 (medicao de performance da suite).

Uso:
  python parse_etapa0.py --junit <junit.xml> [--fases <fases.json>]
                         [--baseline <baseline_junit.summary.json>]
                         [--out <relatorio.md>]

Somente leitura: nao altera banco, fontes nem testes.
"""

from __future__ import annotations

import argparse
import json
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path

BUCKETS = [
    ("0-0.1", 0.0, 0.1),
    ("0.1-0.5", 0.1, 0.5),
    ("0.5-1", 0.5, 1.0),
    ("1-2", 1.0, 2.0),
    ("2-5", 2.0, 5.0),
    (">5", 5.0, float("inf")),
]


def parse_junit(path: Path) -> list[dict]:
    root = ET.parse(path).getroot()
    casos = []
    for tc in root.iter("testcase"):
        status = "passed"
        detail = ""
        for child in tc:
            if child.tag == "failure":
                status = "failed"
                detail = (child.get("message") or "").splitlines()[0][:160]
            elif child.tag == "error":
                status = "error"
                detail = (child.get("message") or "").splitlines()[0][:160]
            elif child.tag == "skipped":
                status = "skipped"
        casos.append(
            {
                "classname": tc.get("classname") or "",
                "name": tc.get("name") or "",
                "time": float(tc.get("time") or 0.0),
                "status": status,
                "detail": detail,
            }
        )
    return casos


def pct(valores: list[float], q: float) -> float:
    if not valores:
        return 0.0
    ordenado = sorted(valores)
    idx = min(len(ordenado) - 1, max(0, int(round(q * (len(ordenado) - 1)))))
    return ordenado[idx]


def stats(casos: list[dict]) -> dict:
    tempos = [c["time"] for c in casos]
    total = sum(tempos)
    por_status = defaultdict(int)
    for c in casos:
        por_status[c["status"]] += 1
    buckets = []
    for rotulo, lo, hi in BUCKETS:
        sel = [t for t in tempos if lo <= t < hi]
        buckets.append((rotulo, len(sel), sum(sel)))
    return {
        "n": len(casos),
        "total": total,
        "media": total / len(tempos) if tempos else 0.0,
        "mediana": pct(tempos, 0.50),
        "p90": pct(tempos, 0.90),
        "p95": pct(tempos, 0.95),
        "p99": pct(tempos, 0.99),
        "max": max(tempos) if tempos else 0.0,
        "status": dict(por_status),
        "buckets": buckets,
    }


def por_arquivo(casos: list[dict]) -> list[tuple[str, int, float]]:
    agg = defaultdict(lambda: [0, 0.0])
    for c in casos:
        chave = c["classname"] or "(sem classname)"
        agg[chave][0] += 1
        agg[chave][1] += c["time"]
    return sorted(((k, v[0], v[1]) for k, v in agg.items()), key=lambda x: -x[2])


def fmt(s: float) -> str:
    return f"{s:.3f}".replace(".", ",")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--junit", required=True)
    ap.add_argument("--fases")
    ap.add_argument("--baseline")
    ap.add_argument("--out")
    args = ap.parse_args()

    casos = parse_junit(Path(args.junit))
    st = stats(casos)
    arquivos = por_arquivo(casos)
    top = sorted(casos, key=lambda c: -c["time"])[:30]

    linhas: list[str] = []
    add = linhas.append

    add("# Etapa 0 — medição da suíte (rodada determinística)")
    add("")
    add(f"- JUnit: `{args.junit}`")
    add(f"- Testes: **{st['n']}**")
    add(
        "- Status: "
        + ", ".join(f"{k}={v}" for k, v in sorted(st["status"].items()))
    )
    add(f"- Soma das fases por teste (JUnit): **{fmt(st['total'])} s**")
    add(
        f"- média {fmt(st['media'])} s · mediana {fmt(st['mediana'])} s · "
        f"p90 {fmt(st['p90'])} · p95 {fmt(st['p95'])} · p99 {fmt(st['p99'])} · "
        f"máx {fmt(st['max'])}"
    )
    add("")
    add("## 1. Distribuição por duração")
    add("")
    add("| Faixa (s) | Testes | Soma (s) | % do total |")
    add("|---|---:|---:|---:|")
    for rotulo, n, soma in st["buckets"]:
        share = (100.0 * soma / st["total"]) if st["total"] else 0.0
        add(f"| {rotulo} | {n} | {fmt(soma)} | {share:.1f}% |")
    add("")

    if args.fases and Path(args.fases).exists():
        dados = json.loads(Path(args.fases).read_text(encoding="utf-8"))
        testes = dados.get("tests", {})
        f_setup = sum(t.get("setup", 0.0) for t in testes.values())
        f_call = sum(t.get("call", 0.0) for t in testes.values())
        f_teardown = sum(t.get("teardown", 0.0) for t in testes.values())
        add("## 2. Fases (setup / call / teardown)")
        add("")
        add("| Fase | Soma (s) | % do total |")
        add("|---|---:|---:|")
        base = f_setup + f_call + f_teardown
        for rotulo, valor in (
            ("setup", f_setup),
            ("call", f_call),
            ("teardown", f_teardown),
        ):
            share = (100.0 * valor / base) if base else 0.0
            add(f"| {rotulo} | {fmt(valor)} | {share:.1f}% |")
        add(f"| **total** | **{fmt(base)}** | 100% |")
        add("")
        add("## 3. Contadores de funções (por sessão)")
        add("")
        add("| Função | Chamadas |")
        add("|---|---:|")
        for nome, qtd in dados.get("counts", {}).items():
            add(f"| `{nome}` | {qtd} |")
        add("")
        # top 20 por call
        ranking = sorted(
            testes.items(), key=lambda kv: -float(kv[1].get("call", 0.0))
        )[:20]
        add("## 4. Top 20 por fase `call`")
        add("")
        add("| # | Teste | setup | call | teardown |")
        add("|---:|---|---:|---:|---:|")
        for i, (nodeid, t) in enumerate(ranking, 1):
            add(
                f"| {i} | `{nodeid}` | {fmt(t.get('setup', 0.0))} | "
                f"{fmt(t.get('call', 0.0))} | {fmt(t.get('teardown', 0.0))} |"
            )
        add("")
        # fases por arquivo
        agg = defaultdict(lambda: [0, 0.0, 0.0, 0.0])
        for nodeid, t in testes.items():
            arq = nodeid.split("::", 1)[0]
            agg[arq][0] += 1
            agg[arq][1] += float(t.get("setup", 0.0))
            agg[arq][2] += float(t.get("call", 0.0))
            agg[arq][3] += float(t.get("teardown", 0.0))
        add("## 5. Fases por arquivo (top 20 por total)")
        add("")
        add("| Arquivo | n | setup | call | teardown | total |")
        add("|---|---:|---:|---:|---:|---:|")
        for arq, (n, s, c, td) in sorted(
            agg.items(), key=lambda kv: -(kv[1][1] + kv[1][2] + kv[1][3])
        )[:20]:
            add(
                f"| `{arq}` | {n} | {fmt(s)} | {fmt(c)} | {fmt(td)} | "
                f"{fmt(s + c + td)} |"
            )
        add("")

    add("## 6. Top 30 testes mais lentos (JUnit, setup+call+teardown)")
    add("")
    add("| # | Teste | s | status |")
    add("|---:|---|---:|---|")
    for i, c in enumerate(top, 1):
        add(
            f"| {i} | `{c['classname']}::{c['name']}` | {fmt(c['time'])} | "
            f"{c['status']} |"
        )
    add("")

    add("## 7. Top 20 arquivos por tempo")
    add("")
    add("| Arquivo | n | soma (s) | média (s) |")
    add("|---|---:|---:|---:|")
    for arq, n, soma in arquivos[:20]:
        add(f"| `{arq}` | {n} | {fmt(soma)} | {fmt(soma / n)} |")
    add("")

    falhas = [c for c in casos if c["status"] in ("failed", "error")]
    add("## 8. Falhas/erros desta rodada")
    add("")
    if not falhas:
        add("Nenhuma.")
    else:
        add("| Teste | status | mensagem |")
        add("|---|---|---|")
        for c in falhas:
            add(
                f"| `{c['classname']}::{c['name']}` | {c['status']} | "
                f"{c['detail']} |"
            )
    add("")

    if args.baseline and Path(args.baseline).exists():
        base = json.loads(Path(args.baseline).read_text(encoding="utf-8"))
        add("## 9. Comparação com o baseline de 2026-11-28")
        add("")
        add("| Métrica | Baseline | Atual | Δ |")
        add("|---|---:|---:|---:|")
        pares = [
            ("testes", base.get("tests"), st["n"]),
            ("tempo total (s)", base.get("total_time_s"), st["total"]),
            ("média (s)", base.get("mean_s"), st["media"]),
            ("mediana (s)", base.get("median_s"), st["mediana"]),
            ("p90 (s)", base.get("p90_s"), st["p90"]),
            ("p95 (s)", base.get("p95_s"), st["p95"]),
            ("p99 (s)", base.get("p99_s"), st["p99"]),
            ("máx (s)", base.get("max_s"), st["max"]),
            ("falhas", base.get("failures"), st["status"].get("failed", 0)),
            ("erros", base.get("errors"), st["status"].get("error", 0)),
        ]
        for rotulo, antes, depois in pares:
            if antes is None:
                continue
            delta = (depois - antes) if isinstance(antes, (int, float)) else ""
            add(f"| {rotulo} | {antes} | {depois} | {delta} |")
        add("")

        def chave(item: dict) -> str:
            return f"{item.get('classname', '')}::{item.get('name', '')}"

        base_falhas = {chave(x) for x in (base.get("failure_list") or [])}
        atual_falhas = {chave(c) for c in falhas}
        add("## 10. Reconciliação de falhas (baseline 2026-11-28 × atual)")
        add("")
        novas = sorted(atual_falhas - base_falhas)
        antigas = sorted(base_falhas - atual_falhas)
        add(f"- Falhas no baseline: {len(base_falhas)}")
        add(f"- Falhas agora: {len(atual_falhas)}")
        add("")
        add("### Novas (não estavam no baseline)")
        add("")
        if novas:
            for nodeid in novas:
                add(f"- `{nodeid}`")
        else:
            add("Nenhuma.")
        add("")
        add("### Corrigidas/ausentes (estavam no baseline, passam agora)")
        add("")
        if antigas:
            for nodeid in antigas:
                add(f"- `{nodeid}`")
        else:
            add("Nenhuma.")
        add("")

    texto = "\n".join(linhas) + "\n"
    if args.out:
        Path(args.out).write_text(texto, encoding="utf-8")
        print(f"relatorio gravado em {args.out}")
    else:
        print(texto)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
