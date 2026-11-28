"""Orquestación: escanear -> traducir por lotes -> aplicar a una COPIA."""
import json
import os
import shutil

from .codes import compose_from_segments, mask, names_preserved, needs_translation, text_segments, unmask
from .engine import EngineError
from .extract import find_data_dir, iter_entries, load_json, protected_names
from .glossary import load_glossary, normalize_names
from .textfit import fit_data


def scan(game_path):
    data_dir = find_data_dir(game_path)
    return data_dir, list(iter_entries(data_dir))


def render(text, memory, protected_terms=(), glossary=None, ja_original_names=False):
    glossary = glossary or load_glossary()
    if ja_original_names:
        return render_ja_original_names(text, memory, glossary)
    prepared = normalize_names(text, glossary)
    if text in memory:
        return normalize_names(memory[text], glossary)
    if prepared in memory:
        return normalize_names(memory[prepared], glossary)
    return (compose_from_segments(prepared, memory, protected_terms)
            or compose_from_segments(prepared, memory, ()))


def render_ja_original_names(text, memory, glossary=None):
    """Reconstruye japonés NLLB preservando los nombres oficiales en inglés.

    Las frases completas NLLB tienen prioridad; la verificación final evita
    transliteraciones accidentales de nombres que figuran en el original.
    """
    from .codes import split_parts

    glossary = glossary or load_glossary()
    prepared = normalize_names(text, glossary)
    original_names = glossary["canonical"]
    # Los segmentos japoneses existentes se tradujeron sin dividir nombres.
    result = (memory[prepared] if prepared in memory
              else compose_from_segments(prepared, memory, ()))
    if result is None:
        return None

    # Sustituye transliteraciones conocidas solo cuando el nombre está en el
    # texto de origen. No altera nombres que no se mencionan en el original.
    ja_names = {
        "Elio": ("エリオ", "エリオー"),
        "Erika": ("エリカ",),
        "Shiori": ("シオリ",),
        "Grant": ("グラント",),
        "Kael": ("ケイル",),
        "Ryou": ("リョウ", "リョー"),
        "Tama": ("タマ",),
    }
    present = {
        name for token, name in ((part, part.rstrip(":")) for is_token, part in
                split_parts(prepared, original_names) if is_token)
        if name in original_names
    }
    for name in present:
        for variant in ja_names.get(name, ()):
            result = result.replace(variant, name)
    # No rechazar automáticamente una traducción porque el japonés omita
    # un nombre presente en inglés. Esos casos se revisan en auditoría.
    return result


def pending_texts(entries, memory, protected_terms=(), glossary=None, ja_original_names=False):
    glossary = glossary or load_glossary()
    seen, out = set(), []
    for entry in entries:
        if entry.text not in seen:
            seen.add(entry.text)
            if needs_translation(entry.text) and render(
                entry.text, memory, protected_terms, glossary, ja_original_names
            ) is None:
                out.append(entry.text)
    return out


def _chunks(seq, size):
    for i in range(0, len(seq), size):
        yield seq[i:i + size]


def _translate_exact(engine, texts, src, tgt):
    outputs = engine.translate_batch(texts, src, tgt)
    if not isinstance(outputs, (list, tuple)) or len(outputs) != len(texts):
        count = len(outputs) if isinstance(outputs, (list, tuple)) else "respuesta no válida"
        raise EngineError("%s devolvió %s resultados para un lote de %d textos."
                          % (engine.name, count, len(texts)))
    if any(not isinstance(item, str) for item in outputs):
        raise EngineError("%s devolvió una traducción que no es texto." % engine.name)
    return outputs


