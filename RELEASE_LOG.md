# Release log

Newest first. One section per day; one line per food chain touched.
Add an entry here whenever a scraper, the manifest or a shared helper changes.

## 2026-12-09

Fixes for the 2026-12-08 wave failures (76 of 79 passed).

- 88_ChickenCottage: allergen-chart OCR timeout 30 s -> 180 s (tesseract needs about 40 s on dm-build; the new per-image OCR limit is 180 s too).
- 70_Cornish: if `requests` is rate-limited (429) on /products/, the allergen PDF is fetched with a browser instead.
- 12_BurgerKing (90, reopened): `burgerking_nutrition.csv` now holds two sources, told apart by the new `data_source` column: `content_api` (Sanity, values as the API gives them) and `website` (the nutrition tables rendered on burgerking.co.uk, 117 components). `source_differences` lists every field that disagrees. The API's `energyKJ` is stale for many items (Big King Double Royale 3196 vs 5154.7 on the site; the site computes kJ as kcal x 4.184 and ignores that field). Meal totals no longer carry a partial kJ sum. The crawl adds about 8 minutes.
- 9_Subway: the site no longer publishes a nutrition PDF (only the two December 2026 allergen PDFs). Manifest now requires the allergen PDF only. Per-item nutrition is not collected for Subway until a new source is found.

## 2026-12-07

Jira MENUTRACKR-90 to 97 (each claim verified against the live site first).

- 12_BurgerKing (90): meal rows are now burger + default side + default drink (the combo record carries no nutrition of its own; it used to fall back to the burger).
- 14_CaffeNero (91): reads the live front end (/uk/menu product pages) instead of the stale S3 JSON; S3 kept only as a fallback.
- 29_AllBarOne (92): scrapes every food menu listed on /food-and-drink (Main, Lunch, Brunch, Sunday roast, ...); `menu_section` is now the menu name.
- 51_FarmhouseInns (93): downloads the "Nutritional Information" PDF instead of the allergen matrix.
- 57_GreeneKing (94): adds `greeneking_web_kcal.csv` scraped from the web menu (the PDF is allergens for drinks only); the manifest now requires it.
- 63_Pieminister (95): new scraper for the per-product "Nutrition" text on www.pieminister.co.uk; back in the manifest.
- 78_BirdsBakery (96): new `basis` column (the table header); "Per 100g" rows fill `*_100`, every other basis fills `*_serving`.
- 88_ChickenCottage (97): OCRs the our-food images into `chickencottage_items.csv` (kcal per item, `confidence` column); needs tesseract and ImageMagick, now installed in the Dockerfile; the manifest requires the CSV.
- Shared: every wave now writes `scraped_urls.csv` (chain id, name, URL, returned type, wave) into the collection folder, built from the URLs the scrapers actually fetched (`url_log.py`, hooked into `helpers.py` and `run_parallel.py`). It is zipped with the collection. Chain name comes from the script filename; per-item URLs collapse to `{id}`/`{slug}` templates.
- Shared: `Master_Compile` no longer lets a failed `scraped_urls.csv` write stop the archive upload.

## 2026-11-16

Triage of the 2026-11-16 weekly run (74 of 78 scripts passed); the four failures were re-run into the same collection folder.

- 36 Bill's: `menus.tenkites.com/bills/bills03` now says "No menus have been published to this page" (0 menu GUIDs,
  empty outputs). `bills02` is the page that lists every menu; the scraper now starts there (569 items, all with kcal)
  and raises when no menu GUIDs are found instead of writing empty files.
- 52 Five Guys: the landing page answered 403 once from dm-build (200 every time from elsewhere, any user agent).
  Not reproducible, so it now retries a 403 up to 3 times with backoff before failing.
- 54 Hungry Horse: no code change. The menu API returned `categories: null` for the Main Menu during the run
  (the fail-loud check from 11-02 worked as intended) and was healthy hours later; re-running fixes it.
  SmartChef has allergens only, so there is no calorie fallback.
