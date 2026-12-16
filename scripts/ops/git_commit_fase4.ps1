# Script para commitar a Fase 4 - JavaScript
# Uso: pwsh -File scripts\ops\git_commit_fase4.ps1

$git = "C:\Program Files\Git\bin\git.exe"
$commitMsg = @"
audit: fase 4 concluida - auditoria JavaScript com evidencias de CSRF

- EscHtml duplicado: 6 implementacoes + FolhaDomSafe.htmlEscape unico
- CSRF: 121 metodos de escrita, 92 protegidos, 29 cobertos pelo patch global robustFetch
- JS-01 (MEDIA): inconsistencia de escape - consolidar em FolhaDomSafe
- JS-03 REFUTADO: fetch de escrita sem CSRF - patch global garante X-CSRFToken
- JS-05: 35/29 listeners no tablet_ponto sem remocao
- JS-06: 11 setInterval sem clearInterval em 8 arquivos
- JS-08: MutationObserver sem disconnect no bootTableEnhancer
- JS-12: nativeFetch exposto como superficie de bypass
- Arte fato js_csrf_verificacao.json com contagem reproduzivel
- Handoff de continuacao atualizado
"@

Write-Host "=== STATUS ATUAL ===" 
& $git status --short

Write-Host "`n=== COMMIT ==="
& $git add `
    AUDITORIA/04_AUDITORIA_JAVASCRIPT.md `
    AUDITORIA/evidencias/resultados_testes/verify_js_csrf.py `
    AUDITORIA/evidencias/resultados_testes/classify_js_csrf_candidates.py `
    AUDITORIA/evidencias/resultados_testes/js_csrf_verificacao.json `
    docs/arquivo/2026-11/HANDOFF_AUDITORIA_2026-11-28_FASE_2_THROUGH_11.md

& $git commit -m $commitMsg

Write-Host "`n=== LOG RECENTE ==="
& $git log --oneline -3