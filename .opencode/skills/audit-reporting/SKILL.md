---
name: audit-reporting
description: Consolida achados da auditoria DG Folha Ponto em relatórios rastreáveis, com severidade, evidências, validação por segundo modelo e plano de correção; use nas fases 11 e 12.
---

# Relatórios de Auditoria — DG Folha Ponto

## Objetivo
Consolidar descobertas sem duplicação, sem perda de evidência e sem expor
segredos ou dados pessoais, separando implementado, inspecionado e testado.

## Estrutura obrigatória
- `AUDITORIA/00_RESUMO_EXECUTIVO.md` — estado geral, principais problemas,
  riscos, pontos positivos e recomendações prioritárias.
- `AUDITORIA/01_MAPEAMENTO.md` … `10_AUDITORIA_ARQUITETURA.md` — relatórios por
  fase, com metodologia, escopo, achados e limitações.
- `AUDITORIA/11_RELATORIO_FINAL.md` — consolidação (seções 1–9 do plano).
- `AUDITORIA/12_PLANO_DE_CORRECOES.md` — prioridade, dependências, risco,
  esforço, critérios de aceite e validação.
- `AUDITORIA/SKILLS_INVENTARIO.md` — skills, origem, instalação, validação.
- `AUDITORIA/evidencias/` — imagens, SQL, resultados de teste e métricas.

## Formato de achado
`ID | Categoria | Arquivo:linha | Descrição | Evidência | Gravidade | Impacto |
Recomendação | Esforço | Confiança | Status (inspecionado/reproduzido/testado)`.

## Procedimento
1. Reúna achados por fase; remova duplicatas mantendo o ID mais antigo e
   referências cruzadas.
2. Calibre severidade: CRÍTICA (segurança/dados/parada), ALTA (falha funcional),
   MÉDIA (estabilidade/qualidade), BAIXA (melhoria).
3. Verifique cada achado contra o código atual; não reporte como aberto o que já
   foi corrigido — registre "corrigido, validar" quando aplicável.
4. Registre a validação por segundo modelo (modelo, data, o que confirmou/refutou).
5. Inclua limitações: ferramentas ausentes, escopo não coberto, dados sintéticos.
6. No plano de correção, ordene por risco × dependência × esforço e defina
   critérios de aceite verificáveis (teste, comando, métrica).
7. Nunca inclua valores de segredos, tokens, chaves, senhas, PII ou fotos.

## Regras
- Não declarar 100% de cobertura ou ausência de risco sem medição.
- Não esconder lacunas com "fora de escopo" sem justificativa.
- Toda recomendação deve citar arquivo e efeito esperado.
- Correções só começam após aprovação explícita do relatório (Fase 12).