- 70 Cornish Bakery: the products page answered 429 and `combo_PDFDownload` silently skipped the PDF (exit 0, then
  the manifest's `*Allergen*.pdf` check failed). `combo_PDFDownload` now retries 429/5xx up to 3 times (honouring
  `Retry-After`); this helps every chain that uses it.

## 2026-11-04

- 69 Tesco Cafe: failed every retry on tesco.com's "Error" page. `setup_driver` picks a random UA and the mobile
  ones (iPhone) always get the interstitial, desktop ones load; the scraper now forces a desktop Chrome UA.
  tesco.com also dropped calories from the menu pages, so `kcal` is now filled from the allergen matrix PDF
  (exact item-name matches only, ~22 of 57; variants/wrapped names stay blank, the PDF is still saved alongside).

## 2026-11-02

Triage of the 2026-11-02 weekly run (75 of 79 scripts passed). Hungry Horse had failed every week since 10-12.

- 54 Hungry Horse: the 10-13 retry never helped. The menu API leaves `categories: null` on some menus for
  hours at a time (still null 30+ minutes after the API's own cache refreshed), so retrying only turned a
  crash into a `RuntimeError`. Menus without categories are now skipped and logged; only an empty Main Menu
  fails the chain. Verified through `Master_Compile` locally while the API was returning 3 null menus:
  259 nutrition rows from Main, Sunday Roasts, Drinks and Breakfast. The NGCI, Kids' and Curry & Drink
  Wednesday menus are missing from the nutrition output while the API withholds them.
- 53 Harvester: on 11-02 only the first of ten menus was scraped (55 rows, was 548) and the run still passed,
  because every other menu's food cards timed out, were logged as a warning and skipped, and validation only
  checks the file is non-empty. A menu whose cards do not render is now reloaded up to 3 times with a longer
  wait, and the script exits non-zero if any menu still has none. Root cause of the missing cards not found
  (logs are not kept for passing runs). Verified through `Master_Compile` locally: 546 rows, all 10 menus.
- 60 Marstons: the 10-13 reload did not help. The site's CloudFront intermittently answers the menus page with
  "403 ERROR The request could not be satisfied", and reloading in the same browser stayed blocked while fresh
  browsers loaded fine. Retries now back off 30/60/90 s in a new browser, and the final error (and every missed
  attempt) names the page title. Verified through `Master_Compile` locally: 788 items. The block is intermittent,
  so a clean local run does not prove the new retries beat it.
- 9 Subway: the allergen PDF glob was case-sensitive, so `UKallergeninformationC5.pdf` failed validation although
  it downloaded. Now `*[Aa]llergen*[Ii]nformation*.pdf`; the filename changes weekly.
- 63 Pieminister: temporarily down. The restaurants still operate, but Pieminister publishes no nutrition
  information right now. `shop.pieminister.co.uk` is gone (Cloudflare error 1001 on every path) and the
  replacement Wix site has only a restaurant allergen PDF with no calorie or nutrient figures. Script renamed
  `63_Pieminister_obsolete.py` and removed from the manifest (78 scripts); restore it if nutrition data returns.

## 2026-10-13

Triage of the 2026-10-12 weekly run (77 of 79 scripts passed, 2 failed).

- 54 Hungry Horse: the menu API answers a cold cache with only the first menu populated and `categories: null`
  on the rest, which crashed the scraper (`TypeError: 'NoneType' object is not iterable`). Now retries up to 4 times
  and raises if any menu is still empty. Verified through `Master_Compile` locally: 351 nutrition + 586 allergen rows.
- 60 Marstons: the menus page sometimes does not hydrate on first load; the tab wait timed out, the error was
  swallowed and the script exited 0 with an empty CSV. Now reloads up to 3 times and no longer swallows errors
  (a mid-run failure exits 1). Verified through `Master_Compile` locally: 811 items in 403 s.

## 2026-10-10

Found by the first manual run of the 2026-10-09 fixes on dm-build.

- Runner (`run_parallel.py`): a script timeout crashed the whole run with `TypeError: can't concat str to bytes`
  (Python returns partial output as bytes on timeout), so no evidence or summary was written. Now decoded.
- 3 Costa Coffee: Chrome's renderer sometimes wedges mid-run ("Timed out receiving message from renderer");
  the old loop kept using that browser and each later page took about 3 minutes, so runs hit the 2400 s timeout.
  A failed product is now retried once in a fresh browser. Verified through `Master_Compile` on dm-build: 137 products in 630 s.

## 2026-10-09

Triage of the 2026-10-05 weekly run (72 of 81 scripts passed, 9 failed) plus
the dead-URL repairs for three pub chains.

### Shared code

- `helpers.safe_get`: imported the missing `TimeoutException` / `WebDriverException`
  (any failed navigation used to raise `NameError`, affecting 10 chains) and now
  also recovers from the raw urllib3 error a hung chromedriver raises.
  Regression test in `test_helpers_driver.py`.

### Fixed or adapted, by chain

| # | Chain | Change |
|---|-------|--------|
| 3 | Costa Coffee | Rewritten for the redesigned site (product pages are now separate links). Collects 136 products: 131 nutrition, 115 allergens, 78 ingredients. 5 snacks have no nutrition table on the site. Runs about 15 min. Parser tests in `test_costa_parse.py`. |
| 16 | Beefeater | Retired (`16_Beefeater_obsolete.py`): site now redirects to Premier Inn. Removed from manifest. |
| 24 | Zizzi | Manifest only: dropped the `*.pdf` expectation; the script collects data files, not a PDF. |
| 46 | Cineworld | Manifest only: output glob changed to `46_Cineworld_*/*.pdf` to match the real filenames. |
| 48 | Common Rooms | Retired (`48_CommonRooms_obsolete.py`): Social Pub & Kitchen publishes no allergen or nutrition data. Removed from manifest. |
| 51 | Farmhouse Inns | Dead PDF ID replaced by `combo_PDFDownload` on the pub allergens page (`keyword="sitecorecontenthub"`). Coverage is now the drink-allergen guide only (accepted). |
| 54 | Hungry Horse | Rewritten, requests only: menu JSON API for kcal/price, SmartChef pages for allergens. Writes `hungryhorse_nutrition.{json,csv}` (350 rows) and `hungryhorse_allergens.{json,csv}` (586 rows). Manifest outputs updated. |
| 57 | Greene King | Same fix as Farmhouse Inns, via the Silver Cross allergens page. |
| 59 | Odeon | PDF links render about 2 s after load; now polls up to 30 s instead of reading the page once. |
| 69 | Tesco Cafe | Intermittent bot-block page: retries up to 3 times with a fresh browser and backoff, and raises instead of writing an empty result. Still can fail on the server IP. |
| 78 | Birds Bakery | Selenium fallback now goes through `safe_get`, so a hung browser is restarted (154 records). |
| 85 | Real Greek | Returned 0 items on the server but 53 locally. Now prints diagnostics and raises on an empty result. Root cause looks environmental (IP). |

### Repo and tooling

- `scraper_manifest.json`: 79 entries after the changes above.
- `menutracker.ipynb`: normalized with nbstripout, run output removed; remarks added for the chains above.
- `test_notebook_clean.py` and a pre-commit nbstripout hook block committed notebook output.
- `scripts/run_collection.sh`: lock file name uses `$(id -un)` instead of `${USER}`.
- `scraping_urls.txt`: closed chains marked, Costa URL pattern added.

### Known open items

- Tesco Cafe and Real Greek may still fail from the production server.
- Farmhouse Inns / Greene King cover less than the old links did.
- Old run logs remain in git history before the notebook cleanup.
