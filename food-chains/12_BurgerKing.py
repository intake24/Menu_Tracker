import json
import urllib.parse
import requests
from datetime import date
import re
import time
import pandas as pd


from define_collection_wave import folder
from helpers import create_folder, clean_text, setup_driver

file_burgerking_csv = create_folder('12_BurgerKing', folder)
file_burgerking_json = file_burgerking_csv + '/burgerking_nutrition.json'
file_burgerking_csv = file_burgerking_csv + '/burgerking_nutrition.csv'

# Sanity GROQ API (GraphQL schema changed; nutrition explorer widget type no longer in schema)
SANITY_GROQ_BASE = 'https://czqk28jt.apicdn.sanity.io/v2023-08-01/data/query/prod_bk_gb'
STATIC_PAGE_ID = 'a180e7eb-948b-44d0-adca-187b413b14f1'
# Website menu (https://www.burgerking.co.uk/menu) – full section list including FLAME-GRILLED with 14 pickers
WEBSITE_MENU_ID = '9670fe1e-0342-41b7-9f92-a8fb1907120f'


# A combo's default meal = its main item + the default option of each slot (side, drink), per the site's meal panel.
_SLOTS_GROQ = (
    'select(_type == "combo" => options[]->{ "name": name.en,'
    ' "defaults": options[defaultAmount > 0]{ defaultAmount,'
    ' "item": option->{ "name": name.en, nutrition, nutritionWithModifiers } } })'
)


def _fetch_website_menu_via_groq():
    """Fetch menu as shown on https://www.burgerking.co.uk/menu (same structure: sections -> pickers -> items)."""
    query = (
        '*[_id == $menuId][0]{'
        ' "options": options[]->{'
        '  _id, _type, "name": name.en,'
        '  "options": options[]->{'
        '   _id, _type, "name": name.en,'
        '   "items": options[].option->{'
        '    _id, _type, "name": name.en,'
        '    "nutrition": coalesce(nutritionWithModifiers, nutrition),'
        '    "allergens": allergens,'
        '"slots": ' + _SLOTS_GROQ + ',' 
        '    "mainItem": mainItem->{ "name": name.en, nutrition, nutritionWithModifiers, allergens }'
        '   }'
        '  }'
        ' }'
        '}'
    )
    url = '{}?query={}&$menuId={}'.format(
        SANITY_GROQ_BASE, urllib.parse.quote(query), urllib.parse.quote(json.dumps(WEBSITE_MENU_ID))
    )
    headers = {
        'accept': '*/*',
        'origin': 'https://www.burgerking.co.uk',
        'user-agent': 'Mozilla/5.0 (Linux; Android 6.0; Nexus 5 Build/MRA58N) AppleWebKit/537.36',
    }
    resp = requests.get(url, headers=headers, timeout=90)
    resp.raise_for_status()
    data = resp.json()
    if 'error' in data:
        raise RuntimeError(data['error'])
    return data.get('result', {})


def _fetch_menu_via_groq():
    """Fetch nutrition explorer menu via Sanity GROQ (avoids broken GraphQL union)."""
    # Menu has options[] = refs to Section. Section has options[] = refs to Picker. Picker has options[].option = refs to Item.
    # We expand: section.options[]-> (Pickers) and picker.options[].option-> (Items).
    query = (
        '*[_id == $pageId][0]{'
        ' "menu": widgets[_type == "nutritionExplorerWidget"][0].menu->{'
        '  "options": options[]->{'
        '   _id, _type, "name": name.en,'
        '   "options": options[]->{'
        '    _id, _type, "name": name.en,'
        '    "items": options[].option->{'
        '     _id, _type, "name": name.en,'
        '     "nutrition": coalesce(nutritionWithModifiers, nutrition),'
        '     "allergens": allergens,'
        '"slots": ' + _SLOTS_GROQ + ',' 
        '     "mainItem": mainItem->{ "name": name.en, nutrition, nutritionWithModifiers, allergens }'
        '    }'
        '   }'
        '  }'
        ' }'
        '}'
    )
    url = '{}?query={}&$pageId={}'.format(
        SANITY_GROQ_BASE, urllib.parse.quote(query), urllib.parse.quote(json.dumps(STATIC_PAGE_ID))
    )
    headers = {
        'accept': '*/*',
        'origin': 'https://www.burgerking.co.uk',
        'user-agent': 'Mozilla/5.0 (Linux; Android 6.0; Nexus 5 Build/MRA58N) AppleWebKit/537.36',
    }
    resp = requests.get(url, headers=headers, timeout=60)
    resp.raise_for_status()
    data = resp.json()
    if 'error' in data:
        raise RuntimeError(data['error'])
    return data.get('result', {})


