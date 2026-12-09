"""Download Chicken Cottage's current allergen chart and menu images.

Chicken Cottage publishes allergens as a single chart image rather than a
PDF or HTML table. The image is downloaded as-is, and OCR'd into a JSON
sidecar file when the optional system `tesseract` binary is available
(same graceful-degradation pattern as 39_BenJerry_selenium.py).

The allergen chart has no calories. The "our food" page (OUR_FOOD_URL) shows the menu
as five 1920x1080 images (BOXES, BURGERS, FRIED, GRILLED, SIDES; no larger original
exists) with a "<n> kcal" line under or beside each item. With tesseract and ImageMagick
installed they are OCR'd into chickencottage_items.csv:
  1. the whole image is upscaled 2x and OCR'd sparsely to locate text lines;
  2. every line holding a digit is cropped, upscaled 3x and re-read on its own: a
     "<n> kcal" in that read is a kcal figure (the small italic kcal text is often
     misread in the whole-image pass);
  3. the item's title is the bold capital heading block above it (left-aligned first,
     else the nearest heading up/left, for kcal printed beside the title); a small
     heading under a bigger aligned one (ICE CREAM 125ML / VANILLA) gets it as prefix;
     "Burger - 359 kcal" style labels and "5PC" size cells become a suffix;
  4. a row is `high` confidence only when independent reads agree (the kcal crop vs the
     whole-image read or a second 2x crop; the heading text vs crop re-reads; size cells
     giving one kcal-per-piece across their group) and its name is unique on the image
     (BURGERS prints CHICKEN FILLET and BBQ CHICKEN under both WRAPS and BURGERS, and
     those script section titles do not OCR). Anything else is `low`: check it against
     the saved image. The "FRIES - 297KCAL / DRINK - 1KCAL" footer notes are skipped.
"""

import csv
import json
import re
import shutil
import subprocess
from datetime import date

import requests
from bs4 import BeautifulSoup

from define_collection_wave import folder
from helpers import create_folder, headers


LANDING_URL = "https://chickencottage.com/allergens/"
OUR_FOOD_URL = "https://chickencottage.com/our-food/"
MENU_IMAGE_RE = re.compile(r"/wp-content/uploads/\d{4}/\d{2}/[A-Z]+\.jpg$")
# lower-case "kcal" only (tesseract: kcal/keal/kaal/kal): the "FRIES - 297KCAL" footer note is not an item
KCAL_RE = re.compile(r"(\d{2,4})\s?k[a-z]{1,3}\b")
HEADING_WORD_RE = re.compile(r"[A-Z0-9&]+")
IMAGE_TOOL = shutil.which("magick") or shutil.which("convert")  # ImageMagick 7 / 6


def discover_chart_url(html):
    soup = BeautifulSoup(html, "html.parser")
    for img in soup.find_all("img", src=True):
        if "allergen" in img["src"].lower():
            return img["src"]
    raise RuntimeError("Chicken Cottage allergen chart image was not found")


def ocr_image(image_bytes):
    if not shutil.which("tesseract"):
        return ""
    result = subprocess.run(
        ["tesseract", "stdin", "stdout", "--psm", "11"],
        input=image_bytes,
        capture_output=True,
        timeout=180,
    )
    return result.stdout.decode(errors="replace").strip() if result.returncode == 0 else ""


def discover_menu_image_urls(html):
    soup = BeautifulSoup(html, "html.parser")
    urls = [i["src"] for i in soup.find_all("img", src=True) if MENU_IMAGE_RE.search(i["src"])]
    if not urls:
        raise RuntimeError("Chicken Cottage our-food menu images were not found")
    return list(dict.fromkeys(urls))


def _run(cmd, data):
    result = subprocess.run(cmd, input=data, capture_output=True, timeout=180)
    return result.stdout if result.returncode == 0 else b""


def _png(image, box=None, scale=2):
    """Crop box=(left, top, right, bottom) in image pixels, then upscale for tesseract."""
    crop = []
    if box:
        left, top = max(0, int(box[0])), max(0, int(box[1]))
        crop = ["-crop", f"{int(box[2]) - left}x{int(box[3]) - top}+{left}+{top}", "+repage"]
    return _run([IMAGE_TOOL, "-", *crop, "-resize", f"{scale * 100}%", "png:-"], image)


