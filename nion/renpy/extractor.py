"""Extractor de plantillas nativas de traduccion Ren'Py."""

from dataclasses import dataclass
from pathlib import Path
import ast
import re


STRING = r'"(?:\\.|[^"\\])*"'

HEADER = re.compile(
    r"^translate\s+(\w+)\s+(\w+):\s*$"
)

OLD = re.compile(r"^\s+old\s+(" + STRING + r")\s*$")
NEW = re.compile(r"^\s+new\s+(" + STRING + r")\s*$")

DIALOGUE = re.compile(
    r"^\s+(?:[\w.]+\s+)?(" + STRING + r")\s*$"
)


@dataclass(frozen=True)
class RenpyEntry:
    file: Path
    line: int
    start: int
    end: int
    text: str
    kind: str
    block: str


def extract_entries(directory):
    directory = Path(directory)
    entries = []

    for path in sorted(directory.rglob("*.rpy")):
        lines = path.read_text(
            encoding="utf-8-sig"
        ).splitlines()

        block = None
        old_text = None

        for index, line in enumerate(lines):
            header = HEADER.match(line)

            if header:
                block = header.group(2)
                old_text = None
                continue

            if line.strip() and not line[0].isspace():
                block = None
                old_text = None

            if block is None:
                continue

            if block == "strings":
                match = OLD.match(line)

                if match:
                    old_text = ast.literal_eval(match.group(1))
                    continue

                match = NEW.match(line)

                if match and old_text is not None:
                    entries.append(RenpyEntry(
                        path, index,
                        match.start(1), match.end(1),
                        old_text, "string", block
                    ))
                    old_text = None

            else:
                match = DIALOGUE.match(line)

                if match:
                    entries.append(RenpyEntry(
                        path, index,
                        match.start(1), match.end(1),
                        ast.literal_eval(match.group(1)),
                        "dialogue", block
                    ))

    return entries
