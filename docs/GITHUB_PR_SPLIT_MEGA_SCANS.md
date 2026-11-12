# [PR] Dividir mega-varreduras em varreduras por área (B)

> Branch: `feature/split-mega-scans` → `main`
> Depende: PR-A (marcador `slow`) aprovada/merged

## O quê

Os testes `test_todas_views_registradas` e `test_views_por_rota_do_mapa`
e `test_todas_rotas_publicas_com_sessao_real` varrem o mapa inteiro de
rotas e sessão real. São ~370s juntos. Dividir em varreduras menores por área
(portal, admin, API, públicas, estático) preservando cobertura e reduzindo
efeito tudo-ou-nada.

## Por quê

- falha isolada em uma área não impede diagnóstico das demais
- cada subárea testa sob um subconjunto de papéis/permissões coerente
- abre caminho para futura paralelização por área sem xdist agora

## Validação

- recortes por área devem ficar verdes
- global v20 completa verde
- medir `slowest 30` para confirmar que nenhum teste isolado passa de 60s por área

## Riscos

- retrabalho em testes que contam chamadas/ordem global pode quebrar
- corrigir o teste com o erro apontado; nunca afrouxar asserts