def read_box(image, box, psm=7, whitelist=None, scale=3):
    """OCR one cropped, upscaled region as plain text."""
    extra = ["-c", f"tessedit_char_whitelist={whitelist}"] if whitelist else []
    out = _run(["tesseract", "stdin", "stdout", "--psm", str(psm), *extra], _png(image, box, scale))
    return out.decode(errors="replace").strip()


def ocr_lines(image, scale=2):
    """Sparse OCR of the whole (upscaled) image: tesseract text lines in image pixels."""
    tsv = _run(["tesseract", "stdin", "stdout", "--psm", "11", "tsv"], _png(image, scale=scale))
    lines = {}
    for row in tsv.decode(errors="replace").splitlines()[1:]:
        c = row.split("\t")
        if len(c) == 12 and c[0] == "5" and c[11].strip():
            left, top, width, height = (int(v) / scale for v in c[6:10])
            lines.setdefault(tuple(c[2:5]), []).append({"text": c[11].strip(), "conf": float(c[10]), "left": left,
                                                        "top": top, "right": left + width, "bottom": top + height})
    return [make_line(words) for words in lines.values()]


def make_line(words):
    return {"words": words, "text": " ".join(w["text"] for w in words),
            "left": min(w["left"] for w in words), "top": min(w["top"] for w in words),
            "right": max(w["right"] for w in words), "bottom": max(w["bottom"] for w in words),
            "height": max(w["bottom"] - w["top"] for w in words)}


def _heading_word(w):
    text = re.sub(r"[^\w&]", "", w["text"])  # "4 NUGGET MEAL" yes, "(526" no
    return (w["bottom"] - w["top"] >= 21 and bool(HEADING_WORD_RE.fullmatch(text))
            and (len(text) <= 2 or text.isupper()))


def _runs(line):
    """Split a tesseract line where capital headings meet small text ("SHARING BOX" | "4732 kcal")."""
    runs, kind = [[]], None
    for w in line["words"]:
        if re.search(r"\w", w["text"]):  # punctuation specks ("=", "-") stay with their neighbours
            if kind is not None and _heading_word(w) != kind:
                runs.append([])
            kind = _heading_word(w)
        runs[-1].append(w)
    return [make_line(r) for r in runs if r]


def _is_heading(line):
    words = [w for w in line["words"] if re.search(r"\w", w["text"])]
    return bool(words) and line["height"] <= 60 and all(_heading_word(w) for w in words)


def _gap(a, b):
    return max(a["top"] - b["bottom"], b["top"] - a["bottom"])


def _block(heads, start):
    """The stacked heading lines sharing start's left edge (CHICKEN / FILLET)."""
    block = [start]
    grown = True
    while grown:
        grown = False
        for h in heads:
            if h not in block and abs(h["left"] - start["left"]) <= 25 and any(
                    _gap(h, b) <= 0.6 * max(h["height"], b["height"]) for b in block):
                block.append(h)
                grown = True
    return sorted(block, key=lambda h: h["top"])


def _title_blocks(heads, anchor):
    """Heading block(s) naming the text at `anchor`: left-aligned above it, else nearest up/left."""
    near = [h for h in heads if h["top"] <= anchor["top"] + 10 and h["left"] <= anchor["left"] + 40
            and anchor["top"] - h["top"] <= 250]
    aligned = [h for h in near if abs(h["left"] - anchor["left"]) <= 40 and h["bottom"] <= anchor["top"] + 2]
    if aligned:
        start = min(aligned, key=lambda h: anchor["top"] - h["bottom"])
    elif near:
        start = min(near, key=lambda h: anchor["top"] - h["top"] + 0.1 * (anchor["left"] - h["left"]))
    else:
        return []
    block = _block(heads, start)
    top, height = block[0]["top"], max(b["height"] for b in block)
    groups = [h for h in heads if abs(h["left"] - block[0]["left"]) <= 25 and h["bottom"] <= top
              and top - h["bottom"] <= 250 and h["height"] >= 1.4 * height]
    if groups:  # ICE CREAM 125ML over VANILLA
        return [_block(heads, max(groups, key=lambda h: h["bottom"])), block]
    return [block]


