"""Data shapes: what the LLM must return, and the final stored recipe."""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

# ---------------------------------------------------------------- LLM output

MetricUnit = Literal["g", "ml", "pcs", "pinch", "to taste"]
Kind = Literal["solid", "liquid", "countable", "seasoning"]


class RawIngredient(BaseModel):
    name: str = Field(description="Ingredient name only, e.g. 'chickpeas, cooked'")
    note: str = Field(description="Short prep note like 'finely chopped', or empty string")
    original_quantity: Optional[float] = Field(description="Number exactly as in the source, fractions as decimals; null if none")
    original_unit: Optional[str] = Field(description="Unit exactly as in the source (cup, tbsp, EL, oz, g, clove, can...); null if none")
    kind: Kind = Field(description="liquid = pourable (water, milk, oil, stock, vinegar, wine, soy sauce); solid = weighed (flour, sugar, butter, spices, cheese); countable = whole items (eggs, onions, garlic cloves); seasoning = salt/pepper to taste")
    metric_quantity: Optional[float] = Field(description="Total amount in metric_unit for the whole recipe")
    metric_unit: MetricUnit


class RawGroup(BaseModel):
    title: str = Field(description="Group name like 'Sauce', or empty string")
    ingredients: list[RawIngredient]


class Extracted(BaseModel):
    is_recipe: bool
    title: str
    description: str = Field(description="One sentence")
    servings: int
    prep_minutes: Optional[int]
    cook_minutes: Optional[int]
    tags: list[str]
    ingredient_groups: list[RawGroup]
    steps: list[str] = Field(description="One action per step, keep all times and temperatures, temperatures in °C")
    notes: list[str]


class NutriItem(BaseModel):
    ingredient: str
    kcal: float
    protein_g: float
    fat_g: float
    saturated_fat_g: float
    carbs_g: float
    sugar_g: float
    fiber_g: float
    salt_g: float


class NutriResult(BaseModel):
    items: list[NutriItem]


class Idea(BaseModel):
    title: str
    summary: str
    uses: list[str]
    extra_needed: list[str]
    minutes: int


class Ideas(BaseModel):
    ideas: list[Idea]


# ---------------------------------------------------------------- stored recipe

NUTRIENTS = ["kcal", "protein_g", "fat_g", "saturated_fat_g", "carbs_g", "sugar_g", "fiber_g", "salt_g"]


class Ing(BaseModel):
    name: str
    quantity: Optional[float] = None
    unit: str = ""  # g | ml | pcs | pinch | "to taste" | ""


class IngGroup(BaseModel):
    title: str = ""
    items: list[Ing] = []


class Recipe(BaseModel):
    path: str = ""
    title: str
    description: str = ""
    servings: int = 1
    prep_min: Optional[int] = None
    cook_min: Optional[int] = None
    tags: list[str] = []
    groups: list[IngGroup] = []
    steps: list[str] = []
    notes: list[str] = []
    nutrition: dict[str, float] = {}  # per serving
    source: str = ""
    converted: str = ""
