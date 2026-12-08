"""Proteccion de elementos especiales de Ren'Py."""

import re

TOKEN = re.compile(
    r"\[\["
    r"|\{\{"
    r"|\[(?:[^\[\]\n]|\[[^\[\]\n]*\])*\]"
    r"|\{[^{}\n]*\}"
    r"|\\[nrt]"
    r"|\n|\r|\t"
    r"|%%"
    r"|%\([^)]+\)[#0 +\-]*\d*(?:\.\d+)?[sdif]"
    r"|%[sdif]"
)


def split_protected(text):
    parts = []
    position = 0

    for match in TOKEN.finditer(text):
        if match.start() > position:
            parts.append((False, text[position:match.start()]))

        parts.append((True, match.group()))
        position = match.end()

    if position < len(text):
        parts.append((False, text[position:]))

    return parts


def protected_tokens(text):
    return TOKEN.findall(text)


def validate_tokens(original, translated):
    return protected_tokens(original) == protected_tokens(translated)