def _kcals(text):
    return [int(m.group(1)) for m in KCAL_RE.finditer(text)]


def _read_title(block, words, read):
    """(text, confirmed): the whole-image heading text, checked against crop re-reads."""
    full = " ".join(h["text"] for h in block)
    # word boxes can stop short of the last letters (CHICK|EN), so the crop runs on to the next word
    right = max(h["right"] for h in block)
    limit = min([w["left"] for w in words if w["left"] > right and w["top"] < block[-1]["bottom"]
                 and w["bottom"] > block[0]["top"]] + [right + 80])
    box = (min(h["left"] for h in block) - 8, block[0]["top"] - 8, limit - 4, block[-1]["bottom"] + 8)
    crops = []
    for scale in (3, 2):
        text = read(box, psm=6, scale=scale)  # a kcal line caught at the crop's edge is not part of the title
        crops.append(" ".join(w for w in text.split() if not re.fullmatch(r"(\d{2,})?(k[a-z]{1,3})?\W*", w)))
        if _norm(crops[-1]) == _norm(full):
            return full, True
    if _norm(crops[0]) and _norm(crops[0]) == _norm(crops[1]):
        return crops[0], True  # two crop reads beat the whole-image read
    return full, False


def _norm(text):
    return re.sub(r"[^A-Z0-9&]", "", text.upper())


def _name(text):
    words = []
    for w in re.sub(r"[^\w&\- ]", "", text).split():
        words.append(w if w in ("BBQ", "&") else w.lower() if re.fullmatch(r"\d+(ML|PC)", w) else w.capitalize())
    return " ".join(words)


def _fit_pieces(group):
    """Size cells: pick piece counts (prefixes of each cell's digits) giving one kcal-per-piece."""
    best = None
    for item in group:
        for n in item["sizes"]:
            per = item["kcal"] / n
            fit = [min((m for m in it["sizes"] if abs(it["kcal"] / m - per) <= 0.01 * per), default=None)
                   for it in group]
            if best is None or sum(f is not None for f in fit) > sum(f is not None for f in best):
                best = fit
    return best or [None] * len(group)


def build_items(lines, read):
    """Pair every kcal figure on one menu image with its item name.

    `lines` come from ocr_lines(); read(box, psm=7, whitelist=None, scale=3) OCRs a region of the image.
    """
    lines = [run for ln in lines for run in _runs(ln)]
    anchors = []
    for line in lines:
        if not re.search(r"\d", line["text"]) or line["height"] > 45 or re.search(r"DRINK|ADULTS", line["text"]):
            continue
        box = (line["left"] - 10, line["top"] - 6, line["right"] + 50, line["bottom"] + 6)
        whole = [int(n) for n in re.findall(r"\d{2,4}", line["text"])]
        text = read(box)
        kcal_ok = _kcals(text) == whole
        if not kcal_ok and (whole or _kcals(text)):  # second opinion from a 2x crop
            second = read(box, scale=2)
            if _kcals(second) and _kcals(second) in (whole, _kcals(text)):
                text, kcal_ok = second, True
        found = list(KCAL_RE.finditer(text))
        start = 0
        for m in found:
            prefix = text[start:m.start()].strip()
            start = m.end()
            label = prefix.rstrip("-– ").strip() if prefix.endswith(("-", "–")) else ""
            if not any(a["kcal"] == int(m.group(1)) and abs(a["line"]["top"] - line["top"]) < 10 for a in anchors):
                anchors.append({"line": line, "kcal": int(m.group(1)), "label": label,
                                "kcal_ok": kcal_ok})

    words = [w for line in lines for w in line["words"]]
    cells = []
    for a in anchors:  # "5PC" size cell directly above the kcal: its digits, read on their own
        a["anchor"], a["sizes"] = a["line"], None
        ln = a["line"]
        cell = next((w for w in words if abs(w["left"] - ln["left"]) <= 25 and 0 <= ln["top"] - w["bottom"] <= 35
                     and 28 <= w["bottom"] - w["top"] <= 50
                     and not (HEADING_WORD_RE.fullmatch(w["text"]) and w["conf"] >= 80)), None)
        digits = cell and re.sub(r"\D", "", read((cell["left"] - 8, cell["top"] - 6, cell["left"] + 100,
                                                  cell["bottom"] + 6), whitelist="0123456789"))
        if digits:
            # small-caps "PC" reads as stray digits ("12PC" -> "125"), so every prefix is a candidate
            a["sizes"] = [int(digits[:i]) for i in range(1, min(len(digits), 2) + 1) if int(digits[:i])]
            a["anchor"] = cell
            cells.append(cell)

    heads = [make_line([w for w in h["words"] if re.search(r"\w", w["text"])]) for h in lines  # drop "=" specks
             if _is_heading(h) and not any(w in cells for w in h["words"])]
    items = []
    for a in anchors:
        blocks = _title_blocks(heads, a["anchor"])
        parts = [_read_title(block, words, read) for block in blocks]
        title = " ".join(text for text, _ in parts)
        items.append({"ocr_title": title, "kcal": a["kcal"], "label": a["label"], "sizes": a["sizes"],
                      "block": blocks and id(blocks[-1][0]),
                      "ok": a["kcal_ok"] and bool(parts) and all(ok for _, ok in parts) and len(_norm(title)) >= 3})

    sized = [it for it in items if it["sizes"]]
    for title in dict.fromkeys(it["ocr_title"] for it in sized):
        group = [it for it in sized if it["ocr_title"] == title]
        for it, n in zip(group, _fit_pieces(group)):
            it["label"] = f"{n or it['sizes'][0]}pc"
            it["ok"] = it["ok"] and n is not None and len(group) > 1

    for it in items:
        it["item_name"] = _name(it["ocr_title"]) + (f" ({it['label']})" if it["label"] else "")
    for it in items:  # same printed title in two places (BURGERS: CHICKEN FILLET wrap and burger)
        if any(o["item_name"] == it["item_name"] and o["block"] != it["block"] for o in items):
            it["ok"] = False
    return [{"ocr_title": it["ocr_title"], "item_name": it["item_name"], "kcal": it["kcal"],
             "confidence": "high" if it["ok"] else "low"} for it in items]


