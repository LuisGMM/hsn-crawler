from __future__ import annotations

from pydantic import BaseModel, Field


class ProductVariant(BaseModel):
    product_id: str
    sku: str
    size: str
    flavor: str | None = None
    price_eur: float
    original_price_eur: float
    in_stock: bool
    image_url: str | None = None
    servings: str | None = None
    cost_per_serving: str | None = None
    price_per_kg: str | None = None
    expiry_date: str | None = None
    ingredients: str | None = None


class NutritionalInfo(BaseModel):
    serving_size: str
    servings_per_container: int | None = None
    per_serving: dict[str, str] = Field(default_factory=dict)
    per_100g: dict[str, str] = Field(default_factory=dict)
    amino_profile: dict[str, str] | None = None


class Product(BaseModel):
    # From Spotler API (Phase 1)
    id: str
    sku: str
    title: str
    title_en: str | None = None
    brand: str
    url: str
    image_url: str
    short_description: str
    categories: list[str] = Field(default_factory=list)
    characteristics: list[str] = Field(default_factory=list)
    product_type: str | None = None
    ingredients_summary: list[str] = Field(default_factory=list)
    price_eur: float
    original_price_eur: float
    discount_pct: float | None = None
    price_pln: float | None = None
    price_chf: float | None = None
    rating: float | None = None
    stock_quantity: int
    in_stock: bool

    # From product page (Phase 2)
    gtin: str | None = None
    review_count: int | None = None
    full_description: str | None = None
    nutritional_info: NutritionalInfo | None = None
    variants: list[ProductVariant] = Field(default_factory=list)
    additional_images: list[str] = Field(default_factory=list)
    warnings: str | None = None
    scraped_at: str