def _fetch_supplemental_pickers():
    """Fetch Pickers not in the nutrition explorer sections (e.g. WHOPPER with Bacon and Cheese) so we include all menu variants."""
    # Pickers that look like menu product groups (exclude offers/prizes in Python)
    query = (
        '*[_type == "picker" && name.en match "*Bacon*"]{'
        ' "name": name.en,'
        ' "items": options[].option->{'
        '  _id, _type, "name": name.en,'
        '  "nutrition": coalesce(nutritionWithModifiers, nutrition),'
        '  "allergens": allergens,'
        '"slots": ' + _SLOTS_GROQ + ',' 
        '  "mainItem": mainItem->{ "name": name.en, nutrition, nutritionWithModifiers, allergens }'
        ' }'
        '}'
    )
    url = '{}?query={}'.format(SANITY_GROQ_BASE, urllib.parse.quote(query))
    headers = {
        'accept': '*/*',
        'origin': 'https://www.burgerking.co.uk',
        'user-agent': 'Mozilla/5.0 (Linux; Android 6.0; Nexus 5 Build/MRA58N) AppleWebKit/537.36',
    }
    resp = requests.get(url, headers=headers, timeout=60)
    resp.raise_for_status()
    data = resp.json()
    if 'error' in data:
        return []
    # Exclude offer/prize pickers (e.g. "Offer - ...", "£5.99 ...", "EASTER EGG")
    exclude_prefixes = ('Offer', 'Prize', 'EASTER', 'Scratch', '£', 'Free ', 'Reward')
    pickers = data.get('result', [])
    return [
        p for p in pickers
        if isinstance(p, dict) and isinstance(p.get('name'), str)
        and not p.get('name', '').startswith(exclude_prefixes)
    ]


def _items_from_section(section):
    """Yield (name, nutrition_dict, allergens_list) from a section.
    Section has options = list of Picker (with .items) or direct Item/Combo (with .nutrition).
    """
    for opt in section.get('options') or []:
        if not isinstance(opt, dict):
            continue
        # Picker: has "items" array (options[].option->)
        items = opt.get('items')
        if items:
            for it in items:
                if not isinstance(it, dict):
                    continue
                name, nutrition_data, allergen_list = _item_to_tuple(it)
                yield name, nutrition_data or {}, allergen_list
            continue
        # Direct Item/Combo (no "items")
        name, nutrition_data, allergen_list = _item_to_tuple(opt)
        if nutrition_data is None:
            continue
        yield name, nutrition_data, allergen_list


def _nutrition_has_values(nut):
    """True if nutrition dict has at least one numeric value (not just _type)."""
    if not nut or not isinstance(nut, dict):
        return False
    return any(
        v is not None and isinstance(v, (int, float))
        for k, v in nut.items()
        if k != '_type'
    )


def _add_meal_parts(nutrition, item):
    """Meal total = main item nutrition + each slot's default item (x amount). Parts without data add nothing."""
    total = dict(nutrition)
    kj_complete = 'energyKJ' in total
    for slot in item.get('slots') or []:
        for opt in (slot or {}).get('defaults') or []:
            part = (opt.get('item') or {})
            part = part.get('nutrition') if _nutrition_has_values(part.get('nutrition')) else part.get('nutritionWithModifiers')
            if not _nutrition_has_values(part):
                continue
            kj_complete = kj_complete and 'energyKJ' in part
            for k, v in part.items():
                if k != '_type' and isinstance(v, (int, float)):
                    total[k] = round(total.get(k, 0) + v * (opt.get('defaultAmount') or 1), 2)
    if not kj_complete:
        total.pop('energyKJ', None)  # the API gives kJ for the burger only; a partial sum would be wrong
    return total


