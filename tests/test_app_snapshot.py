import json
from pathlib import Path

from tools.snapshot_app import snapshot            # ADAPTAR o import conforme onde colocar

GOLDEN = Path(__file__).with_name("_app_snapshot.json")


def test_create_app_preserva_comportamento_estrutural(app):    # `app` = fixture create_app({"TESTING": True})
    atual = json.loads(json.dumps(snapshot(app), sort_keys=True))
    esperado = json.loads(GOLDEN.read_text(encoding="utf-8"))
    for chave in esperado:
        assert atual[chave] == esperado[chave], f"mudou: {chave}"