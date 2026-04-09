# HSN Store Crawler

Crawls all products from [hsnstore.com](https://www.hsnstore.com/) and exports as JSON.

## Features

- **Phase 1**: Fetches all ~1470 products from the Spotler Search API (catalog data, prices, categories, ratings). Takes ~5 seconds.
- **Phase 2**: Enriches each product by scraping detail pages (variants, nutritional info, ingredients, reviews, images). Takes ~3h for all products with default delay.

## Installation

Requires Python 3.11+.

```bash
# Clone the repo
git clone https://github.com/LuisGMM/hsn-crawler.git
cd hsn-crawler

# Create a virtual environment (recommended)
python3 -m venv .venv
source .venv/bin/activate

# Install dependencies
pip install -r requirements.txt
```

## Usage

```bash
# Full run: API + page scraping (limit to N products for testing)
python3 -m crawler --limit 10

# API-only (fast, ~5 seconds for all 1470 products)
python3 -m crawler --api-only

# Enrich previously fetched products (resume from where it left off)
python3 -m crawler --enrich-only --limit 50

# Custom delay between page requests (default: 8s)
python3 -m crawler --enrich-only --delay 5

# Full crawl (all products, all details)
python3 -m crawler
```

### Recommended workflow

1. Run `python3 -m crawler --api-only` to get the full catalog quickly
2. Review `output/products_api.json` to check it looks correct
3. Run `python3 -m crawler --enrich-only --limit 5` to test enrichment on a few products
4. Run `python3 -m crawler --enrich-only` to enrich all products (resumable — skips already enriched)

## Output

- `output/products_api.json` — Phase 1 catalog data (~2 MB)
- `output/products.json` — Full enriched data (~15-25 MB when complete)

## Data per product

| Field | Source |
|-------|--------|
| Title (ES + EN), brand, SKU | API |
| Prices (EUR, PLN, CHF), discount % | API |
| Categories, characteristics (allergens, vegan, etc.) | API |
| Product type (Polvo, Tabletas, Cápsulas...) | API |
| Rating, stock quantity | API |
| Short description | API |
| Review count, GTIN | Detail page |
| Variants (size x flavor, per-variant prices, SKUs, stock) | Detail page |
| Per-variant images, servings, cost/serving, price/kg, expiry date | Detail page |
| Nutritional info (per serving + per 100g + amino acid profile) | Detail page |
| Full ingredients text per variant | Detail page |
| Warnings/allergens | Detail page |