def _item_to_tuple(item):
    """Extract (name, nutrition_dict or None, allergens_list) from an item or combo."""
    name = item.get('name') or item.get('_id') or 'Unknown'
    if isinstance(name, dict):
        name = name.get('en', 'Unknown')
    # API sometimes returns nutritionWithModifiers as empty {_type}; use first source that has numeric values
    nutrition = None
    for candidate in (item.get('nutrition'), item.get('nutritionWithModifiers')):
        if _nutrition_has_values(candidate):
            nutrition = candidate
            break
    own = nutrition is not None
    if nutrition is None and item.get('mainItem'):
        main = item['mainItem']
        for candidate in (main.get('nutrition'), main.get('nutritionWithModifiers')):
            if _nutrition_has_values(candidate):
                nutrition = candidate
                break
    if item.get('slots') and not own:
        # combo with no nutrition of its own: meal total = main item (if any) + default side/drink
        total = _add_meal_parts(nutrition or {}, item)
        nutrition = total if _nutrition_has_values(total) else None
    allergens = item.get('allergens')
    if allergens is None and item.get('mainItem'):
        allergens = item['mainItem'].get('allergens')
    if nutrition is None:
        return name, None, []
    nutrition_data = {k: v for k, v in nutrition.items()
                     if v is not None and not isinstance(v, str) and k != '_type'}
    allergen_list = []
    if isinstance(allergens, dict):
        allergen_list = [k for k, v in allergens.items()
                        if v and not isinstance(v, str) and (v > 0 if isinstance(v, (int, float)) else True)]
    return name, nutrition_data, allergen_list


# ---- Source 2: the rendered website (https://www.burgerking.co.uk/menu/<type>-<id>) ----
# The site shows one table per component of the default item (burger, side, drink), not a meal total.
# Its kJ is kcal x 4.184 computed in the browser; it ignores the API's energyKJ field.
SITE_FIELDS = {
    'Carbohydrates': 'carbohydrates', 'Of Which Sugars': 'sugar', 'Fat': 'fat',
    'Of Which Saturates': 'saturatedFat', 'Proteins': 'proteins', 'Salt': 'salt',
}
COMPARE_FIELDS = ['calories', 'energyKJ', 'carbohydrates', 'sugar', 'fat', 'saturatedFat', 'proteins', 'salt']


def _num(text):
    m = re.search(r'-?[\d,]*\.?\d+', text or '')
    return float(m.group(0).replace(',', '')) if m else None


def parse_website_nutrition(text):
    """Parse the rendered nutrition modal text into one dict per component table."""
    lines = text.split('\n')
    out = []
    for i, line in enumerate(lines):
        if not (line.startswith('Nutrient\t') and '\tEnergy\t' not in line and 'Energy\t' in line):
            continue
        j = i - 1
        while j >= 0 and (not lines[j].strip() or lines[j].startswith(('Allergen Information', 'Contains', 'May contain'))):
            j -= 1
        row = {'product_name': clean_text(lines[j].strip()) if j >= 0 else ''}
        energy = line.split('Energy\t', 1)[1].split('\t')[0]
        kcal, kj = re.search(r'([\d,.]+)\s*kcal', energy), re.search(r'([\d,.]+)\s*kJ', energy)
        row['calories'] = _num(kcal.group(1)) if kcal else None
        row['energyKJ'] = _num(kj.group(1)) if kj else None
        for k in range(i + 1, len(lines)):
            label, _, rest = lines[k].partition('\t')
            if label not in SITE_FIELDS:
                break
            row[SITE_FIELDS[label]] = _num(rest.split('\t')[0])
        out.append(row)
    return out


