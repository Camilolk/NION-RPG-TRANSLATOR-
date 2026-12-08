"""Contextual token protection."""
import re
from .tokens import TOKEN, validate_tokens

FORMAT_PAIR = re.compile(r"\{([a-zA-Z]+)(?:=[^{}]*)?\}(.*?)\{/\1\}", re.DOTALL)
NAME_VARIABLES = {"[player]", "[player_name]", "[mc_name]", "[name]"}
NUMBER_VARIABLES = {"[gold]", "[money]", "[coins]", "[amount]", "[count]", "[score]"}

def validate_context(original, translated):
    if not isinstance(translated, str) or (original.strip() and not translated.strip()):
        return False
    if not validate_tokens(original, translated):
        return False
    a, b = FORMAT_PAIR.findall(original), FORMAT_PAIR.findall(translated)
    return len(a) == len(b) and all(x == y and (not p.strip() or q.strip())
        for (x,p),(y,q) in zip(a,b))

def mask_context(text):
    mapping = []
    def replace(match):
        token = match.group()
        i = len(mapping)
        candidates = (["Alex", "Daniel", "David", "Lucas"] if token.lower() in NAME_VARIABLES
                      else [str(98765+i)] if token.lower() in NUMBER_VARIABLES else [])
        candidates += [f"({100+i+j*1000})" for j in range(100)]
        for marker in candidates:
            if marker.casefold() not in text.casefold() and all(marker != m for m,_ in mapping):
                mapping.append((marker, token))
                return marker
        raise ValueError("No available marker")
    return TOKEN.sub(replace, text), mapping

def restore_context(original, translated, mapping):
    if not isinstance(translated, str):
        return None
    replacements = {}
    for marker, token in mapping:
        pattern = r"(?<!\w)" + re.escape(marker) + r"(?!\w)" if marker[0].isalnum() else re.escape(marker)
        if len(re.findall(pattern, translated)) != 1:
            return None
        replacements[marker] = token
    if replacements:
        pattern = "|".join(r"(?<!\w)"+re.escape(m)+r"(?!\w)" if m[0].isalnum() else re.escape(m)
                           for m in sorted(replacements, key=len, reverse=True))
        translated = re.sub(pattern, lambda m: replacements[m.group()], translated)
    return translated if validate_context(original, translated) else None
