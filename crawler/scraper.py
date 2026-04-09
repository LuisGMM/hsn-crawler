from __future__ import annotations

import json
import logging
import re
from html import unescape

from curl_cffi import requests as curl_requests

from crawler.models import NutritionalInfo, Product, ProductVariant

logger = logging.getLogger(__name__)

REQUEST_HEADERS = {
    'accept': 'text/html,application/xhtml+xml',
    'accept-language': 'es-ES,es;q=0.9',
    'user-agent': 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/145.0.0.0 Safari/537.36',
}


def fetch_product_page(url: str) -> str:
    # Ensure HTTPS
    if url.startswith('http://'):
        url = url.replace('http://', 'https://', 1)
    resp = curl_requests.get(url, headers=REQUEST_HEADERS, impersonate='chrome', timeout=30)
    resp.raise_for_status()
    return resp.text


def _extract_json_ld(html: str) -> list[dict]:
    blocks = []
    for match in re.finditer(r'<script type="application/ld\+json">(.*?)</script>', html, re.DOTALL):
        try:
            blocks.append(json.loads(match.group(1)))
        except json.JSONDecodeError:
            continue
    return blocks


def _extract_product_json_ld(json_ld_blocks: list[dict]) -> dict | None:
    for block in json_ld_blocks:
        if block.get('@type') == 'Product':
            return block
    return None


def _extract_config_json(html: str) -> dict | None:
    start = html.find('{"attributes":{')
    if start < 0:
        return None
    try:
        decoder = json.JSONDecoder()
        data, _ = decoder.raw_decode(html, start)
        return data
    except json.JSONDecodeError:
        logger.warning('Failed to parse config JSON')
        return None


def _build_option_labels(config: dict) -> dict[str, dict[str, str]]:
    """Build mapping: attribute_id -> {option_id -> label} for resolving variant names."""
    result: dict[str, dict[str, str]] = {}
    for attr_id, attr in config.get('attributes', {}).items():
        id_to_label = {}
        for opt in attr.get('options', []):
            id_to_label[str(opt['id'])] = opt['label']
        result[attr_id] = id_to_label
    return result


def _extract_variants(config: dict) -> list[ProductVariant]:
    if not config:
        return []

    attrs = config.get('attributes', {})
    index = config.get('index', {})
    option_prices = config.get('optionPrices', {})
    skus = config.get('skus', {})
    additional_info = config.get('additionalInfo', {})
    salable = config.get('salable', {})
    images = config.get('images', {})

    # Build label lookups
    option_labels = _build_option_labels(config)

    # Identify attribute codes
    attr_id_to_code: dict[str, str] = {}
    for attr_id, attr in attrs.items():
        attr_id_to_code[attr_id] = attr.get('code', '')

    variants: list[ProductVariant] = []
    for product_id, attr_selections in index.items():
        # Resolve size and flavor from attribute selections
        size = ''
        flavor = None
        for attr_id, option_id in attr_selections.items():
            code = attr_id_to_code.get(attr_id, '')
            label = option_labels.get(attr_id, {}).get(str(option_id), '')
            if code == 'content_weight':
                size = label
            elif code == 'flavour':
                flavor = label
            elif not size:
                size = label

        # Prices
        prices = option_prices.get(product_id, {})
        price_eur = prices.get('finalPrice', {}).get('amount', 0.0)
        original_price_eur = prices.get('oldPrice', {}).get('amount', 0.0)

        # Stock
        is_salable = salable.get(str(product_id), True)

        # Image
        image_list = images.get(product_id, [])
        image_url = image_list[0]['full'] if image_list else None

        # Additional info
        info = additional_info.get(product_id, {})

        variants.append(
            ProductVariant(
                product_id=str(product_id),
                sku=skus.get(product_id, skus.get(str(product_id), '')),
                size=size,
                flavor=flavor,
                price_eur=round(price_eur, 2),
                original_price_eur=round(original_price_eur, 2),
                in_stock=is_salable if isinstance(is_salable, bool) else bool(is_salable),
                image_url=image_url,
                servings=info.get('servs'),
                cost_per_serving=info.get('shot'),
                price_per_kg=info.get('price_kg', {}).get('value') if isinstance(info.get('price_kg'), dict) else None,
                expiry_date=info.get('expiry_date'),
            )
        )

    return variants


