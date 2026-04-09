from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from pathlib import Path

from crawler.api import fetch_all_products
from crawler.models import Product
from crawler.scraper import enrich_product, fetch_product_page

logger = logging.getLogger(__name__)

OUTPUT_DIR = Path(__file__).parent.parent / 'output'
API_OUTPUT = OUTPUT_DIR / 'products_api.json'
FULL_OUTPUT = OUTPUT_DIR / 'products.json'


def _save_products(products: list[Product], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = [p.model_dump(mode='json') for p in products]
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding='utf-8')
    logger.info(f'Saved {len(products)} products to {path}')


def _load_products(path: Path) -> list[Product]:
    data = json.loads(path.read_text(encoding='utf-8'))
    return [Product.model_validate(item) for item in data]


def phase1() -> list[Product]:
    logger.info('=== Phase 1: Fetching all products from Spotler API ===')
    products = fetch_all_products()
    _save_products(products, API_OUTPUT)
    return products


def phase2(products: list[Product], limit: int | None = None, delay: float = 8.0) -> list[Product]:
    logger.info('=== Phase 2: Enriching products from detail pages ===')
    to_process = products[:limit] if limit else products

    for i, product in enumerate(to_process):
        # Skip already enriched
        if product.review_count is not None:
            logger.info(f'[{i + 1}/{len(to_process)}] Skipping (already enriched): {product.title}')
            continue

        logger.info(f'[{i + 1}/{len(to_process)}] Scraping: {product.title}')
        try:
            html = fetch_product_page(product.url)
            enrich_product(product, html)
            logger.info(
                f'  -> {len(product.variants)} variants, '
                f'{product.review_count or 0} reviews, '
                f'nutritional: {"yes" if product.nutritional_info else "no"}'
            )
        except Exception:
            logger.exception(f'  -> FAILED to scrape {product.url}')

        # Save progress every 10 products
        if (i + 1) % 10 == 0:
            _save_products(products, FULL_OUTPUT)

        if i < len(to_process) - 1:
            time.sleep(delay)

    _save_products(products, FULL_OUTPUT)
    return products


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s %(levelname)s %(message)s',
        datefmt='%H:%M:%S',
    )

    parser = argparse.ArgumentParser(description='HSN Store Crawler')
    parser.add_argument('--api-only', action='store_true', help='Phase 1 only (API fetch)')
    parser.add_argument('--enrich-only', action='store_true', help='Phase 2 only (enrich from pages)')
    parser.add_argument('--limit', type=int, help='Limit number of products to enrich in Phase 2')
    parser.add_argument('--delay', type=float, default=8.0, help='Delay between page requests (seconds)')
    args = parser.parse_args()

    if args.enrich_only:
        if not FULL_OUTPUT.exists() and not API_OUTPUT.exists():
            logger.error('No products file found. Run Phase 1 first.')
            sys.exit(1)
        source = FULL_OUTPUT if FULL_OUTPUT.exists() else API_OUTPUT
        products = _load_products(source)
        logger.info(f'Loaded {len(products)} products from {source}')
        phase2(products, limit=args.limit, delay=args.delay)
    elif args.api_only:
        phase1()
    else:
        products = phase1()
        phase2(products, limit=args.limit, delay=args.delay)


if __name__ == '__main__':
    main()
