"""Pipeline de traduccion local para plantillas Ren'Py."""

from pathlib import Path
from collections import defaultdict
import argparse
import json
import shutil
import time

from ..engine import get_engine
from ..memory import Memory
from ..pipeline import _translate_resilient
from .extractor import extract_entries
from .tokens import split_protected, validate_tokens


def translate_templates(source, output, memory_path,
                        engine_name="ct2-multi",
                        src="en", tgt="es", batch=64):

    source = Path(source).resolve()
    output = Path(output).resolve()

    if not source.is_dir():
        raise ValueError("No existe la carpeta de plantillas.")

    if source == output or source in output.parents:
        raise ValueError("La salida debe estar fuera del original.")

    if output.exists():
        raise FileExistsError("La carpeta de salida ya existe.")

    started = time.perf_counter()
    entries = extract_entries(source)
    originals = list(dict.fromkeys(e.text for e in entries))

    if not entries:
        raise ValueError("No se encontraron textos.")

    memory = Memory(str(memory_path))
    engine = get_engine(engine_name)

    plans = {}
    segments = {}

    for text in originals:
        if text in memory and validate_tokens(text, memory[text]):
            continue

        plans[text] = split_protected(text)

        for protected, part in plans[text]:
            core = part.strip()

            if not protected and core and any(c.isalpha() for c in core):
                segments.setdefault(core, None)

    pending = list(segments)

    print("Entradas:", len(entries), flush=True)
    print("Textos unicos:", len(originals), flush=True)
    print("Segmentos pendientes:", len(pending), flush=True)

    for i in range(0, len(pending), batch):
        chunk = pending[i:i+batch]

        results = _translate_resilient(
            engine, chunk, src, tgt, print
        )

        for original, translated in zip(chunk, results):
            if translated and validate_tokens(original, translated):
                segments[original] = translated.strip()

        for original, parts in plans.items():
            if original in memory and validate_tokens(
                original, memory[original]
            ):
                continue

            translated_parts = []
            complete = True

            for protected, part in parts:
                core = part.strip()

                if protected or not core or not any(
                    c.isalpha() for c in core
                ):
                    translated_parts.append(part)
                    continue

                translated = segments.get(core)

                if translated is None:
                    complete = False
                    break

                left = part[:len(part)-len(part.lstrip())]
                right = part[len(part.rstrip()):]

                translated_parts.append(left + translated + right)

            if complete:
                result = "".join(translated_parts)

                if validate_tokens(original, result):
                    memory.set(original, result)

        memory.save()

        print(
            "Procesados:", min(i+batch, len(pending)),
            "/", len(pending),
            flush=True
        )

    missing = [
        text for text in originals
        if text not in memory
        or not validate_tokens(text, memory[text])
    ]

    if missing:
        print("Textos pendientes:", len(missing))

        for text in missing[:10]:
            print(repr(text))

        raise RuntimeError(
            "Exportacion cancelada: traducciones incompletas."
        )

    shutil.copytree(
        source, output,
        ignore=shutil.ignore_patterns("*.rpyc", "__pycache__")
    )

    grouped = defaultdict(list)

    for entry in entries:
        grouped[entry.file].append(entry)

    for original_file, items in grouped.items():
        destination = output / original_file.relative_to(source)

        lines = original_file.read_text(
            encoding="utf-8-sig"
        ).splitlines(keepends=True)

        for entry in sorted(
            items,
            key=lambda e: (e.line, e.start),
            reverse=True
        ):
            replacement = json.dumps(
                memory[entry.text],
                ensure_ascii=False
            )

            line = lines[entry.line]

            lines[entry.line] = (
                line[:entry.start]
                + replacement
                + line[entry.end:]
            )

        destination.write_text(
            "".join(lines), encoding="utf-8"
        )

    elapsed = time.perf_counter() - started

    print("\nTRADUCCION FINALIZADA")
    print("Entradas exportadas:", len(entries))
    print("Textos unicos:", len(originals))
    print("Tiempo total:", round(elapsed, 2), "s")
    print("Salida:", output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()

    parser.add_argument("source")
    parser.add_argument("output")
    parser.add_argument("--memory", required=True)
    parser.add_argument("--engine", default="ct2-multi")
    parser.add_argument("--src", default="en")
    parser.add_argument("--tgt", default="es")
    parser.add_argument("--batch", type=int, default=64)

    args = parser.parse_args()

    if args.batch < 1:
        parser.error("El batch debe ser mayor que cero.")

    translate_templates(
        args.source,
        args.output,
        args.memory,
        args.engine,
        args.src,
        args.tgt,
        args.batch
    )
