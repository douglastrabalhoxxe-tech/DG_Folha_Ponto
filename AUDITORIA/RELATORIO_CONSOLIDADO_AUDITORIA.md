# Relatório Consolidado — Revisão da Auditoria e Plano de Correção com Código

**Sistema:** DG Folha Ponto (Flask 3.1.3 · SQLite WAL · Jinja2 · JS vanilla · Android TWA/kiosque · PowerShell)
**Base de análise:** os 18 arquivos enviados (relatórios 00–12, plano da auditoria, inventário de skills e 3 artefatos de evidência de CSRF)
**Data:** 28/11/2026

---

## 0. Como ler e usar este relatório

**O que eu fiz.** Li todos os relatórios, cruzei os números entre eles, calibrei as gravidades, procurei o que ficou de fora e escrevi as correções em código. Cada correção traz: por que fazer, o código, como validar e o risco.

**O que eu não tive.** Acesso ao repositório. Os trechos de código seguem o que os relatórios descrevem (nomes de arquivo, linhas, funções). Antes de aplicar qualquer um, confira nomes e assinaturas reais. Onde eu precisei supor algo, está escrito `ADAPTAR`.

**Legenda de verificação de cada trecho de código**

| Marca | Significado |
|---|---|
| ✅ **Testado** | Executado no sandbox (Python 3.12, Flask 3.1.3, Flask-WTF 1.3, cryptography 50, Flasgger 0.9.7.1, SQLite, Node 22 + jsdom + ESLint 9, JDK 17). O código mostrado é o que rodou. |
| ⚠️ **Não executado** | PowerShell (sem `pwsh` no sandbox), Android/Gradle (sem SDK) e a integração com o seu código. Escrito com cuidado, mas valide. |

**Regra de ouro:** nada disto deve ser aplicado antes do **Passo 0** (baseline de testes). A auditoria inteira é estática; ninguém rodou a suíte.

**Sumário**

