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
from .contextual import mask_context, restore_context, validate_context
from .dynamic import normalize_dynamic, restore_dynamic
from .fallback import translate_dynamic_segments
from .quality import valid, repair_all
from .tokens import split_protected, validate_tokens


def translate_templates(source, output, memory_path,
                        engine_name="ct2-multi",
                        src="en", tgt="es", batch=64, strategy="segmented", glossary_path=None, repair_limit=500):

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

    if batch < 1 or repair_limit < 0:
        raise ValueError("Invalid batch or repair limit")
    if strategy not in ("segmented","hybrid","dynamic","dynamic-fast","quality"):
        raise ValueError("Invalid strategy")
    glossary = {}
    if glossary_path:
        glossary = json.loads(Path(glossary_path).read_text(encoding="utf-8-sig"))
        if not isinstance(glossary,dict) or not all(isinstance(k,str) and k and isinstance(v,str) and v for k,v in glossary.items()):
            raise ValueError("Glossary must map nonempty strings to strings")
    if strategy == "quality":
        import hashlib
        identity = json.dumps([src,tgt,engine_name,strategy,"v4.0",glossary,repair_limit],sort_keys=True)
        memory_path = str(memory_path) + "." + hashlib.sha256(identity.encode()).hexdigest()[:16] + ".json"
    check = valid if strategy in ("dynamic-fast","quality") else validate_context
    memory = Memory(str(memory_path))
    engine = get_engine(engine_name)

    contextual_ok = contextual_failed = dynamic_saved = 0
    if strategy != "segmented":
        groups = defaultdict(list)
        context_plans = {}
        for text in originals:
            if text in memory and check(text,memory[text]):
                continue
            if not any(c.isalpha() for protected,part in split_protected(text) if not protected for c in part):
                memory.set(text,text)
                continue
            normalized,number = normalize_dynamic(text) if strategy != "hybrid" and src=="en" else (text,None)
            try:
                if normalized not in context_plans:
                    context_plans[normalized] = mask_context(normalized)
            except ValueError:
                contextual_failed += 1
                continue
            groups[normalized].append((text,number))
        pending_context = list(groups)
        dynamic_saved = sum(map(len,groups.values()))-len(groups)
        for i in range(0,len(pending_context),batch):
            chunk = pending_context[i:i+batch]
            results = _translate_resilient(engine,[context_plans[t][0] for t in chunk],src,tgt,print)
            for text,result in zip(chunk,results):
                restored = restore_context(text,result,context_plans[text][1])
                for original,number in groups[text]:
                    final = restore_dynamic(original,restored,number)
                    if check(original,final):
                        memory.set(original,final)
                        contextual_ok += 1
                    else:
                        contextual_failed += 1
            memory.save()
    plans = {}
    segments = {}

    for text in originals:
        if text in memory and check(text, memory[text]):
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

    if strategy in ("dynamic-fast","quality"):
        results = translate_dynamic_segments(engine,pending,src,tgt,print,batch)
        for original,translated in zip(pending,results):
            if check(original,translated):
                segments[original] = translated.strip()
    else:
        for i in range(0,len(pending),batch):
            chunk = pending[i:i+batch]
            results = _translate_resilient(engine,chunk,src,tgt,print)
            for original,translated in zip(chunk,results):
                if check(original,translated):
                    segments[original] = translated.strip()
    for original,parts in plans.items():
        translated_parts = []
        for protected,part in parts:
            core = part.strip()
            if protected or not core or not any(c.isalpha() for c in core):
                translated_parts.append(part)
            elif segments.get(core) is None:
                break
            else:
                translated_parts.append(part[:len(part)-len(part.lstrip())]+segments[core]+part[len(part.rstrip()):])
        else:
            result = "".join(translated_parts)
            if check(original,result):
                memory.set(original,result)
    memory.save()

    missing = [
        text for text in originals
        if text not in memory
        or not check(text, memory[text])
    ]

    if missing:
        print("Textos pendientes:", len(missing))

        for text in missing[:10]:
            print(repr(text))

        raise RuntimeError(
            "Exportacion cancelada: traducciones incompletas."
        )

    report = None
    if strategy == "quality":
        report = repair_all(originals,memory,engine,src,tgt,glossary,repair_limit)
        memory.save()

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

    if report is not None:
        (output / "nion_quality_report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
        print("Quality:", report)
    print("Strategy:",strategy)
    print("Dynamic saved:",dynamic_saved)
    print("Contextual OK:",contextual_ok)
    print("Contextual fallback:",contextual_failed)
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

    parser.add_argument("--strategy", choices=["segmented","hybrid","dynamic","dynamic-fast","quality"], default="segmented")
    parser.add_argument("--glossary")
    parser.add_argument("--repair-limit",type=int,default=500)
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
        args.batch, args.strategy, args.glossary, args.repair_limit
    )
