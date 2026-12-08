import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import define_collection_wave as dcw


def load_nero():
    """Import the digit-prefixed script without creating collection folders."""
    with tempfile.TemporaryDirectory() as tmp, \
            patch.object(dcw, "folder", tmp), \
            patch("helpers.create_folder", return_value=tmp):
        path = Path(__file__).parent / "food-chains" / "14_CaffeNero.py"
        spec = importlib.util.spec_from_file_location("caffenero", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module


nero = load_nero()


def page(variants, name="NEW Tiramisu Latte"):
    """Minimal Next.js product page: the RSC payload carries productName + variants as escaped JSON."""
    payload = '$L6a",null,{"productName":%s,"variants":%s}' % (json.dumps(name), json.dumps(variants))
    return ('<p class="text-base leading-relaxed">Rich &amp; creamy</p>'
            '<script>self.__next_f.push([1,%s])</script>' % json.dumps(payload))


def variant(label, kcal, fat):
    nut = {"energy_kcal": {"per_100g": "66", "per_product": kcal}, "fat": {"per_100g": "1.4", "per_product": fat}}
    return {"label": label, "dietary": [{"label": "Vegetarian", "value": "vegetarian"}], "nutrition": json.dumps(nut)}


class ProductPageTests(unittest.TestCase):
    def test_one_row_per_variant_with_nutrition_and_section(self):
        html = page([variant("Oat / Grande", "300", "7.5"), variant("Default / Default", "244", "5.2")])
        rows = nero.parse_product_page(html, "/uk/menu/coffee/product/tiramisu-latte")
        self.assertEqual([r["item_name"] for r in rows], ["Tiramisu Latte, Oat, Grande", "Tiramisu Latte"])
        self.assertEqual(rows[0]["energy_kcal"], "300")
        self.assertEqual(rows[0]["energy_kcal_uom"], "kcal")
        self.assertEqual(rows[1]["fat"], "5.2")
        self.assertEqual(rows[1]["fat_uom"], "g")
        self.assertEqual(rows[1]["menu_section"], "COFFEE")
        self.assertEqual(rows[1]["item_description"], "Rich & creamy")
        self.assertEqual(rows[1]["dietary"], ["vegetarian"])

    def test_repeated_label_parts_collapse(self):
        rows = nero.parse_product_page(page([variant("Single / Single", "8", "0.2")], "Espresso"),
                                       "/uk/menu/food/breakfast/product/espresso")
        self.assertEqual(rows[0]["item_name"], "Espresso, Single")
        self.assertEqual(rows[0]["menu_section"], "FOOD, BREAKFAST")
