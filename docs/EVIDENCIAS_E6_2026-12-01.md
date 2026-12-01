# Evidência — Lote E6: ESLint 9 no frontend e portão de zero erros

**Data:** 2026-12-01  
**Achado:** lacuna “sem lint JS” (§9.6).  
**Escopo:** configuração flat do ESLint, dependências pinadas, scripts e CI.

## 1. Infraestrutura

- `package.json` / `package-lock.json` com `private: true`, `eslint@9.39.5` e
  `globals@17.15.0` exatos.
- `npm run lint:js`: análise completa, com warnings visíveis.
- `npm run lint:js:errors`: portão de erros (`eslint static/js --quiet`).
- `eslint.config.js`: scripts clássicos de navegador, ECMAScript 2022, vendor
  ignorado; regras `no-undef`, `no-implied-eval`, `no-eval`, `no-new-func`,
  `no-script-url`, `no-redeclare`, `no-console` e proibição de
  `window.__nativeFetch`.

`npm ci` foi executado com sucesso a partir do lockfile: 87 pacotes, **0
vulnerabilidades** reportadas pelo npm. O aviso de depreciação do ESLint 9 foi
registrado; a versão segue a exigida pelo plano.

## 2. Medição inicial e correção da configuração

Primeira execução: **134 erros e 107 warnings**. Todos os erros eram `no-undef`
e se concentravam em 10 nomes:

| Nome | Ocorrências | Origem verificada |
|---|---:|---|
| `appReadJson` | 54 | `app-core.js` |
| `showConfirm` | 39 | `app-core.js` |
| `bootstrap` | 16 | vendor Bootstrap carregado pelo layout |
| `showPrompt` | 7 | `app-core.js` |
| `loadChartJs` | 6 | `app-core.js` |
| `construirUrlAnalytics` | 4 | `analytics___filtros_avancados.js` |
| `appEmptyState` | 4 | `layout__main.js` |
| `appFetch` | 1 | `app-core.js` |
| `editFunc` / `editVale` | 2 | `window.editFunc` / `window.editVale` |
| `FaceDetector` | 1 | API de navegador, usada com feature detection |

Essas globais foram declaradas explicitamente, com comentários de origem. Nenhuma
regra foi desligada e nenhum diretório `pages/**` foi excluído da análise.

## 3. Resultado final

```text
✖ 107 problems (0 errors, 107 warnings)
```

- **0 erros** em todo `static/js`.
- 106 warnings `no-unused-vars` (muitos são funções chamadas por templates ou
  `data-app-action` e exigem revisão antes de qualquer remoção).
- 1 warning `eqeqeq` em `usuarios.js`.

Os warnings continuam visíveis em `npm run lint:js`; não foram ocultados por
`--max-warnings=0`, mudança de severidade ou exclusões. O portão desta etapa é o
prometido pelo plano: **zero erros**.

## 4. CI e contratos

Novo job `JavaScript (ESLint)` em `.github/workflows/ci.yml`:

1. `actions/setup-node@v4` com Node 22 e cache npm;
2. `npm ci`;
3. `npm run lint:js:errors`.

`tests/test_e6_eslint_contract_20261201.py` impede, por contrato:

- versões flutuantes das dependências;
- remoção dos scripts ou do lockfile;
- desligar `no-undef` e demais regras de erro;
- excluir `static/js/pages/**` para obter sucesso;
- retirar a proibição de `__nativeFetch`;
- usar `--max-warnings=0` em qualquer comando `run:` da CI.

## 5. Execução e controle negativo

- `npm ci`: sucesso.
- `npm run lint:js:errors`: exit **0**.
- `npm run lint:js`: **0 erros / 107 warnings**.
- Controle negativo real: criado temporariamente
  `pages/__e6_negative_control.js` com `globalInexistenteE6();` → **1 error
  `no-undef`**, exit 1; arquivo removido.
- Testes E6 + frontend + CSP: **20 passed em 2,68 s**.
- Ruff/compileall do teste e `node --check eslint.config.js`: limpos.
- `.github/workflows/ci.yml` parseado com `yaml.safe_load`: **YAML OK**.

## 6. Limites

- A execução remota do novo job será medida pela CI do PR/merge; este documento
  prova a execução local e a configuração, não antecipa um run remoto.
- Os 107 warnings permanecem como dívida para revisão posterior, não como erros
  silenciados.
- Não houve suíte global Python nem acesso a dados/serviços operacionais.
