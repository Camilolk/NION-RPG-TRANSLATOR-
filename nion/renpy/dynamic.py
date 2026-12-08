"""Conservative mission identifier normalization."""
import re
from .contextual import validate_context
SENTINEL = "987654321"
MISSION = re.compile(r"\bMission ([0-9]+)(?=\.$)")
SENTINEL_PATTERN = re.compile(r"(?<!\d)" + SENTINEL + r"(?!\d)")

def normalize_dynamic(text):
    if SENTINEL in text:
        return text, None
    m = MISSION.search(text)
    if not m:
        return text, None
    return text[:m.start(1)] + SENTINEL + text[m.end(1):], m.group(1)

def restore_dynamic(original, translated, number):
    if not isinstance(translated, str):
        return None
    if number is not None:
        if len(SENTINEL_PATTERN.findall(translated)) != 1:
            return None
        translated = SENTINEL_PATTERN.sub(lambda m: number, translated, count=1)
    return translated if validate_context(original, translated) else None
