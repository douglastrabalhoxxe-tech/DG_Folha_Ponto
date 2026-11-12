"""Extrai JavaScript inline sem expressoes Jinja para static/js/pages.

Blocos com contexto Jinja ficam intocados para migracao explicita por data-*.
O comando e idempotente e pode ser usado pela auditoria da Fase 7.
"""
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


def _asset_name(path: Path, block_index: int) -> str:
    relative = path.relative_to(TEMPLATES).with_suffix("")
    base = "__".join(relative.parts)
    return f"{base}.js" if block_index == 1 else f"{base}__block{block_index}.js"


def extract() -> tuple[int, int]:
    PAGES.mkdir(parents=True, exist_ok=True)
    extracted_blocks = 0
    changed_files = 0
    for template_path in sorted(TEMPLATES.rglob("*.html")):
        source = template_path.read_text(encoding="utf-8")
        block_index = 0

        def replace(match: re.Match[str]) -> str:
            nonlocal block_index, extracted_blocks
            body = match.group("body")
            if "{{" in body or "{%" in body:
                return match.group(0)
            block_index += 1
            extracted_blocks += 1
            asset = _asset_name(template_path, block_index)
            (PAGES / asset).write_text(body.strip().rstrip() + "\n", encoding="utf-8")
            indent = match.group("indent")
            return (
                f"{indent}<script src=\"{{{{ url_for('static', filename='js/pages/{asset}') }}}}"
                f"?v={{{{ static_asset_version('js/pages/{asset}') }}}}\"></script>"
            )

        updated = INLINE_SCRIPT.sub(replace, source)
        if not block_index:
            continue
        template_path.write_text(updated, encoding="utf-8")
        changed_files += 1
    return changed_files, extracted_blocks


if __name__ == "__main__":
    files, blocks = extract()
    print(f"templates atualizados: {files}; blocos extraidos: {blocks}")
