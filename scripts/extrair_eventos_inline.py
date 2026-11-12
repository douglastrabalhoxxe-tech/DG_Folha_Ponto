"""Converte atributos DOM on* dos templates em eventos declarativos externos."""
from __future__ import annotations

import json
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = ROOT / "templates"
EVENT_ATTR = re.compile(
    r"\s+(?P<attr>on(?:click|change|input|submit))\s*=\s*"
    r"(?P<quote>['\"])(?P<code>.*?)(?P=quote)",
    re.IGNORECASE | re.DOTALL,
)
CALL = re.compile(r"^(?P<name>[A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)*)\((?P<args>.*)\)\s*;?$")

DIRECT_ACTIONS: dict[str, tuple[str, list[str]]] = {
    "return false;": ("appPreventDefault", []),
    "document.getElementById('portal-contest-box').hidden = !document.getElementById('portal-contest-box').hidden": (
        "appToggleHidden", [json.dumps("portal-contest-box", ensure_ascii=False)]
    ),
    "document.querySelector('[data-bs-target=&quot;#tab-escalas&quot;]')?.click()": (
        "appClickSelector", [json.dumps('[data-bs-target="#tab-escalas"]', ensure_ascii=False)]
    ),
}


def _split_args(source: str) -> list[str]:
    if not source.strip():
        return []
    args: list[str] = []
    current: list[str] = []
    quote = ""
    depth = 0
    index = 0
    while index < len(source):
        char = source[index]
        if quote:
            current.append(char)
            if char == quote and (index == 0 or source[index - 1] != "\\"):
                quote = ""
        elif char in "'\"":
            quote = char
            current.append(char)
        elif char in "([{":
            depth += 1
            current.append(char)
        elif char in ")]}":
            depth -= 1
            current.append(char)
        elif char == "," and depth == 0:
            args.append("".join(current).strip())
            current = []
        else:
            current.append(char)
        index += 1
    args.append("".join(current).strip())
    return args


def _jinja_json(token: str) -> str:
    inner = token[2:-2].strip()
    if re.search(r"\|\s*tojson\b", inner):
        return "{{ (" + inner + ")|forceescape }}"
    return "{{ ((" + inner + ")|tojson)|forceescape }}"


def _argument_json(argument: str) -> str:
    value = argument.strip()
    if value == "this":
        return json.dumps("__APP_EVENT_SELF__")
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
        inner = value[1:-1]
        if inner.startswith("{{") and inner.endswith("}}"):
            return _jinja_json(inner)
        return json.dumps(inner, ensure_ascii=False)
    if value.startswith("{{") and value.endswith("}}"):
        return _jinja_json(value)
    if value in {"true", "false", "null"} or re.fullmatch(r"-?\d+(?:\.\d+)?", value):
        return value
    raise ValueError(f"argumento nao suportado: {argument}")


def _convert(code: str) -> tuple[str, list[str]]:
    normalized = code.strip()
    if normalized in DIRECT_ACTIONS:
        return DIRECT_ACTIONS[normalized]
    match = CALL.fullmatch(normalized)
    if not match:
        raise ValueError(f"handler nao suportado: {normalized}")
    return match.group("name"), [_argument_json(arg) for arg in _split_args(match.group("args"))]


def migrate() -> tuple[int, int]:
    changed_files = converted = 0
    for path in sorted(TEMPLATES.rglob("*.html")):
        source = path.read_text(encoding="utf-8")

        def replace(match: re.Match[str]) -> str:
            nonlocal converted
            event_name = match.group("attr")[2:].lower()
            action, args = _convert(match.group("code"))
            converted += 1
            attributes = f' data-app-event="{event_name}" data-app-action="{action}"'
            if args:
                attributes += " data-app-args='[" + ",".join(args) + "]'"
            return attributes

        updated = EVENT_ATTR.sub(replace, source)
        if updated != source:
            path.write_text(updated, encoding="utf-8")
            changed_files += 1
    return changed_files, converted


if __name__ == "__main__":
    files, handlers = migrate()
    print(f"templates atualizados: {files}; handlers convertidos: {handlers}")
