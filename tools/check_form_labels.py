"""Detecta campos sem nome acessível e ``label for`` sem destino.

Tolerante a Jinja (``{{ }}``/``{% %}``) e somente leitura.
Uso: ``python tools/check_form_labels.py templates``.
"""

from __future__ import annotations

import sys
from html.parser import HTMLParser
from pathlib import Path

CHECK_TYPES_SKIP = {"hidden", "submit", "button", "reset", "image"}
NAMING_ATTRS = ("aria-label", "aria-labelledby", "title")


class FormLabelParser(HTMLParser):
    """Coleta controles, labels e IDs sem tentar interpretar expressões Jinja."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.fields: list[dict[str, object]] = []
        self.ids: set[str] = set()
        self.label_for: set[str] = set()
        self.label_open = 0
        self.labels_for_lines: list[tuple[str, int]] = []

    def handle_starttag(
        self, tag: str, attrs: list[tuple[str, str | None]]
    ) -> None:
        attributes = {key: (value or "") for key, value in attrs}
        line = self.getpos()[0]
        element_id = attributes.get("id", "")
        if element_id:
            # Labels também podem apontar para outros elementos labelable, como
            # button/output. Restringir os destinos a input/select/textarea
            # produziria falso positivo.
            self.ids.add(element_id)
        if tag == "label":
            self.label_open += 1
            target = attributes.get("for")
            if target:
                self.label_for.add(target)
                self.labels_for_lines.append((target, line))
        if tag not in {"input", "select", "textarea"}:
            return
        if (
            tag == "input"
            and attributes.get("type", "text").lower() in CHECK_TYPES_SKIP
        ):
            return
        if (
            attributes.get("aria-hidden", "").lower() == "true"
            and attributes.get("tabindex") == "-1"
        ):
            # Controle técnico fora da árvore de acessibilidade e da ordem de
            # foco (ex.: username para gerenciador de senhas). Um elemento só
            # aria-hidden, mas ainda focável, continua sendo verificado.
            return
        self.fields.append(
            {
                "tag": tag,
                "id": element_id,
                "line": line,
                "named": any(attributes.get(key) for key in NAMING_ATTRS),
                "nested": self.label_open > 0,
                "placeholder": bool(attributes.get("placeholder")),
            }
        )

    def handle_endtag(self, tag: str) -> None:
        if tag == "label" and self.label_open:
            self.label_open -= 1


def check(path: Path) -> list[str]:
    """Retorna problemas de nome acessível encontrados em um template."""

    parser = FormLabelParser()
    parser.feed(path.read_text(encoding="utf-8", errors="replace"))
    problems: list[str] = []
    for field in parser.fields:
        field_id = str(field["id"])
        named = bool(
            field["named"]
            or field["nested"]
            or (field_id and field_id in parser.label_for)
        )
        if named:
            continue
        id_suffix = f" id={field_id}" if field_id else ""
        placeholder_suffix = " (só placeholder)" if field["placeholder"] else ""
        problems.append(
            f"{path}:{field['line']}: <{field['tag']}{id_suffix}> "
            f"sem label/aria-label{placeholder_suffix}"
        )
    for target, line in parser.labels_for_lines:
        if "{{" in target or "{%" in target:
            continue
        if target not in parser.ids:
            problems.append(
                f'{path}:{line}: <label for="{target}"> '
                "aponta para id inexistente neste template"
            )
    return problems


def main(root: str) -> int:
    problems = [
        message
        for path in sorted(Path(root).rglob("*.html"))
        for message in check(path)
    ]
    print("\n".join(problems) or "OK: nenhum problema")
    print(f"TOTAL: {len(problems)}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "templates"))
