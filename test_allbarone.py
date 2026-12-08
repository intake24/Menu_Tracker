import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import define_collection_wave as dcw


def load_abo():
    """Import the digit-prefixed script without creating collection folders."""
    with tempfile.TemporaryDirectory() as tmp, \
            patch.object(dcw, "folder", tmp), \
            patch("helpers.create_folder", return_value=tmp):
        path = Path(__file__).parent / "food-chains" / "29_AllBarOne.py"
        spec = importlib.util.spec_from_file_location("allbarone", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module


abo = load_abo()


def card(href, title):
    return f'<a class="MenuListingItem MenuListingItem__link" href="{href}"><h4>{title}</h4><span>blurb</span></a>'


class MenuLinkTests(unittest.TestCase):
    def test_lists_food_menus_in_order_without_drinks_or_repeats(self):
        html = card("/foodmenu", "Main Menu") + card("/sunday-menu", "Sunday Roast") + card("/drink", "Drinks") \
            + card("/foodmenu", "Main Menu") + '<a href="/jobs"><h4>Jobs</h4></a>'
        self.assertEqual(abo.parse_menu_links(html), [
            ("Main Menu", "https://www.allbarone.co.uk/foodmenu"),
            ("Sunday Roast", "https://www.allbarone.co.uk/sunday-menu"),
        ])