def _extract_nutritional_info(html: str) -> NutritionalInfo | None:
    # Find the nutritional info section
    idx = html.find('Información nutricional')
    if idx < 0:
        return None

    chunk = html[idx : idx + 15000]

    # Extract serving size
    serving_match = re.search(r'Tamaño de la dosis:\s*(.*?)(?:<|$)', chunk)
    serving_size = unescape(serving_match.group(1).strip()) if serving_match else 'N/A'

    # Extract servings count
    servings_match = re.search(r'Servicios:\s*(\d+)', chunk)
    servings_count = int(servings_match.group(1)) if servings_match else None

    # Extract nutrient rows: name | per_serving | per_100g
    per_serving: dict[str, str] = {}
    per_100g: dict[str, str] = {}

    # Clean HTML: strip SVGs first (they break tag removal), then strip remaining tags
    clean = re.sub(r'<svg[^>]*>.*?</svg>', '', chunk, flags=re.DOTALL)
    clean = re.sub(r'<[^>]+>', '|', clean)
    clean = re.sub(r'\|+', '|', clean)
    clean = unescape(re.sub(r'\s+', ' ', clean))

    # Find the nutrient table rows
    # Format varies: "Name| | val1 | | val2 |" or "Name| val1 | val2 |"
    # Strategy: split by | and scan for nutrient-value-value triplets
    parts = [p.strip() for p in clean.split('|') if p.strip()]

    # Scan for patterns: a non-numeric name followed by two numeric values
    i = 0
    skip_words = {
        'cantidad', 'por servicio', 'por 100', 'nutriente', 'aminoácido',
        'cantidad de nutrientes', 'información nutricional', 'servicios:',
        'dosis diaria', 'tamaño de la dosis',
    }
    while i < len(parts) - 2:
        name = parts[i]
        val1 = parts[i + 1]
        val2 = parts[i + 2]
        # Name should be text, values should contain digits
        if (
            not re.match(r'^[\d.,]+', name)
            and re.search(r'\d', val1)
            and re.search(r'\d', val2)
            and not any(skip in name.lower() for skip in skip_words)
            and len(name) >= 2
            and len(name) <= 60
        ):
            per_serving[name] = val1
            per_100g[name] = val2
            i += 3
        else:
            i += 1

    # Stop at amino profile section
    amino_start_keys = {'Perfil de aminoácidos', 'Aminoácido'}
    for key in list(per_serving):
        if key in amino_start_keys or 'aminoácido' in key.lower():
            del per_serving[key]
            per_100g.pop(key, None)

    # Amino acid profile - pattern: |Name|value|
    amino_profile: dict[str, str] = {}
    amino_section = re.search(r'(?:Perfil de aminoácidos|Aminoácido)(.*?)(?:\|Ingredientes|\|Advertencias|$)', clean, re.DOTALL)
    if amino_section:
        amino_text = amino_section.group(1)
        for amino_match in re.finditer(
            r'\|([A-ZÁÉÍÓÚa-záéíóúñ][A-Za-záéíóúñÁÉÍÓÚ\s-]+)\|([\d.,]+\s*(?:mg|g|µg))\|',
            amino_text,
        ):
            amino_profile[amino_match.group(1).strip()] = amino_match.group(2).strip()

    if not per_serving and not amino_profile:
        return None

    return NutritionalInfo(
        serving_size=serving_size,
        servings_per_container=servings_count,
        per_serving=per_serving,
        per_100g=per_100g,
        amino_profile=amino_profile if amino_profile else None,
    )


def _extract_ingredients(html: str) -> list[str]:
    """Extract ingredient texts (one per variant)."""
    ingredients: list[str] = []
    for match in re.finditer(
        r'(?:>Ingredientes\s*:?\s*</\w+>\s*<\w+[^>]*>)(.*?)(?:</)',
        html,
        re.DOTALL,
    ):
        text = re.sub(r'<[^>]+>', ' ', match.group(1)).strip()
        text = unescape(text)
        text = re.sub(r'\s+', ' ', text)
        if len(text) > 10 and text not in ingredients:
            ingredients.append(text)
    return ingredients


def _extract_warnings(html: str) -> str | None:
    match = re.search(r'>Advertencias\s*</\w+>\s*<\w+[^>]*>(.*?)</\w+>', html, re.DOTALL)
    if match:
        text = re.sub(r'<[^>]+>', ' ', match.group(1)).strip()
        text = unescape(text)
        text = re.sub(r'\s+', ' ', text)
        if len(text) > 10:
            return text
    return None


def enrich_product(product: Product, html: str) -> Product:
    """Enrich a product with data from its detail page HTML."""
    # JSON-LD
    json_ld_blocks = _extract_json_ld(html)
    product_ld = _extract_product_json_ld(json_ld_blocks)

    if product_ld:
        product.gtin = product_ld.get('gtin13')
        aggregate = product_ld.get('aggregateRating', {})
        product.review_count = aggregate.get('reviewCount')
        product.full_description = product_ld.get('description')

    # Config JSON (variants)
    config = _extract_config_json(html)
    if config:
        product.variants = _extract_variants(config)

        # Collect additional images from variants
        all_images: list[str] = []
        seen_images: set[str] = set()
        images_data = config.get('images', {})
        for _pid, img_list in images_data.items():
            for img in img_list:
                full_url = img.get('full', '')
                if full_url and full_url not in seen_images:
                    seen_images.add(full_url)
                    all_images.append(full_url)
        product.additional_images = all_images

    # Nutritional info
    product.nutritional_info = _extract_nutritional_info(html)

    # Ingredients per variant
    ingredient_texts = _extract_ingredients(html)
    if ingredient_texts and product.variants:
        # Assign ingredients to variants (they appear in order)
        for i, variant in enumerate(product.variants):
            if i < len(ingredient_texts):
                variant.ingredients = ingredient_texts[i]
    elif ingredient_texts:
        # No variants, store as first ingredient
        product.ingredients_summary = ingredient_texts

    # Warnings
    product.warnings = _extract_warnings(html)

    return product
