from pathlib import Path
from tools.check_form_labels import check

BASELINE = 25   # ADAPTAR: rode e fixe o número de hoje


def test_campos_com_nome_acessivel():
    problemas = [m for f in sorted(Path("templates").rglob("*.html")) for m in check(f)]
    assert len(problemas) <= BASELINE, "\n".join(problemas)