def _translate_resilient(engine, texts, src, tgt, log):
    """Aísla fallos de CT2 sin descartar traducciones sanas del mismo lote.

    No inventa salidas para los textos fallidos: permanecen pendientes.
    """
    if not texts:
        return []
    try:
        return _translate_exact(engine, texts, src, tgt)
    except (EngineError, ValueError, RuntimeError) as error:
        if engine.name not in ("ct2-multi", "ct2-id"):
            raise
        if len(texts) == 1:
            log("  PENDIENTE por error CT2: %s | %s" %
                (texts[0][:80], str(error)[:160]))
            return [None]
        midpoint = len(texts) // 2
        return (_translate_resilient(engine, texts[:midpoint], src, tgt, log)
                + _translate_resilient(engine, texts[midpoint:], src, tgt, log))


def translate_pending(entries, memory, engine, src, tgt, log=print,
                      protected_terms=(), glossary=None):
    """Guarda memoria por lote; códigos y nombres oficiales quedan fuera del motor."""
    glossary = glossary or load_glossary()
    protected_terms = protected_terms or protected_names(glossary=glossary)
    pending = pending_texts(entries, memory, protected_terms, glossary)
    log("Textos por traducir: %d (%d caracteres)" % (len(pending), sum(map(len, pending))))
    leftovers = []

    if engine.supports_masking:
        done = 0
        for chunk in _chunks(pending, engine.max_batch):
            plan = [
                mask(normalize_names(text, glossary), engine.placeholder, ())
                for text in chunk
            ]
            outputs = _translate_exact(engine, [masked for masked, _ in plan], src, tgt)
            for original, (masked, tokens), translated in zip(chunk, plan, outputs):
                restored = unmask(translated, tokens, engine.placeholder)
                prepared = normalize_names(original, glossary)
                if restored is not None and not names_preserved(prepared, restored, protected_terms):
                    restored = None
                if restored is None and hasattr(engine, "retry_masked"):
                    retried = engine.retry_masked(masked, src, tgt)
                    restored = unmask(retried, tokens, engine.placeholder)
                    if restored is not None and not names_preserved(prepared, restored, protected_terms):
                        restored = None
                if restored is None:
                    leftovers.append(original)
                else:
                    memory.set(original, restored)
            memory.save()
            done += len(chunk)
            log("  traducido %d / %d" % (done, len(pending)))
    else:
        leftovers = list(pending)

    if leftovers:
        log("Traducción por trozos para %d textos con tokens protegidos..." % len(leftovers))
        segments = []
        seen_segments = set()
        prepared_texts = {text: normalize_names(text, glossary) for text in leftovers}
        for text in leftovers:
            for _, core, _ in text_segments(prepared_texts[text], protected_terms if tgt == "id" else ()):
                if core not in memory and core not in seen_segments:
                    seen_segments.add(core)
                    segments.append(core)
        done = 0
        for chunk in _chunks(segments, engine.max_batch):
            outputs = _translate_resilient(engine, chunk, src, tgt, log)
            from .quality import inspect as inspect_quality
            for core, translated in zip(chunk, outputs):
                if translated is None:
                    continue
                severe = {"traduccion_vacia", "repeticion_anomala",
                          "expansion_extrema", "reduccion_extrema",
                          "codigos_diferentes", "marcadores_diferentes"}
                problems = severe.intersection(inspect_quality(core, translated, target_lang=tgt))
                if problems and engine.name == "ct2-multi" and tgt != "zh" and hasattr(engine, "translate_repair"):
                    try:
                        retried = engine.translate_repair(core, src, tgt)
                        retry_problems = severe.intersection(inspect_quality(core, retried, target_lang=tgt))
                        if not retry_problems:
                            translated = retried
                            problems = set()
                            log("  RECUPERADO con decodificación alternativa: %s" % core[:70])
                    except (EngineError, ValueError, RuntimeError) as error:
                        log("  Reintento fallido: %s" % error)
                if problems:
                    log("  ALERTA calidad: %s | texto: %s" %
                        (", ".join(sorted(problems)), core[:90]))
                    # Nunca guardar respuestas que sigan siendo sospechosas.
                    continue
                memory.set(core, translated)
            done += len(chunk)
            # Evitar reescribir miles de entradas JSON tras cada lote de 16.
            # Se guarda cada 320 segmentos y al finalizar la fase.
            if done % (engine.max_batch * 20) == 0:
                memory.save()
            log("  trozos %d / %d" % (done, len(segments)))
        memory.save()
        for text in leftovers:
            composed = compose_from_segments(prepared_texts[text], memory, protected_terms if tgt == "id" else ())
            if composed is not None:
                memory.set(text, composed)
    memory.save()


