"""Migração 012 (N-03). Se a ausência for intencional, fixe a lista no teste."""
# Se a ausência for intencional, fixe a lista no teste:
# 012 permanece intencionalmente ausente; 24 é numeric_guards (Lote C2).
VERSOES_ESPERADAS = [*range(1, 12), *range(13, 35), 36]


def test_versoes_de_migracao_sao_as_esperadas():
    from nucleo import migrations
    assert sorted(m.version for m in migrations.MIGRATIONS) == VERSOES_ESPERADAS   # ADAPTAR nomes