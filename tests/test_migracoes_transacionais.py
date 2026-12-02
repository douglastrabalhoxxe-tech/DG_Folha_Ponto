"""P-11: migrações precisam ser 100% transacionais (SAVEPOINT + retry só é seguro assim)."""
import ast
import re
from pathlib import Path

ARQ = Path(__file__).resolve().parents[1] / "nucleo" / "migrations.py"


def _find_executescript_calls(source: str) -> list[tuple[int, str]]:
    """Encontra chamadas reais a .executescript() ignorando comentários e strings."""
    tree = ast.parse(source, filename=str(ARQ))
    calls = []
    for node in ast.walk(tree):
        # Verifica se não é o método _execute_script (próprio do projeto)
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "executescript"
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id != "_execute_script"
        ):
            calls.append((node.lineno, ast.get_source_segment(source, node) or ""))
    return calls


def test_migracoes_sem_efeito_nao_transacional():
    source = ARQ.read_text(encoding="utf-8")
    achados = []

    # 1) .executescript() real (não _execute_script)
    for line, code in _find_executescript_calls(source):
        achados.append((line, code))

    # 2) ATTACH DATABASE, VACUUM, PRAGMA de modo (fora de comentários/strings)
    linhas = source.splitlines()
    in_multiline_string = False
    for i, line in enumerate(linhas, 1):
        stripped = line.strip()
        # Ignora comentários
        if stripped.startswith("#"):
            continue
        # Detecta strings multilinha simples
        if '"""' in stripped or "'''" in stripped:
            in_multiline_string = not in_multiline_string
        if in_multiline_string and not (stripped.endswith('"""') or stripped.endswith("'''")):
            continue
        # Verifica padrões proibidos
        if re.search(r"\b(ATTACH\s+DATABASE|VACUUM|PRAGMA\s+(?:journal_mode|foreign_keys|synchronous)\s*=)", stripped, re.I):
            achados.append((i, stripped))

    assert not achados, (
        "executescript() faz COMMIT implícito (quebra o SAVEPOINT); ATTACH/VACUUM/PRAGMA de modo não são "
        "desfeitos por ROLLBACK:\n" + "\n".join(f"  linha {i}: {trecho}" for i, trecho in achados)
    )