def _set_path(data, path, value):
    node = data
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = value


def _normalize_actor_names(out_dir, glossary):
    """Normaliza solo nombres de actores; no altera identificadores de eventos."""
    path = os.path.join(out_dir, "Actors.json")
    if not os.path.isfile(path):
        return
    data = load_json(path)
    changed = False
    if isinstance(data, list):
        for actor in data:
            if isinstance(actor, dict) and isinstance(actor.get("name"), str):
                normalized = normalize_names(actor["name"], glossary)
                if normalized != actor["name"]:
                    actor["name"] = normalized
                    changed = True
    if changed:
        temporary = path + ".nion-tmp"
        try:
            with open(temporary, "w", encoding="utf-8") as fh:
                json.dump(data, fh, ensure_ascii=False, separators=(",", ":"))
            os.replace(temporary, path)
        finally:
            if os.path.exists(temporary):
                os.remove(temporary)


def apply_translations(game_path, out_dir, memory, log=print, glossary=None,
                       textfit=False, textfit_width=48, ja_original_names=False):
    """No crea una salida parcial: exige todas las traducciones antes de copiar."""
    glossary = glossary or load_glossary()
    data_dir = find_data_dir(game_path)
    protected_terms = protected_names(data_dir, glossary)
    data_abs, out_abs = os.path.abspath(data_dir), os.path.abspath(out_dir)
    if out_abs == data_abs or os.path.commonpath([data_abs, out_abs]) == data_abs:
        raise EngineError("La salida no puede ser la carpeta original ni estar dentro de ella.")
    if os.path.exists(out_abs):
        raise EngineError("La carpeta de salida ya existe; elige otra para no mezclar archivos antiguos.")

    by_file, missing = {}, {}
    for entry in iter_entries(data_dir):
        by_file.setdefault(entry.file, []).append(entry)
        if needs_translation(entry.text) and render(
            entry.text, memory, protected_terms, glossary, ja_original_names
        ) is None:
            missing[entry.text] = 1
    if missing:
        log("Exportación cancelada: faltan %d textos. No se creó ninguna copia." % len(missing))
        return 0, list(missing)

    parent = os.path.dirname(out_abs)
    if parent:
        os.makedirs(parent, exist_ok=True)
    shutil.copytree(data_dir, out_abs)

    applied = 0
    fit_count = fit_skipped = 0
    for filename, entries in by_file.items():
        data = load_json(os.path.join(data_dir, filename))
        changed = False
        for entry in entries:
            translated = (render(entry.text, memory, protected_terms, glossary, ja_original_names)
                          if needs_translation(entry.text) else None)
            if translated is not None:
                _set_path(data, entry.path, translated)
                applied += 1
                changed = True
        if textfit:
            fixed, skipped = fit_data(data, filename[:-5], textfit_width)
            fit_count += fixed
            fit_skipped += skipped
            changed = changed or bool(fixed)
        if changed:
            target = os.path.join(out_abs, filename)
            temporary = target + ".nion-tmp"
            try:
                with open(temporary, "w", encoding="utf-8") as fh:
                    json.dump(data, fh, ensure_ascii=False, separators=(",", ":"))
                os.replace(temporary, target)
            finally:
                if os.path.exists(temporary):
                    os.remove(temporary)
    _normalize_actor_names(out_abs, glossary)
    if textfit:
        log("TextFit: %d cuadros ajustados; %d omitidos por seguridad (revisar manualmente)." %
            (fit_count, fit_skipped))
    log("Textos aplicados: %d | sin traducir: 0" % applied)
    return applied, []