1. [Veredito](#1-veredito)
2. [Qualidade da própria auditoria (corrija antes de agir)](#2-qualidade-da-própria-auditoria-corrija-antes-de-agir)
3. [Cinco perguntas abertas (quatro decidem gravidades)](#3-cinco-perguntas-abertas-quatro-decidem-gravidades)
4. [Passo 0 — medir antes de corrigir](#4-passo-0--medir-antes-de-corrigir)
5. [Lote A — Testes](#5-lote-a--testes-fundamento-de-tudo)
6. [Lote B — Segurança de deploy, kiosque e backup](#6-lote-b--segurança-de-deploy-kiosque-e-backup)
7. [Lote C — Sessão e integridade de dados](#7-lote-c--sessão-e-integridade-de-dados)
8. [Lote D — Arquitetura](#8-lote-d--arquitetura)
9. [Lote E — Frontend, JavaScript e UX](#9-lote-e--frontend-javascript-e-ux)
10. [Lote F — Desempenho](#10-lote-f--desempenho)
11. [Lote G — Manutenibilidade pesada](#11-lote-g--manutenibilidade-pesada)
12. [Roteiro recomendado e critérios de aceite](#12-roteiro-recomendado-e-critérios-de-aceite)
13. [Apêndice A — Catálogo reconciliado (72 achados)](#apêndice-a--catálogo-reconciliado-72-achados)
14. [Apêndice B — CI sugerido](#apêndice-b--ci-sugerido)

---

## 1. Veredito

### 1.1 Concordo com a conclusão central, com ressalvas

A auditoria conclui que **segurança e integridade de dados estão em nível alto** (fail-closed, sessão server-side com hash, CSP com nonce, SQL com identificadores validados, migrações atômicas, backup validado) e que **o ponto fraco é a rede de testes**. Pelos trechos descritos, a conclusão é plausível e bem fundamentada.

Ressalvas que mudam a leitura:

1. **É 100% análise estática.** Nenhum teste, scanner ou navegador foi executado. Vários achados estão marcados "não reproduzido" ou "não confirmado". Tratar tudo como hipótese forte, não como fato.
2. **Quatro pontos podem subir a gravidade** (seção 3): `/apidocs` pública, `escHtml` usado em atributo HTML, rotas isentas de CSRF que aceitam cookie, e a ponte nativa do kiosque confiando em origem HTTP. Cada um se responde em minutos com os scripts deste relatório.
3. **Cobertura alta com asserções fracas é uma combinação perigosa.** O histórico cita 99% de linhas e 98% de branches, e ao mesmo tempo 144 testes só exigem "não é 500". Cobertura mede o que foi executado, não o que foi verificado. O ganho real vem de apertar as asserções, não de mais testes.

### 1.2 As 10 ações que eu faria, em ordem

| # | Ação | Por quê agora | Esforço (estimativa minha) | Seção |
|---|---|---|---|---|
| 1 | Rodar o baseline (suíte + cobertura) e instalar `pip-audit`, `bandit`, ESLint | Sem isso nada é verificável; CVEs de dependência nunca foram checados | 2–4 h | 4 |
| 2 | Responder as 5 perguntas abertas | Decidem se S-01, JS-01 e a ponte do kiosque (J-01) sobem ou não de gravidade; N-03 é só verificação | 2–3 h | 3 |
| 3 | Instalar a **catraca** de asserções fracas e o teste de camadas | Impede piorar enquanto se corrige; custo quase zero | 1–2 h | 5.1 e 8.2 |
| 4 | Gate/nonce em `/apidocs` + teste que prova | Fecha o vetor de XSS mais citado | 2–4 h | 6.1 |
| 5 | Política de confiança da ponte do kiosque (HTTPS vs HTTP local) | É o único item ALTA de superfície real | 1–2 dias | 6.2 |
| 6 | Trocar as 21 tautologias e endurecer `sid_real()` / `_chamar()` | Fecha falso positivo em autorização; baixo esforço | 3–5 h | 5.3–5.5 |
| 7 | Converter os `!= 500` com base em status observados | Maior ganho de regressão; incremental | 1–3 dias, em lotes | 5.2 |
| 8 | Unificar `escHtml` (e corrigir a variante que não escapa aspas) | Possível XSS de atributo; ver N-01 | 0,5–1 dia | 9.1 |
| 9 | Triggers de validação numérica (em vez de `CHECK` com recriação de tabela) | Defesa em profundidade sem risco de cascade | 3–5 h | 7.2 |
| 10 | Chave de backup com KDF + verificação de hash nos downloads PowerShell | Hardening barato | 0,5–1 dia | 6.5, 6.4 |

---

## 2. Qualidade da própria auditoria (corrija antes de agir)

A auditoria é honesta nas limitações e registra refutações, o que é raro. Mas ao cruzar os 14 relatórios encontrei inconsistências que, se não corrigidas, geram trabalho errado ou falsa sensação de completude.

### 2.1 Achado refutado que sobreviveu no relatório final e no plano

| Onde | O que está escrito | Realidade |
|---|---|---|
| `03` §0 e §8 | DB-02 **refutado e removido** (a FK existe em `nucleo/database.py:833`) | correto |
| `11` §3 (tabela) e §5 | DB-02 "FK ausente em `ponto_marcacao_origens`" listado como achado BAIXA; "uma FK ausente (DB-02)" | **errado** — ainda constam |
| `12` matriz | "DB-02 — FK em `ponto_marcacao_origens`" no Lote C | **errado** — remover |

**Ação:** remover DB-02 de `11` e `12`. Executar o plano como está criaria uma migração para uma FK que já existe.

Além disso, `00` §6 e `11` §3 dizem "Achados refutados e removidos: 1 (E2 da Fase 9)". Os refutados documentados são **quatro**: E2 (Fase 9), DB-02 (Fase 3), JS-03 (Fase 4) e A-02 do especialista da Fase 2 (resta só a ressalva P-11).

### 2.2 Colisões de ID

Vários IDs significam coisas diferentes conforme a fase. Isso quebra qualquer rastreabilidade ("corrigi P-05" — qual?).

| ID | Significados | Proposta |
|---|---|---|
| `P-05` | (Fase 2) timezone de `last_seen_at` · (Fase 6) download PowerShell sem hash | `P-05py` e `P-05ps` |
| `A-02` | (Fase 2, especialista) retry de migração — refutado · (Fase 10) modelo importa serviço | `A-02arq` para o da Fase 10 |
| `J-01…J-08` | (Fase 6) usados como **positivos** *e* como **achados** (J-01 mixed content) na mesma fase | positivos → `J+01…J+08` |
| `P-01…P-09` | (Fase 2) achados de Python · (Fase 6) positivos `P-01…P-04` e achados `P-05…P-09` de PowerShell | sufixo `ps` em tudo da Fase 6 |
| `S-01` | (Fase 2, especialista) f-string SQL · (Fase 7) `/apidocs` | o da Fase 2 virou P-10 |

O catálogo do Apêndice A já usa essa convenção.

### 2.3 Números que não batem

| Afirmação | Onde | O que os dados mostram |
|---|---|---|
| "35 achados únicos: 2 ALTA, 19 MÉDIA, 12 BAIXA, 2 INFO" | `00` §6, `11` §3 | A tabela da Seção 3 de `11` tem **31 linhas: 3 ALTA, 22 MÉDIA, 6 BAIXA, 0 INFO** (contei por script). O total real, somando todas as fases e fundindo duplicatas, é **72 IDs únicos** (Apêndice A). |
| "ALTA: 2 (T-01, J-01)" | `00` §2 e §6 | `11` lista **3 ALTA** (T-01, J-01/S-08 e PE-02). |
| 232 arquivos de teste | `00`, `11` | 233 em `01`, `09`, `10` |
| `rotas/`: 22 arquivos | `10` §2 | 23 em `01` (a própria `01` registra a correção) |
| "23 migrações versionadas" | `01`, `03` | A lista em `03` §2.3 tem **22** (`011` pula direto para `013`). Ver N-03. |
| JS-06: "11 `setInterval` sem `clearInterval` em 8 arquivos" | `04` | A lista do mesmo achado soma **14** (1+1+1+1+1+1+4+4) em 8 arquivos. |
| `escHtml` duplicado | `04` (JS-01) diz **6**; `10` (A-05) diz **8** | Conferir por grep (comando na seção 9.1). |
| "Java: 5 arquivos, 17,1 k linhas" | `06` §1 | `LauncherActivity` (~2,6 k linhas) + 4 arquivos pequenos não somam 17 k; provavelmente o número inclui outros arquivos de `android/`. |
| Matriz restaurada "2026-11-27 00:20" | `00`, `SKILLS_INVENTARIO` | Os bloqueios de quota são de "2026-11-27 22:30" e a Fase 4 é de 28/11. Provável erro de data (28/11 00:20). |
| Rota da documentação | `01` §6: `/api/docs` e `/apispec.json` · `07`: `/apidocs` | A exceção de CSP testa `request.path.startswith("/apidocs")`. Se a rota real for `/api/docs`, a exceção **nem se aplica**. Ver N-04. |

### 2.4 Texto desatualizado sobre ferramentas

`00` §7 e `11` §11 listam `pwsh`/PSScriptAnalyzer como ausentes, e `06` §6 diz "sem PSScriptAnalyzer; análise manual". Mas o próprio `06` traz achados PS-01…PS-07 de linter real e `SKILLS_INVENTARIO` §7 confirma `pwsh 7.7.0` e PSScriptAnalyzer 1.25.0 instalados. O correto: **6** ferramentas ausentes (Pyright, Bandit, pip-audit, Node/ESLint, Java/Gradle, `sqlite3` CLI).

### 2.5 Achados que ficaram fora da consolidação e do plano

O plano `12` cobre **29** dos 72 achados únicos. **43 ficaram de fora** (7 INFO, 30 BAIXA e 6 MÉDIA). Os seis MÉDIA sem plano:

| ID | Descrição | Onde está tratado neste relatório |
|---|---|---|
| JS-01b | fallback sem escape em `trabalho.js:4` | 9.1 |
| JS-11 | credencial de dispositivo no quiosque | 3 (N-02) e 9.5 |
| PS-02 | funções destrutivas sem `ShouldProcess` | 6.4 |
| PS-03 | `catch {}` vazio | 6.4 |
| PE-04 | O(n²)/N+1 em analytics (não medido) | 10.2 |
| T-05 | sessão montada sem `sid` real | 5.5 |

Todos os 43 estão no Apêndice A com lote atribuído. Nota: a Fase 4 inteira (JS) e a Fase 6 PowerShell estão praticamente ausentes do plano `12`.

### 2.6 Calibração de gravidade

Mantive a rubrica da auditoria (gravidade mede o risco do achado). Mudei só onde há razão concreta:

| ID | Original → Recomendada | Razão |
|---|---|---|
| **J-01** | ALTA → **ALTA (redefinido)** | O problema central não é a flag de mixed content: é a **ponte nativa confiar em uma origem HTTP** (`activeBaseUrl` pode ser `http://10.0.0.199:5000`). Em HTTP, quem estiver no caminho da rede altera a página e herda a ponte. Ver N-05. |
| **PE-02** | ALTA → MÉDIA (latente) | Redis vem **desabilitado por padrão**; só vira ALTA se Redis for ligado com keyspace grande. |
| **J-02** | MÉDIA → BAIXA | Em TWA (bubblewrap) o conteúdo web vive no perfil do Chrome, **não** no diretório do app; `allowBackup` expõe só dados privados do app (preferências do TWA). Corrigir é trivial e vale, mas o impacto citado ("cookies de sessão, IndexedDB") não se aplica a TWA. |
| **PS-01** | MÉDIA → BAIXA | `$CredentialFile` tem "File" no nome e o relatório admite que o conteúdo não foi lido: quase certamente é um **caminho**, e a regra do linter é falso positivo por nome. O risco real é a **ACL** do arquivo de credenciais do Cloudflare. |
| **P-05py** | MÉDIA → BAIXA (até reproduzir) | `datetime.now(last_seen.tzinfo)` com `tzinfo=None` devolve datetime naive e a subtração funciona. O `TypeError` só ocorre se algum caminho gravar um valor *aware*. Escreva o teste de regressão (7.1); se falhar, sobe. |
| **P-06** | MÉDIA → BAIXA | Intencional e documentado; falta só o teste de invariante. |
| **JS-05 / JS-06 / JS-08** | MÉDIA → BAIXA | O app é **multi-página** (Jinja), não SPA: ao navegar, listeners/timers/observers morrem com a página. `setInterval` sem `clear` num quiosque que vive numa página é *design*, não vazamento. Só vira problema se a rotina de init rodar **mais de uma vez** na mesma página. Verificar isso (9.4) antes de mexer. |
| **JS-01** | MÉDIA → MÉDIA, **ALTA se confirmar N-01** | A variante `textContent → innerHTML` não escapa aspas. |
| **S-01** | MÉDIA → MÉDIA, **ALTA se `/apidocs` for pública** | Conforme a própria Fase 7. |

Efeito: pela calibração, **ALTA fica em 2** (T-01 e J-01), consistente com o `00`; **MÉDIA 26**, **BAIXA 37**, **INFO 7**.

### 2.7 Lacunas reais (não são falhas da auditoria; são trabalho pendente)

1. **Nenhuma execução**: suíte, cobertura, `EXPLAIN QUERY PLAN`, navegador, scanner.
2. **`nucleo/field_crypto.py` não inspecionado** (modo AEAD, nonce/IV, vinculação ao contexto). É a lacuna de segurança mais importante. Checklist em 6.7.
3. **Leitura parcial** de `tablet_piloto_service.py` (5.691 L, lidas ~1.639) e `nucleo/database.py` (1.886 L, lidas 1.255). Achados desses arquivos têm confiança menor.
4. **CVEs de dependências** nunca verificados (`pip-audit` ausente).
5. **Sem lint JS** (ESLint não configurado) e sem teste visual em navegador.
6. **Sem achado de decomposição** para os arquivos gigantes: `tablet_piloto_service.py` (5.691 L) e `analytics_service.py` (~7.000 L) aparecem no mapeamento como "god modules", mas não viraram achado nem item de plano. Ver 11.2.
7. **Validação por segundo modelo ausente** nas Fases 1–6, 8, 10 e 11 (registrado pelo `11` §10). Este relatório funciona como uma revisão adicional, mas não substitui a validação formal que o plano exige.

### 2.8 O que a auditoria fez bem

- Registrou limitações e "não confirmado" sem esconder.
- Removeu achados refutados em vez de defendê-los (o erro do coordenador sobre DB-02 está reconhecido no texto).
- Separou "controle adequado" de "risco" ao recalibrar a Fase 7 (gravidade invertida do especialista).
- Entregou scripts de evidência reexecutáveis para a conclusão de CSRF (JS-03).

---

## 3. Cinco perguntas abertas (quatro decidem gravidades)

Cada uma se responde rápido e muda a prioridade de itens grandes (a N-03 é uma verificação de consistência, não de gravidade). Faça-as **antes** de planejar a ordem das correções.

### N-01 — `escHtml` é usado dentro de atributos HTML?

**Hipótese:** a variante de `layout__main.js:37` (`textContent → innerHTML`) **não escapa aspas**. Isso é seguro para texto, mas em atributo permite injeção. Verifiquei com jsdom: a entrada `" autofocus onfocus="alert(1)" x="` passa intacta pela variante `textContent → innerHTML` e cria os atributos `autofocus`, `onfocus` e `x` no elemento; a variante por regex (`[&<>"']`) deixa só o atributo `title`.

**Como responder** ✅ testado:

```powershell
.venv\Scripts\python.exe tools\find_attr_context_escape.py static\js templates
```

- **0 resultados:** JS-01 fica como manutenibilidade (MÉDIA).
- **≥ 1 resultado:** é XSS de atributo potencial (ALTA) se o dado vier de usuário/API. Corrigir primeiro (9.1).

Script (`tools/find_attr_context_escape.py`):

```python
"""JS-01/A-05: acha escHtml() usado DENTRO de valor de atributo HTML montado por string.
A variante textContent->innerHTML NÃO escapa aspas; nesse contexto permite injeção de atributo (XSS).
    python tools/find_attr_context_escape.py static/js templates
"""
import re
import sys
from pathlib import Path

ESC = r"(?:escHtml|escHtmlLocal|htmlEscape|FolhaDomSafe\.htmlEscape)"
PATTERNS = [
    # template literal:  title="${escHtml(x)}"   /  title='${escHtml(x)}'
    re.compile(r"""[\w:-]+\s*=\s*(["'])[^"'\n]*\$\{\s*""" + ESC + r"\("),
    # concatenação:      title="' + escHtml(x) + '"
    re.compile(r"""[\w:-]+\s*=\s*\\?["']\s*['"]?\s*\+\s*""" + ESC + r"\("),
    re.compile(r"""[\w:-]+\s*=\s*\\?["'][^"'\n]*["']\s*\+\s*""" + ESC + r"\("),
]

def main(roots):
    total = 0
    for root in roots:
        for p in sorted(Path(root).rglob("*")):
            if p.suffix not in {".js", ".html"} or "vendor" in p.parts:
                continue
            for n, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                if any(rx.search(line) for rx in PATTERNS):
                    total += 1
                    print(f"{p}:{n}: {line.strip()[:140]}")
    print(f"TOTAL: {total}")

if __name__ == "__main__":
    main(sys.argv[1:] or ["static/js", "templates"])
```

### N-02 — Alguma rota isenta de CSRF aceita a sessão por cookie?

**Por quê:** `02` registra "exceção documentada para endpoints de tablet" no CSRF. Rota isenta de CSRF só é segura se **não** aceitar cookie como credencial (cookie o navegador envia sozinho; header/token de dispositivo, não). A conclusão JS-03 ("CSRF coberto pelo patch global de `fetch`") vale para as páginas web. Pelo `js_csrf_verificacao.json`, **26 das 29** chamadas "sem CSRF explícito" são do quiosque (`kiosk_offline_face.js` 2, `tablet_ponto__context1.js` 11, `tablet_ponto__context1_v26.js` 13), onde `window.csrfToken` pode não existir; as 3 restantes (`configuracoes.js:58`, `funcionario_app_facial_admin.js:373,381`) são páginas administrativas normais, cobertas pelo patch. A pergunta certa para o quiosque é qual **autenticação** cada rota exige.

**Como responder** ✅ testado (em app sintético com Flask-WTF; a mesma API existe na 1.2.2 que vocês usam):

```powershell
.venv\Scripts\python.exe tools\audit_csrf_exempt_routes.py app:create_app --csv AUDITORIA\evidencias\csrf_isentas.csv
```

A saída lista cada rota de escrita isenta e classifica: `REVISAR` (usa cookie e não mostra credencial de dispositivo), `SEM AUTH VISÍVEL` ou `ok?`. **Ajuste os regex `COOKIE_AUTH` e `DEVICE_AUTH` no topo** aos nomes reais (`ADAPTAR`). É heurística de triagem: o que sair como `REVISAR` ou `SEM AUTH VISÍVEL` vai para revisão humana.

```python
"""JS-11 / CSRF: inventário das rotas de escrita ISENTAS de CSRF e de como elas se autenticam.

Rotas isentas de CSRF só são seguras se NÃO aceitarem a sessão por cookie como credencial
(cookie é enviado automaticamente pelo navegador; header/token de dispositivo não é).

Uso (na raiz do projeto, com o .venv ativo):
    python tools/audit_csrf_exempt_routes.py app:create_app  [--csv saida.csv]
"""
from __future__ import annotations

import argparse
import csv
import importlib
import inspect
import os
import re
import sys

WRITE = {"POST", "PUT", "PATCH", "DELETE"}
# Ajuste estes padrões aos nomes REAIS do projeto:
COOKIE_AUTH = re.compile(r"login_required|session\[|session\.get|has_permission|has_current_permission|is_admin|require_validated_session")
DEVICE_AUTH = re.compile(r"X-Device|device_credential|credencial|Authorization|Bearer|hmac|signature|assinatura|nonce|reconhecimento_token|device_token", re.I)


def load_app(spec: str):
    sys.path.insert(0, os.getcwd())  # raiz do projeto, não tools/
    mod, _, attr = spec.partition(":")
    obj = getattr(importlib.import_module(mod), attr or "app")
    return obj({"TESTING": True}) if callable(obj) and not hasattr(obj, "url_map") else obj


def find_csrf(app):
    ext = getattr(app, "extensions", {})
    return ext.get("csrf") or next((v for v in ext.values() if v.__class__.__name__ == "CSRFProtect"), None)


def chain(fn):
    seen, out = set(), []
    while fn is not None and id(fn) not in seen:
        seen.add(id(fn)); out.append(fn)
        fn = getattr(fn, "__wrapped__", None)
    return out


def main(spec: str, csv_path: str | None) -> int:
    app = load_app(spec)
    csrf = find_csrf(app)
    if csrf is None:
        print("CSRFProtect não encontrado em app.extensions['csrf']"); return 2
    exempt_views = set(getattr(csrf, "_exempt_views", set()))
    exempt_bps = set(getattr(csrf, "_exempt_blueprints", set()))

    rows = []
    for rule in app.url_map.iter_rules():
        methods = (rule.methods or set()) & WRITE
        if not methods:
            continue
        view = app.view_functions[rule.endpoint]
        name = f"{view.__module__}.{view.__name__}"
        bp = rule.endpoint.split(".")[0] if "." in rule.endpoint else ""
        isento = name in exempt_views or bp in exempt_bps
        if not isento:
            continue
        # código-fonte de TODA a cadeia de decoradores + função final
        src = ""
        for f in chain(view):
            try:
                src += inspect.getsource(f)
            except (OSError, TypeError):
                pass
        cookie = bool(COOKIE_AUTH.search(src))
        device = bool(DEVICE_AUTH.search(src))
        risco = "REVISAR" if cookie and not device else ("SEM AUTH VISÍVEL" if not cookie and not device else "ok?")
        rows.append([rule.rule, ",".join(sorted(methods)), rule.endpoint, cookie, device, risco])

    rows.sort(key=lambda r: (r[5] != "REVISAR", r[5] != "SEM AUTH VISÍVEL", r[0]))
    print(f"{'rota':45} {'métodos':12} cookie device  parecer")
    for r in rows:
        print(f"{r[0]:45} {r[1]:12} {str(r[3]):6} {str(r[4]):6} {r[5]}")
    print(f"\n{len(rows)} rotas de escrita isentas de CSRF; "
          f"{sum(r[5]!='ok?' for r in rows)} para revisão humana.")
    if csv_path:
        with open(csv_path, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh); w.writerow(["rota", "metodos", "endpoint", "usa_cookie", "usa_cred_dispositivo", "parecer"]); w.writerows(rows)
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("app"); ap.add_argument("--csv")
    a = ap.parse_args(); sys.exit(main(a.app, a.csv))
```

Ação para cada `REVISAR`: provar com teste que uma sessão de admin **sem** a credencial de dispositivo recebe 401/403 (não 400/422: um 400 pode significar "passou da autenticação e falhou na validação").

### N-03 — O que aconteceu com a migração 012?

A lista de migrações em `03` pula de `011_individual_vale_acceptance` para `013_retire_plaintext_session_tokens`, mas o texto afirma 23. Pode ser lacuna intencional, arquivo que não entrou na lista ou 012 realmente ausente. Verifique:

```powershell
Select-String -Path nucleo\migrations.py -Pattern 'version\s*=\s*\d+|_migration_0\d+' | Select-Object -First 40
```

Se for lacuna intencional, documente no cabeçalho de `migrations.py` e adicione um teste que fixa a lista de versões esperada (assim uma migração apagada por engano reprova na CI).

### N-04 — `/apidocs` é pública? E qual é a rota real?

Já há teste pronto em 6.1 que **descobre as rotas pelo `url_map`** (não depende de `/apidocs` vs `/api/docs`) e reprova se alguma documentação responder 200 para visitante anônimo.

### N-05 — A ponte nativa do kiosque confia em origem HTTP?

A Fase 6 descreve que `isTrustedOrigin` aceita `activeBaseUrl`, que pode ser `http://10.0.0.199:5000`. Se for assim, a proteção `isTrustedWebViewContext()` (16/16 métodos, ótimo) fica tão forte quanto o canal: em HTTP, quem está na rede troca a resposta do servidor e passa a controlar uma página "confiável". Abrir `LauncherActivity.java` em `isTrustedOrigin`/`isTrustedTabletUri` e confirmar. Correção em 6.2.
---

## 4. Passo 0 — medir antes de corrigir

Tudo na auditoria foi lido, nada foi medido. Antes de qualquer edição:

```powershell
# 0) trabalho isolado e limpo
git switch main; git pull
git switch -c fix/auditoria-2026-11-28
git status --short                      # deve estar vazio

# 1) baseline da suíte (use o MESMO comando da CI; este é só um exemplo)
New-Item -ItemType Directory -Force AUDITORIA\evidencias\resultados_testes | Out-Null
.venv\Scripts\python.exe -m pytest -q `
  --junitxml=AUDITORIA\evidencias\resultados_testes\baseline_junit.xml `
  --cov --cov-branch --cov-report=xml:AUDITORIA\evidencias\resultados_testes\baseline_cov.xml `
  --durations=30

# 2) as 6 ferramentas que o inventário registra como ausentes
.venv\Scripts\python.exe -m pip install pip-audit bandit pyright
.venv\Scripts\python.exe -m pip_audit -r requirements.txt
.venv\Scripts\python.exe -m bandit -r app.py nucleo modelos servicos rotas -ll -f txt -o AUDITORIA\evidencias\bandit.txt
.venv\Scripts\python.exe -m pyright app.py nucleo modelos servicos rotas

# Node/ESLint (winget) — config pronta em 9.6
winget install OpenJS.NodeJS.LTS
npm init -y; npm i -D eslint@9 globals; npx eslint static/js

# sqlite3 CLI não é necessário: use o módulo sqlite3 do .venv em CÓPIAS do banco
```

**Como ler a saída:**

- `pip-audit`: qualquer CVE em Flask, Werkzeug, cryptography, Pillow, ReportLab, numpy ou opencv sobe para o topo da fila (a auditoria nunca olhou isso).
- `bandit -ll` (severidade média ou maior): espere falsos positivos (`assert`, `subprocess`, `random`). Triar, não zerar.
- `pyright`: comece em modo básico; é para achar `None`/atributos inexistentes, não para tipar tudo.

**Registre** o número de testes, a cobertura de linhas/branches e os 30 testes mais lentos. É a régua do "antes/depois" que o plano exige.

---

## 5. Lote A — Testes (fundamento de tudo)

**Por que primeiro:** os testes são a rede que valida todas as outras correções. E o item T-01 é o único ALTA que não é vulnerabilidade, é perda de capacidade de detectar regressão.

### 5.1 Catraca: parar de piorar (1–2 h) ✅

Antes de converter qualquer teste, impeça que entrem novos. A catraca compara a contagem atual de assertions fracas com um baseline e **só aceita diminuir**.

**Passos**

1. Adicione `tools/__init__.py` (vazio) e os dois arquivos abaixo.
2. Gere o baseline: `.venv\Scripts\python.exe tools\audit_weak_asserts.py --json tests\_weak_asserts_baseline.json`
3. Commite o baseline. Daqui em diante, quem adicionar `!= 500` ou `in (True, False)` reprova na CI.
4. A cada lote convertido, rode o comando do passo 2 de novo e commite o baseline menor.

O detector usa **AST**, não regex: pega `assert x.status_code != 500, "msg"`, `not in (500,)`, `in (True, False)` / `[False, True]` / `{True, False}`, e informa o teste que contém cada ocorrência. Contagem esperada para conferir com a auditoria: 144 em ~25 arquivos e 21 em 8 arquivos.

`tools/audit_weak_asserts.py`:

```python
"""Detecta assertions fracas em tests/ (T-01 e T-02). Somente leitura.

Uso:
    python tools/audit_weak_asserts.py                 # lista tudo
    python tools/audit_weak_asserts.py --json out.json # salva
"""
from __future__ import annotations

import argparse
import ast
import json
import sys
from pathlib import Path

BOOLS = {True, False}


def _is_status_code_attr(node: ast.AST) -> bool:
    return isinstance(node, ast.Attribute) and node.attr in {"status_code", "status"}


def _const_values(node: ast.AST):
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        vals = []
        for elt in node.elts:
            if not isinstance(elt, ast.Constant):
                return None
            vals.append(elt.value)
        return vals
    return None


def scan_file(path: Path) -> list[dict]:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except SyntaxError as exc:  # arquivo quebrado não deve derrubar a varredura
        return [{"kind": "syntax_error", "line": exc.lineno or 0, "detail": str(exc)}]

    # mapeia cada linha -> função de teste que a contém
    enclosing: dict[int, str] = {}
    for fn in ast.walk(tree):
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for ln in range(fn.lineno, (fn.end_lineno or fn.lineno) + 1):
                enclosing[ln] = fn.name

    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assert) or not isinstance(node.test, ast.Compare):
            continue
        cmp_ = node.test
        if len(cmp_.ops) != 1 or len(cmp_.comparators) != 1:
            continue
        op, right = cmp_.ops[0], cmp_.comparators[0]
        left = cmp_.left

        # T-01: assert x.status_code != 500   /   not in (500,)
        if _is_status_code_attr(left):
            if isinstance(op, ast.NotEq) and isinstance(right, ast.Constant) and right.value == 500:
                found.append({"kind": "status_ne_500", "line": node.lineno,
                              "test": enclosing.get(node.lineno, "?")})
            elif isinstance(op, ast.NotIn):
                vals = _const_values(right)
                if vals == [500]:
                    found.append({"kind": "status_ne_500", "line": node.lineno,
                                  "test": enclosing.get(node.lineno, "?")})

        # T-02: assert f() in (True, False)  (também lista/conjunto)
        if isinstance(op, ast.In):
            vals = _const_values(right)
            if vals is not None and set(vals) == BOOLS and len(vals) == 2:
                found.append({"kind": "bool_tautology", "line": node.lineno,
                              "test": enclosing.get(node.lineno, "?")})
    return found


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="tests")
    ap.add_argument("--json")
    args = ap.parse_args()

    report: dict[str, list[dict]] = {}
    for path in sorted(Path(args.root).rglob("test_*.py")):
        hits = scan_file(path)
        if hits:
            report[path.as_posix()] = hits

    totals = {"status_ne_500": 0, "bool_tautology": 0}
    for hits in report.values():
        for h in hits:
            if h["kind"] in totals:
                totals[h["kind"]] += 1
    print(f"status != 500 : {totals['status_ne_500']}  em {sum(any(h['kind']=='status_ne_500' for h in v) for v in report.values())} arquivos")
    print(f"tautologias   : {totals['bool_tautology']}  em {sum(any(h['kind']=='bool_tautology' for h in v) for v in report.values())} arquivos")
    if args.json:
        root = Path(args.root)
        by_file = {}
        for fname, hits in report.items():
            counts = {k: sum(1 for h in hits if h["kind"] == k) for k in totals}
            if any(counts.values()):
                by_file[Path(fname).relative_to(root).as_posix()] = counts
        Path(args.json).write_text(
            json.dumps({"totals": totals, "by_file": by_file, "files": report}, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

`tests/test_qualidade_assertions_ratchet.py`:

```python
"""Catraca de qualidade: o número de assertions fracas só pode DIMINUIR.

- Gere/atualize o baseline com:  python tools/audit_weak_asserts.py --json tests/_weak_asserts_baseline.json
- Ao converter testes, rode de novo o comando acima e commite o baseline menor.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "tools"))
from audit_weak_asserts import scan_file  # noqa: E402

BASELINE = ROOT / "_weak_asserts_baseline.json"
KINDS = ("status_ne_500", "bool_tautology")


def _current() -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = {}
    for path in sorted(ROOT.rglob("test_*.py")):
        if path.name == Path(__file__).name:
            continue
        counts = {k: 0 for k in KINDS}
        for hit in scan_file(path):
            if hit["kind"] in counts:
                counts[hit["kind"]] += 1
        if any(counts.values()):
            out[path.relative_to(ROOT).as_posix()] = counts
    return out


def test_assertions_fracas_nao_aumentam():
    baseline = json.loads(BASELINE.read_text(encoding="utf-8"))["by_file"] if BASELINE.exists() else {}
    current = _current()
    regress = []
    for file, counts in current.items():
        for kind, n in counts.items():
            allowed = baseline.get(file, {}).get(kind, 0)
            if n > allowed:
                regress.append(f"{file}: {kind} {allowed} -> {n}")
    assert not regress, "Novas assertions fracas (use código esperado + asserção de efeito):\n" + "\n".join(regress)
```

### 5.2 T-01: converter os `!= 500` com base no comportamento observado (1–3 dias, em lotes) ✅

**Problema.** 144 testes aceitam qualquer status exceto 500. Um 200 que vira 403 (autorização quebrada) ou 404 (rota renomeada) continua verde.

**Estratégia: teste de caracterização + revisão humana.** Em vez de adivinhar o código certo de cada teste, grave o que a suíte realmente recebe hoje e use isso como proposta de asserção. O ponto crítico é a revisão dos casos `>= 400`: é onde regressão escondida mora.

**Passos**

1. Plugin que registra `(teste, método, rota, status)` de toda chamada do test client (só para esta rodada, não vai para a CI normal):

   `tools/status_recorder_plugin.py`

   ```python
   """Plugin pytest: grava (teste, método, rota, status) de TODA chamada do test client.

   Ative só na rodada de caracterização (não faz parte do CI normal):
       pytest -p tools.status_recorder_plugin --status-out=AUDITORIA/evidencias/status_observados.json
   """
   from __future__ import annotations

   import json
   from collections import defaultdict
   from pathlib import Path

   import pytest

   _RECORDS: dict[str, list[dict]] = defaultdict(list)


   def pytest_addoption(parser):
       parser.addoption("--status-out", default="status_observados.json")


   @pytest.fixture(autouse=True)
   def _record_client_status(request, monkeypatch):
       from flask.testing import FlaskClient

       original = FlaskClient.open
       nodeid = request.node.nodeid

       def recording_open(self, *args, **kwargs):
           response = original(self, *args, **kwargs)
           try:
               req = response.request
               _RECORDS[nodeid].append(
                   {"method": req.method, "path": req.path, "status": response.status_code}
               )
           except Exception:  # nunca quebrar o teste por causa do gravador
               pass
           return response

       monkeypatch.setattr(FlaskClient, "open", recording_open)
       yield


   def pytest_sessionfinish(session, exitstatus):
       out = Path(session.config.getoption("--status-out"))
       out.parent.mkdir(parents=True, exist_ok=True)
       out.write_text(json.dumps(_RECORDS, indent=1, ensure_ascii=False), encoding="utf-8")
   ```

2. Rodar a suíte com o plugin (use `python -m pytest` para o diretório atual entrar no `sys.path`):

   ```powershell
   .venv\Scripts\python.exe -m pytest -q -p tools.status_recorder_plugin --status-out=AUDITORIA\evidencias\status_observados.json
   ```

3. Cruzar com os `!= 500` e gerar a tabela de sugestões:

   `tools/suggest_status_asserts.py`

   ```python
   """Cruza os `!= 500` encontrados (AST) com os status realmente observados e sugere a troca.

       python tools/suggest_status_asserts.py status_observados.json
   Saída: tabela arquivo:linha | teste | códigos observados | sugestão.
   Não edita arquivos. A decisão de que o código observado é o CORRETO é humana.
   """
   from __future__ import annotations

   import json
   import sys
   from pathlib import Path

   sys.path.insert(0, str(Path(__file__).parent))
   from audit_weak_asserts import scan_file  # noqa: E402


   def main(observed_path: str, root: str = "tests") -> None:
       observed = json.loads(Path(observed_path).read_text(encoding="utf-8"))
       # indexa por (arquivo, nome do teste) — ignora parametrização "[...]"
       by_test: dict[tuple[str, str], list[int]] = {}
       for nodeid, calls in observed.items():
           file_part, _, rest = nodeid.partition("::")
           name = rest.split("::")[-1].split("[")[0]
           by_test.setdefault((Path(file_part).as_posix(), name), []).extend(c["status"] for c in calls)

       print("arquivo:linha | teste | observados | sugestão")
       for path in sorted(Path(root).rglob("test_*.py")):
           for hit in scan_file(path):
               if hit["kind"] != "status_ne_500":
                   continue
               codes = sorted(set(by_test.get((path.as_posix(), hit["test"]), [])))
               if not codes:
                   sug = "SEM DADO (teste não rodou ou não usa client)"
               elif len(codes) == 1:
                   sug = f"assert resp.status_code == {codes[0]}"
               else:
                   sug = f"mais de um código ({codes}): separar por chamada ou usar in {tuple(codes)}"
               flag = "  <-- REVISAR (não-2xx)" if any(c >= 400 for c in codes) else ""
               print(f"{path.as_posix()}:{hit['line']} | {hit['test']} | {codes} | {sug}{flag}")


   if __name__ == "__main__":
       main(sys.argv[1], *(sys.argv[2:3]))
   ```

   ```powershell
   .venv\Scripts\python.exe tools\suggest_status_asserts.py AUDITORIA\evidencias\status_observados.json > AUDITORIA\evidencias\sugestoes_status.txt
   ```

   Exemplo de saída (do teste que fiz):

   ```
   tests/test_sample_b.py:3  | test_ok     | [200]      | assert resp.status_code == 200
   tests/test_sample_b.py:7  | test_secret | [403]      | assert resp.status_code == 403  <-- REVISAR (não-2xx)
   tests/test_sample_b.py:11 | test_two    | [200, 403] | mais de um código: separar por chamada
   ```

4. **Triagem** de cada linha:

   | Observado | O que fazer |
   |---|---|
   | `[200]`, `[201]`, `[302]` e o cenário espera exatamente isso | trocar por `==` **e** adicionar uma asserção de efeito (abaixo) |
   | `[4xx]` | **Pare e pergunte**: o teste *devia* dar 4xx? Se o cenário era "usuário autorizado acessa", o 403 é uma **regressão já presente na suíte**: investigue antes de travar |
   | Vários códigos | separar por chamada (um `assert` por resposta) |
   | `SEM DADO` | o teste não usa o client padrão ou não rodou: converter à mão |

5. **Asserção de efeito** (sem isso `== 200` ainda é fraco):

   ```python
   # ANTES
   r = client.get("/vales")
   assert r.status_code != 500

   # DEPOIS — leitura: código + conteúdo-chave
   r = client.get("/vales")
   assert r.status_code == 200
   assert b"Vales" in r.data                       # ADAPTAR: texto estável da página

   # DEPOIS — escrita: código + efeito no banco
   r = client.post("/vales/novo", data={...}, follow_redirects=False)
   assert r.status_code == 302
   with get_conn() as conn:                        # ADAPTAR: helper real de acesso ao banco
       assert conn.execute("SELECT COUNT(*) FROM vales WHERE funcionario_id=?", (fid,)).fetchone()[0] == 1
   ```

6. Converter **por arquivo, um commit cada**, e atualizar o baseline da catraca (5.1, passo 4). As 25 famílias listadas em `09` T-01 são o backlog.

**Limites a conhecer:**

- O plugin só intercepta o `FlaskClient`. Chamadas por outra via (requests, `werkzeug.test.Client` puro) não aparecem.
- Em teste parametrizado o id `[...]` é descartado; vários códigos no mesmo teste caem na linha "vários códigos".
- Travar o status observado é **caracterização**: congela o comportamento atual. Por isso a revisão dos `>= 400` é obrigatória.

### 5.3 T-02: substituir as 21 tautologias por valores reais (3–5 h) ⚠️

`assert auth.is_admin() in (True, False)` passa com admin **e** sem admin: não testa nada. Cada guard precisa de **um par** de testes: caso que permite e caso que nega.

**Locais** (da auditoria; confirme com `tools/audit_weak_asserts.py`): `test_cob_app_auth.py` (7), `test_cob_monitoring_auth.py` (3), `test_cob_push_timeline_cache.py` (3), `test_cob_ponto_notif_jobs.py` (2), `test_dominio.py` (2), `test_tablet_piloto_unitario.py` (2), `test_cob_modelos_nucleo.py` (1), `test_cob_servicos_auxiliares.py` (1).

**Padrão** (`ADAPTAR` os helpers aos reais de `tests/_cob_helpers.py`):

```python
import pytest
from nucleo import auth
from tests._cob_helpers import sessao_admin            # ADAPTAR: assinatura real
from tests._cob_helpers import sid_real_strict          # ver 5.5


@pytest.mark.parametrize(
    "contexto, esperado",
    [("admin", True), ("portal", False), ("anonimo", False)],
)
def test_is_admin_por_contexto(app, contexto, esperado):
    with app.test_request_context():
        if contexto == "admin":
            sessao_admin()                               # sessão com sid REAL (5.5)
        elif contexto == "portal":
            ...                                          # ADAPTAR: sessão de funcionário do portal
        assert auth.is_admin() is esperado               # `is`, nunca `in (True, False)`
```

Repita o par para `is_super_admin`, `is_portal_employee`, `has_permission`, `can_access_employee` e `_validacao_facial_aprovada`. Onde o contexto não for controlável (função pura que só devolve bool), use `assert isinstance(x, bool)`: expressa a intenção real, em vez de simular uma verificação.

### 5.4 T-03: `_chamar()` continua tolerante, mas passa a contar e separar bugs (1–2 h) ✅

**Contexto.** `test_cob_bastao_modulos.py` é uma varredura de **cobertura** (o docstring diz isso): chama funções com argumentos sintéticos e engole exceções. Está certo manter o propósito. O defeito é engolir também `AssertionError`/`NameError`, que são bugs reais.

**Divergência consciente da auditoria:** `09` recomenda banir `TypeError`. Com argumentos sintéticos, `TypeError` é o erro **mais comum e legítimo** (aridade errada). Em vez de banir, filtro a aridade com `inspect.signature().bind()` antes de chamar, e só reprovo por exceções que indicam bug de código (`AssertionError`, `NameError`, `UnboundLocalError`, `ImportError`, `SyntaxError`, `RecursionError`). `TypeError`/`AttributeError` pós-`bind` ficam contados no relatório, não reprovados.

`chamar` (substitua `_chamar`):

```python
import inspect
from collections import Counter

# Exceções que indicam BUG de código (não erro de negócio causado por argumentos sintéticos)
BUG_EXC = (AssertionError, NameError, UnboundLocalError, ImportError, SyntaxError, RecursionError)

def chamar(fn, args, kwargs, stats: Counter, bugs: list):
    """Versão de `_chamar()` que continua tolerante, mas CONTA e separa bugs reais."""
    try:
        inspect.signature(fn).bind(*args, **kwargs)
    except TypeError:
        stats["assinatura_incompativel"] += 1       # argumentos sintéticos não servem: pular
        return None
    try:
        out = fn(*args, **kwargs)
        stats["ok"] += 1
        return out
    except BUG_EXC as exc:
        stats["bug"] += 1
        bugs.append(f"{getattr(fn, '__module__', '?')}.{getattr(fn, '__qualname__', fn)}: {type(exc).__name__}: {exc}")
    except Exception as exc:                          # erro de negócio/validação: esperado
        stats[f"negocio:{type(exc).__name__}"] += 1
    return None
```

No teste que dispara a varredura, no final:

```python
assert not bugs, "bugs reais encontrados pela varredura:\n" + "\n".join(bugs)
print(dict(stats))          # fica no log: ok / negocio:* / assinatura_incompativel / bug
```

Resultado do meu teste: `{'ok': 1, 'negocio:ValueError': 1, 'bug': 2, 'assinatura_incompativel': 1}`: a função com `NameError` e a que dispara `assert` foram separadas das exceções de negócio.

### 5.5 T-04 / T-05: sessão real obrigatória (1–2 h) ⚠️

**Problema.** `sid_real()` devolve `""` em falha e `sessao_admin` monta `session["logged_in"]`, `role` e `permissions` mesmo assim. O teste segue com sessão "logada" **sem registro server-side**. A própria auditoria registra que `has_permission` consulta o banco e não confia em `session["permissions"]`: portanto, esse teste não exercita a autorização persistida.

Em `tests/_cob_helpers.py` (`ADAPTAR`):

```python
def sid_real_strict(*args, **kwargs) -> str:
    """Igual a sid_real(), mas falha alto em vez de seguir sem sessão real."""
    sid = sid_real(*args, **kwargs)
    assert sid, "sessao real nao foi criada (sid vazio): a rota seria exercitada sem sessao server-side"
    return sid
```

E em `sessao_admin(...)`, um parâmetro `strict=True` por padrão:

```python
def sessao_admin(client_or_session, *, strict: bool = True, **kw):
    sid = sid_real_strict(**kw) if strict else sid_real(**kw)
    ...  # resto igual
```

Use `strict=False` **somente** nos testes que documentadamente trocam o caminho do banco no meio do teste (o próprio comentário em `_cob_helpers.py:36-39` fala disso), e comente o motivo.

**Controle negativo** (prova que a autorização não confia na sessão do cliente):

```python
def test_sessao_forjada_sem_sid_nao_autoriza(app, client):
    with client.session_transaction() as s:
        s["logged_in"] = True
        s["role"] = "admin"
        s["permissions"] = ["*"]          # tudo que um atacante colocaria no cookie
        # sem "sid" server-side
    r = client.get("/configuracoes")      # ADAPTAR: rota protegida real
    assert r.status_code in (302, 401, 403)   # aqui o conjunto é legítimo: TODAS são "negado"
    assert r.status_code != 200
```

### 5.6 P-08 / P-09: Ruff em `tests/` (30 min) ⚠️

```powershell
.venv\Scripts\python.exe -m ruff check tests --select I001,E731 --fix
.venv\Scripts\python.exe -m ruff check tests --select F823      # corrigir à mão (abaixo)
```

- **I001** (ordem de imports): `--fix` resolve.
- **E731** (`tests/test_tablet_crypto_fault_contracts.py:110`): trocar `f = lambda x: ...` por `def f(x): ...`. O `--fix` converte quando seguro.
- **F823** (`tests/test_cob_ponto_notif_jobs.py:124`): `datetime` usado antes do `import datetime` local. É bug de teste, não estilo: o import local sombreia o global e a linha anterior vai falhar quando executada. Mover o import para o topo ou renomear (`import datetime as dt_mod`).

### 5.7 Opcional, depois de A: teste de mutação em 2 módulos

Para medir se a suíte **detecta** defeitos (e não só executa linhas), rode uma ferramenta de mutação (`mutmut` ou `cosmic-ray`) apenas em `nucleo/auth.py` e `servicos/ponto_service.py`, os dois módulos onde um defeito silencioso custa mais. É caro: use só nesses. Não testei estas ferramentas aqui.
---

## 6. Lote B — Segurança de deploy, kiosque e backup

### 6.1 S-01: `/apidocs` sem `unsafe-inline` (2–4 h) ✅

**Problema.** `nucleo/security_headers.py:176-177` acrescenta `'unsafe-inline'` ao `script-src` para `/apidocs`, desligando a CSP forte do projeto nessa rota. É um XSS sem barreira se a rota for pública ou se houver conteúdo refletido na UI.

**Passo 1: responder se é pública.** Este teste descobre as rotas de documentação pelo `url_map` (assim funciona qualquer que seja o nome: `/apidocs/`, `/api/docs`, `/apispec_1.json`) e reprova se qualquer uma responder 200 sem login. No meu app de exemplo ele falha com o Flasgger "puro" (`['/apidocs/', '/apispec_1.json']`) e passa depois do gate.

`tests/test_apidocs_acesso.py` (a fixture `app` é a sua; `ADAPTAR`):

```python
"""S-01: a documentação Swagger NÃO pode ser pública. Descobre as rotas reais pelo url_map
(evita depender de '/apidocs' vs '/api/docs')."""
import re

import pytest

DOC_RULE = re.compile(r"(apidocs|apispec|swagger|/api/docs|flasgger_static)", re.I)


def _doc_paths(app):
    paths = set()
    for rule in app.url_map.iter_rules():
        if DOC_RULE.search(rule.rule) and "GET" in (rule.methods or ()) and "<" not in rule.rule:
            paths.add(rule.rule)
    return sorted(paths)


def test_existem_rotas_de_documentacao_mapeadas(app):
    assert _doc_paths(app), "nenhuma rota de docs encontrada: ajuste DOC_RULE ao nome real da rota"


def test_docs_nao_sao_publicas(app):
    anon = app.test_client()
    publicas = []
    for path in _doc_paths(app):
        if "flasgger_static" in path:        # assets estáticos do UI podem ser públicos
            continue
        resp = anon.get(path, follow_redirects=False)
        if resp.status_code == 200:
            publicas.append(path)
    assert not publicas, f"documentação acessível sem login: {publicas}"
```

> O `07` §4 diz que a autorização de documentação para não-admin está em `app.py:738-783`. Se o teste passar sem mudança, o gate já existe: pule para o Passo 3.

**Passo 2 (se reprovou): gate por permissão.** Cinco linhas, junto dos outros `before_request` em `create_app` (`ADAPTAR` o nome da permissão e do helper):

```python
from flask import abort, request
from nucleo.auth import has_current_permission                       # ADAPTAR

DOC_PREFIXES = ("/apidocs", "/api/docs", "/apispec")                  # confira com o url_map

@app.before_request
def _proteger_documentacao():
    if request.path.startswith(DOC_PREFIXES) and not has_current_permission("system.docs"):   # ADAPTAR
        abort(403)
```

(Deixei `/flasgger_static` fora de propósito: são os JS/CSS públicos da biblioteca, sem dado do sistema.)

**Passo 3 (a correção de verdade): nonce no Swagger UI, e remover a exceção de CSP.** Verifiquei com o mesmo Flasgger 0.9.7.1 que o UI3 só tem **dois** trechos inline: um `<style>` em `head.html` e um `<script>` em `swagger.html` (além de um `style=` em `footer.html`, coberto pelo `style-src-attr` que já existe). Como o Flask procura templates do app antes dos do blueprint, basta sobrescrever esses dois arquivos com o nonce.

`tools/gen_flasgger_nonce.py`: gera os dois templates a partir dos instalados:

```python
"""Gera templates/flasgger/{swagger,head}.html a partir dos do Flasgger instalado, com nonce de CSP.
Rode de novo (e reveja o diff) sempre que atualizar o Flasgger.
    python tools/gen_flasgger_nonce.py
"""
import re
from pathlib import Path

import flasgger

SRC = Path(flasgger.__file__).parent / "ui3" / "templates" / "flasgger"
DST = Path("templates") / "flasgger"
DST.mkdir(parents=True, exist_ok=True)

for name in ("swagger.html", "head.html"):          # únicos arquivos com <script>/<style> inline (0.9.7.1)
    text = (SRC / name).read_text(encoding="utf-8")
    text = re.sub(r"<script>", '<script nonce="{{ csp_nonce() }}">', text)
    text = re.sub(r"<style>", '<style nonce="{{ csp_nonce() }}">', text)
    (DST / name).write_text(text, encoding="utf-8")
    print(f"{name}: {text.count('nonce=')} tag(s) com nonce")
```

```powershell
.venv\Scripts\python.exe tools\gen_flasgger_nonce.py        # cria templates\flasgger\swagger.html e head.html
```

Resultado do teste: sem o override, `inline sem nonce: 2 ['<style>', '<script>']`; com o override, `0`.

Depois, **remova** o ramo `/apidocs` de `security_headers.py`:

```python
# REMOVER:
# if request.path.startswith("/apidocs"):
#     script_policy += " 'unsafe-inline'"
```

E trave o resultado com estes testes (`ADAPTAR` fixture de admin e rota):

```python
"""S-01 (opção B): a página de docs não pode ter <script>/<style> inline SEM nonce."""
import re

INLINE = re.compile(r"<(script|style)\b([^>]*)>", re.I)


def test_docs_sem_inline_sem_nonce(client_admin, docs_path="/apidocs/"):   # ADAPTAR: fixture e rota reais
    html = client_admin.get(docs_path).get_data(as_text=True)
    sem_nonce = [
        m.group(0)
        for m in INLINE.finditer(html)
        if "src=" not in m.group(2) and "nonce=" not in m.group(2)   # externos (src=) são cobertos por 'self'
    ]
    assert not sem_nonce, f"inline sem nonce (exigiria 'unsafe-inline'): {sem_nonce}"


def test_csp_das_docs_sem_unsafe_inline_em_script(client_admin, docs_path="/apidocs/"):
    csp = client_admin.get(docs_path).headers.get("Content-Security-Policy", "")
    script_src = next((d for d in csp.split(";") if d.strip().startswith("script-src")), "")
    assert script_src, "CSP sem script-src"
    assert "'unsafe-inline'" not in script_src
```

**Validação manual obrigatória** (não rodei navegador): abrir a documentação como admin, conferir o console (sem violação de CSP), expandir um endpoint e usar "Try it out". Ao atualizar o Flasgger, rode o gerador de novo e revise o diff.

**Risco:** baixo. Se algo do UI depender de inline não previsto, a CSP bloqueia e o console mostra qual: o gate do Passo 2 continua protegendo enquanto isso.

### 6.2 J-01: a ponte nativa do kiosque não deve confiar em HTTP (1–2 dias) ✅ lógica · ⚠️ integração

**Onde está o risco de verdade.** A Fase 6 elogia (corretamente) que os 16 métodos `@JavascriptInterface` exigem `isTrustedWebViewContext()`. Mas a origem confiável pode ser `activeBaseUrl = http://10.0.0.199:5000`. Em HTTP, quem estiver no caminho da rede reescreve a resposta do servidor e passa a executar JS "confiável" com acesso à ponte (preferências, proxy de rede, atualização de APK). `MIXED_CONTENT_ALWAYS_ALLOW` agrava, mas o ponto central é o **nível de confiança do canal**.

**Pergunta de arquitetura que decide a correção:** no modo local, o shell é carregado por **HTTP** e fala com a API **HTTP** (mesma origem), ou carrega **HTTPS** e chama API HTTP?

- Mixed content só se aplica a uma **página HTTPS** que pede recurso HTTP. Se a página já é HTTP, a flag não faz diferença.
- Se o shell é HTTPS e a API local é HTTP, `NEVER_ALLOW` quebra o modo local, e é provavelmente por isso que alguém escolheu `ALWAYS_ALLOW`. A saída certa é servir shell e API do mesmo esquema (ou TLS na LAN), não liberar tudo.
- O padrão do WebView desde a API 21 já é `MIXED_CONTENT_NEVER_ALLOW`: o código está **sobrescrevendo** o padrão seguro.

**A política (Java puro, testada).** Três níveis de confiança em vez de sim/não:

| Nível | Quando | Ponte |
|---|---|---|
| `HTTPS` | `https` e host = `SHELL_HOST` ou mesma origem da base ativa | completa |
| `LAN_HTTP` | `http`, build com `ALLOW_LAN_HTTP`, **IPv4 literal privado** (10/8, 172.16/12, 192.168/16), mesma origem (host+porta) da base ativa | **limitada**: métodos sensíveis recusados |
| `NONE` | qualquer outra coisa (inclui `user@host`, sufixo de domínio, outra porta, `javascript:`, `null`) | nenhuma |

`KioskTrustPolicy.java` (pacote `com.example.folhaponto.ponto`, ao lado de `LauncherActivity`):

```java
package com.example.folhaponto.ponto;

import java.net.URI;
import java.util.Locale;
import java.util.regex.Pattern;

/** Decide se uma URL pode usar a ponte nativa (KioskNative). Java puro: testável sem Android. */
final class KioskTrustPolicy {
    enum Level { NONE, LAN_HTTP, HTTPS }

    private static final Pattern IPV4 =
            Pattern.compile("^(25[0-5]|2[0-4]\\d|1?\\d?\\d)(\\.(25[0-5]|2[0-4]\\d|1?\\d?\\d)){3}$");

    private final String shellHost;        // ex.: host público HTTPS do portal
    private final URI activeBase;          // base ativa (pública ou local) configurada no pareamento
    private final boolean allowLanHttp;    // BuildConfig.ALLOW_LAN_HTTP (false em release)

    KioskTrustPolicy(String shellHost, String activeBaseUrl, boolean allowLanHttp) {
        this.shellHost = shellHost == null ? "" : shellHost.toLowerCase(Locale.ROOT);
        this.activeBase = parse(activeBaseUrl);
        this.allowLanHttp = allowLanHttp;
    }

    Level levelFor(String url) {
        URI u = parse(url);
        if (u == null || u.getHost() == null || u.getRawUserInfo() != null) return Level.NONE; // bloqueia user@host
        String scheme = u.getScheme() == null ? "" : u.getScheme().toLowerCase(Locale.ROOT);
        String host = u.getHost().toLowerCase(Locale.ROOT);

        if (scheme.equals("https")) {
            if (host.equals(shellHost) || sameOrigin(u, activeBase)) return Level.HTTPS;
            return Level.NONE;
        }
        if (scheme.equals("http") && allowLanHttp && isPrivateLanIpv4(host) && sameOrigin(u, activeBase)) {
            return Level.LAN_HTTP;   // ponte LIMITADA: métodos sensíveis exigem HTTPS
        }
        return Level.NONE;
    }

    /** Exige HTTPS para métodos sensíveis (credenciais, proxy de rede, atualização de APK). */
    boolean allowsSensitiveBridge(String url) { return levelFor(url) == Level.HTTPS; }
    boolean allowsBasicBridge(String url)     { return levelFor(url) != Level.NONE; }

    static boolean isPrivateLanIpv4(String host) {          // só literal IPv4: nunca faz DNS
        if (host == null || !IPV4.matcher(host).matches()) return false;
        String[] p = host.split("\\.");
        int a = Integer.parseInt(p[0]), b = Integer.parseInt(p[1]);
        return a == 10 || (a == 172 && b >= 16 && b <= 31) || (a == 192 && b == 168);
    }

    private static boolean sameOrigin(URI a, URI b) {
        if (a == null || b == null || a.getHost() == null || b.getHost() == null) return false;
        return norm(a.getScheme()).equals(norm(b.getScheme()))
                && a.getHost().equalsIgnoreCase(b.getHost())
                && port(a) == port(b);
    }
    private static String norm(String s) { return s == null ? "" : s.toLowerCase(Locale.ROOT); }
    private static int port(URI u) {
        if (u.getPort() != -1) return u.getPort();
        return "https".equalsIgnoreCase(u.getScheme()) ? 443 : 80;
    }
    private static URI parse(String s) {
        try { return s == null || s.isEmpty() ? null : new URI(s.trim()); } catch (Exception e) { return null; }
    }
}
```

Teste unitário (JUnit ou o `main` abaixo). Rodei compilando com JDK 17: **17 casos, todos OK**, incluindo os ataques de URL (`http://10.0.0.199@evil.com/`, `http://10.0.0.199.evil.com:5000/`, `https://ponto.empresa.com.br.evil.com/`):

```java
package com.example.folhaponto.ponto;
public class KioskTrustPolicyTest {
    static int fails = 0;
    static void eq(Object exp, Object got, String name) {
        boolean ok = exp.equals(got); if (!ok) fails++;
        System.out.println((ok ? "ok   " : "FALHA") + " " + name + " -> " + got);
    }
    public static void main(String[] a) {
        KioskTrustPolicy rel = new KioskTrustPolicy("ponto.empresa.com.br", "https://ponto.empresa.com.br", false);
        KioskTrustPolicy lan = new KioskTrustPolicy("ponto.empresa.com.br", "http://10.0.0.199:5000", true);
        eq(KioskTrustPolicy.Level.HTTPS, rel.levelFor("https://ponto.empresa.com.br/tablet/ponto"), "https público");
        eq(KioskTrustPolicy.Level.NONE,  rel.levelFor("http://10.0.0.199:5000/tablet/ponto"), "release recusa http LAN");
        eq(KioskTrustPolicy.Level.LAN_HTTP, lan.levelFor("http://10.0.0.199:5000/tablet/ponto"), "debug/LAN aceita http na base ativa");
        eq(KioskTrustPolicy.Level.NONE,  lan.levelFor("http://10.0.0.200:5000/x"), "outro IP da LAN recusado");
        eq(KioskTrustPolicy.Level.NONE,  lan.levelFor("http://10.0.0.199:8080/x"), "outra porta recusada");
        eq(KioskTrustPolicy.Level.NONE,  lan.levelFor("http://10.0.0.199@evil.com/"), "truque user@host");
        eq(KioskTrustPolicy.Level.NONE,  lan.levelFor("http://10.0.0.199.evil.com:5000/"), "sufixo de domínio");
        eq(KioskTrustPolicy.Level.NONE,  rel.levelFor("https://ponto.empresa.com.br.evil.com/"), "https host parecido");
        eq(KioskTrustPolicy.Level.NONE,  rel.levelFor("javascript:alert(1)"), "esquema javascript");
        eq(KioskTrustPolicy.Level.NONE,  rel.levelFor(null), "null");
        eq(false, lan.allowsSensitiveBridge("http://10.0.0.199:5000/x"), "LAN http NÃO libera métodos sensíveis");
        eq(true,  lan.allowsBasicBridge("http://10.0.0.199:5000/x"), "LAN http libera métodos básicos");
        eq(true,  KioskTrustPolicy.isPrivateLanIpv4("172.16.5.4"), "172.16/12");
        eq(false, KioskTrustPolicy.isPrivateLanIpv4("172.32.0.1"), "172.32 fora");
        eq(true,  KioskTrustPolicy.isPrivateLanIpv4("192.168.1.10"), "192.168/16");
        eq(false, KioskTrustPolicy.isPrivateLanIpv4("300.1.1.1"), "octeto inválido");
        eq(false, KioskTrustPolicy.isPrivateLanIpv4("meu-servidor.local"), "hostname não é literal");
        System.out.println(fails == 0 ? "TODOS OK" : (fails + " FALHAS"));
        System.exit(fails == 0 ? 0 : 1);
    }
}
```

**Integração em `LauncherActivity`** ⚠️ (`ADAPTAR` aos nomes reais):

```java
private KioskTrustPolicy trust() {
    return new KioskTrustPolicy(SHELL_HOST, activeBaseUrl, BuildConfig.ALLOW_LAN_HTTP);
}

// 1) isTrustedOrigin(...) / isTrustedTabletUri(...) passam a delegar:
private boolean isTrustedOrigin(String url) { return trust().allowsBasicBridge(url); }

// 2) nos @JavascriptInterface que expõem credencial, proxy de rede, SharedPreferences
//    ou atualização de APK, exigir HTTPS:
if (!isTrustedWebViewContext() || !trust().allowsSensitiveBridge(trustedWebViewUrl)) return /* valor negativo */;

// 3) voltar ao padrão seguro (configureWebView, linha ~396):
settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
```

**Classifique os 16 métodos** (tabela para preencher; defina `allowsSensitiveBridge` só onde for `sim`):

| Método da ponte | Lê/grava segredo? | Faz rede/proxy? | Instala APK? | Exige HTTPS? |
|---|---|---|---|---|
| `saveDeviceConfig` | sim (chave) | não | não | **sim** |
| … (preencher os 15 restantes) | | | | |

**Bloqueio de HTTP fora da LAN** (caso `usesCleartextTraffic` continue ligado, o que é necessário se o modo LAN HTTP for requisito de produto):

```java
// no WebViewClient do kiosque
@Override
public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest req) {
    Uri u = req.getUrl();
    if ("http".equalsIgnoreCase(u.getScheme()) && !KioskTrustPolicy.isPrivateLanIpv4(u.getHost())) {
        return new WebResourceResponse("text/plain", "utf-8", 403, "Blocked",
                java.util.Collections.<String, String>emptyMap(),
                new java.io.ByteArrayInputStream(new byte[0]));
    }
    return super.shouldInterceptRequest(view, req);
}
```

**`build.gradle` do terminal** ⚠️:

```groovy
android {
    buildFeatures { buildConfig true }      // AGP 8+: BuildConfig não é gerado por padrão
    buildTypes {
        debug   { buildConfigField "boolean", "ALLOW_LAN_HTTP", "true" }
        // Se o modo LAN HTTP é requisito de produção, deixe true: o nível LAN_HTTP só libera ponte LIMITADA.
        release { buildConfigField "boolean", "ALLOW_LAN_HTTP", "false" }
    }
}
```

**Sobre "restringir à faixa local" via `networkSecurityConfig`** (recomendação do relatório `06`): o `network-security-config` **não aceita faixas CIDR**, só hosts/IPs exatos. Funciona se o servidor local tiver IP/host **fixo e conhecido no build**:

```xml
<!-- res/xml/network_security_config.xml (referenciado em android:networkSecurityConfig) -->
<network-security-config>
    <base-config cleartextTrafficPermitted="false"/>
    <domain-config cleartextTrafficPermitted="true">
        <domain includeSubdomains="false">10.0.0.199</domain>   <!-- ADAPTAR: IP/host fixo -->
    </domain-config>
</network-security-config>
```

Como o IP vem do pareamento em runtime (`SharedPreferences`), a restrição pelo código (`KioskTrustPolicy` + `shouldInterceptRequest`) é a que vale. Verifique em dispositivo se o seu WebView respeita a config de rede; o guard em `shouldInterceptRequest` não depende disso.

**Longo prazo (o que realmente fecha):** TLS também na LAN (CA própria instalada nos quiosques ou certificado fixado). Aí o nível `LAN_HTTP` deixa de existir.

**Validação:** (1) os testes Java acima; (2) em dispositivo, com `ALLOW_LAN_HTTP=false`, confirmar que o modo público HTTPS funciona e que `http://` externo é recusado; (3) com `true`, confirmar que o modo local funciona e que `allowsSensitiveBridge` recusa.

### 6.3 J-02 / J-03 / J-04: TWA do portal (1 h) ⚠️

```xml
<!-- folha-ponto-apk/app/src/main/AndroidManifest.xml
     dataExtractionRules vale para Android 12+ (targetSdk 35: ok) -->
<application
    android:allowBackup="false"
    android:fullBackupContent="false"
    android:dataExtractionRules="@xml/data_extraction_rules"
    ... >
```

```xml
<!-- res/xml/data_extraction_rules.xml -->
<?xml version="1.0" encoding="utf-8"?>
<data-extraction-rules>
    <cloud-backup>
        <exclude domain="root"/><exclude domain="file"/><exclude domain="database"/>
        <exclude domain="sharedpref"/><exclude domain="external"/>
    </cloud-backup>
    <device-transfer>
        <exclude domain="root"/><exclude domain="file"/><exclude domain="database"/>
        <exclude domain="sharedpref"/><exclude domain="external"/>
    </device-transfer>
</data-extraction-rules>
```

Lembrete de calibração (2.6): em TWA o conteúdo web fica no perfil do navegador; o impacto é baixo, mas o ajuste é trivial.
**J-03:** confirme que `enableNotification` é `false` em builds que não usam Web Push. **J-04:** mova `hostName`/URL default para `BuildConfig` ou recurso por flavor para não depender de constante com placeholder.

### 6.4 PowerShell (P-05ps, PS-01…PS-07) ⚠️ não executado (sem `pwsh` no sandbox)

Esta seção usa a evidência real do PSScriptAnalyzer 1.25.0 que o `06` registrou. **Rode o analisador antes e depois de cada alteração.**

**a) P-05ps: verificar SHA-256 de tudo que for baixado** (`instalar_dependencias.ps1:259`, `instalar_servico_windows.ps1:97`):

```powershell
function Invoke-VerifiedDownload {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory)][string]$Uri,
        [Parameter(Mandatory)][string]$OutFile,
        [Parameter(Mandatory)][ValidatePattern('^[A-Fa-f0-9]{64}$')][string]$ExpectedSha256
    )
    $ErrorActionPreference = 'Stop'
    $ProgressPreference    = 'SilentlyContinue'       # PS 5.1: a barra de progresso torna o download muito lento
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    $partial = "$OutFile.partial"
    try {
        Invoke-WebRequest -Uri $Uri -OutFile $partial -UseBasicParsing
        $actual = (Get-FileHash -LiteralPath $partial -Algorithm SHA256).Hash
        if ($actual -ine $ExpectedSha256) {
            throw "SHA-256 divergente para $Uri`n  esperado: $ExpectedSha256`n  obtido:   $actual"
        }
        Move-Item -LiteralPath $partial -Destination $OutFile -Force
    }
    finally {
        if (Test-Path -LiteralPath $partial) { Remove-Item -LiteralPath $partial -Force -ErrorAction SilentlyContinue }
    }
}

# uso (versão e hash FIXOS no script; atualizar os dois juntos ao subir de versão):
$WinSwVersion = '2.12.0'                                                    # ADAPTAR
$WinSwSha256  = '<sha256 do WinSW-x64.exe dessa versão>'                    # ADAPTAR
Invoke-VerifiedDownload -Uri "https://github.com/winsw/winsw/releases/download/v$WinSwVersion/WinSW-x64.exe" `
                        -OutFile $winswPath -ExpectedSha256 $WinSwSha256
```

Como obter o hash: baixe uma vez numa máquina confiável, compare com o valor publicado pelo projeto na página da release e fixe no script. Faça o mesmo para o `cloudflared` e demais binários. Falha de hash **aborta** a instalação (fail-closed).

**b) PS-01: provável falso positivo, o risco real é a ACL.** Veja como o parâmetro é usado:

```powershell
Select-String -Path scripts\windows\instalar_cloudflare_servico.ps1 -Pattern 'CredentialFile'
```

- Se for **caminho** de arquivo (o mais provável): renomeie e restrinja a ACL do arquivo de credenciais do túnel.
- Se for o **conteúdo** da credencial: aí sim `[SecureString]`.

```powershell
param(
    [Alias('CredentialFile')]
    [Parameter(Mandatory)][string]$CredentialsPath       # caminho, não segredo; o alias mantém chamadas antigas
)

function Set-RestrictedAcl {
    [CmdletBinding(SupportsShouldProcess)]
    param([Parameter(Mandatory)][string]$Path)
    $acl = Get-Acl -LiteralPath $Path
    $acl.SetAccessRuleProtection($true, $false)                    # corta herança
    foreach ($rule in @($acl.Access)) { [void]$acl.RemoveAccessRule($rule) }
    # ADAPTAR: inclua a conta sob a qual o serviço do cloudflared executa, se não for SYSTEM
    foreach ($id in 'NT AUTHORITY\SYSTEM', 'BUILTIN\Administrators') {
        $ace = New-Object System.Security.AccessControl.FileSystemAccessRule($id, 'FullControl', 'Allow')
        $acl.AddAccessRule($ace)
    }
    if ($PSCmdlet.ShouldProcess($Path, 'Restringir ACL a SYSTEM e Administrators')) {
        Set-Acl -LiteralPath $Path -AclObject $acl
    }
}
Set-RestrictedAcl -Path $CredentialsPath
```

**c) PS-02: `ShouldProcess` nas 6 funções destrutivas** (`Remove-ExistingService` ×2, `Stop-And-Remove-Service`, `Set-AndroidSdkLocalProperties`, `New-FolhaShortcut`, `New-FolhaPontoKey`). Modelo:

```powershell
function Remove-ExistingService {
    [CmdletBinding(SupportsShouldProcess, ConfirmImpact = 'High')]
    param([Parameter(Mandatory)][string]$Name)

    $svc = Get-Service -Name $Name -ErrorAction SilentlyContinue
    if (-not $svc) { return }
    if ($PSCmdlet.ShouldProcess($Name, 'Parar e remover o serviço Windows')) {
        if ($svc.Status -ne 'Stopped') { Stop-Service -Name $Name -Force -ErrorAction Stop }
        & sc.exe delete $Name | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "sc.exe delete falhou para '$Name' (código $LASTEXITCODE)" }
    }
}
# agora:  Remove-ExistingService -Name FolhaPonto -WhatIf     # mostra o efeito sem executar
```

**d) P-06ps: registrar e restaurar dependentes do serviço parado:**

```powershell
$dependentes = @(Get-Service -Name $ServiceName -DependentServices -ErrorAction SilentlyContinue |
                 Where-Object Status -eq 'Running')
if ($dependentes) { Write-Warning ('Serviços dependentes que serão parados: ' + ($dependentes.Name -join ', ')) }
Stop-Service -Name $ServiceName -Force -ErrorAction Stop       # sem SilentlyContinue: falha de parada tem que aparecer
# ... se a instalação falhar, no catch/finally:
foreach ($d in $dependentes) { Start-Service -Name $d.Name -ErrorAction Continue }
```

**e) PS-03 / P-08ps: nada de `catch { }` vazio** (`instalar_dependencias.ps1:48`, `Configurar_Servidor_FolhaPonto.ps1:89`):

```powershell
try { <operação> }
catch { Write-Warning "Falha em <operação>: $($_.Exception.Message)" }   # decida: continuar ou `throw`
```

No topo de cada script (introduza **um por vez** e rode: `Latest` falha em variável não inicializada):

```powershell
#Requires -RunAsAdministrator                 # P-09ps: falha cedo e de forma clara sem UAC
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
```

**f) P-07ps: validar a raiz antes de `Remove-Item -Recurse`** (`instalar_dependencias.ps1:280`):

```powershell
$tempRoot = [IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd('\')
$target   = [IO.Path]::GetFullPath($temporaryRoot)
if (-not $target.StartsWith($tempRoot + '\', [StringComparison]::OrdinalIgnoreCase)) {
    throw "Recusado: '$target' não está dentro de '$tempRoot'."
}
Remove-Item -LiteralPath $target -Recurse -Force
```

**g) PS-05: BOM UTF-8** nos 4 arquivos. Cuidado: reescrever às cegas pode corromper acentos de arquivos que estavam em ANSI. Este script detecta:

```powershell
if ($PSVersionTable.PSEdition -eq 'Core') {
    [Text.Encoding]::RegisterProvider([Text.CodePagesEncodingProvider]::Instance)   # habilita Windows-1252 no PS 7
}
$utf8Strict = New-Object System.Text.UTF8Encoding($false, $true)    # lança erro se houver byte inválido
$utf8Bom    = New-Object System.Text.UTF8Encoding($true)
Get-ChildItem scripts\windows -Filter *.ps1 -Recurse | ForEach-Object {
    $bytes = [IO.File]::ReadAllBytes($_.FullName)
    if ($bytes.Length -ge 3 -and $bytes[0] -eq 0xEF -and $bytes[1] -eq 0xBB -and $bytes[2] -eq 0xBF) { return }   # já tem BOM
    try   { $text = $utf8Strict.GetString($bytes) }                                   # era UTF-8 sem BOM
    catch { $text = [Text.Encoding]::GetEncoding(1252).GetString($bytes) }            # era ANSI
    [IO.File]::WriteAllText($_.FullName, $text, $utf8Bom)
    Write-Output "BOM adicionado: $($_.FullName)"
}
```

Confira com `git diff`: só os acentos corretos devem aparecer; qualquer `Ã§` indica problema.

**h) PS-04, PS-06, PS-07: configuração do analisador para a CI.** Para o `Write-Host` de instaladores interativos, exclua a regra de forma explícita e justificada (em vez de ruído permanente); renomeie verbos aprovados aos poucos (`Ensure-Directory` → `Initialize-Directory`, `Configure-*` → `Set-*`).

```powershell
# PSScriptAnalyzerSettings.psd1
@{
    Severity     = @('Error', 'Warning')
    ExcludeRules = @('PSAvoidUsingWriteHost')     # instaladores interativos; revisitar se virarem automação
}
```

```powershell
Invoke-ScriptAnalyzer -Path scripts/windows -Recurse -Settings ./PSScriptAnalyzerSettings.psd1 -EnableExit
```

### 6.5 DB-06 / S-09: chave de backup com KDF e salt (0,5–1 dia) ✅

**Problema.** Hoje, uma chave que não é Fernet vira `urlsafe_b64encode(sha256(chave))` (`backup_service.py:78-83`): sem salt e sem custo, então uma frase fraca do operador é quebrável por força bruta offline. SHA-256 simples só é aceitável para chaves **aleatórias de 32 bytes**.

**Solução, sem quebrar backups existentes:**

- Chave Fernet válida (44 caracteres base64): usada direto (já é aleatória; sem KDF).
- Frase: **scrypt** (n=2¹⁵, r=8, p=1; ~80 ms e ~32 MB, em uma máquina de teste) com **salt aleatório de 16 bytes por arquivo**, gravado no cabeçalho (`FPB2` + salt + token).
- **Leitura retrocompatível:** blob sem o cabeçalho `FPB2` é tratado como o formato antigo (SHA-256).
- **Falha fechado:** frase com menos de 16 caracteres é recusada ao configurar.

`backup_crypto.py` (ou dentro de `servicos/backup_service.py`):

```python
import base64, hashlib, os, re
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

MAGIC = b"FPB2"            # formato novo: MAGIC + salt(16) + token Fernet
SALT_LEN = 16
_SCRYPT = dict(n=2**15, r=8, p=1, length=32)
MIN_PASSPHRASE_LEN = 16

def _is_fernet_key(value: str) -> bool:
    try:
        return len(base64.urlsafe_b64decode(value.encode())) == 32 and len(value) == 44
    except Exception:
        return False

def _legacy_key(secret: str) -> bytes:           # comportamento ATUAL (somente para ler backups antigos)
    return base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest())

def _scrypt_key(secret: str, salt: bytes) -> bytes:
    return base64.urlsafe_b64encode(Scrypt(salt=salt, **_SCRYPT).derive(secret.encode()))

def validar_chave_backup(secret: str) -> None:
    """Falha fechado: chave Fernet válida OU frase longa."""
    if _is_fernet_key(secret):
        return
    if len(secret) < MIN_PASSPHRASE_LEN:
        raise ValueError(f"FOLHA_PONTO_BACKUP_KEY fraca: use chave Fernet (Fernet.generate_key()) ou frase com >= {MIN_PASSPHRASE_LEN} caracteres")

def encrypt_backup(data: bytes, secret: str) -> bytes:
    validar_chave_backup(secret)
    if _is_fernet_key(secret):
        return Fernet(secret.encode()).encrypt(data)        # chave aleatória: sem KDF
    salt = os.urandom(SALT_LEN)
    return MAGIC + salt + Fernet(_scrypt_key(secret, salt)).encrypt(data)

def decrypt_backup(blob: bytes, secret: str) -> bytes:
    if _is_fernet_key(secret):
        return Fernet(secret.encode()).decrypt(blob)
    if blob.startswith(MAGIC):
        salt, token = blob[4:4 + SALT_LEN], blob[4 + SALT_LEN:]
        return Fernet(_scrypt_key(secret, salt)).decrypt(token)
    return Fernet(_legacy_key(secret)).decrypt(blob)         # backup antigo (somente leitura)
```

Testes (6 casos, passam):

```python
import pytest
from cryptography.fernet import Fernet, InvalidToken

# ADAPTAR: importe do módulo real onde colocar as funções (ex.: servicos.backup_service)
from backup_crypto import (MAGIC, _legacy_key, decrypt_backup, encrypt_backup, validar_chave_backup)

SENHA = "frase-bem-longa-do-operador"
DADOS = b"conteudo do backup sqlite"


def test_roundtrip_com_frase_usa_formato_novo_com_salt():
    blob = encrypt_backup(DADOS, SENHA)
    assert blob.startswith(MAGIC)
    assert decrypt_backup(blob, SENHA) == DADOS


def test_dois_backups_da_mesma_frase_tem_salt_diferente():
    assert encrypt_backup(DADOS, SENHA)[4:20] != encrypt_backup(DADOS, SENHA)[4:20]


def test_chave_fernet_aleatoria_funciona_sem_kdf():
    k = Fernet.generate_key().decode()
    assert decrypt_backup(encrypt_backup(DADOS, k), k) == DADOS


def test_backup_antigo_sha256_continua_legivel():
    legado = Fernet(_legacy_key(SENHA)).encrypt(DADOS)
    assert decrypt_backup(legado, SENHA) == DADOS


def test_chave_errada_falha():
    with pytest.raises(InvalidToken):
        decrypt_backup(encrypt_backup(DADOS, SENHA), SENHA + "x")


def test_frase_curta_e_recusada_antes_de_gravar():
    with pytest.raises(ValueError):
        validar_chave_backup("123456")
```

**Integração:** onde hoje se deriva a chave (`backup_service.py:78-83`), chame `encrypt_backup`/`decrypt_backup`; na validação de configuração chame `validar_chave_backup` e recuse iniciar o backup cifrado com chave fraca. Para gerar uma chave forte:

```powershell
.venv\Scripts\python.exe -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Backups antigos continuam abrindo. Se quiser migrá-los, re-cifre em uma janela de manutenção (decrypt legado → encrypt novo) e guarde o manifesto. Obs.: `Fernet` carrega o arquivo inteiro em memória (comportamento já existente); para bancos muito grandes considere cifra em streaming (fora do escopo desta correção).

### 6.6 P-07 / S-07: redação de parâmetros em log, fail-closed (1–2 h) ✅

**Problema.** `_slow_query_param_keys` infere nomes de coluna por regex; parâmetro posicional sem chave inferida só é mascarado se `_redact_log_value` "reconhecer" o valor. O padrão inseguro é esse: **o que não se reconhece sai em claro**.

**Regra invertida:** sem chave inferida, **esconda**, exceto inteiros curtos (ids, contagens), que ajudam o diagnóstico e não são sensíveis.

```python
import re

SENSITIVE = re.compile(r"senha|password|passwd|token|secret|chave|key|cpf|cnpj|hash|credencial|credential|biometr|foto|photo|template|assinatura|signature", re.I)
SAFE_VALUE = re.compile(r"^-?\d{1,12}$")          # inteiros curtos (ids, contagens) podem ir em claro

def redact_params(params, inferred_keys):
    """Fail-closed: só mostra valor em claro quando a chave foi INFERIDA e não é sensível,
    ou quando o valor é um inteiro curto. Qualquer dúvida -> [REDACTED]."""
    out = []
    for i, value in enumerate(params):
        key = inferred_keys[i] if i < len(inferred_keys) else ""
        if key and SENSITIVE.search(key):
            out.append("[REDACTED]")
        elif not key and not (isinstance(value, int) and not isinstance(value, bool)) and not (isinstance(value, str) and SAFE_VALUE.match(value)):
            out.append("[REDACTED]")                 # sem chave inferida => esconde
        else:
            out.append(value if not isinstance(value, (bytes, bytearray)) else f"<{len(value)} bytes>")
    return out
```

Testes (4 casos, passam):

```python
# ADAPTAR: importe da função real (ex.: nucleo.database)
from redact_params import redact_params


def test_sem_chave_inferida_so_inteiro_passa():
    assert redact_params(["segredo"], []) == ["[REDACTED]"]
    assert redact_params([5], []) == [5]


def test_chave_sensivel_sempre_redigida():
    assert redact_params(["123.456.789-09"], ["cpf"]) == ["[REDACTED]"]


def test_chave_nao_sensivel_aparece():
    assert redact_params(["maria"], ["nome"]) == ["maria"]


def test_bytes_nunca_aparecem():
    assert redact_params([b"\x00" * 10], ["outro"]) == ["<10 bytes>"]
```

**Integração:** em `_LoggingConnection` (`nucleo/database.py:434-539`), passe a lista de chaves inferidas (pode vir vazia) e use o retorno de `redact_params` no log.

### 6.7 Lacuna: `nucleo/field_crypto.py` não foi inspecionado ⚠️

É a lacuna de segurança mais relevante da auditoria. Faça a revisão com este checklist (30–60 min de leitura):

| Ponto | O que deve ser verdade | Sinal de alerta |
|---|---|---|
| Modo | AEAD (AES-GCM ou ChaCha20-Poly1305); se for CBC, **encrypt-then-MAC** com HMAC sobre IV+ciphertext | CBC sem MAC; MAC sobre o plaintext; ECB |
| Nonce/IV | 96 bits **aleatórios por cifragem** (`os.urandom`), nunca derivados do dado nem de contador reiniciável | nonce fixo; derivado do id; reutilizado |
| Vinculação (AAD) | tabela + coluna (+ id da linha) como *associated data* | ciphertext copiável entre linhas/colunas sem falhar |
| Chaves | nunca no código; subchaves por finalidade via HKDF (`info` distinto: campo, backup, tablet, foto) | mesma chave para tudo |
| Formato | prefixo de versão (`v1:`) e identificador da chave (permite rotação) | sem versão: rotação vira migração manual |
| Falhas | falha de autenticação ⇒ erro, **sem** fallback silencioso para plaintext | `except: return valor` |
| Comparações | `hmac.compare_digest` | `==` em MAC/token |

Testes de propriedade a escrever (`ADAPTAR` os nomes às funções reais):

```python
def test_roundtrip(): assert decrypt(encrypt("12345678901", ctx), ctx) == "12345678901"
def test_mesma_entrada_gera_saidas_diferentes(): assert encrypt("x", ctx) != encrypt("x", ctx)   # nonce aleatório
def test_adulteracao_de_qualquer_byte_falha():
    blob = bytearray(encrypt("x", ctx).encode()); blob[len(blob)//2] ^= 1
    with pytest.raises(Exception): decrypt(bytes(blob).decode(), ctx)
def test_contexto_errado_falha(): 
    with pytest.raises(Exception): decrypt(encrypt("x", ctx_a), ctx_b)            # AAD de outra coluna/linha
def test_chave_errada_falha(): ...
```
---

## 7. Lote C — Sessão e integridade de dados

### 7.1 P-05py / S-06: leitura única e tolerante de `last_seen_at` (2–3 h) ✅

**Situação.** `nucleo/auth.py:861` usa `datetime.now(last_seen.tzinfo) - last_seen`; `:950-951` usa `datetime.now() - last_seen_at`. O valor é gravado **naive em horário local** (`sessoes_model._now_naive`). O `TypeError` ("can't subtract offset-naive and offset-aware") só ocorre se algum caminho entregar um valor *aware*; por isso classifiquei como BAIXA até reproduzir (2.6).

**Correção:** um único ponto de leitura que aceita naive, aware e string ISO, e devolve segundos. Coloque em `nucleo/time_utils.py` (já existe):

```python
from datetime import datetime, timezone, timedelta

def parse_last_seen(value) -> datetime | None:
    """Normaliza last_seen_at (str ISO, naive ou aware) para datetime AWARE em UTC.
    Naive é interpretado como horário LOCAL do servidor (contrato atual de sessoes_model._now_naive)."""
    if value in (None, ""):
        return None
    dt = value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
    if dt.tzinfo is None:
        dt = dt.astimezone()          # assume local -> aware local
    return dt.astimezone(timezone.utc)

def seconds_since(value, now: datetime | None = None) -> float | None:
    seen = parse_last_seen(value)
    if seen is None:
        return None
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    return (now - seen).total_seconds()
```

**Troca** (`ADAPTAR` ao que a função faz com `None`; sugiro tratar `None` como expirada, falhando fechado):

```python
from nucleo.time_utils import seconds_since

# auth.py:861   ANTES: idade = datetime.now(last_seen.tzinfo) - last_seen
idade = seconds_since(last_seen)

# auth.py:950   ANTES: datetime.now() - last_seen_at
idade = seconds_since(last_seen_at)
if idade is None or idade > TIMEOUT_SEGUNDOS:      # ADAPTAR a constante real
    ...                                            # sessão expirada/inválida (fail-closed)
```

**Teste de regressão** (5 casos, passam). O último prova o comportamento antigo:

```python
from datetime import datetime, timedelta, timezone

# ADAPTAR: importe de nucleo.time_utils (onde o helper deve morar)
from last_seen import parse_last_seen, seconds_since


def test_naive_local_aware_utc_e_string_dao_o_mesmo_resultado():
    naive = datetime.now() - timedelta(seconds=30)                    # contrato atual de sessoes_model._now_naive
    aware = datetime.now(timezone.utc) - timedelta(seconds=30)
    off = datetime.now(timezone(timedelta(hours=-3))) - timedelta(seconds=30)
    for valor in (naive, aware, off, naive.isoformat(), aware.isoformat()):
        assert 29 <= seconds_since(valor) <= 32


def test_none_e_vazio_nao_quebram():
    assert parse_last_seen(None) is None and parse_last_seen("") is None
    assert seconds_since(None) is None


def test_comportamento_antigo_quebrava_com_valor_aware():
    import pytest
    with pytest.raises(TypeError):
        datetime.now() - (datetime.now(timezone.utc))                  # o que `datetime.now() - last_seen_at` fazia
```

**Depois (opcional):** gravar `last_seen_at` em UTC com offset numa migração futura. O horário local naive é ambíguo na troca de horário de verão; o Brasil não tem mais, mas o servidor pode estar em outro fuso.

### 7.2 DB-01: valores numéricos, com **triggers** em vez de `CHECK` (3–5 h) ✅

A recomendação da auditoria ("migração com `CHECK`") subestima o esforço e tem um risco sério. Em SQLite **não existe `ALTER TABLE ADD CONSTRAINT`**: para pôr um `CHECK` numa tabela existente é preciso recriá-la. Aqui isso é perigoso:

- `funcionarios` é referenciada por **mais de dez tabelas** com `ON DELETE CASCADE` (`03` §3.1).
- `DROP TABLE` com `foreign_keys=ON` faz um `DELETE` implícito que **dispara os cascades e apaga os filhos** (registros de ponto, vales, fechamentos).
- A receita oficial desliga `PRAGMA foreign_keys`, mas essa PRAGMA é **no-op dentro de transação/SAVEPOINT**, e o runner de migrações executa cada migração em `SAVEPOINT`.

**Triggers dão a mesma garantia sem recriar tabela.** Recusam `INSERT`/`UPDATE` inválido, preservam linhas legadas, são idempotentes (`IF NOT EXISTS`) e entram na migração normal.

**Passos**

1. **Confira o schema real.** As linhas citadas (`database.py:775-780`) são do *bootstrap*; a migração `007_money_cents` pode ter introduzido colunas em centavos. Ajuste os nomes em `REGRAS_FUNCIONARIOS`:

   ```powershell
   # em uma CÓPIA do banco
   .venv\Scripts\python.exe -c "import sqlite3,sys; c=sqlite3.connect(sys.argv[1]); [print(r) for r in c.execute('PRAGMA table_info(funcionarios)')]" copia.db
   ```

2. **Procure dados legados inválidos** (em cópia; a migração não os altera, mas você precisa saber):

   ```sql
   SELECT id, valor_hora, salario_mensal, carga_horaria FROM funcionarios
   WHERE valor_hora < 0 OR valor_hora > 1e9 OR salario_mensal < 0 OR carga_horaria <= 0 OR carga_horaria > 24;
   ```

3. **Migração nova** (número = o próximo real; `ADAPTAR` à classe/assinatura do runner). Dois detalhes que testei e importam:
   - cada `CREATE TRIGGER` é **um** `conn.execute(...)` (o corpo tem `;` interno, então não dá para dividir por `;`);
   - **não use `executescript()`** em migração: ele faz `COMMIT` implícito e quebra o `SAVEPOINT`. Demonstrei: uma linha inserida antes do `executescript` sobreviveu ao `rollback()`.

   ```python
   # (coluna, condição de INVALIDADE sobre NEW.<coluna>) — ajuste aos nomes/colunas REAIS após `PRAGMA table_info`
   REGRAS_FUNCIONARIOS = {
       "valor_hora":     "NEW.valor_hora < 0 OR NEW.valor_hora > 1e9",
       "salario_mensal": "NEW.salario_mensal < 0 OR NEW.salario_mensal > 1e12",
       "carga_horaria":  "NEW.carga_horaria <= 0 OR NEW.carga_horaria > 24",
   }


   def triggers_ddl(tabela: str, regras: dict[str, str]) -> list[str]:
       """Um CREATE TRIGGER por item. NÃO junte com ';' nem use executescript() em migração:
       executescript faz COMMIT implícito e quebraria o SAVEPOINT do runner."""
       cond_ins = " OR ".join(f"({c})" for c in regras.values())
       stmts = [
           f"CREATE TRIGGER IF NOT EXISTS trg_{tabela}_chk_ins BEFORE INSERT ON {tabela} WHEN {cond_ins} "
           f"BEGIN SELECT RAISE(ABORT, '{tabela}: valor numerico fora da faixa permitida'); END"
       ]
       for col, cond in regras.items():
           stmts.append(
               f"CREATE TRIGGER IF NOT EXISTS trg_{tabela}_chk_upd_{col} BEFORE UPDATE OF {col} ON {tabela} WHEN {cond} "
               f"BEGIN SELECT RAISE(ABORT, '{tabela}.{col}: valor fora da faixa permitida'); END"
           )
       return stmts


   def migration_024_numeric_guards(conn) -> None:
       """Chamada pelo runner dentro do SAVEPOINT da migração (adapte à assinatura real)."""
       for stmt in triggers_ddl("funcionarios", REGRAS_FUNCIONARIOS):
           conn.execute(stmt)
   ```

4. **Triggers por coluna no `UPDATE`.** Na primeira versão que escrevi, um único trigger de `UPDATE` bloqueava até a alteração de uma coluna sem relação quando a **linha legada** tinha outra coluna inválida. Separei por coluna: só barra o valor que está sendo gravado.

5. **Testes** (6 casos, passam: inserção válida, 4 recusas, e a linha legada não bloqueia o update de outra coluna):

   ```python
   import sqlite3

   import pytest

   from triggers_numericos import migration_024_numeric_guards   # ADAPTAR: nucleo/migrations.py


   @pytest.fixture
   def conn():
       c = sqlite3.connect(":memory:", isolation_level=None)   # o runner controla a transação
       c.execute("CREATE TABLE funcionarios(id INTEGER PRIMARY KEY, valor_hora REAL NOT NULL DEFAULT 0,"
                 " salario_mensal REAL DEFAULT 0, carga_horaria REAL DEFAULT 8.0)")
       c.execute("INSERT INTO funcionarios(valor_hora) VALUES (-5)")          # linha LEGADA inválida
       c.execute("BEGIN"); c.execute("SAVEPOINT migration_24")
       migration_024_numeric_guards(c)
       migration_024_numeric_guards(c)                                          # idempotente
       c.execute("RELEASE migration_24"); c.execute("COMMIT")
       return c


   @pytest.mark.parametrize("sql", [
       "INSERT INTO funcionarios(valor_hora) VALUES (-1)",
       "INSERT INTO funcionarios(valor_hora) VALUES (1e300)",
       "INSERT INTO funcionarios(carga_horaria) VALUES (0)",
       "UPDATE funcionarios SET salario_mensal=-10 WHERE id=1",
   ])
   def test_valores_invalidos_sao_recusados(conn, sql):
       with pytest.raises(sqlite3.IntegrityError):
           conn.execute(sql)


   def test_valor_valido_passa(conn):
       conn.execute("INSERT INTO funcionarios(valor_hora,salario_mensal,carga_horaria) VALUES (20,3000,8)")


   def test_linha_legada_invalida_nao_bloqueia_update_de_outra_coluna(conn):
       conn.execute("UPDATE funcionarios SET carga_horaria=8 WHERE id=1")       # não deve falhar
   ```

6. **Garanta que a aplicação converte o erro.** `RAISE(ABORT)` vira `sqlite3.IntegrityError`. Rotas que gravam esses campos devem capturá-lo e responder 400/422, não 500.

Para as demais tabelas do achado (ex.: `mes BETWEEN 1 AND 12` em fechamentos), reuse `triggers_ddl("fechamentos_mensais", {"mes": "NEW.mes < 1 OR NEW.mes > 12"})`.

### 7.3 P-11 e a migração 012 (1 h) ✅

**P-11.** O retry com `SAVEPOINT` só é seguro se **toda** migração for transacional. Registre a invariante e faça a CI cobrá-la. Este teste reprova `executescript()` (COMMIT implícito), `ATTACH`, `VACUUM` e `PRAGMA journal_mode/foreign_keys/synchronous =` dentro de `migrations.py` (testei: aprova arquivo limpo e reprova `executescript` + `VACUUM`):

```python
"""P-11: migrações precisam ser 100% transacionais (SAVEPOINT + retry só é seguro assim)."""
import re
from pathlib import Path

ARQ = Path(__file__).resolve().parents[1] / "nucleo" / "migrations.py"          # ADAPTAR se o teste ficar noutro lugar
PROIBIDO = re.compile(
    r"\b(ATTACH\s+DATABASE|VACUUM|PRAGMA\s+(?:journal_mode|foreign_keys|synchronous)\s*=)|\.executescript\s*\(",
    re.I,
)


def test_migracoes_sem_efeito_nao_transacional():
    achados = [(i, l.strip()) for i, l in enumerate(ARQ.read_text(encoding="utf-8").splitlines(), 1) if PROIBIDO.search(l)]
    assert not achados, (
        "executescript() faz COMMIT implícito (quebra o SAVEPOINT); ATTACH/VACUUM/PRAGMA de modo não são "
        f"desfeitos por ROLLBACK:\n" + "\n".join(f"  linha {i}: {l}" for i, l in achados)
    )
```

Se `migrations.py` já usar `executescript` em alguma migração, é **achado novo**: a atomicidade que a auditoria elogia (positivo S-01 da Fase 3) estaria furada nessa migração.

**Migração 012 (N-03).** Se a ausência for intencional, fixe a lista no teste:

```python
VERSOES_ESPERADAS = [*range(1, 12), *range(13, 24)]           # 012 ausente de propósito (comente por quê)
def test_versoes_de_migracao_sao_as_esperadas():
    from nucleo import migrations
    assert sorted(m.version for m in migrations.MIGRATIONS) == VERSOES_ESPERADAS   # ADAPTAR nomes
```

---

## 8. Lote D — Arquitetura

### 8.1 A-04: uma API de conexão, com ciclo de vida explícito (1–2 dias) ✅ lógica · ⚠️ integração

**Problema.** `get_conn()` (`database.py:632`) e `get_db()` (`:1850`) têm contratos diferentes: em `get_db()` o chamador precisa fechar. Mais de 20 usos (analytics, KPI). Quem esquece o `close()` vaza conexão.

**Passo 1: medir o problema.** Este detector (AST) lista `get_db()` fora de `with` (inclui `with closing(get_db())`). Ele **vai marcar** `conn = get_db()` seguido de `try/finally: conn.close()`: são falsos positivos para revisão, não bugs.

`tools/find_unmanaged_get_db.py`:

```python
"""A-04: lista chamadas get_db() que NÃO estão em `with` (risco de vazamento de conexão)."""
from __future__ import annotations

import ast
import sys
from pathlib import Path


class Finder(ast.NodeVisitor):
    def __init__(self, source_name: str):
        self.name = source_name
        self.safe_calls: set[int] = set()
        self.hits: list[tuple[int, str]] = []

    def visit_With(self, node):  # with get_db() as conn:
        for item in node.items:
            for sub in ast.walk(item.context_expr):
                if isinstance(sub, ast.Call):
                    self.safe_calls.add(id(sub))
        self.generic_visit(node)

    visit_AsyncWith = visit_With

    def visit_Call(self, node):
        fn = node.func
        called = fn.id if isinstance(fn, ast.Name) else fn.attr if isinstance(fn, ast.Attribute) else None
        if called == "get_db" and id(node) not in self.safe_calls:
            self.hits.append((node.lineno, "get_db() fora de `with`"))
        self.generic_visit(node)


def main(roots: list[str]) -> int:
    total = 0
    for root in roots:
        for path in Path(root).rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            f = Finder(path.name)
            # primeiro passo: marcar os `with`, depois visitar chamadas
            for n in ast.walk(tree):
                if isinstance(n, (ast.With, ast.AsyncWith)):
                    for item in n.items:
                        for sub in ast.walk(item.context_expr):  # cobre closing(get_db())
                            if isinstance(sub, ast.Call):
                                f.safe_calls.add(id(sub))
            f.visit(tree)
            for line, msg in f.hits:
                total += 1
                print(f"{path}:{line}: {msg}")
    print(f"TOTAL: {total}")
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:] or ["modelos", "servicos", "rotas", "nucleo"]))
```

```powershell
.venv\Scripts\python.exe tools\find_unmanaged_get_db.py modelos servicos rotas nucleo
```

**Passo 2: uma API só.** Mantenha `get_conn()` (conexão compartilhada por thread, nunca fechada pelo chamador) para o fluxo de requisição/worker. Substitua `get_db()` por um **gerenciador de contexto** que abre conexão **dedicada**, faz commit/rollback e **sempre fecha**; `get_db()` vira alias obsoleto (emite `DeprecationWarning`) até migrar os chamadores. Testei os 4 comportamentos: commit no sucesso, rollback + propagação no erro, conexão sempre fechada e aviso de obsolescência.

```python
import contextlib
import sqlite3
import warnings

# ADAPTAR: use a função interna que get_db() já usa para abrir a conexão (PRAGMAs, row_factory, timeout...)
def _open_connection(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path, timeout=20.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


@contextlib.contextmanager
def db_session(path: str, *, immediate: bool = False):
    """Conexão DEDICADA (fora do pool thread-local): commit no sucesso, rollback no erro, sempre fecha."""
    conn = _open_connection(path)
    conn.isolation_level = None                       # controle explícito da transação
    try:
        conn.execute("BEGIN IMMEDIATE" if immediate else "BEGIN")
        yield conn
        conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


def get_db(path: str) -> sqlite3.Connection:
    """OBSOLETA. Mantém o contrato antigo (quem chama fecha) até todos os usos migrarem."""
    warnings.warn("get_db() está obsoleta; use `with db_session() as conn`", DeprecationWarning, stacklevel=2)
    return _open_connection(path)
```

```python
import sqlite3
import warnings

import pytest

from db_session import db_session, get_db


@pytest.fixture
def path(tmp_path):
    p = str(tmp_path / "t.db")
    c = sqlite3.connect(p); c.execute("CREATE TABLE t(x)"); c.commit(); c.close()
    return p


def _n(path):
    c = sqlite3.connect(path); n = c.execute("SELECT count(*) FROM t").fetchone()[0]; c.close(); return n


def test_commit_no_sucesso(path):
    with db_session(path) as c:
        c.execute("INSERT INTO t VALUES (1)")
    assert _n(path) == 1


def test_rollback_no_erro_e_propaga(path):
    with pytest.raises(RuntimeError):
        with db_session(path) as c:
            c.execute("INSERT INTO t VALUES (1)")
            raise RuntimeError("falha")
    assert _n(path) == 0


def test_conexao_sempre_fechada(path):
    with db_session(path) as c:
        pass
    with pytest.raises(sqlite3.ProgrammingError):
        c.execute("SELECT 1")


def test_get_db_antiga_emite_aviso_e_continua_funcionando(path):
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        c = get_db(path)
        c.close()
    assert any(issubclass(x.category, DeprecationWarning) for x in w)
```

**Passo 3: migrar por módulo**, de `analytics_model` (15+ usos) para os demais, um commit cada. Habilite os `DeprecationWarning` como erro nos testes (`-W error::DeprecationWarning` só para esse aviso) para achar o que faltou. Quando o detector zerar, ponha-o na CI.

**Risco:** médio. O ponto sensível é `get_db()` ser usado hoje em código que **fecha** a conexão manualmente e em código que não fecha. Por isso os dois contratos coexistem durante a migração.

### 8.2 A-02arq: remover a inversão `modelos → servicos` (3–6 h) ✅ teste · ⚠️ extração

`modelos/assinatura_model.py:22` faz `from servicos import ponto_service`. Persistência dependendo de domínio cria risco de ciclo e impede testar o modelo isolado.

**Passos**

1. Ver o que o modelo usa de fato:

   ```powershell
   Select-String -Path modelos\assinatura_model.py -Pattern 'ponto_service\.\w+' -AllMatches | ForEach-Object { $_.Matches.Value } | Sort-Object -Unique
   ```

2. Se forem **funções puras** (sem I/O nem Flask): mover para `nucleo/ponto_calculos.py` (novo). Em `servicos/ponto_service.py`, reexportar para não quebrar ninguém:

   ```python
   from nucleo.ponto_calculos import calcular_x  # noqa: F401  (reexport de compatibilidade)
   ```

   Em `assinatura_model.py`: `from nucleo import ponto_calculos`.

3. Se **precisarem de banco/serviço**: injeção. O serviço passa a função como parâmetro (`assinar(..., calcular=ponto_service.calcular_x)`) e o modelo não importa nada de cima.

4. Instalar o **teste de camadas**: garante `rotas → servicos → modelos → nucleo` e **não deixa piorar**. Ele inclui imports tardios (dentro de função) e verifica também `nucleo → camadas superiores`, que a auditoria **não verificou**: pode revelar mais dívida; entre com ela na lista `DIVIDA_CONHECIDA`, que só pode **encolher** (o teste reprova se uma dívida for resolvida e não for removida da lista). Testei os cenários: dívida conhecida passa, violação nova reprova, import tardio é pego, e correção + remoção da lista passa.

   Armadilha que o teste me mostrou: `DIVIDA_CONHECIDA = {}` vazio é um `dict`, não um `set` (e quebra a subtração). Use `set([...])`, como está abaixo.

   `tests/test_arquitetura_camadas.py`:

   ```python
   """Fluxo permitido: rotas -> servicos -> modelos -> nucleo. Nunca para cima."""
   import ast
   from pathlib import Path

   ROOT = Path(__file__).resolve().parent
   PROIBIDO = {
       "nucleo":   {"modelos", "servicos", "rotas"},
       "modelos":  {"servicos", "rotas"},
       "servicos": {"rotas"},
   }
   # dívida conhecida (arquivo, pacote). Só pode ENCOLHER; remova a linha ao corrigir.
   DIVIDA_CONHECIDA = set([
   ])

   def _imports(path: Path):
       tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
       for node in ast.walk(tree):                       # inclui imports dentro de funções
           if isinstance(node, ast.Import):
               for a in node.names:
                   yield a.name.split(".")[0], node.lineno
           elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
               yield node.module.split(".")[0], node.lineno

   def test_camadas():
       violacoes = set()
       for camada, proibidos in PROIBIDO.items():
           for py in (ROOT / camada).rglob("*.py"):
               for pkg, line in _imports(py):
                   if pkg in proibidos:
                       violacoes.add((py.relative_to(ROOT).as_posix(), pkg))
       novas = violacoes - DIVIDA_CONHECIDA
       resolvidas = DIVIDA_CONHECIDA - violacoes
       assert not novas, f"inversão de camada nova: {sorted(novas)}"
       assert not resolvidas, f"dívida resolvida — remova de DIVIDA_CONHECIDA: {sorted(resolvidas)}"
   ```

### 8.3 A-03: `Flask` só como tipo (30 min) ⚠️

```python
# servicos/security_monitor.py
from __future__ import annotations
from typing import TYPE_CHECKING

if TYPE_CHECKING:                  # não importa Flask em tempo de execução
    from flask import Flask

def init_security_monitor(app: Flask) -> None:
    ...
```

Os outros 4 serviços usam `current_app`/`has_request_context`: é aceitável; documente no docstring do módulo que exigem *app context*.

### 8.4 P-06 / S-05: invariante do superadmin (1–2 h) ⚠️

O comportamento é intencional e documentado; falta travar a regressão. Teste (`ADAPTAR` às funções reais de `modelos/usuarios_model.py`):

```python
import pytest

def test_admin_reservado_nao_pode_ser_renomeado(app):
    with app.app_context():
        with pytest.raises(Exception):
            usuarios_model.renomear_usuario("admin", "outro")          # ADAPTAR

def test_admin_reservado_nao_pode_ser_removido_nem_desativado(app):
    with app.app_context():
        for operacao in (usuarios_model.remover_usuario, usuarios_model.desativar_usuario):   # ADAPTAR
            with pytest.raises(Exception):
                operacao("admin")
```

Evolução natural (opcional): coluna `is_superadmin` em `usuarios` no lugar de `username == "admin"`, com migração e verificação de integridade (HMAC) cobrindo o campo.

### 8.5 P-10: lista fechada para o prefixo de schema (30 min) ✅ lógica

`f"... FROM {table_prefix}tablet_biometrias"` hoje é seguro (literal fixo). Para continuar seguro depois de qualquer refatoração, troque a interpolação por **lista fechada** (mais forte que regex):

```python
_PREFIXOS_TABLET = {"": "", "tablet_store": "tablet_store."}

def _table_prefix(tablet_schema: str) -> str:
    try:
        return _PREFIXOS_TABLET[tablet_schema]
    except KeyError:
        raise ValueError(f"schema do tablet desconhecido: {tablet_schema!r}") from None
```

### 8.6 DB-03: `validate=False` só em teste (30 min) ⚠️

```python
# nucleo/database.py
import os

def set_db_path_for_testing(path, *, validate: bool = True):
    if not validate and os.environ.get("FOLHA_PONTO_TESTING") != "1":
        raise RuntimeError("validate=False só é permitido com FOLHA_PONTO_TESTING=1")
    ...
```

E em `tests/conftest.py`, antes da coleta: `os.environ["FOLHA_PONTO_TESTING"] = "1"`. Antes de aplicar: `Select-String -Path *.py -Pattern 'validate=False' -Recurse` para garantir que nenhum código de produção usa.

### 8.7 S-02 / S-04: apertar a CSP aos poucos (1–2 dias, baixa prioridade) ⚠️

- **S-02 (`style-src-attr 'unsafe-inline'`):** primeiro **meça**. Em modo *report-only*, acrescente à resposta, sem remover a política atual, e olhe o console do navegador nas 20 telas principais:

  ```python
  resp.headers["Content-Security-Policy-Report-Only"] = "style-src-attr 'none'"
  ```

  Inventário de uso: `Select-String -Path templates\*.html,static\js\*.js -Pattern 'style="' -Recurse`. Troque por classes e só então remova o `'unsafe-inline'` de `style-src-attr`.
- **S-04 (`frame-src`):** CSP aceita caminho. Restrinja o Google ao caminho do embed: `frame-src 'self' https://www.google.com/maps/` (`ADAPTAR` à URL real do iframe). Teste o mapa depois.
---

## 9. Lote E — Frontend, JavaScript e UX

### 9.1 JS-01 / JS-01b / A-05: um único `escHtml`, que escape aspas (0,5–1 dia) ✅

**O que muda em relação à auditoria.** O relatório trata a duplicação como manutenibilidade e nota que há "duas semânticas". O que **não** diz é a consequência: a variante `textContent → innerHTML` (de `layout__main.js:37`) **não escapa `"` nem `'`**. Provei com jsdom: a entrada `" autofocus onfocus="alert(1)" x="` colocada em `title="${escHtml(x)}"` cria os atributos `autofocus`, `onfocus` e `x`. Em **texto** é seguro; em **atributo** é XSS. Por isso a primeira coisa é a pergunta N-01 (seção 3).

**Passos**

1. **Medir** com `tools/find_attr_context_escape.py` (seção 3, N-01) e contar as declarações:

   ```powershell
   Get-ChildItem static\js -Recurse -Filter *.js | Select-String -Pattern 'function\s+escHtml\w*|(const|let|var)\s+escHtml\w*\s*='
   ```

   Isto reconcilia o "6 vs 8" entre as Fases 4 e 10.

2. **Confirmar o contrato de `FolhaDomSafe.htmlEscape`** (escapa `& < > " '`, aceita `null`). Este teste roda no Node com jsdom contra o arquivo real (`DOM_SAFE` muda o caminho). Rodei contra um stand-in: 5 casos OK. Contra o **arquivo real** é `ADAPTAR`/⚠️:

   ```powershell
   npm i -D jsdom
   node --test static/js/tests/test_escape_contract.mjs
   ```

   ```javascript
   // node --test static/js/tests/test_escape_contract.mjs   (precisa: npm i -D jsdom)
   import { test } from 'node:test';
   import assert from 'node:assert/strict';
   import { readFileSync } from 'node:fs';
   import { JSDOM } from 'jsdom';

   const ARQ = process.env.DOM_SAFE || 'static/js/core/dom-safe.js';
   const dom = new JSDOM('<!doctype html><body></body>', { runScripts: 'outside-only' });
   dom.window.eval(readFileSync(ARQ, 'utf8'));
   const esc = (v) => dom.window.FolhaDomSafe.htmlEscape(v);

   test('escapa os 5 caracteres perigosos', () => {
     assert.equal(esc(`&<>"'`), '&amp;&lt;&gt;&quot;&#39;');
   });
   test('null/undefined viram string vazia', () => {
     assert.equal(esc(null), ''); assert.equal(esc(undefined), '');
   });
   test('payload de atributo não cria atributos novos', () => {
     const host = dom.window.document.createElement('div');
     host.innerHTML = `<input title="${esc('" autofocus onfocus="alert(1)" x="')}">`;
     assert.deepEqual([...host.firstChild.attributes].map((a) => a.name), ['title']);
   });
   test('payload de tag vira texto', () => {
     const host = dom.window.document.createElement('div');
     host.innerHTML = `<p>${esc('<img src=x onerror=alert(1)>')}</p>`;
     assert.equal(host.querySelectorAll('img').length, 0);
   });
   test('escHtml global (se existir) é o mesmo contrato', () => {
     if (typeof dom.window.escHtml === 'function') assert.equal(dom.window.escHtml(`"`), '&quot;');
   });
   ```

3. **Definir o global uma vez, no primeiro script** (`core/dom-safe.js` é o 1º carregado, `base.html:27-30`), e não em `layout__main.js`: assim não existe mais dependência de ordem (JS-04):

   ```js
   // final de static/js/core/dom-safe.js
   if (typeof window.escHtml !== 'function') {
     window.escHtml = function escHtml(value) { return window.FolhaDomSafe.htmlEscape(value); };
   }
   ```

4. **Remover** as declarações locais: `layout__main.js:37`, `contingencia__context1.js:8`, `fechamento_guiado__context1.js:6`, `funcionario_app_home__context1.js:13`, `tablet_piloto_admin__context1.js:80`, `ponto_pendencias.js:1` (+ a `escHtmlLocal`). Uma página **não pode** redeclarar com `const`/`let` o que já existe como função global (é por isso que `auditoria.js:33` tem o comentário): isso é `SyntaxError`.

5. **JS-01b:** `trabalho.js:4`. O fallback atual devolve o valor **cru** quando `escHtml` não carregou:

   ```js
   // ANTES
   return typeof escHtml === 'function' ? escHtml(String(value ?? '')) : String(value ?? '');
   // DEPOIS (nunca devolve sem escape)
   return window.FolhaDomSafe.htmlEscape(String(value ?? ''));
   ```

6. **Travar** com a catraca (✅ testei: reprova `escHtml` declarado fora do arquivo permitido; aprova depois de remover). O ESLint **não pega** isto: `no-redeclare` só vê o mesmo arquivo, e as declarações estão em arquivos diferentes.

   `tests/test_escape_html_ratchet.py`:

   ```python
   import re
   from pathlib import Path

   ROOT = Path(__file__).resolve().parents[1]   # raiz do projeto
   DECL = re.compile(r"(?:function\s+(escHtml\w*)\s*\(|(?:const|let|var)\s+(escHtml\w*)\s*=)")
   PERMITIDOS = {"static/js/core/dom-safe.js"}   # após a unificação: só aqui (e shims de 1 linha delegando)

   def declaracoes():
       out = {}
       for p in sorted((ROOT / "static/js").rglob("*.js")):
           if "vendor" in p.parts:
               continue
           n = len(DECL.findall(p.read_text(encoding="utf-8", errors="replace")))
           if n:
               out[p.relative_to(ROOT).as_posix()] = n
       return out

   def test_escape_html_nao_e_redeclarado():
       extras = {f: n for f, n in declaracoes().items() if f not in PERMITIDOS}
       assert not extras, f"escHtml redeclarado fora de {PERMITIDOS}: {extras}"
   ```

7. **Regressão de renderização (Playwright, ⚠️ não rodei navegador).** Cadastre um funcionário com `<img src=x onerror=alert(1)>` e `"'&` no nome e confira que a lista mostra o texto literal e nenhum diálogo abre:

   ```python
   from playwright.sync_api import sync_playwright

   PAYLOAD = '<img src=x onerror=alert(1)> "aspas" \'simples\' &amp;'

   def test_nome_malicioso_e_exibido_como_texto(base_url, login_admin):   # ADAPTAR: fixtures reais
       with sync_playwright() as p:
           page = p.chromium.launch().new_page()
           dialogos = []
           page.on("dialog", lambda d: (dialogos.append(d.message), d.dismiss()))
           login_admin(page)
           # ... criar funcionário com nome=PAYLOAD (via API/seed) e abrir /funcionarios ...
           page.goto(f"{base_url}/funcionarios")
           assert page.locator("img[src='x']").count() == 0
           assert PAYLOAD in page.content() or "&lt;img" in page.content()
           assert not dialogos
   ```

### 9.2 PE-05 / A-06: um só `tablet_ponto__context1.js`, versionado por hash (0,5–1 dia) ✅

**Antes de apagar qualquer coisa**, responda: qual arquivo cada template usa, e há service worker que faz cache deles?

```powershell
Select-String -Path templates\*.html -Pattern 'tablet_ponto__context1'
Select-String -Path static\tablet_piloto_sw.js -Pattern 'tablet_ponto__context1'      # precache do quiosque offline!
git diff --no-index --stat static\js\pages\tablet_ponto__context1.js static\js\pages\tablet_ponto__context1_v26.js
```

Se o service worker pré-cacheia um dos nomes, remover o arquivo **quebra a instalação offline**: atualize a lista do SW junto. Observação útil: 24 dos POSTs "sem CSRF explícito" do quiosque se repartem em 11 + 13 entre as duas cópias (mais 2 em `kiosk_offline_face.js`); uma das cópias provavelmente é código morto.

**Cache.** `01` registra `Cache-Control: no-store` em HTML/JS (`app.py:832-839`), então os ~160 KB do quiosque são rebaixados a cada carga (salvo se o service worker os guardar). Duplicar arquivo agrava, mas o ganho maior é: **URL versionada por hash do conteúdo + cache imutável só para ela**. Testei: a URL muda quando o arquivo muda; a página continua `no-store`; sem `?v=` o comportamento não muda.

```python
import hashlib
from pathlib import Path
from flask import Flask, request, url_for, render_template_string

app = Flask(__name__)

_hash_cache: dict[tuple[str, float], str] = {}

def static_v(filename: str) -> str:
    """URL de estático com ?v=<hash do conteúdo>. Muda quando o arquivo muda; cache longo é seguro."""
    path = Path(app.static_folder) / filename
    try:
        mtime = path.stat().st_mtime
        key = (filename, mtime)
        if key not in _hash_cache:
            _hash_cache[key] = hashlib.sha256(path.read_bytes()).hexdigest()[:12]
        return url_for("static", filename=filename, v=_hash_cache[key])
    except OSError:
        return url_for("static", filename=filename)

app.jinja_env.globals["static_v"] = static_v

@app.after_request
def _headers(resp):
    # ESTE bloco substitui o no-store de HTML/JS (app.py:832-839) APENAS para /static versionado
    if request.endpoint == "static" and request.args.get("v"):
        resp.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    elif request.endpoint != "static":
        resp.headers.setdefault("Cache-Control", "no-store")
    return resp
```

No trecho acima, `app` e o `render_template_string` são só o cenário de teste. O que você leva para o projeto é `static_v()` (registrada como global do Jinja) e **o ramo** `if request.endpoint == "static" and request.args.get("v")` do `after_request`. O `elif ... setdefault("Cache-Control", "no-store")` do trecho só simula o seu bloco existente (`app.py:832-839`): **mantenha o seu** e acrescente o ramo novo **depois** dele (a ordem importa: o último a rodar vence). Nos templates: `<script src="{{ static_v('js/pages/tablet_ponto__context1.js') }}" nonce="{{ csp_nonce() }}"></script>`.

**Validação:** abrir o quiosque, recarregar, conferir no DevTools que o JS sai do cache; editar o arquivo e confirmar que o `?v=` muda. **Risco:** médio, só pelo service worker: teste o quiosque **offline** depois da mudança.

### 9.3 UX-01…UX-04: nome acessível em todos os campos (0,5 dia, mecânico) ✅

O detector (tolerante a Jinja) lista `input/select/textarea` sem `aria-label`/`aria-labelledby`/`title`, sem `<label for>` correspondente e fora de `<label>`, e `<label for>` apontando para `id` inexistente. Testei em template sintético: 5 problemas detectados (placeholder-only, `label` sem `for`, `select`, checkbox, `for` fantasma), e **não** acusa campo `hidden`, label aninhado, nem `aria-label`.

`tools/check_form_labels.py`:

```python
"""UX-01/02/03: campos de formulário sem nome acessível, e <label for> apontando para id inexistente.
Tolerante a Jinja ({{ }} / {% %}). Somente leitura.   python tools/check_form_labels.py templates
"""
from __future__ import annotations

import re
import sys
from html.parser import HTMLParser
from pathlib import Path

CHECK_TYPES_SKIP = {"hidden", "submit", "button", "reset", "image"}


class P(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.fields: list[dict] = []
        self.label_for: set[str] = set()
        self.label_open = 0          # dentro de <label> ... </label> (associação por aninhamento)
        self.labels_for_lines: list[tuple[str, int]] = []

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        line = self.getpos()[0]
        if tag == "label":
            self.label_open += 1
            if a.get("for"):
                self.label_for.add(a["for"])
                self.labels_for_lines.append((a["for"], line))
        if tag in {"input", "select", "textarea"}:
            if tag == "input" and a.get("type", "text").lower() in CHECK_TYPES_SKIP:
                return
            self.fields.append({"tag": tag, "id": a.get("id", ""), "line": line,
                                "named": any(a.get(k) for k in ("aria-label", "aria-labelledby", "title")),
                                "nested": self.label_open > 0,
                                "placeholder": bool(a.get("placeholder"))})

    def handle_endtag(self, tag):
        if tag == "label" and self.label_open:
            self.label_open -= 1


def check(path: Path) -> list[str]:
    p = P()
    p.feed(path.read_text(encoding="utf-8", errors="replace"))
    ids = {f["id"] for f in p.fields if f["id"]}
    out = []
    for f in p.fields:
        ok = f["named"] or f["nested"] or (f["id"] and f["id"] in p.label_for)
        if not ok:
            out.append(f"{path}:{f['line']}: <{f['tag']}{' id='+f['id'] if f['id'] else ''}> sem label/aria-label"
                       f"{' (só placeholder)' if f['placeholder'] else ''}")
    for target, line in p.labels_for_lines:
        if "{{" in target:           # id dinâmico: não dá para validar estaticamente
            continue
        if target not in ids:
            out.append(f"{path}:{line}: <label for=\"{target}\"> aponta para id inexistente neste template")
    return out


def main(root: str) -> int:
    problems = [m for f in sorted(Path(root).rglob("*.html")) for m in check(f)]
    print("\n".join(problems) or "OK: nenhum problema")
    print(f"TOTAL: {len(problems)}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "templates"))
```

```powershell
.venv\Scripts\python.exe tools\check_form_labels.py templates
```

**Correções** (não mudam o layout visível, usam a classe do Bootstrap 5):

```html
<!-- UX-01: placeholder NÃO é rótulo -->
<label class="visually-hidden" for="anomalia-comentario">Comentário da anomalia</label>
<input id="anomalia-comentario" class="form-control" placeholder="Comentário…">

<!-- UX-02: associar o label existente -->
<label class="form-label" for="meta-valor">Meta</label>
<input id="meta-valor" class="form-control">

<!-- UX-03: checkbox por linha, com contexto da linha -->
<input type="checkbox" class="alerta-check" aria-label="Selecionar alerta {{ a.id }}">

<!-- UX-04: igual vales.html:55 -->
<input id="mf-cpf" inputmode="numeric" autocomplete="off" ...>
```

**Catraca** (fixe o número atual; só pode diminuir; `ADAPTAR` o valor depois de rodar uma vez):

```python
from pathlib import Path
from tools.check_form_labels import check

BASELINE = 25   # ADAPTAR: rode e fixe o número de hoje

def test_campos_com_nome_acessivel():
    problemas = [m for f in sorted(Path("templates").rglob("*.html")) for m in check(f)]
    assert len(problemas) <= BASELINE, "\n".join(problemas)
```

**Limites:** não vê campos criados por JS nem `id` dinâmico (`{{ ... }}`); para isso e para **contraste/ordem de foco** (que a Fase 5 não mediu), rode o **axe-core** via Playwright em ~20 telas.

### 9.4 JS-05 / JS-06 / JS-08: medir antes de mexer (2–4 h) ⚠️ · helper ✅

Pela calibração (2.6), estes três são BAIXA num app multi-página: ao navegar, a página morre com seus timers e listeners. **Só há vazamento se a rotina de inicialização rodar mais de uma vez na mesma página** (ex.: reconexão de rede reexecutando `init()`). Meça:

```python
# Playwright: conta setInterval vivos e verifica se crescem depois de quedas de rede
INIT = """
(() => {
  const real = window.setInterval, clear = window.clearInterval, live = new Set();
  window.setInterval = (fn, ms, ...a) => { const id = real(fn, ms, ...a); live.add(id); return id; };
  window.clearInterval = (id) => { live.delete(id); return clear(id); };
  window.__liveIntervals = () => live.size;
})();
"""
page.add_init_script(INIT)
page.goto(f"{base_url}/tablet/ponto")
n0 = page.evaluate("window.__liveIntervals()")
for _ in range(5):
    context.set_offline(True);  page.wait_for_timeout(500)
    context.set_offline(False); page.wait_for_timeout(500)
assert page.evaluate("window.__liveIntervals()") == n0, "timers cresceram após reconexão: vazamento real"
```

Se **não** crescer, JS-06 vira "documentar" e está encerrado. Se crescer, use o helper abaixo (testei em jsdom: listener removido, timer parado, observer desconectado e `once()` executando 1 vez).

`static/js/core/lifecycle.js`, carregar logo após `dom-safe.js`:

```javascript
/* static/js/core/lifecycle.js — carregar logo após dom-safe.js
 * Uma vez por PÁGINA: registra listeners/timers/observers e os desfaz em `pagehide`.
 * Uso:
 *   el.addEventListener('click', fn, { signal: FolhaLifecycle.signal });
 *   FolhaLifecycle.every(carregarNotificacoes, 300000);
 *   FolhaLifecycle.observe(new MutationObserver(cb), target, { childList: true, subtree: true });
 *   FolhaLifecycle.once('tablet:init', initTablet);   // impede dupla inicialização
 */
(function (global) {
  'use strict';
  if (global.FolhaLifecycle) return;

  const controller = new AbortController();
  const once_ = new Set();

  function every(fn, ms, opts) {
    const o = opts || {};
    let id = null;
    const tick = () => {
      if (controller.signal.aborted) return;
      if (o.pauseWhenHidden !== false && global.document && global.document.hidden) return;
      try { const r = fn(); if (r && typeof r.catch === 'function') r.catch(() => {}); }
      catch (e) { if (global.console) global.console.error('[lifecycle] timer', e); }
    };
    id = global.setInterval(tick, ms);
    controller.signal.addEventListener('abort', () => global.clearInterval(id), { once: true });
    if (o.immediate) tick();
    return () => global.clearInterval(id);          // stop manual
  }

  function observe(observer, target, options) {
    observer.observe(target, options);
    controller.signal.addEventListener('abort', () => observer.disconnect(), { once: true });
    return observer;
  }

  function once(key, fn) {
    if (once_.has(key)) return false;
    once_.add(key);
    fn();
    return true;
  }

  function dispose() { controller.abort(); }
  global.addEventListener('pagehide', dispose, { once: true });
  // bfcache: página restaurada depois do teardown perderia listeners/timers -> recarrega
  global.addEventListener('pageshow', function (e) {
    if (e.persisted && controller.signal.aborted) global.location.reload();
  });

  global.FolhaLifecycle = Object.freeze({ signal: controller.signal, every, observe, once, dispose });
})(typeof window !== 'undefined' ? window : globalThis);
```

Uso (o que trocar nos arquivos apontados pela Fase 4):

```js
// setInterval(...) solto                       → timers com teardown
FolhaLifecycle.every(updateFuncionarioAppClock, 1000);
FolhaLifecycle.every(carregarNotificacoes, 300000);
// IMPORTANTE no quiosque: sync/polling NÃO deve pausar com a aba oculta
FolhaLifecycle.every(schedulePendingQueueSync, 15000, { pauseWhenHidden: false });   // ADAPTAR intervalos reais

// addEventListener que precisa morrer com a página
window.addEventListener('online', onOnline, { signal: FolhaLifecycle.signal });

// app-core.js:502-503 (MutationObserver sem disconnect)
FolhaLifecycle.observe(new MutationObserver(cb), target, { childList: true, subtree: true });

// init que não pode rodar duas vezes (ex.: tablet_ponto)
FolhaLifecycle.once('tablet:init', initTablet);
```

Por padrão `every()` **pausa com `document.hidden`** (economiza bateria no portal). Nas rotinas de sincronização do quiosque passe `pauseWhenHidden: false`. Na restauração por *bfcache* (`pageshow` com `persisted`) o helper recarrega a página, porque os listeners já foram removidos no `pagehide`.

### 9.5 JS-11 / JS-12 / JS-09 / JS-13 / JS-07 / JS-02 / JS-10

**JS-11: mapear autenticação de cada rota do quiosque.** Use `tools/audit_csrf_exempt_routes.py` (seção 3, N-02) para gerar a tabela *quiosque ↔ rota ↔ autenticação*. Depois centralize o envio da credencial em **um** wrapper, em vez de 1 de 24 POSTs fazê-lo manualmente (⚠️, `ADAPTAR` a origem real da credencial, a mesma de `tablet_ponto__context1_v26.js:2416-2417`, e a assinatura do `robustFetch` para `timeoutMs`/`silent`):

```js
// static/js/core/kiosk-fetch.js
(function (global) {
  'use strict';
  function kioskFetch(url, init, opts) {
    const auth = global.getKioskDeviceAuth && global.getKioskDeviceAuth();   // ADAPTAR: { id, credential }
    const headers = new Headers((init && init.headers) || {});
    if (auth) {
      headers.set('X-Device-Id', auth.id);
      headers.set('X-Device-Credential', auth.credential);
    }
    // credentials:'omit' garante que o quiosque NÃO depende de cookie (autoridade ambiente)
    return global.fetch(url, Object.assign({}, init, { headers: headers, credentials: 'omit' }), opts);
  }
  global.kioskFetch = kioskFetch;
})(window);
```

Se alguma rota do quiosque hoje depende do cookie de sessão, `credentials: 'omit'` vai quebrá-la: **é justamente o que a pergunta N-02 quer descobrir.** Faça por rota, com teste.

**JS-12:** remover `window.__nativeFetch = nativeFetch;` (`app-core.js:11`): a Fase 4 confirmou que ninguém o usa. O ESLint da 9.6 reprova o retorno (`no-restricted-properties`).

**JS-09:** `fetch` direto sem `response.ok` quebra com `TypeError` em 4xx/5xx. Como `window.fetch` já é o patch (timeout/CSRF), falta só o tratamento padrão. Helper testado (200 → corpo, 403 → erro com mensagem do servidor e `status`, 500 sem JSON → `HTTP 500`):

```javascript
/** app-core.js — resposta com tratamento de erro padrão. `window.fetch` já é o robustFetch (timeout, CSRF). */
async function fetchJson(url, init) {
  const resp = await window.fetch(url, init);
  let body = null;
  try { body = await resp.json(); } catch (_) { /* corpo vazio ou não-JSON */ }
  if (!resp.ok) {
    const err = new Error((body && (body.erro || body.error || body.message)) || ('HTTP ' + resp.status));
    err.status = resp.status;
    err.body = body;
    throw err;
  }
  return body;
}
if (typeof module !== 'undefined') module.exports = { fetchJson };
```

```js
// ANTES  (analytics__gestao.js:58-60, funcionario_app_base.js:250...)
const r = await fetch(url, init); const data = await r.json();
// DEPOIS
const data = await fetchJson(url, init);     // lança Error com .status e .body; trate no catch (toast)
```

**JS-13:** o patch aplica timeout de 20 s a tudo, inclusive a fila offline do quiosque. O wrapper já aceita `opts.timeoutMs`/`opts.silent`: passe `{ timeoutMs: 120000, silent: true }` em `schedulePendingQueueSync` e `pollRemoteSyncCommand` (`ADAPTAR` à assinatura real).

**JS-07:** com a regra `no-console` (warn) da 9.6, troque `console.log` com payloads por `console.error`/`console.warn` sem dados pessoais, ou remova.

**JS-02:** `if (previousFocus && document.contains(previousFocus)) previousFocus.focus();` em `showConfirm`/`showPrompt` (`app-core.js:69,118`).

**JS-10:** listeners globais de inatividade com `{ passive: true }` (e `signal` da 9.4): `document.addEventListener(ev, resetInactivityTimer, { passive: true, signal: FolhaLifecycle.signal })`.

### 9.6 ESLint: a lacuna "sem lint JS" (1 h) ✅

Configuração para **JS vanilla no navegador, sem bundler** (ESLint 9, flat config). Testei contra um arquivo com os defeitos citados: pega `no-undef`, `eqeqeq`, `no-redeclare` (dentro do arquivo), `no-console` e `window.__nativeFetch`.

`eslint.config.js` (na raiz):

```javascript
// ESLint 9 (flat config) — JS vanilla no navegador, sem bundler.
const globals = require('globals');

module.exports = [
  { ignores: ['static/js/vendor/**', 'node_modules/**'] },
  {
    files: ['static/js/**/*.js'],
    languageOptions: {
      ecmaVersion: 2022,
      sourceType: 'script',               // scripts clássicos (não módulos ES)
      globals: {
        ...globals.browser,
        // globais definidas por outros arquivos do projeto (carregados antes):
        FolhaDomSafe: 'readonly', FolhaLifecycle: 'readonly',
        escHtml: 'writable', showToast: 'readonly', robustFetch: 'readonly', Chart: 'readonly',
      },
    },
    rules: {
      'no-undef': 'error',
      'no-unused-vars': ['warn', { args: 'none', caughtErrors: 'none' }],
      'eqeqeq': ['warn', 'smart'],
      'no-implied-eval': 'error',
      'no-eval': 'error',
      'no-new-func': 'error',
      'no-script-url': 'error',
      'no-redeclare': ['error', { builtinGlobals: false }],   // redeclaração DENTRO do mesmo arquivo
      'no-console': ['warn', { allow: ['warn', 'error'] }],   // JS-07: console.log com payloads
      'no-restricted-properties': ['error',                    // JS-12: fetch sem CSRF/timeout
        { object: 'window', property: '__nativeFetch', message: 'use window.fetch (robustFetch)' },
      ],
    },
  },
];
```

```powershell
npm init -y; npm i -D eslint@9 globals
npx eslint static/js
```

**Primeira execução vai gerar muito ruído** (`no-undef` para globais dos outros scripts). Ajuste `globals` e trate por arquivo; comece com os erros (`error`), deixe os `warn` para depois.

### 9.7 P-01: informar a tolerância aplicada, sem mudar o cálculo (1–2 h) ✅

`ponto_service.py:121-126` faz `tolerance_min = min(num_marcacoes * 5, 10)` e **zera** extras/faltas quando `0 < valor <= tolerance_min`, sem dizer que abateu. A regra do plano é "não alterar regras de ponto": o cálculo **continua igual**; só passa a informar quanto foi absorvido, para o RH/auditor não ler "sem extras" onde havia 8 minutos.

```python
def aplicar_tolerancia(valor_min: int, num_marcacoes: int) -> tuple[int, int]:
    """Retorna (valor_apos_tolerancia, tolerancia_aplicada_min). NÃO muda a regra: só informa o abatimento."""
    tolerance_min = min(num_marcacoes * 5, 10)
    if 0 < valor_min <= tolerance_min:
        return 0, valor_min
    return valor_min, 0
```

Teste (6 casos, passam):

```python
import pytest
from tolerancia import aplicar_tolerancia   # ADAPTAR: servicos/ponto_service.py


@pytest.mark.parametrize(
    "valor, marcacoes, esperado",
    [(8, 4, (0, 8)), (11, 4, (11, 0)), (3, 2, (0, 3)), (0, 4, (0, 0)), (5, 1, (0, 5)), (6, 1, (6, 0))],
)
def test_tolerancia_informa_o_abatimento(valor, marcacoes, esperado):
    assert aplicar_tolerancia(valor, marcacoes) == esperado
```

```python
# em calcular_mensalista_dia (ADAPTAR nomes):
extras, tol_extras = aplicar_tolerancia(extras_50_min, num_marcacoes)
faltas, tol_faltas = aplicar_tolerancia(faltas_min,    num_marcacoes)
return {
    ...,
    "extras_50_min": extras,
    "faltas_min": faltas,
    "tolerancia_aplicada_min": {"extras": tol_extras, "faltas": tol_faltas},   # campo NOVO (aditivo)
}
```

**Cuidados:** (1) confira os testes de contrato da API/OpenAPI (`nucleo/openapi_schemas.py`): campo novo precisa entrar no schema; (2) o PDF/espelho pode exibir o abatimento numa linha discreta ("tolerância: 8 min"); (3) rode a suíte de ponto antes/depois: os valores de `extras_50_min`/`faltas_min` devem ser **idênticos**.

---

## 10. Lote F — Desempenho

### 10.1 PE-02: `SCAN` + `UNLINK` no lugar de `KEYS` (1–2 h) ✅

`cache_service.py:373` usa `client.keys(pattern)`: O(N) sobre o keyspace inteiro, bloqueando o Redis. Calibrei para MÉDIA (latente) porque o Redis vem desabilitado; vira urgente no dia em que for ligado em produção.

`invalidate_pattern` (substitui o corpo atual que usa `KEYS`; `ADAPTAR` o nome do cliente):

```python
import fnmatch
from itertools import islice

def invalidate_pattern(client, pattern: str, *, scan_count: int = 500, batch_size: int = 500) -> int:
    """Remove chaves por padrão SEM bloquear o Redis (SCAN incremental + UNLINK em lote)."""
    removed = 0
    batch: list = []
    for key in client.scan_iter(match=pattern, count=scan_count):
        batch.append(key)
        if len(batch) >= batch_size:
            removed += _unlink(client, batch)
            batch = []
    if batch:
        removed += _unlink(client, batch)
    return removed

def _unlink(client, keys) -> int:
    try:
        return int(client.unlink(*keys))
    except Exception:                 # servidores < 4.0 não têm UNLINK
        return int(client.delete(*keys))
```

Teste (um Redis falso; verifica que **não** chama `KEYS`, remove 1.200 chaves em lotes 500+500+200 e preserva as chaves fora do padrão):

```python
import fnmatch

from cache_invalidate import invalidate_pattern   # ADAPTAR: servicos/cache_service.py


class FakeRedis:
    def __init__(self, keys): self.keys_ = set(keys); self.keys_called = False; self.unlink_sizes = []
    def keys(self, p): self.keys_called = True; return [k for k in self.keys_ if fnmatch.fnmatch(k, p)]
    def scan_iter(self, match=None, count=None): yield from [k for k in sorted(self.keys_) if fnmatch.fnmatch(k, match)]
    def unlink(self, *ks): self.unlink_sizes.append(len(ks)); [self.keys_.discard(k) for k in ks]; return len(ks)


def test_invalida_em_lotes_sem_usar_keys():
    r = FakeRedis([f"analytics:t1:{i}" for i in range(1200)] + ["outro:x"])
    assert invalidate_pattern(r, "analytics:t1:*") == 1200
    assert r.keys_ == {"outro:x"} and not r.keys_called and r.unlink_sizes == [500, 500, 200]
```

Mantenha o padrão **com prefixo do tenant** (`analytics:<tenant>:*`): `SCAN` com `MATCH` ainda varre o keyspace (mas em fatias, sem bloquear). Requer Redis ≥ 4.0 para `UNLINK` (há fallback para `DELETE`).

### 10.2 PE-04: transformar "não medido" em medido (0,5 dia) ✅

Dois instrumentos, um por tipo de problema:

**(a) N+1 de SQL:** conta as queries com `n` pequeno e grande; se crescem com `n`, há N+1. Testei: a versão agrupada dá `[1, 1]`; a ingênua dá `{10: 11, 100: 101}` e reprova.

```python
import sqlite3
from contextlib import contextmanager

@contextmanager
def contar_queries(conn: sqlite3.Connection):
    """Conta SELECT/INSERT/UPDATE/DELETE executados na conexão durante o bloco."""
    stmts: list[str] = []
    conn.set_trace_callback(lambda s: stmts.append(s) if s.lstrip()[:6].upper() in {"SELECT", "INSERT", "UPDATE", "DELETE"} else None)
    try:
        yield stmts
    finally:
        conn.set_trace_callback(None)

def assert_sem_n_mais_1(fn_factory, tamanhos=(10, 100), tolerancia=2):
    """Roda fn(n) com n pequeno e grande; o nº de queries NÃO pode crescer com n."""
    contagens = []
    for n in tamanhos:
        conn, executar = fn_factory(n)
        with contar_queries(conn) as stmts:
            executar()
        contagens.append(len(stmts))
    assert contagens[1] - contagens[0] <= tolerancia, f"queries crescem com N: {dict(zip(tamanhos, contagens))}"
    return contagens
```

```python
import sqlite3

import pytest

from query_budget import assert_sem_n_mais_1


def _monta(n, ruim):
    conn = sqlite3.connect(":memory:")
    conn.executescript("CREATE TABLE f(id INTEGER PRIMARY KEY); CREATE TABLE r(id INTEGER PRIMARY KEY, fid INT, min INT);")
    conn.executemany("INSERT INTO f(id) VALUES (?)", [(i,) for i in range(n)])
    conn.executemany("INSERT INTO r(fid,min) VALUES (?,?)", [(i % n, 5) for i in range(n * 3)])

    def n_mais_1():
        for (fid,) in conn.execute("SELECT id FROM f").fetchall():
            conn.execute("SELECT sum(min) FROM r WHERE fid=?", (fid,)).fetchone()

    def agrupado():
        conn.execute("SELECT fid, sum(min) FROM r GROUP BY fid").fetchall()

    return conn, (n_mais_1 if ruim else agrupado)


def test_agrupado_nao_cresce_com_n():
    assert assert_sem_n_mais_1(lambda n: _monta(n, False)) == [1, 1]


def test_n_mais_1_e_detectado():
    with pytest.raises(AssertionError):
        assert_sem_n_mais_1(lambda n: _monta(n, True))
```

Para aplicar: monte dados sintéticos com `n=10` e `n=100` funcionários (helpers do próprio projeto), chame o serviço de analytics (`servicos/analytics_anomalias*.py`) e use a conexão de `get_conn()` em `contar_queries` (`set_trace_callback` é método de `sqlite3.Connection`, que o `_LoggingConnection` herda).

**(b) O(n²) em Python** (não aparece como query): perfil do caminho:

```python
import cProfile, pstats
with cProfile.Profile() as pr:
    servico.gerar_anomalias(mes, ano)        # ADAPTAR
pstats.Stats(pr).sort_stats("cumulative").print_stats(15)
```

Só então decida mover agrupamento para `GROUP BY`.

### 10.3 PE-06 / AR-07: expor o número de conexões por thread (1 h) ✅

Hoje não há métrica. Um *gauge* Prometheus (a lib já está em uso, `prometheus-client 0.21.1`) calculado a cada *scrape*. Testei: conta só threads vivas.

```python
"""PE-06: expõe quantas conexões SQLite por thread estão vivas (hoje não há métrica)."""
import threading

from prometheus_client import Gauge

# ADAPTAR: use o dict/lock reais de nucleo/database.py (_thread_local_connections: Thread -> conexão)
_thread_local_connections: dict[threading.Thread, object] = {}
_lock = threading.Lock()


def open_connection_count() -> int:
    with _lock:
        return sum(1 for t in _thread_local_connections if t.is_alive())


SQLITE_CONNECTIONS = Gauge("folha_ponto_sqlite_connections", "Conexões SQLite por thread vivas")
SQLITE_CONNECTIONS.set_function(open_connection_count)      # calculado a cada scrape de /metrics
```

Documente o limite operacional (`WAITRESS_THREADS` + threads de serviço ≈ 8–10) no handoff e crie alerta se passar de ~2× esse valor.

### 10.4 T-06 / T-08: suíte mais rápida sem perder cenário (2–4 h) ⚠️

```python
# conftest.py — T-06: sleep real vira registro de chamada (para testes que só esperam)
import time, pytest

@pytest.fixture
def sem_sleep(monkeypatch):
    chamadas = []
    monkeypatch.setattr(time, "sleep", lambda s: chamadas.append(s))
    return chamadas

# T-08: create_app uma vez por módulo onde não há isolamento de banco entre os casos
@pytest.fixture(scope="module")
def app_modulo():
    from app import create_app
    return create_app({"TESTING": True})
```

Use `sem_sleep` apenas onde o teste espera tempo passar sem verificar concorrência real; para os que verificam comportamento temporal, injete um relógio (como já feito em `test_monitoring_window_deterministic.py`). Alvos: `test_lote14_residuais.py:659,692,701,731`, `test_connection_pool.py:211`, `test_cobertura_extra.py:74`.

---

## 11. Lote G — Manutenibilidade pesada

São refatorações **sem mudança de comportamento**. Regra: primeiro um teste de **caracterização** que prova "nada mudou", depois mover código.

### 11.1 A-08 / PE-01: quebrar `create_app` (700 linhas) (1–2 dias) ✅

Antes de mexer, fotografe o que a função produz: rotas (com métodos e endpoints), blueprints, **ordem** dos `before_request`/`after_request`/`teardown` (a ordem de segurança importa), *error handlers*, extensões, *context processors* e as **chaves** de config (nunca os valores: podem ter segredo). Testei: o snapshot passa em app idêntico e **detecta** inversão na ordem dos hooks.

`tools/snapshot_app.py`:

```python
"""Caracterização do create_app: o que a refatoração NÃO pode mudar (rotas, ordem dos hooks, blueprints, extensões).
Gerar o golden ANTES de refatorar:   python tools/snapshot_app.py app:create_app tests/_app_snapshot.json
Conferir depois (e na CI):           pytest tests/test_app_snapshot.py
"""
from __future__ import annotations

import importlib
import json
import os
import sys


def snapshot(app) -> dict:
    def names(funcs):                                    # ordem importa (ex.: segurança antes de auth)
        return [f"{f.__module__}.{getattr(f, '__qualname__', repr(f))}" for f in funcs]

    return {
        "rules": sorted(f"{r.rule} [{','.join(sorted((r.methods or set()) - {'HEAD', 'OPTIONS'}))}] -> {r.endpoint}"
                        for r in app.url_map.iter_rules()),
        "blueprints": sorted(app.blueprints),
        "before_request": {str(k): names(v) for k, v in sorted(app.before_request_funcs.items(), key=lambda kv: str(kv[0]))},
        "after_request": {str(k): names(v) for k, v in sorted(app.after_request_funcs.items(), key=lambda kv: str(kv[0]))},
        "teardown": {str(k): names(v) for k, v in sorted(app.teardown_request_funcs.items(), key=lambda kv: str(kv[0]))},
        "error_handlers": sorted(f"{k}:{sorted(map(str, v))}" for k, v in app.error_handler_spec.get(None, {}).items()),
        "extensions": sorted(app.extensions),
        "context_processors": {str(k): names(v) for k, v in sorted(app.template_context_processors.items(), key=lambda kv: str(kv[0]))},
        "config_keys": sorted(app.config),               # só as chaves, nunca os valores (podem ter segredo)
    }


def load_app(spec: str):
    sys.path.insert(0, os.getcwd())
    mod, _, attr = spec.partition(":")
    return getattr(importlib.import_module(mod), attr)({"TESTING": True})


if __name__ == "__main__":
    spec, out = sys.argv[1], sys.argv[2]
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(snapshot(load_app(spec)), fh, indent=1, ensure_ascii=False, sort_keys=True)
    print("snapshot gravado em", out)
```

`tests/test_app_snapshot.py`:

```python
import json
from pathlib import Path

from tools.snapshot_app import snapshot            # ADAPTAR o import conforme onde colocar

GOLDEN = Path(__file__).with_name("_app_snapshot.json")


def test_create_app_preserva_comportamento_estrutural(app):    # `app` = fixture create_app({"TESTING": True})
    atual = json.loads(json.dumps(snapshot(app), sort_keys=True))
    esperado = json.loads(GOLDEN.read_text(encoding="utf-8"))
    for chave in esperado:
        assert atual[chave] == esperado[chave], f"mudou: {chave}"
```

Depois, a extração (nomes sugeridos pela Fase 8; mantenha a **ordem de chamada** idêntica à de hoje):

```python
def create_app(test_config=None):
    app = Flask(__name__)
    _configure_app(app, test_config)          # config, secret, cookies
    _configure_security(app)                  # CSRF, headers, rate limit
    _register_error_handlers(app)
    _register_blueprints(app)
    _configure_docs(app)                      # Flasgger/OpenAPI
    _configure_metrics(app)                   # Prometheus
    _register_context_processors(app)
    return app
```

Uma função por vez, um commit por função, `pytest tests/test_app_snapshot.py` em cada um.

### 11.2 Os arquivos gigantes: o achado que faltava (semanas, incremental)

| Arquivo | Linhas | Sugestão |
|---|---:|---|
| `servicos/tablet_piloto_service.py` | 5.691 | pacote `servicos/tablet/` com `sync.py`, `crypto.py`, `nonce_replay.py`, `gps.py`, `apk.py`, `idempotencia.py`; o módulo antigo vira **fachada** que reexporta (nenhum import externo muda) |
| `servicos/analytics_service.py` | ~7.000 | um módulo por dashboard (principal, executivo, gestão, impactos) + `analytics_cache.py` |
| `nucleo/database.py` | 1.886 | separar `conexao.py` (pool/PRAGMAs), `bootstrap.py`, `validacao.py` (caminho/identificador), `logging_conn.py` |
| `nucleo/migrations.py` | 1.246 | um arquivo por migração em `nucleo/migrations/` + runner |

Método *strangler*: mover **um** grupo coeso por PR, reexportar no módulo antigo, testes inalterados. Meça o avanço: `.venv\Scripts\python.exe -m ruff check --select C901 servicos\tablet_piloto_service.py` (complexidade ciclomática). Só faça isto **depois** do Lote A: refatorar 5.700 linhas com testes que aceitam "não é 500" é arriscado.

### 11.3 A-09 / J-05: `LauncherActivity.java` (107 KB) ⚠️

Ordem de extração (cada passo compila e roda no dispositivo antes do próximo):

1. `KioskTrustPolicy` (já pronta, 6.2): lógica pura, testável em JUnit.
2. `KioskNetworkClient`: circuit breaker (`EndpointCircuit`), requests em voo, timeouts: **o melhor candidato a teste unitário** (lógica pura de estado).
3. `KioskUpdateManager` (`PackageInstaller`).
4. `KioskPermissionController`.
5. `KioskNativeBridge` como classe de topo, recebendo as dependências por construtor.

### 11.4 A-07: DDL de bootstrap duplicado com as migrações ✅

Mova o DDL para a migração 001 **só depois** de travar o resultado. Este teste grava o schema normalizado de uma instalação **nova** (tabelas, índices, triggers) e o compara depois da mudança. Testei a normalização: ignora espaços e quebras de linha, e detecta índice extra e constraint diferente.

```python
"""A-07: o schema de uma instalação NOVA não pode mudar quando o DDL de bootstrap for movido para a migração 001.
Gere o golden ANTES de mexer: rode este teste uma vez sem o JSON (ele grava `_schema_golden.json`) e commite.
"""
import json
import re
import sqlite3
from pathlib import Path

GOLDEN = Path(__file__).with_name("_schema_golden.json")


def schema_normalizado(conn: sqlite3.Connection) -> list[list[str]]:
    rows = conn.execute(
        "SELECT type, name, tbl_name, sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY type, name"
    ).fetchall()
    def norm(sql: str) -> str:
        sql = re.sub(r"\s+", " ", sql or "").strip()
        return re.sub(r"\s*([(),])\s*", r"\1", sql)       # ignora espaços em volta de ( ) ,
    return [[t, n, tb, norm(s)] for t, n, tb, s in rows]


def criar_banco_novo(path) -> sqlite3.Connection:
    # ADAPTAR: o caminho completo que uma instalação vazia percorre (init_db + run_migrations)
    from nucleo import database
    database.set_db_path_for_testing(str(path))
    database.init_db()
    return database.get_conn()


def test_schema_de_instalacao_nova_e_estavel(tmp_path):
    atual = schema_normalizado(criar_banco_novo(tmp_path / "novo.db"))
    if not GOLDEN.exists():
        GOLDEN.write_text(json.dumps(atual, indent=1, ensure_ascii=False), encoding="utf-8")
        return
    assert atual == json.loads(GOLDEN.read_text(encoding="utf-8"))
```

### 11.5 P-02 e demais BAIXA de código (backlog)

**P-02 (recálculo redundante):** extraia a função pura do resumo do dia e prove equivalência com a antiga em entradas aleatórias, antes de apagar o código velho:

```python
import random

def test_resumo_novo_equivale_ao_antigo():
    rnd = random.Random(1234)
    for _ in range(10_000):
        entrada = gerar_dia_aleatorio(rnd)                  # ADAPTAR: gerador de dia de ponto
        assert resumo_dia_novo(entrada) == resumo_dia_antigo(entrada)
```

**P-03, P-04, J-03, DB-04, S-03, JS-10, PE-03, T-07:** aceitáveis como estão (documentar). **P-04:** o regex de observação é frágil, mas o XSS já está mitigado (`escape()` antes de `<br/>`): trate quando mexer no módulo.

---

## 12. Roteiro recomendado e critérios de aceite

### 12.1 Ordem (diferente do plano `12` em três pontos)

O plano `12` começa pelos testes (certo) e termina em arquitetura. Eu mudo três coisas: **(1)** as 4 perguntas abertas e o Passo 0 vêm antes de tudo, porque decidem gravidade; **(2)** a **catraca** entra no primeiro dia, antes da conversão dos 144 testes; **(3)** a Fase 4 (JS) e a Fase 6 PowerShell, que ficaram fora do plano, entram nos lotes E e B.

| Etapa | Conteúdo | Pré-requisito | Critério de saída |
|---|---|---|---|
| **0** | Seção 4 (baseline, `pip-audit`, `bandit`, ESLint) + seção 3 (N-01…N-05) | nenhum | baseline arquivado; as 5 perguntas respondidas por escrito; gravidades reclassificadas |
| **1** | 5.1 (catraca) + 8.2-passo 4 (camadas) + 5.3–5.6 (T-02/03/04/05, Ruff) | etapa 0 | suíte verde; catracas na CI; **nenhum teste foi afrouxado** |
| **2** | 6.1 (`/apidocs`), 6.2 (kiosque), 6.3 (TWA) | 1 | teste de docs passa; testes Java passam; kiosque validado em dispositivo |
| **3** | 6.4 (PowerShell), 6.5 (backup), 6.6 (logs), 6.7 (revisão `field_crypto`) | 1 | PSScriptAnalyzer sem *warning* inesperado; backup antigo ainda abre; relatório de `field_crypto` |
| **4** | 7 (sessão, triggers, migrações) | 1 | migração aplicada em **cópia sintética**; `integrity_check` e `foreign_key_check` OK |
| **5** | 9.1–9.3, 9.5–9.7 (frontend/UX/ponto) | 1 e N-01 | axe sem violação 1.3.1/3.3.2; contrato de escape verde; valores de ponto idênticos |
| **6** | 5.2 (converter os 144 `!= 500`, por arquivo) | 1 | baseline da catraca decrescendo a cada commit |
| **7** | 8.1, 8.3–8.7 (conexões, camadas, CSP), 9.2, 9.4, 10 | 1 e 6 (parcial) | detector de `get_db()` zerado; métricas expostas |
| **8** | 11 (refatorações pesadas) | 6 concluída | snapshot/schema *golden* verdes antes e depois |

A etapa 6 roda **em paralelo** às 2–5 (é por arquivo, e a catraca impede regressão). Estimativa total, minha: **3 a 5 semanas de uma pessoa** para as etapas 0–7; a 8 é aberta.

### 12.2 Validação por lote (do plano `12`, com os acréscimos)

- [ ] Teste de regressão específico: vermelho antes, verde depois (os desta seção já vêm com essa intenção)
- [ ] `ruff check` e `python -m compileall` dos arquivos alterados
- [ ] Recorte dos testes afetados + catracas (`test_qualidade_assertions_ratchet`, `test_arquitetura_camadas`, `test_escape_html_ratchet`)
- [ ] Para banco: migração em **cópia sintética**, depois `PRAGMA integrity_check` e `PRAGMA foreign_key_check`
- [ ] Para Android/PowerShell: validação em dispositivo/ambiente de teste (ninguém executou isso na auditoria)
- [ ] Revisão independente por hash (`code-review`), commit, push, PR, **um PR por lote**

### 12.3 Decisões que só você pode tomar

1. **Modo local do kiosque é requisito de produção?** Se sim, `ALLOW_LAN_HTTP=true` com ponte limitada; se não, remova o cleartext. (6.2)
2. **O servidor local tem IP/host fixo?** Define se `networkSecurityConfig` serve ou só o guard em código. (6.2)
3. **`/apidocs` precisa existir em produção?** O mais seguro é só em ambiente de teste (flag). (6.1)
4. **Os backups cifrados existentes precisam ser re-cifrados** ou basta a leitura retrocompatível? (6.5)
5. **Há dado legado inválido** (consulta da 7.2)? Corrigir antes de confiar nos triggers.
6. **Quem valida por segundo modelo** os itens P0/P1 antes de implementar (o `11` §10 recomenda para T-01/T-02/S-01).

### 12.4 Correções a fazer nos próprios documentos da auditoria

- [ ] `11` §3 e §5 e `12` (matriz): **remover DB-02**
- [ ] `00` §6 e `11` §3/§4: totais reais (31 linhas na Seção 3; **72 IDs únicos**; refutados = 4); alinhar "ALTA 2" com a tabela (PE-02)
- [ ] `00` §7, `11` §11, `06` §6: remover `pwsh`/PSScriptAnalyzer da lista de ausentes (restam 6)
- [ ] Resolver as colisões de ID (2.2) e a data da correção da matriz (2.3)
- [ ] `01`/`10`: 233 testes e 23 arquivos em `rotas/`; `03`: lista de migrações (012)
- [ ] `04`: JS-06 de 11 para 14 (ou corrigir a lista); JS-01 de 6 para o número real de `escHtml`
- [ ] `12`: incluir os 43 achados ausentes (Apêndice A, colunas "Lote")

---

## Apêndice A — Catálogo reconciliado (72 achados)

Todos os achados das Fases 2 a 10, com IDs fundidos contados **uma vez**, colisões resolvidas (2.2) e os 4 refutados fora. As contagens abaixo foram **calculadas por script a partir desta tabela**, não digitadas.

| Gravidade | Original (nos relatórios) | Recomendada (2.6) |
|---|---:|---:|
| ALTA | 3 | **2** |
| MÉDIA | 32 | **26** |
| BAIXA | 31 | **37** |
| INFO | 6 | **7** |
| **Total** | **72** | **72** |

Observações de leitura:

- Itens que os relatórios marcam como "BAIXA/INFO" (JS-04, JS-10, JS-12, PS-07) foram contados pela primeira gravidade citada; o número exato de BAIXA × INFO pode variar em 1–3 unidades conforme esse critério.
- **Refutados e fora da tabela:** E2 (Fase 9), DB-02 (Fase 3), JS-03 (Fase 4), A-02 do especialista da Fase 2 (resta P-11).
- Coluna **Lote** = onde o item é tratado neste relatório (`A`…`G` são as seções 5 a 11; `—` = aceitável/sem ação).
- ⬇ = gravidade recomendada menor que a original (justificativa em 2.6; `P-03` é só registro de "aceitável").
- **43 destes 72 não estavam no plano `12`**; os 6 MÉDIA sem plano são JS-01b, JS-11, PS-02, PS-03, PE-04 e T-05.

| ID | Fase | Resumo | Grav. original | Grav. recomendada | Status | Lote |
|---|---|---|---|---|---|---|
| P-01 | 2 | Tolerância (até 10 min) zera extras/faltas sem informar no resultado | MÉDIA | MÉDIA | confirmado (2 modelos) | E |
| P-02 | 2 | Recálculo redundante do resumo do dia em `build_ponto_days` | BAIXA | BAIXA | confirmado | G |
| P-03 | 2 | `import reportlab` inline (lazy-load) | BAIXA | INFO | confirmado; aceitável | — |
| P-04 | 2 | Regex de filtro de observação frágil (XSS já mitigado por `escape()`) | BAIXA | BAIXA | confirmado | G |
| P-05py | 2/7 | Leitura de `last_seen_at` mistura naive/aware (= S-06) | MÉDIA | BAIXA ⬇ | não reproduzido | C |
| P-06 | 2/7 | Superadmin identificado por `username == 'admin'` (= S-05) | MÉDIA | BAIXA ⬇ | confirmado; intencional | D |
| P-07 | 2/3/7 | Redação de params de slow-query por regex (= DB-05 = S-07) | MÉDIA | MÉDIA | confirmado | B |
| P-08/09 | 2 | Ruff em `tests/` (I001, F823, E731) | BAIXA | BAIXA | confirmado | A |
| P-10 | 2 | SQL com `f"{table_prefix}"` (literal fixo; não explorável) | BAIXA | BAIXA | confirmado | D |
| P-11 | 2 | Migração futura com efeito não transacional quebraria o retry | BAIXA | BAIXA | ressalva | D |
| DB-01 | 3 | Sem `CHECK` em valores numéricos (valor_hora, salário, carga) | MÉDIA | MÉDIA | confirmado (2 modelos) | C |
| DB-03 | 3 | `set_db_path_for_testing(validate=False)` sem gate de teste | BAIXA | BAIXA | confirmado | D |
| DB-04 | 3 | `executescript` loga truncado | INFO | INFO | confirmado | — |
| DB-06 | 3/7 | Chave de backup não-Fernet = SHA-256 sem salt/KDF (= S-09) | MÉDIA | MÉDIA | confirmado (2 modelos) | B |
| JS-01 | 4/10 | `escHtml` duplicado (6 na Fase 4, 8 na Fase 10) com 2 semânticas (= A-05) | MÉDIA | MÉDIA | inspecionado; ver N-01 | E |
| JS-01b | 4 | `trabalho.js:4`: fallback sem escape se `escHtml` não carregou | MÉDIA | MÉDIA | inspecionado | E |
| JS-02 | 4 | `previousFocus` nulo em overlays | BAIXA | BAIXA | não confirmado | G |
| JS-04 | 4 | Dependência implícita de ordem de carga (`escHtml` global) | BAIXA | BAIXA | inspecionado | E |
| JS-05 | 4 | Muitos `addEventListener` sem teardown no quiosque | MÉDIA | BAIXA ⬇ | não reproduzido | E |
| JS-06 | 4 | `setInterval` sem `clearInterval` (relatório: 11; lista dá 14) | MÉDIA | BAIXA ⬇ | não reproduzido | E |
| JS-07 | 4 | `console.log` com payloads de API | BAIXA | BAIXA | inspecionado | E |
| JS-08 | 4 | `MutationObserver` sem `disconnect` | MÉDIA | BAIXA ⬇ | não reproduzido | E |
| JS-09 | 4 | `fetch` direto sem `response.ok` | BAIXA | BAIXA | inspecionado | E |
| JS-10 | 4 | Listeners globais com `scroll` sem throttle | INFO | INFO | inspecionado | — |
| JS-11 | 4 | Só 1 de 24 POSTs do quiosque envia credencial de dispositivo | MÉDIA | MÉDIA | não confirmado → ver N-02 | E |
| JS-12 | 4 | `window.__nativeFetch` expõe fetch sem CSRF | BAIXA | BAIXA | inspecionado | E |
| JS-13 | 4 | Timeout de 20 s aborta sync longa do quiosque; toast offline | BAIXA | BAIXA | inspecionado | E |
| UX-01 | 5 | ~25 campos só com `placeholder` (sem label/aria-label) | MÉDIA | MÉDIA | inspecionado | E |
| UX-02 | 5 | `<label>` sem `for` em `analytics/gestao.html` | MÉDIA | MÉDIA | inspecionado | E |
| UX-03 | 5 | Checkboxes sem `aria-label` em `gestao_avancada.html` | MÉDIA | MÉDIA | inspecionado | E |
| UX-04 | 5 | CPF/CNPJ sem `inputmode`/`autocomplete` | BAIXA | BAIXA | inspecionado | E |
| UX-11 | 5 | `tablet_ponto.html` precisa de teste em navegador real | INFO | INFO | pendente | E |
| J-01 | 6/7 | Kiosque: `MIXED_CONTENT_ALWAYS_ALLOW` + cleartext + ponte nativa confiável sobre HTTP (= S-08) | ALTA | ALTA | inspecionado; ver N-05 | B |
| J-02 | 6 | TWA do portal com `allowBackup="true"` | MÉDIA | BAIXA ⬇ | inspecionado | B |
| J-03 | 6 | `DelegationService` exportado por flag | BAIXA | BAIXA | inspecionado | — |
| J-04 | 6 | URL/host default são placeholders | BAIXA | BAIXA | inspecionado | G |
| J-05 | 6/10 | `LauncherActivity.java` com ~107 KB (= A-09) | MÉDIA | MÉDIA | inspecionado | G |
| P-05ps | 6 | Downloads em PS sem verificação de SHA-256 | MÉDIA | MÉDIA | inspecionado | B |
| P-06ps | 6 | `Stop-Service -Force` sem tratar dependentes | BAIXA | BAIXA | inspecionado | B |
| P-07ps | 6 | `Remove-Item -Recurse -Force` sem validar raiz temporária | BAIXA | BAIXA | inspecionado | B |
| P-08ps | 6 | `$ErrorActionPreference` inconsistente (localizado em PS-03) | BAIXA | BAIXA | inspecionado | B |
| P-09ps | 6 | Elevação (UAC) não declarada nos scripts | INFO | INFO | inspecionado | B |
| PS-01 | 6 | `$CredentialFile` tipado `[string]` (regra PSAvoidUsingPlainTextForPassword) | MÉDIA | BAIXA ⬇ | provável falso positivo | B |
| PS-02 | 6 | 6 funções destrutivas sem `ShouldProcess` | MÉDIA | MÉDIA | linter | B |
| PS-03 | 6 | 2 blocos `catch {}` vazios | MÉDIA | MÉDIA | linter | B |
| PS-04 | 6 | Parâmetros declarados e não usados | BAIXA | BAIXA | linter | B |
| PS-05 | 6 | 4 `.ps1` sem BOM UTF-8 | BAIXA | BAIXA | linter | B |
| PS-06 | 6 | `Write-Host` em ~90 pontos | BAIXA | BAIXA | linter | B |
| PS-07 | 6 | Verbos não aprovados / substantivos plurais | BAIXA | BAIXA | linter | B |
| S-01 | 7 | `/apidocs` recebe `script-src 'unsafe-inline'` | MÉDIA | MÉDIA | inspecionado; ALTA se pública | B |
| S-02 | 7 | `style-src-attr 'unsafe-inline'` irrestrito | BAIXA | BAIXA | inspecionado | D |
| S-03 | 7 | `wasm-unsafe-eval` só em `/tablet/ponto` (necessário p/ ONNX) | INFO | INFO | aceitável | — |
| S-04 | 7 | `frame-src` amplo para Google | BAIXA | BAIXA | inspecionado | D |
| PE-02 | 8 | `KEYS` do Redis em `invalidate_pattern` (Redis desabilitado por padrão) | ALTA | MÉDIA ⬇ | inspecionado; latente | F |
| PE-03 | 8 | `_local_delete_pattern` O(n) | BAIXA | BAIXA | aceitável com limite 256 | — |
| PE-04 | 8 | Processamento O(n²)/N+1 em analytics | MÉDIA | MÉDIA | não medido | F |
| PE-05 | 8/10 | JS do quiosque duplicado (`context1` vs `_v26`) (= A-06) | MÉDIA | MÉDIA | inspecionado; qual é usado? | E |
| PE-06 | 8/10 | Uma conexão SQLite por thread, sem limite/métrica (= AR-07) | MÉDIA | MÉDIA | inspecionado | F |
| A-08 | 8/10 | `create_app` com ~700 linhas (= PE-01) | MÉDIA | MÉDIA | inspecionado | G |
| T-01 | 9 | 144 × `assert status_code != 500` em ~25 arquivos | ALTA | ALTA | inspecionado | A |
| T-02 | 9 | 21 tautologias `assert f() in (True, False)` | MÉDIA | MÉDIA | inspecionado | A |
| T-03 | 9 | `_chamar()` engole `AssertionError/NameError/TypeError` | MÉDIA | MÉDIA | inspecionado | A |
| T-04 | 9 | `sid_real()` devolve `""` em falha | MÉDIA | MÉDIA | inspecionado | A |
| T-05 | 9 | Sessão Flask montada sem `sid` real nos helpers | MÉDIA | MÉDIA | inspecionado | A |
| T-06 | 9 | `time.sleep` real em testes | BAIXA | BAIXA | inspecionado | F |
| T-07 | 9 | `# pragma: no cover` documentados | INFO | INFO | aceitável | — |
| T-08 | 9 | `create_app` recriado por teste | BAIXA | BAIXA | inspecionado | F |
| A-02arq | 10 | `modelos/assinatura_model.py` importa `servicos` (inversão) | MÉDIA | MÉDIA | inspecionado | D |
| A-03 | 10 | 5 serviços dependem de Flask (`security_monitor` importa a classe) | BAIXA | BAIXA | inspecionado | D |
| A-04 | 10 | Duas APIs de conexão: `get_conn` × `get_db` | MÉDIA | MÉDIA | inspecionado | D |
| A-07 | 10 | DDL de bootstrap duplicado com as migrações | BAIXA | BAIXA | inspecionado | G |
| AR-08 | 10 | Estado global de caminho de banco mutável | BAIXA | BAIXA | inspecionado | D |

### Itens novos levantados nesta revisão (não estavam em nenhum relatório)

| ID | Item | Seção |
|---|---|---|
| N-01 | `escHtml` por `textContent → innerHTML` não escapa aspas: provável XSS de atributo, **a confirmar** com o scanner | 3, 9.1 |
| N-02 | Rotas isentas de CSRF do quiosque: confirmar que nenhuma aceita cookie como credencial | 3, 9.5 |
| N-03 | Migração 012 ausente da lista (22 listadas × 23 declaradas); verificar `executescript` nas migrações | 3, 7.3 |
| N-04 | Nome real da rota de documentação (`/apidocs` × `/api/docs`) e se a exceção de CSP se aplica | 3, 6.1 |
| N-05 | A ponte nativa do kiosque pode confiar em origem HTTP (o risco real de J-01) | 3, 6.2 |
| N-06 | `DB-01` com `CHECK` exige recriar tabela com FKs `CASCADE` e `PRAGMA foreign_keys` não vale em `SAVEPOINT`: usar triggers | 7.2 |
| N-07 | `executescript()` faz `COMMIT` implícito e fura o `SAVEPOINT` do runner de migrações | 7.2, 7.3 |
| N-08 | `network-security-config` não aceita CIDR: a restrição "à faixa local" do relatório 06 precisa ser feita em código | 6.2 |
| N-09 | `JS` com `no-store`: o quiosque rebaixa ~160 KB a cada carga; URL versionada + cache imutável | 9.2 |
| N-10 | Sem decomposição planejada dos arquivos gigantes (`tablet_piloto_service` 5.691 L, `analytics_service` ~7.000 L) | 11.2 |
| N-11 | Sem CI de segurança (`pip-audit`, `bandit`), de JS (ESLint) e de PowerShell (PSScriptAnalyzer) | Apêndice B |
| N-12 | Os relatórios 00, 06 e 11 estão desatualizados quanto a `pwsh`/PSScriptAnalyzer | 2.4 |

---

## Apêndice B — CI sugerido ⚠️ (não executado)

Acrescente jobs ao `ci.yml` existente (que já roda Ruff, a suíte sintética e o portão de cobertura). `pip-audit` e `bandit` vão falhar na primeira vez se houver achados reais: comece com `continue-on-error: true`, triar, e só então torne obrigatório.

```yaml
# .github/workflows/qualidade-seguranca.yml   (ADAPTAR caminhos e versões)
name: qualidade-seguranca
on: [push, pull_request]

jobs:
  python-seguranca:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: '3.12' }
      - run: pip install -r requirements.txt -r requirements-dev.txt pip-audit bandit
      - name: CVEs de dependências
        run: pip-audit -r requirements.txt
        continue-on-error: true            # tornar obrigatório depois da triagem
      - name: SAST (severidade média ou maior)
        run: bandit -r app.py nucleo modelos servicos rotas -ll
        continue-on-error: true
      - name: Conexões sem with (depois de zerar, 8.1)
        run: python tools/find_unmanaged_get_db.py
        continue-on-error: true

  js:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-node@v4
        with: { node-version: '22' }
      - run: npm ci                          # exige package-lock.json versionado
      - run: npx eslint static/js
      - run: node --test static/js/tests/    # contrato do escape HTML (9.1)

  powershell:
    runs-on: windows-latest
    steps:
      - uses: actions/checkout@v4
      - shell: pwsh
        run: |
          Install-Module PSScriptAnalyzer -Force -Scope CurrentUser
          Invoke-ScriptAnalyzer -Path scripts/windows -Recurse -Settings ./PSScriptAnalyzerSettings.psd1 -EnableExit
```

As catracas (`test_qualidade_assertions_ratchet`, `test_arquitetura_camadas`, `test_escape_html_ratchet`, `test_app_snapshot`, `test_schema_golden`) já entram na suíte `pytest` existente: não precisam de job próprio.

---

*Fim do relatório. Código testado: Python 3.12 · Flask 3.1.3 · Flask-WTF 1.3.0 · cryptography 50.0.2 · Flasgger 0.9.7.1 · prometheus-client 0.21.1 · Node 22 + jsdom + ESLint 9 · OpenJDK 17. Não executado: PowerShell, Android/Gradle, navegador (Playwright) e a integração com o código real do repositório.*
