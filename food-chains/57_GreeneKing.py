"""Greene King: allergen PDFs plus per-item kcal from the pub's web menu pages.

The allergen PDF only covers drinks and has no nutrition, so kcal comes from the
iOrder menu widget on a representative pub page (one tab per menu).
"""

import json
import re
from datetime import date

import pandas as pd
from bs4 import BeautifulSoup
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait

from define_collection_wave import folder
from helpers import combo_PDFDownload, create_folder, setup_driver, set_driver_timeouts, safe_get, try_click_accept_cookies

REST_NAME = "Greene King"
PUB_URL = "https://www.greeneking.co.uk/pubs/greater-london/silver-cross"
MENU_URL = PUB_URL + "/menu"
TOP_TAB = "button.base-nav-list__item:not(.base-nav-list__item--second-level)"


def parse_menu_html(html, menu_name):
    """Rows for every item in the currently displayed menu (kcal is None when not shown)."""
    soup = BeautifulSoup(html, "html.parser")
    rows = []
    for listing in soup.select(".iorder-menu-list-legacy__listing"):
        heading = listing.select_one(".iorder-menu-list-legacy__listing-heading")
        section = re.sub(r"\s*\(\d+\)$", "", heading.get_text(strip=True)) if heading else ""
        for item in listing.select(".iorder-item-legacy"):
            def text(sel):
                el = item.select_one(sel)
                return el.get_text(" ", strip=True) if el else ""
            kcal = re.search(r"(\d+)\s*kcal", text(".iorder-item-legacy__param--calories"), re.I)
            price = [p.get_text(strip=True) for p in item.select(".iorder-item-legacy__param:not(.iorder-item-legacy__param--calories)")]
            rows.append({
                "collection_date": date.today().strftime("%b-%d-%Y"),
                "rest_name": REST_NAME,
                "menu_name": menu_name,
                "menu_section": section,
                "item_name": text(".iorder-item-legacy__title"),
                "item_description": text(".iorder-item-legacy__desc"),
                "price": price[0] if price else "",
                "kcal": int(kcal.group(1)) if kcal else None,
            })
    return rows


def scrape_web_kcal(url):
    driver = setup_driver()
    set_driver_timeouts(driver)
    rows = []
    try:
        driver = safe_get(driver, url, wait_timeout=15)
        try_click_accept_cookies(driver)
        WebDriverWait(driver, 20).until(lambda d: d.find_elements(By.CSS_SELECTOR, ".iorder-item-legacy"))
        names = [b.get_attribute("data-text") for b in driver.find_elements(By.CSS_SELECTOR, TOP_TAB)]
        for name in names or [""]:
            if name:
                tab = next(b for b in driver.find_elements(By.CSS_SELECTOR, TOP_TAB) if b.get_attribute("data-text") == name)
                driver.execute_script("arguments[0].click();", tab)
                WebDriverWait(driver, 15).until(lambda d: (d.find_element(By.CSS_SELECTOR, ".iorder-menu-list-legacy__heading").text.strip().lower() == name.lower()))
            WebDriverWait(driver, 15).until(lambda d: d.find_elements(By.CSS_SELECTOR, ".iorder-item-legacy"))
            rows += parse_menu_html(driver.page_source, name or "Main Menu")
    finally:
        driver.quit()
    return rows


if __name__ == "__main__":
    combo_PDFDownload("57_GreeneKing", PUB_URL + "/allergens", keyword="sitecorecontenthub")
    path_out = create_folder("57_GreeneKing", folder)
    rows = scrape_web_kcal(MENU_URL)
    if not rows:
        raise RuntimeError(f"No menu items found at {MENU_URL}")
    with open(path_out + "/greeneking_web_kcal.json", "w") as f:
        json.dump(rows, f, indent=2)
    pd.DataFrame(rows).to_csv(path_out + "/greeneking_web_kcal.csv", index=False)
