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
        path = Path(__file__).parent / "food-chains" / "88_ChickenCottage.py"
        spec = importlib.util.spec_from_file_location("chickencottage", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module


cc = load_script()


class FakeImage:
    """OCR lines plus what a crop re-read of each line returns (coordinates from the real images)."""

    def __init__(self):
        self.lines, self.reads = [], []

    def line(self, text, left, top, height, conf=90, reads=None):
        words, x = [], left
        for t in text.split():
            words.append({"text": t, "conf": conf, "left": x, "top": top, "right": x + 0.6 * height * len(t),
                          "bottom": top + height})
            x = words[-1]["right"] + 0.3 * height
        self.lines.append(cc.make_line(words))
        self.reads.append(((left + words[-1]["right"]) / 2, top + height / 2, reads or {3: text}))

    def read(self, box, psm=7, whitelist=None, scale=3):
        hits = [r for x, y, r in self.reads if box[0] <= x <= box[2] and box[1] <= y <= box[3]]
        return "\n".join(r.get("digits", "") if whitelist else r.get(scale, r[3]) for r in hits)

    def items(self):
        return [(i["item_name"], i["kcal"], i["confidence"]) for i in cc.build_items(self.lines, self.read)]


class BuildItemsTests(unittest.TestCase):
    def test_title_above_wins_over_nearer_annotation_and_title_beside(self):
        img = FakeImage()  # BURGERS.jpg right column, its "The OG CHICKEN" annotation, and a BOXES.jpg row
        img.line("MOUNTAIN", 1320, 237, 34)
        img.line("BURGER", 1320, 277, 34)
        img.line("Mild or Spicy (761 kcal)", 1317, 331, 17)
        img.line("CHICK", 1146, 334, 25)
        img.line("FILLET BOX", 148, 1100, 35)
        img.line("Fillet Burger (Mild or Spicy), 1pc Chicken,", 149, 1155, 20)
        img.line("1421 kcal", 766, 1160, 14)
        self.assertEqual(img.items(), [("Mountain Burger", 761, "high"), ("Fillet Box", 1421, "high")])

    def test_size_cells_resolved_by_one_kcal_per_piece(self):
        img = FakeImage()  # FRIED.jpg: the small-caps PC reads as stray digits ("12PC" -> "125")
        img.line("CHICKEN WINGS", 115, 87, 34)
        for left, cell, digits, kcal in [(114, "5pc", "5", 1005), (255, "8rc", "8", 1608),
                                         (396, "12pc", "125", 2412), (534, "20¢rc", "2050", 4020)]:
            img.line(cell, left, 144, 38, conf=0, reads={3: cell, "digits": digits})
            img.line(f"{kcal} kcal", left, 203, 14)
        self.assertEqual(img.items(), [("Chicken Wings (5pc)", 1005, "high"), ("Chicken Wings (8pc)", 1608, "high"),
                                       ("Chicken Wings (12pc)", 2412, "high"), ("Chicken Wings (20pc)", 4020, "high")])

    def test_labels_and_group_headings_join_the_name(self):
        img = FakeImage()  # GRILLED.jpg "Burger - 359 kcal" beside its title; SIDES.jpg ice cream column
        img.line("GRILLED", 353, 429, 34)
        img.line("BURGER", 354, 469, 34)
        img.line("OR WRAP", 353, 509, 34)
        img.line("Burger - 359 kcal", 540, 436, 17)
        img.line("Wrap - 231 kcal", 541, 457, 17)
        img.line("ICE", 1039, 584, 34)
        img.line("CREAM", 1038, 624, 34)
        img.line("125ML", 1039, 665, 22)
        img.line("VANILLA", 1038, 721, 22)
        img.line("206 kcal", 1038, 757, 14)
        img.line("CHOCOLATE", 1039, 779, 22)
        img.line("232kcal", 1037, 806, 14)
        self.assertEqual(img.items(), [("Grilled Burger Or Wrap (Burger)", 359, "high"),
                                       ("Grilled Burger Or Wrap (Wrap)", 231, "high"),
                                       ("Ice Cream 125ml Vanilla", 206, "high"),
                                       ("Ice Cream 125ml Chocolate", 232, "high")])

    def test_unconfirmed_reads_and_repeated_names_are_low(self):
        img = FakeImage()
        img.line("SHARING BOX", 1584, 149, 25)  # GRILLED.jpg: whole-image pass reads "4732 kcal" as ".75"
        img.line(".75", 1808, 160, 14, reads={3: "4732 kcal", 2: "4782 kcal"})
        img.line("CHICKEN", 111, 529, 34)  # BURGERS.jpg: wrap and burger share a printed title
        img.line("FILLET", 112, 570, 32)
        img.line("335 kcal", 110, 620, 14)
        img.line("CHICKEN", 1318, 384, 35)
        img.line("FILLET", 1318, 425, 33)
        img.line("Mild or Spicy (526 kcal)", 1318, 475, 15)
        img.line("FRIES – 297KCAL DRINK – 1KCAL PER 330ML CAN", 1318, 1009, 20)
        img.line("VEGGIE", 110, 834, 34, reads={3: "VEGGI", 2: "VEGG1E"})
        img.line("WRAP", 110, 875, 32, reads={3: "WRAP", 2: "WRAP"})
        img.line("344 kcal", 110, 925, 14)
        self.assertEqual(img.items(), [("Sharing Box", 4732, "low"), ("Chicken Fillet", 335, "low"),
                                       ("Chicken Fillet", 526, "low"), ("Veggie Wrap", 344, "low")])

    def test_second_crop_read_confirms_a_misread_kcal(self):
        img = FakeImage()
        img.line("SHARING BOX", 1584, 149, 25)
        img.line(".75", 1808, 160, 14, reads={3: "4732 kcal", 2: "4732 kcal"})
        self.assertEqual(img.items(), [("Sharing Box", 4732, "high")])

    def test_discover_filters_logo(self):
        html = ('<img src="https://x/wp-content/uploads/2026/06/BOXES.jpg">'
                '<img src="https://x/wp-content/uploads/2021/04/CC-LOGO-1024x171.png">')
        self.assertEqual(cc.discover_menu_image_urls(html), ["https://x/wp-content/uploads/2026/06/BOXES.jpg"])


if __name__ == "__main__":
    unittest.main()
