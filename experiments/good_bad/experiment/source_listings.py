"""Извлечение актуальных определений функций для разделов отчёта."""

import ast
import os
from functools import lru_cache
from html import escape
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]


@lru_cache(maxsize=None)
def source_file(filename):
    source = (ROOT / filename).read_text(encoding="utf-8")
    return ast.parse(source), source.splitlines()


def code_extract(filename, names):
    tree, lines = source_file(filename)
    chunks = []
    for name in names:
        scope = tree
        parts = name.split(".")
        for part in parts:
            scope = next(
                (
                    node
                    for node in scope.body
                    if isinstance(node, (ast.ClassDef, ast.FunctionDef)) and node.name == part
                ),
                None,
            )
            if scope is None:
                raise ValueError(f"Определение {name} не найдено в {filename}")
        start = min((node.lineno for node in scope.decorator_list), default=scope.lineno)
        indent = scope.col_offset
        excerpt = "\n".join(line[indent:] for line in lines[start - 1 : scope.end_lineno])
        chunks.append(excerpt)
    return "\n\n".join(chunks)


def stage_code(title, filename, names, report_path):
    source = ROOT / filename
    try:
        target = quote(Path(os.path.relpath(source, report_path.parent)).as_posix(), safe="/")
    except ValueError:
        target = source.as_uri()
    label = escape(filename)
    return (
        '<details class="stage-code">'
        f"<summary>{escape(title)}</summary>"
        f'<p class="small">Исходный файл <a href="{escape(target, quote=True)}">{label}</a></p>'
        f'<pre tabindex="0" aria-label="{escape(title, quote=True)}"><code>{escape(code_extract(filename, names))}</code></pre>'
        "</details>"
    )
