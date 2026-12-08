import html
import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import pandas as pd
import requests

from define_collection_wave import folder
from helpers import create_folder

path_caffenero = create_folder('14_CaffeNero', folder)
file_caffenero_json = path_caffenero + '/caffenero_items.json'
file_caffenero_csv = path_caffenero + '/caffenero_items.csv'

SITE = 'https://www.caffenero.com'
HEADERS = {'user-agent': 'Mozilla/5.0'}
# Legacy back end: stale (misses newer items, older nutrient values). Only used if the live site yields nothing.
S3_URL = 'https://caffenero-webassets-production.s3.eu-west-2.amazonaws.com/menus/menu_gb_en-gb.json'
UNITS = {'energy_kj': 'kj', 'energy_kcal': 'kcal'}  # everything else is grams


def parse_nutrition(json_nutrition):
    nutrient_dict = {}
    for nutrient in json_nutrition:
        nutrient_dict.update({
            nutrient + '_100': json_nutrition.get(nutrient).get('per_100g'),
            nutrient: json_nutrition.get(nutrient).get('per_product'),
            nutrient + '_uom': json_nutrition.get(nutrient).get('units')
        })
    return nutrient_dict


def parse_s3(response_nero):
    """Flatten the legacy S3 menu JSON into item dicts."""
    items = []

    def parse_item(json_products, cat_name):
        if json_products.get('menus') == []:
            for section in json_products.get('sections'):
                section_name = section.get('details').get('title')
                for product in section.get('products'):
                    item_name = product.get('details').get('title')
                    item_description = product.get('details').get('description').strip()
                    for variant, variant_ in product.get('variants').items():
                        name_v = item_name if variant == 'default' else item_name + ', ' + variant
                        for variant__, data in variant_.items():
                            name = name_v if variant__ == 'default' else name_v + ', ' + variant__
                            item = {
                                'collection_date': date.today().strftime("%b-%d-%Y"),
                                'rest_name': 'Caffe Nero',
                                'item_name': name,
                                'item_description': item_description,
                                'dietary': data.get('dietary'),
                                'menu_section': cat_name + ', ' + section_name,
                            }
                            item.update(parse_nutrition(data.get('nutrition')))
                            items.append(item)
        else:
            for menu in json_products.get('menus'):
                parse_item(menu, cat_name)

    for category in response_nero:
        parse_item(category, category.get('details').get('title'))
    return items


def parse_product_page(page_html, url_path):
    """One row per variant (milk/size) from the Next.js payload of a front-end product page."""
    chunks = re.findall(r'self\.__next_f\.push\(\[1,"(.*?)"\]\)</script>', page_html, re.S)
    payload = ''.join(json.loads('"' + c + '"') for c in chunks)
    m = re.search(r'"productName":"((?:[^"\\]|\\.)*)","variants":', payload)
    variants, _ = json.JSONDecoder().raw_decode(payload, m.end())
    name = re.sub(r'^NEW\s+', '', html.unescape(json.loads('"' + m.group(1) + '"'))).strip()
    desc = re.search(r'<p class="text-base leading-relaxed">(.*?)</p>', page_html, re.S)
    segments = [s for s in url_path.split('/')[3:] if s != 'product'][:-1]  # /uk/menu/<cat>/<sub>/product/<slug>
    section = ', '.join(s.replace('-', ' ').upper() for s in segments)
    items = []
    for v in variants:
        parts = list(dict.fromkeys(p for p in v['label'].split(' / ') if p != 'Default'))  # 'Single / Single' -> 'Single'
        nutrition = json.loads(v['nutrition']) if v.get('nutrition') else {}
        for k in nutrition:
            nutrition[k]['units'] = UNITS.get(k, 'g')
        item = {
            'collection_date': date.today().strftime("%b-%d-%Y"),
            'rest_name': 'Caffe Nero',
            'item_name': ', '.join([name] + parts),
            'item_description': html.unescape(desc.group(1)).strip() if desc else '',
            'dietary': [d['value'] for d in v.get('dietary') or []],
            'menu_section': section,
        }
        item.update(parse_nutrition(nutrition))
        items.append(item)
    return items


def scrape_front_end():
    """Crawl caffenero.com/uk/menu category pages for product links, then parse every product page."""
    seen, products, todo = set(), set(), ['/uk/menu']
    while todo:
        page = todo.pop()
        if page in seen:
            continue
        seen.add(page)
        text = requests.get(SITE + page, headers=HEADERS, timeout=60).text
        for link in set(re.findall(r'href="(/uk/menu/[^"#?]+)"', text)):
            (products.add if '/product/' in link else todo.append)(link)

    def fetch(path):
        try:
            return parse_product_page(requests.get(SITE + path, headers=HEADERS, timeout=60).text, path)
        except Exception as e:
            print(f"Skipping {path}: {e}")
            return []

    with ThreadPoolExecutor(8) as pool:
        return [item for rows in pool.map(fetch, sorted(products)) for item in rows]


if __name__ == '__main__':
    items = scrape_front_end()
    if not items:
        print("Front end yielded nothing; falling back to legacy S3 menu.")
        items = parse_s3(requests.get(S3_URL, timeout=60).json())

    pd.DataFrame(items).to_csv(file_caffenero_csv)
    print(f"Scraped {len(items)} items. Data saved to {file_caffenero_csv}.")
    with open(file_caffenero_json, 'w') as f:
        json.dump(items, f, indent=2)
    print(f"Scraped {len(items)} items. Data saved to {file_caffenero_json}.")