def _website_urls():
    """Every picker/item page linked from the website menu."""
    q = '*[_id == "%s"][0]{"s": options[]->{"n": name.en, "p": options[]->{_id, _type}}}' % WEBSITE_MENU_ID
    resp = requests.get('{}?query={}'.format(SANITY_GROQ_BASE, urllib.parse.quote(q)),
                        headers={'origin': 'https://www.burgerking.co.uk'}, timeout=60)
    resp.raise_for_status()
    seen, urls = set(), []
    for sec in (resp.json().get('result') or {}).get('s') or []:
        for o in sec.get('p') or []:
            if o and o.get('_id') not in seen:
                seen.add(o['_id'])
                urls.append('https://www.burgerking.co.uk/menu/{}-{}'.format(o['_type'], o['_id']))
    return urls


def crawl_website_nutrition(urls=None):
    """Render each menu page, open the nutrition modal, return component rows with data_source='website'."""
    rows = []
    driver = setup_driver()
    try:
        for url in urls or _website_urls():
            try:
                driver.get(url)
                clicked = False
                for _ in range(20):  # the SPA renders late; poll up to ~20 s for the button
                    clicked = driver.execute_script(
                        "for(const e of document.querySelectorAll('button,a,[role=button]'))"
                        "{if((e.innerText||'').trim().startsWith('Nutritional Information')){e.click();return true}}return false")
                    if clicked:
                        break
                    time.sleep(1)
                if not clicked:
                    print(f'website: no nutrition panel at {url}')
                    continue
                time.sleep(2)
                for comp in parse_website_nutrition(driver.execute_script('return document.body.innerText')):
                    comp.update(source_url=url, data_source='website')
                    rows.append(comp)
            except Exception as e:  # one bad page must not lose the rest
                print(f'website: {url}: {e}')
    finally:
        driver.quit()
    return rows


def _differences(api_row, site_row):
    diffs = []
    for f in COMPARE_FIELDS:
        a, w = api_row.get(f), site_row.get(f)
        if isinstance(a, (int, float)) and isinstance(w, (int, float)):
            if abs(a - w) > max(0.06, 0.001 * abs(w)):
                diffs.append(f'{f}: content_api {a} vs website {w}')
        elif (a is None) != (w is None):
            diffs.append(f'{f}: content_api {a} vs website {w}')
    return '; '.join(diffs)


def merge_sources(api_rows, site_rows):
    """One CSV, `data_source` says which source each row came from; `source_differences` lists disagreements."""
    site_by_name = {}
    for r in site_rows:
        site_by_name.setdefault(r['product_name'], r)
    api_names = {r['product_name'] for r in api_rows}
    out = []
    for r in api_rows:
        r = dict(r, data_source='content_api')
        w = site_by_name.get(r['product_name'])
        if w:
            r['source_differences'] = _differences(r, w) or 'none'
            r['source_url'] = w['source_url']
        else:
            r['source_differences'] = 'no website counterpart (meal totals are summed by the scraper; the site lists components only)' \
                if ' Meal ' in f" {r['product_name']} " else 'no website counterpart'
        out.append(r)
    for n, w in site_by_name.items():
        w = dict(w, rest_name='Burger King', collection_date=date.today().strftime('%b-%d-%Y'),
                 category_name='website component')
        a = next((x for x in api_rows if x['product_name'] == n), None)
        w['source_differences'] = _differences(a, w) or 'none' if a else 'not in content_api'
        out.append(w)
    return out


