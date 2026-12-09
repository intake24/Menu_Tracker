import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import define_collection_wave as dcw


def load_bk():
    """Import the digit-prefixed script without creating collection folders."""
    with tempfile.TemporaryDirectory() as tmp, \
            patch.object(dcw, "folder", tmp), \
            patch("helpers.create_folder", return_value=tmp):
        path = Path(__file__).parent / "food-chains" / "12_BurgerKing.py"
        spec = importlib.util.spec_from_file_location("burgerking", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module


bk = load_bk()

BURGER = {"_type": "nutrition", "calories": 1232, "fat": 43, "salt": 6.4}
FRIES = {"calories": 269.12, "fat": 11.37, "salt": 0.55}
COKE_ZERO = {"calories": 2, "fat": 0, "salt": None}


def combo(**kw):
    item = {
        "name": "Big King Meal Medium",
        "nutrition": None,
        "mainItem": {"name": "Big King", "nutrition": BURGER},
        "slots": [
            {"defaults": [{"defaultAmount": 1, "item": {"nutrition": FRIES}}]},
            {"defaults": [{"defaultAmount": 1, "item": {"nutrition": COKE_ZERO}}]},
            {"defaults": [{"defaultAmount": 1, "item": {"nutrition": None}}]},
        ],
    }
    item.update(kw)
    return item


class MealTotalTests(unittest.TestCase):
    def test_meal_is_burger_plus_default_side_and_drink(self):
        _, nut, _ = bk._item_to_tuple(combo())
        self.assertEqual(nut["calories"], 1503.12)
        self.assertEqual(nut["fat"], 54.37)
        self.assertEqual(nut["salt"], 6.95)

    def test_combo_without_main_item_nutrition_sums_slots(self):
        _, nut, _ = bk._item_to_tuple(combo(mainItem={"name": "x", "nutrition": None}))
        self.assertEqual(nut["calories"], 271.12)

    def test_standalone_item_and_combo_with_own_nutrition_unchanged(self):
        _, nut, _ = bk._item_to_tuple({"name": "Big King", "nutrition": BURGER, "slots": None})
        self.assertEqual(nut["calories"], 1232)
        _, nut, _ = bk._item_to_tuple(combo(nutrition=BURGER))
        self.assertEqual(nut["calories"], 1232)


class EnergyKjTests(unittest.TestCase):
    def test_stale_api_kj_is_derived_from_calories(self):
        n = {"calories": 1232, "energyKJ": 3196}
        bk._fix_energy_kj(n)
        self.assertEqual(n["energyKJ"], 5154.7)

    def test_consistent_or_missing_kj(self):
        ok = {"calories": 100, "energyKJ": 418}
        bk._fix_energy_kj(ok)
        self.assertEqual(ok["energyKJ"], 418)
        none = {"calories": 100}
        bk._fix_energy_kj(none)
        self.assertEqual(none["energyKJ"], 418.4)
