import unittest
from nion.renpy.contextual import mask_context, restore_context
from nion.renpy.dynamic import normalize_dynamic, restore_dynamic
from nion.renpy.quality import valid, flags
from nion.renpy.fallback import translate_dynamic_segments

class Echo:
    name = "echo"
    def translate_batch(self,texts,src,tgt):
        return [t.replace("Mission","Misión") for t in texts]

class QualityTests(unittest.TestCase):
    def test_context(self):
        text = "[player] found {b}map{/b}."
        masked,mapping = mask_context(text)
        self.assertEqual(restore_context(text,masked,mapping),text)
        self.assertIsNone(restore_context(text,"missing",mapping))
    def test_numbers(self):
        self.assertFalse(valid("Mission 1.","Misión 2."))
        n,num = normalize_dynamic("Mission 12.")
        self.assertEqual(restore_dynamic("Mission 12.",n.replace("Mission","Misión"),num),"Misión 12.")
    def test_global_fallback(self):
        texts = ["Mission 1.","Mission 2.","Mission 3."]
        self.assertEqual(translate_dynamic_segments(Echo(),texts,"en","es",lambda _:None,1),["Misión 1.","Misión 2.","Misión 3."])
    def test_flags(self):
        self.assertIn("possible_missing_finite_verb",flags("[player] found the map.","[player] encontrado el mapa."))
        self.assertFalse(flags("[player] found the map.","[player] encontró el mapa."))
        self.assertIn("glossary:map",flags("map","plano",glossary={"map":"mapa"}))
