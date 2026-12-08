import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import define_collection_wave as dcw


def load_script():
    """Import the digit-prefixed script without creating collection folders."""
    with tempfile.TemporaryDirectory() as tmp, \
            patch.object(dcw, "folder", tmp), \
            patch("helpers.create_folder", return_value=tmp):
        path = Path(__file__).parent / "food-chains" / "63_Pieminister.py"
        spec = importlib.util.spec_from_file_location("pieminister", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module


pm = load_script()


class ParseNutritionTests(unittest.TestCase):
    def test_very_merry_veggie(self):
        got = pm.parse_nutrition("Nutrition per 100 g: Energy 1005kJ, 240kcal; Fat 12.7g; Saturated fat 7.4g; "
                                 "Carbohydrate 25g; Sugar 3.4g; Protein 5.7g; Salt 0.75g")
        self.assertEqual(got, {"basis": "per 100g", "kj": "1005", "kcal": "240", "fat": "12.7", "satfat": "7.4",
                               "carb": "25", "sugar": "3.4", "protein": "5.7", "salt": "0.75"})

    def test_live_typos_missing_space_and_trailing_dot(self):
        got = pm.parse_nutrition("Nutrition per 100g: Energy 1011kJ, 242kcal; Fat 14.3g; Saturated fat 8.1g; "
                                 "Carbohydrate 20g; Sugar 1.3g; Protein 7.2g; Salt0.90 g")
        self.assertEqual(got["salt"], "0.90")
        self.assertEqual(pm.parse_nutrition("Salt 0.70g.")["salt"], "0.70")

    def test_fat_does_not_match_saturated_fat(self):
        self.assertEqual(pm.parse_nutrition("Saturated fat 7.4g; Fat 12.7g")["fat"], "12.7")


if __name__ == "__main__":
    unittest.main()
