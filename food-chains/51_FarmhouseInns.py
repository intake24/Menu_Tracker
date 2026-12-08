"""Download Farmhouse Inns' nutrition PDF (Download > Nutritional Information).

The menu page embeds its Download list as JSON; the allergen page's PDF has no
nutrients, so pick the "Nutritional Information" entry from the menu page.
"""

import os
import re

import requests
from fake_useragent import UserAgent

import define_collection_wave as dcw
from helpers import PDFDownloader, create_folder

MENU_URL = "https://www.farmhouseinns.co.uk/pubs/bedfordshire/maypole-farm/menu?type=main+menu"


def find_nutrition_pdf_url(html):
    """Return the 'Nutritional Information' download href from the page's embedded JSON, or None."""
    m = re.search(r'"text":"Nutritional Information","href":"(https:[^"]+)"', html)
    return m.group(1).replace("\\u002F", "/") if m else None


if __name__ == "__main__":
    path = create_folder("51_FarmhouseInns", dcw.folder)
    page = requests.get(MENU_URL, headers={"User-Agent": UserAgent().random}, timeout=30)
    page.raise_for_status()
    pdf_url = find_nutrition_pdf_url(page.text)
    if not pdf_url:
        raise RuntimeError(f"No 'Nutritional Information' download link found at {MENU_URL}")
    PDFDownloader(pdf_url, os.path.join(path, "farmhouse_nutritional_information.pdf"))
