import unittest
from pathlib import Path
from nion.renpy.automation import separate, run

class AutomationTests(unittest.TestCase):
    def test_nested_workspace(self):
        with self.assertRaises(ValueError):
            separate(Path("game"),Path("game/work"))
    def test_untrusted(self):
        with self.assertRaises(ValueError):
            run("game","work","sdk",name="Test",package="com.test.game",version="1")
