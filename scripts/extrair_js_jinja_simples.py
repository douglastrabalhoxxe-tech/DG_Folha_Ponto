"""Extrai blocos JS com expressoes Jinja simples usando contexto HTML JSON."""
from __future__ import annotations

import re
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = ROOT / "templates"
PAGES = ROOT / "static" / "js" / "pages"
INLINE_SCRIPT = re.compile(
    r"(?P<indent>^[ \t]*)<script(?![^>]*\bsrc=)[^>]*>(?P<body>.*?)</script>",
    re.IGNORECASE | re.MULTILINE | re.DOTALL,
)
TOKEN = re.compile(
    r"(?P<quote>['\"])\s*(?P<quoted>{{.*?}})\s*(?P=quote)|(?P<bare>{{.*?}})",
    re.DOTALL,
)
EMBEDDED_IN_STRING = re.compile(
    r"(?P<quote>['\"`])(?:(?!(?P=quote)).)*{{.*?}}(?:(?!(?P=quote)).)*(?P=quote)",
    re.DOTALL,
)


def _base_name(path: Path) -> str:
    return "__".join(path.relative_to(TEMPLATES).with_suffix("").parts)


def _context_identifiers(asset_name: str) -> tuple[str, str]:
    safe_name = re.sub(r"\W", "_", Path(asset_name).stem)
    return f"__page_context_{safe_name}", f"__context_value_{safe_name}"


def _json_expression(token: str) -> str:
    inner = token[2:-2].strip()
    if re.search(r"\|\s*tojson\b", inner) or re.match(
        r"^['\"]true['\"]\s+if\s+.*\s+else\s+['\"]false['\"]$",
        inner,
        re.DOTALL,
    ):
        return "{{ (" + inner + ")|forceescape }}"
    return "{{ ((" + inner + ")|tojson)|forceescape }}"


def extract() -> tuple[int, int]:
    PAGES.mkdir(parents=True, exist_ok=True)
    changed = blocks = 0
    for path in sorted(TEMPLATES.rglob("*.html")):
        source = path.read_text(encoding="utf-8")
        block_index = 0

        def replace(match: re.Match[str]) -> str:
            nonlocal block_index, blocks
            body = match.group("body")
            if "{{" not in body or "{%" in body:
                return match.group(0)
            # Interpolacoes dentro de textos/URLs exigem migracao manual para
            # template literals; a extracao automatica so aceita valores inteiros.
            if EMBEDDED_IN_STRING.search(body):
                return match.group(0)
            expressions: list[str] = []

            def token_replace(token_match: re.Match[str]) -> str:
                token = token_match.group("quoted") or token_match.group("bare")
                index = len(expressions)
                expressions.append(_json_expression(token))
                return f"__ctx({index})"

            external = TOKEN.sub(token_replace, body).strip()
            if "{{" in external or not expressions:
                return match.group(0)
            block_index += 1
            blocks += 1
            name = f"{_base_name(path)}__context{block_index}.js"
            context_id = f"js-context-{_base_name(path)}-{block_index}"
            page_context, context_value = _context_identifiers(name)
            external = re.sub(r"\b__ctx\b", context_value, external)
            prefix = (
                f"const {page_context} = JSON.parse(document.getElementById('{context_id}').dataset.values);\n"
                f"const {context_value} = (index) => {page_context}[index];\n\n"
            )
            (PAGES / name).write_text(prefix + external + "\n", encoding="utf-8")
            values = ",".join(expressions)
            indent = match.group("indent")
            return (
                f'{indent}<div hidden id="{context_id}" data-values="[{values}]"></div>\n'
                f'{indent}<script src="{{{{ url_for(\'static\', filename=\'js/pages/{name}\') }}}}'
                f'?v={{{{ static_asset_version(\'js/pages/{name}\') }}}}"></script>'
            )

        updated = INLINE_SCRIPT.sub(replace, source)
        if updated != source:
            path.write_text(updated, encoding="utf-8")
            changed += 1
    return changed, blocks


def normalize_context_assets() -> int:
    """Remove nomes globais repetidos dos assets gerados por versoes antigas."""
    old_header = re.compile(
        r"^const __pageContext = (?P<expression>.*?);\n"
        r"const __ctx = \(index\) => __pageContext\[index\];\n\n",
    )
    changed = 0
    for path in sorted(PAGES.glob("*__context*.js")):
        source = path.read_text(encoding="utf-8")
        match = old_header.match(source)
        if not match:
            continue
        page_context, context_value = _context_identifiers(path.name)
        body = old_header.sub(
            f"const {page_context} = {match.group('expression')};\n"
            f"const {context_value} = (index) => {page_context}[index];\n\n",
            source,
            count=1,
        )
        body = re.sub(r"\b__ctx\b", context_value, body)
        path.write_text(body, encoding="utf-8")
        changed += 1
    return changed


if __name__ == "__main__":
    files, blocks = extract()
    normalized = normalize_context_assets()
    print(
        f"templates atualizados: {files}; blocos extraidos: {blocks}; "
        f"assets normalizados: {normalized}"
    )
