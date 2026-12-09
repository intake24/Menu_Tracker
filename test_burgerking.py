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


SITE_TEXT = (
    "Big King Double Royale\nAllergen Information\n\nContains: Milk\n\n\n"
    "Nutrient\tPer serving\tPer 100g or 100mlEnergy\t1,232 kcal / 5,154.7 kJ\t0 kJ / 0 kcal\n"
    "Carbohydrates\t75.9 g\t0g\nOf Which Sugars\t17.2 g\t0g\nFat\t43 g\t0g\n"
    "Of Which Saturates\t8.4 g\t0g\nProteins\t40 g\t0g\nSalt\t6.4 g\t0g\n"
    "Large Coca-Cola Zero\nNutrient\tPer serving\tPer 100g or 100mlEnergy\t3 kcal / 12.6 kJ\t0 kJ / 0 kcal\n"
    "Carbohydrates\t0g\t0g\n"
)


class WebsiteSourceTests(unittest.TestCase):
    def test_parse_website_tables(self):
        rows = bk.parse_website_nutrition(SITE_TEXT)
        self.assertEqual([r["product_name"] for r in rows], ["Big King Double Royale", "Large Coca-Cola Zero"])
        self.assertEqual((rows[0]["calories"], rows[0]["energyKJ"], rows[0]["proteins"]), (1232, 5154.7, 40))
        self.assertEqual(rows[1]["energyKJ"], 12.6)

    def test_merge_marks_source_and_kj_difference(self):
        api = [{"product_name": "Big King Double Royale", "calories": 1232, "energyKJ": 3196, "carbohydrates": 75.9,
                "sugar": 17.2, "fat": 43, "saturatedFat": 8.4, "proteins": 40, "salt": 6.4},
               {"product_name": "Big King Double Royale Meal Large", "calories": 1572}]
        site = [dict(r, source_url="u", data_source="website") for r in bk.parse_website_nutrition(SITE_TEXT)]
        out = bk.merge_sources(api, site)
        by = {(r["data_source"], r["product_name"]): r for r in out}
        self.assertEqual(by[("content_api", "Big King Double Royale")]["source_differences"],
                         "energyKJ: content_api 3196 vs website 5154.7")
        self.assertIn("meal totals", by[("content_api", "Big King Double Royale Meal Large")]["source_differences"])
        self.assertEqual(by[("website", "Large Coca-Cola Zero")]["source_differences"], "not in content_api")

    def test_meal_kj_dropped_when_parts_lack_it(self):
        item = {"slots": [{"defaults": [{"defaultAmount": 1, "item": {"nutrition": {"calories": 337}}}]}]}
        total = bk._add_meal_parts({"calories": 1232, "energyKJ": 3196}, item)
        self.assertEqual(total, {"calories": 1569})
