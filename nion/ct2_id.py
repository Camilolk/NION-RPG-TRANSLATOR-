"""Indonesian NLLB CT2 with sentence-level decoding."""
import re
from .nllb_ct2_ja import NLLBCT2Japanese
from .engine import Engine, EngineError

class IndonesianEngine(Engine):
    name = "ct2-id"
    max_batch = 64
    supports_masking = False

    def __init__(self):
        self.model = None

    def translate_batch(self, texts, src, tgt):
        if (src, tgt) != ("en", "id"):
            raise EngineError("ct2-id requiere en -> id")
        if not texts:
            return []
        if self.model is None:
            self.model = NLLBCT2Japanese()
            self.model.target_lang = "ind_Latn"
        plans = [re.split(r'(?<=[.!?])\s+(?=[A-Z])', t) for t in texts]
        flat = [s for plan in plans for s in plan]
        translated = []
        for i in range(0, len(flat), self.max_batch):
            translated.extend(self.model.translate(flat[i:i+self.max_batch], beams=1))
        if len(translated) != len(flat):
            raise EngineError("Lote incompleto")
        for i, (source, result) in enumerate(zip(flat, translated)):
            if not result.strip() or (len(source)>35 and len(result)<len(source)*0.4):
                retry = self.model.translate([source], beams=4)[0]
                if len(retry)>len(result):
                    result = retry
            result = re.sub(r'\bRbau\b', 'Bau', result)
            # Remove exact doubled complete output only when source is not doubled.
            m = re.fullmatch(r'(.+[.!?])\s+\1', result)
            if m and not re.fullmatch(r'(.+[.!?])\s+\1', source):
                result = m.group(1)
            translated[i] = result
        out = []
        offset = 0
        for plan in plans:
            out.append(" ".join(translated[offset:offset+len(plan)]))
            offset += len(plan)
        return out
