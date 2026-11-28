"""Motor indonesio que reutiliza el modelo NLLB CT2 existente."""
from .nllb_ct2_ja import NLLBCT2Japanese
from .engine import Engine, EngineError

class IndonesianEngine(Engine):
    name = "ct2-id"
    max_batch = 8
    supports_masking = False

    def __init__(self):
        self.model = None

    def translate_batch(self, texts, src, tgt):
        if (src, tgt) != ("en", "id"):
            raise EngineError("ct2-id requiere en -> id")
        if self.model is None:
            self.model = NLLBCT2Japanese()
            self.model.target_lang = "ind_Latn"
        return self.model.translate(texts, beams=4)