def crawl_burgerking_nutrition():
    """Crawl Burger King nutrition data using Sanity GROQ API. Uses website menu (burgerking.co.uk/menu) for full burger list."""
    try:
        print("Making request to Burger King (Sanity GROQ) API...")
        # Prefer website menu – matches https://www.burgerking.co.uk/menu (more sections and pickers)
        result = _fetch_website_menu_via_groq()
        menu_options = result.get('options') or []
        if not menu_options:
            # Fallback to nutrition explorer static page
            result = _fetch_menu_via_groq()
            menu = result.get('menu') or {}
            menu_options = menu.get('options') or []

        if not menu_options:
            print("Error extracting menu data: no menu options found.")
            debug_path = file_burgerking_json.rsplit('/', 1)[0] + '/burgerking_api_response_debug.json'
            try:
                with open(debug_path, 'w') as f:
                    json.dump(result, f, indent=2)
                print(f"Raw response saved to {debug_path}")
            except Exception as save_err:
                print(f"Could not save debug file: {save_err}")
            return

        results = []
        total_items = 0

        for category in menu_options:
            try:
                category_name = clean_text(category.get('name') or 'Unknown Category')
                if isinstance(category_name, dict):
                    category_name = clean_text(category_name.get('en', 'Unknown Category'))
                print(f"Processing category: {category_name}")

                for product_name, nutrition_data, allergen_list in _items_from_section(category):
                    try:
                        product_name = clean_text(product_name)
                        item_dict = {
                            'rest_name': 'Burger King',
                            'collection_date': date.today().strftime("%b-%d-%Y"),
                            'category_name': category_name,
                            'product_name': product_name,
                            'allergens': allergen_list,
                        }
                        if nutrition_data:
                            item_dict.update(nutrition_data)
                        results.append(item_dict)
                        total_items += 1
                    except Exception as e:
                        print(f"Error processing product '{product_name}': {str(e)}")
                        continue
            except Exception as e:
                print(f"Error processing category: {str(e)}")
                continue

        # Supplemental: Pickers not in explorer sections (e.g. WHOPPER® with Bacon and Cheese Meal Large)
        seen = {(clean_text(c.get('category_name', '')), clean_text(c.get('product_name', ''))) for c in results}
        supplemental = _fetch_supplemental_pickers()
        added = 0
        for picker in supplemental:
            if not isinstance(picker, dict):
                continue
            category_name = picker.get('name') or 'FLAME-GRILLED BURGERS'
            if isinstance(category_name, dict):
                category_name = category_name.get('en', 'FLAME-GRILLED BURGERS')
            category_name = clean_text(category_name)
            for it in picker.get('items') or []:
                if not isinstance(it, dict):
                    continue
                name, nutrition_data, allergen_list = _item_to_tuple(it)
                product_name = clean_text(name)
                key = (category_name, product_name)
                if key in seen:
                    continue
                seen.add(key)
                try:
                    item_dict = {
                        'rest_name': 'Burger King',
                        'collection_date': date.today().strftime("%b-%d-%Y"),
                        'category_name': category_name,
                        'product_name': product_name,
                        'allergens': allergen_list or [],
                    }
                    if nutrition_data:
                        item_dict.update(nutrition_data)
                    results.append(item_dict)
                    total_items += 1
                    added += 1
                except Exception as e:
                    print(f"Error processing supplemental product '{product_name}': {str(e)}")
        if added:
            print(f"Added {added} items from supplemental pickers (e.g. WHOPPER® with Bacon and Cheese).")

        print("API response received successfully")
        with open(file_burgerking_json, 'w') as f:
            json.dump(results, f, indent=2)
        print(f"Scraped {total_items} items from {len(menu_options)} categories. Data saved to {file_burgerking_json}.")

        try:
            site_rows = crawl_website_nutrition()
            print(f"Website: {len(site_rows)} component tables read")
        except Exception as e:  # the API rows are still valid without the website comparison
            site_rows = []
            print(f"Website crawl failed: {e}")
        if site_rows:
            results = merge_sources(results, site_rows)
        else:
            results = [dict(r, data_source='content_api', source_differences='website not checked') for r in results]
        with open(file_burgerking_json, 'w') as f:
            json.dump(results, f, indent=2)

        if results:
            df = pd.DataFrame(results)
            df.to_csv(file_burgerking_csv, index=False)
            print(f"Data also saved to CSV: {file_burgerking_csv}")
        else:
            print("No data to save to CSV")

    except requests.RequestException as e:
        print(f"Error making API request: {str(e)}")
    except json.JSONDecodeError as e:
        print(f"Error parsing JSON response: {str(e)}")
    except Exception as e:
        print(f"Unexpected error: {str(e)}")


if __name__ == '__main__':
    crawl_burgerking_nutrition()
