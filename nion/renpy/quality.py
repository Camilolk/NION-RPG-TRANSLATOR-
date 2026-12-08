"""Conservative quality flags, not a semantic correctness guarantee."""
import re
from .contextual import validate_context, mask_context, restore_context
from .tokens import TOKEN
from .dynamic import normalize_dynamic, restore_dynamic
from ..engine import EngineError

def valid(source, target):
    return validate_context(source,target) and re.findall(r"\d+",source)==re.findall(r"\d+",target)

def flags(source, target, src="en", tgt="es", glossary=None):
    if not valid(source,target):
        return ["integrity"]
    a,b = TOKEN.sub("",source).strip(),TOKEN.sub("",target).strip()
    issues = []
    if src != tgt and a.casefold()==b.casefold() and len(a.split())>=3 and any(c.isalpha() for c in a):
        issues.append("unchanged_phrase")
    if len(a.split())>=8 and len(b.split()) < len(a.split())*0.4:
        issues.append("possible_omission")
    if tgt=="es" and re.search(r"^\s*\[[^\]]+\]\s+\w+(?:ado|ido)\s+(?:el|la|los|las)\b",target,re.I):
        issues.append("possible_missing_finite_verb")
    for term, expected in (glossary or {}).items():
        if re.search(r"(?<!\w)"+re.escape(term)+r"(?!\w)",a,re.I) and not re.search(r"(?<!\w)"+re.escape(expected)+r"(?!\w)",b,re.I):
            issues.append("glossary:"+term)
    return issues

def repair_all(originals,memory,engine,src,tgt,glossary=None,limit=500):
    cache = {}
    report = {"flagged":0,"repaired":0,"attempts":0,"remaining":{}}
    for original in originals:
        old = memory[original]
        issues = flags(original,old,src,tgt,glossary)
        if not issues:
            continue
        report["flagged"] += 1
        normalized,number = normalize_dynamic(original) if src=="en" else (original,None)
        if normalized not in cache and report["attempts"]<limit and hasattr(engine,"translate_repair"):
            report["attempts"] += 1
            try:
                masked,mapping = mask_context(normalized)
                cache[normalized] = restore_context(normalized,engine.translate_repair(masked,src,tgt),mapping)
            except (EngineError,ValueError,RuntimeError):
                cache[normalized] = None
        candidate = restore_dynamic(original,cache.get(normalized),number)
        if valid(original,candidate) and len(flags(original,candidate,src,tgt,glossary)) < len(issues):
            memory.set(original,candidate)
            report["repaired"] += 1
            issues = flags(original,candidate,src,tgt,glossary)
        for issue in issues:
            report["remaining"][issue] = report["remaining"].get(issue,0)+1
    return report