def parse_menu_image(image):
    return build_items(ocr_lines(image), lambda box, psm=7, whitelist=None, scale=3:
                       read_box(image, box, psm, whitelist, scale))


if __name__ == "__main__":
    response = requests.get(LANDING_URL, headers=headers, timeout=30)
    response.raise_for_status()
    chart_url = discover_chart_url(response.text)

    image_response = requests.get(chart_url, headers=headers, timeout=30)
    image_response.raise_for_status()

    output_dir = create_folder("88_ChickenCottage", folder)
    filename = chart_url.split("/")[-1].split("?")[0]
    with open(f"{output_dir}/{filename}", "wb") as f:
        f.write(image_response.content)

    ocr_text = ocr_image(image_response.content)
    with open(f"{output_dir}/allergen_chart_ocr.json", "w", encoding="utf-8") as f:
        json.dump({"source_image": chart_url, "ocr_text": ocr_text}, f, indent=2)

    page = requests.get(OUR_FOOD_URL, headers=headers, timeout=30)
    page.raise_for_status()
    ocr_ready = bool(shutil.which("tesseract") and IMAGE_TOOL)
    rows = []
    for url in discover_menu_image_urls(page.text):
        img = requests.get(url, headers=headers, timeout=30)
        img.raise_for_status()
        with open(f"{output_dir}/{url.split('/')[-1]}", "wb") as f:
            f.write(img.content)
        for it in parse_menu_image(img.content) if ocr_ready else []:
            rows.append({"collection_date": date.today().strftime("%b-%d-%Y"), "rest_name": "Chicken Cottage",
                         "menu_section": url.split("/")[-1].rsplit(".", 1)[0].title(),
                         "item_name": it["item_name"], "kcal": it["kcal"], "confidence": it["confidence"],
                         "ocr_title": it["ocr_title"], "source_image": url})
    if not ocr_ready:
        print("tesseract/ImageMagick not installed: menu images saved, chickencottage_items.csv skipped")
    elif not rows:
        raise RuntimeError("No kcal figures could be read from the Chicken Cottage menu images")
    else:
        with open(f"{output_dir}/chickencottage_items.csv", "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        print(f"Wrote {len(rows)} kcal rows ({sum(r['confidence'] == 'low' for r in rows)} low confidence)")
