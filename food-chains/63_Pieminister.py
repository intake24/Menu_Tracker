"""Pieminister: nutrition text from the Wix product pages.

The old shop.pieminister.co.uk is gone. www.pieminister.co.uk product pages have a
'Nutrition' section with one line of text, e.g.
'Nutrition per 100g: Energy 1005kJ, 240kcal; Fat 12.7g; Saturated fat 7.4g; ...'.
Products without that section (cookbooks, vouchers, merchandise) are skipped.
"""
import os
import re
import json
from datetime import date

import requests
import pandas as pd
from bs4 import BeautifulSoup

from define_collection_wave import folder
from helpers import create_folder, headers

REST_NAME = 'Pieminister'
SITEMAP = 'https://www.pieminister.co.uk/store-products-sitemap.xml'

path_out = create_folder('63_Pieminister', folder)
file_json = os.path.join(path_out, 'pieminister_items.json')
file_csv = os.path.join(path_out, 'pieminister_items.csv')

# label as written on the page -> output column; the text has no fibre figure
NUTRIENTS = {'kcal': 'kcal', 'fat': 'fat', 'saturated fat': 'satfat', 'carbohydrate': 'carb',
             'sugar': 'sugar', 'fibre': 'fibre', 'protein': 'protein', 'salt': 'salt'}


def parse_nutrition(text):
    """'Nutrition per 100g: Energy 1005kJ, 240kcal; Fat 12.7g; ...' -> {'basis', 'kJ', 'kcal', ...}."""
    out = {}
    m = re.match(r'\s*Nutrition\s+(per\s+[\d.]*\s*\w+)\s*:', text, re.I)
    out['basis'] = 'per ' + re.sub(r'\s+', '', m.group(1)[3:]) if m else None
    kj = re.search(r'(\d+(?:\.\d+)?)\s*kJ', text, re.I)
    if kj:
        out['kj'] = kj.group(1)
    for label, col in NUTRIENTS.items():
        # kcal has no label of its own; the others read 'Fat 12.7g' or (typo seen live) 'Salt0.90 g'
        pat = r'(\d+(?:\.\d+)?)\s*kcal' if label == 'kcal' else rf'(?<![a-z] ){label}\s*(\d+(?:\.\d+)?)\s*g\b'
        hit = re.search(pat, text, re.I)
        if hit:
            out[col] = hit.group(1)
    return out


def parse_product(url):
    soup = BeautifulSoup(requests.get(url, headers=headers, timeout=30).text, 'lxml')
    nutrition = None
    for li in soup.select('li[data-hook=collapse-info-item]'):
        title = li.select_one('[data-hook=info-section-title]')
        if title and title.get_text(strip=True).lower() == 'nutrition':
            nutrition = li.get_text(' ', strip=True)[len(title.get_text(strip=True)):].strip()
    if not nutrition:
        return None
    desc = soup.find('meta', property='og:description')
    item = {
        'collection_date': date.today().strftime('%b-%d-%Y'),
        'rest_name': REST_NAME,
        'menu_section': 'Pies',
        'item_name': soup.find('h1').get_text(strip=True),
        'item_description': desc['content'] if desc else None,
        'nutrition_text': nutrition,
        'url': url,
    }
    item.update(parse_nutrition(nutrition))
    return item


if __name__ == '__main__':
    sitemap = requests.get(SITEMAP, headers=headers, timeout=30)
    sitemap.raise_for_status()
    urls = re.findall(r'<loc>([^<]+)</loc>', sitemap.text)
    items = [i for i in (parse_product(u) for u in urls) if i]
    if not items:
        raise RuntimeError('No Pieminister product page had a Nutrition section')
    print(f'Scraped {len(items)} of {len(urls)} product pages.')
    with open(file_json, 'w', encoding='utf-8') as f:
        json.dump(items, f, ensure_ascii=False, indent=2)
    pd.DataFrame(items).to_csv(file_csv, index=False)
