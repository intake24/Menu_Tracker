import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import define_collection_wave as dcw


def load(script):
    """Import a digit-prefixed script without creating collection folders."""
    with tempfile.TemporaryDirectory() as tmp, \
            patch.object(dcw, "folder", tmp), \
            patch("helpers.create_folder", return_value=tmp):
        path = Path(__file__).parent / "food-chains" / script
        spec = importlib.util.spec_from_file_location(script[:-3], path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module


gk = load("57_GreeneKing.py")
fh = load("51_FarmhouseInns.py")

GK_HTML = """
<div class="iorder-menu-list-legacy__listing">
  <h3 class="iorder-menu-list-legacy__listing-heading">Small Plates (2)</h3>
  <div class="iorder-menu-list-legacy__content">
    <div class="iorder-item-legacy"><div class="iorder-item-legacy__content">
      <h4 class="iorder-item-legacy__title">Chicken Wings</h4>
      <div class="iorder-item-legacy__params"><span class="iorder-item-legacy__param">£7.75</span>
      <span class="iorder-item-legacy__param iorder-item-legacy__param--calories">426 kcal </span></div></div></div>
    <div class="iorder-item-legacy"><div class="iorder-item-legacy__content">
      <h4 class="iorder-item-legacy__title">Mystery</h4><p class="iorder-item-legacy__desc">no cals</p>
      <div class="iorder-item-legacy__params"><span class="iorder-item-legacy__param">£1.00</span></div></div></div>
  </div>
</div>"""


class GreeneKingParseTests(unittest.TestCase):
    def test_rows_have_menu_section_price_and_kcal(self):
        rows = gk.parse_menu_html(GK_HTML, "main menu")
        self.assertEqual([(r["menu_name"], r["menu_section"], r["item_name"], r["price"], r["kcal"]) for r in rows],
                         [("main menu", "Small Plates", "Chicken Wings", "£7.75", 426),
                          ("main menu", "Small Plates", "Mystery", "£1.00", None)])
        self.assertEqual(rows[1]["item_description"], "no cals")


class FarmhouseLinkTests(unittest.TestCase):
    def test_picks_nutritional_information_not_other_downloads(self):
        html = ('{"text":"Nutritional Information","href":"https:\\u002F\\u002Fx.cloud\\u002Fa?v=1","id":"1"},'
                '{"text":"Main Menu","href":"https:\\u002F\\u002Fx.cloud\\u002Fb?v=2"}')
        self.assertEqual(fh.find_nutrition_pdf_url(html), "https://x.cloud/a?v=1")
        self.assertIsNone(fh.find_nutrition_pdf_url('{"text":"Main Menu","href":"https://x"}'))
