from __future__ import annotations

import logging
from datetime import datetime, timezone

import httpx

from crawler.models import Product

logger = logging.getLogger(__name__)

SPOTLER_URL = 'https://search.spotlersearch.com/v2/search'
INDEX_UUID = '288ab786-3b92-4078-8896-724f51d19305'
PAGE_SIZE = 100

HEADERS = {
    'accept': 'application/json',
    'content-type': 'application/json',
    'origin': 'https://www.hsnstore.com',
    'referer': 'https://www.hsnstore.com/',
    'user-agent': 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/145.0.0.0 Safari/537.36',
}


def _build_payload(offset: int, limit: int) -> dict:
    return {
        'url': 'https://www.hsnstore.com/',
        'scope': 'search',
        'index_uuid': INDEX_UUID,
        'search_term': '',
        'user_session_id': 'crawler-session',
        'datasets': {
            'items': {
                'filters': [
                    {'type': 'where', 'field': 'sqr:content_type', 'value': 'product'},
                    {'type': 'where', 'field': 'sqr:country', 'value': 'hsnes_es'},
                ],
                'limit': limit,
                'offset': offset,
            }
        },
    }


def _parse_product(item: dict, now_iso: str) -> Product:
    props = item['properties']

    def first(key: str, default=None):
        val = props.get(key)
        if isinstance(val, list):
            return val[0] if val else default
        return val if val is not None else default

    price_eur = props.get('sqr:price_EUR_hsnes_es', 0.0)
    original_price_eur = props.get('sqr:normal_price_EUR_hsnes_es', 0.0)

    discount_pct = None
    if original_price_eur and original_price_eur > 0 and price_eur < original_price_eur:
        discount_pct = round((1 - price_eur / original_price_eur) * 100, 1)

    rating_raw = first('sqr:rating_sooqr_hsnes_es')
    rating = float(rating_raw) if rating_raw else None

    return Product(
        id=props.get('id', ''),
        sku=first('sqr:sku', ''),
        title=props.get('title', ''),
        title_en=first('sqr:product_name_en'),
        brand=first('sqr:brand_hsnes_es', ''),
        url=props.get('detail_url', ''),
        image_url=props.get('image', ''),
        short_description=first('sqr:short_description_hsnes_es', ''),
        categories=props.get('sqr:category_hsnes_es', []),
        characteristics=props.get('sqr:characteristics_hsnes_es', []),
        product_type=first('sqr:producttypes_hsnes_es'),
        ingredients_summary=props.get('sqr:ingredients_hsnes_es', []),
        price_eur=price_eur,
        original_price_eur=original_price_eur,
        discount_pct=discount_pct,
        price_pln=props.get('sqr:price_PLN_hsnes_es'),
        price_chf=props.get('sqr:price_CHF_hsnes_es'),
        rating=rating,
        stock_quantity=props.get('sqr:qty_sooqr_hsnes_es', 0),
        in_stock=props.get('sqr:stock', 0) > 0 or props.get('sqr:qty_sooqr_hsnes_es', 0) > 0,
        scraped_at=now_iso,
    )


def fetch_all_products() -> list[Product]:
    now_iso = datetime.now(timezone.utc).isoformat()
    products: list[Product] = []
    offset = 0

    with httpx.Client(headers=HEADERS, timeout=30) as client:
        # First request to get total
        resp = client.post(SPOTLER_URL, json=_build_payload(0, PAGE_SIZE))
        resp.raise_for_status()
        data = resp.json()

        total = data['items']['meta']['total']
        logger.info(f'Total products: {total}')

        # Parse first page
        for item in data['items']['data']:
            products.append(_parse_product(item, now_iso))
        offset += PAGE_SIZE
        logger.info(f'[{len(products)}/{total}] Fetched page 1')

        # Remaining pages
        while offset < total:
            resp = client.post(SPOTLER_URL, json=_build_payload(offset, PAGE_SIZE))
            resp.raise_for_status()
            page_data = resp.json()

            for item in page_data['items']['data']:
                products.append(_parse_product(item, now_iso))

            offset += PAGE_SIZE
            logger.info(f'[{len(products)}/{total}] Fetched page {offset // PAGE_SIZE}')

    logger.info(f'Fetched {len(products)} products total')
    return products
