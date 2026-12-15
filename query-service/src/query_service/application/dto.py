"""DTO (Data Transfer Objects) — моделі даних на межі сервісу.

DTO описують, що приходить у запиті та що повертається у відповіді API.
Вони відокремлені від доменних класів навмисно: можна змінити формат відповіді
для UI, не чіпаючи бізнес-логіку, і навпаки. Pydantic автоматично перевіряє
вхідні дані (типи, межі значень) і генерує документацію API (/docs).
"""

from datetime import datetime

from pydantic import BaseModel, Field

from query_service.application.limits import MAX_RATE, MAX_READ_RATE, MIN_RATE, MIN_READ_RATE

# ---------- Рецепти ----------


class RecipeShortDTO(BaseModel):
    """Коротка картка для списків."""

    id: str
    title: str
    cuisine: str | None
    cook_time_min: int | None
    calories: float | None


class RecipeCardDTO(RecipeShortDTO):
    """Повна картка рецепта."""

    chef_id: str
    chef_name: str
    ingredients: list[str]
    steps: list[str]
    description: str
    tags: list[str]


class RecipeFilterDTO(BaseModel):
    """Параметри фільтрації списку рецептів."""

    cuisine: str | None = None
    max_cook_time_min: int | None = Field(default=None, ge=1)
    max_calories: float | None = Field(default=None, ge=0)
    page: int = Field(default=1, ge=1)
    size: int = Field(default=20, ge=1, le=100)


class RecommendationDTO(BaseModel):
    recipe_id: str
    title: str
    reason: str  # наприклад, «спільних інгредієнтів: 5»


# ---------- Шефи ----------


class ChefDTO(BaseModel):
    id: str
    full_name: str


class ChefProfileDTO(ChefDTO):
    recipes: list[RecipeShortDTO]


# ---------- Пошук ----------


class SearchRequestDTO(BaseModel):
    query: str = Field(min_length=1, max_length=200)
    cuisine: str | None = None
    max_cook_time_min: int | None = Field(default=None, ge=1)
    max_calories: float | None = Field(default=None, ge=0)
    page: int = Field(default=1, ge=1)
    size: int = Field(default=10, ge=1, le=50)


class SearchHitDTO(BaseModel):
    recipe_id: str
    title: str
    snippet: str
    score: float


class SearchResponseDTO(BaseModel):
    query: str
    normalized_key: str
    from_cache: bool
    took_ms: float
    hits: list[SearchHitDTO]


class SearchLogDTO(BaseModel):
    query: str
    status: str  # «Знайдено» / «Пусто»
    hits_count: int
    from_cache: bool
    timestamp: datetime


# ---------- Моніторинг ----------


class IngestConfigDTO(BaseModel):
    """Значення слайдера та перемикача Старт/Стоп."""

    rate_per_sec: int = Field(ge=MIN_RATE, le=MAX_RATE)
    running: bool = True


class ReaderConfigDTO(BaseModel):
    """Слайдер фонового читання з БД."""

    rate_per_sec: int = Field(ge=MIN_READ_RATE, le=MAX_READ_RATE)
    running: bool = False


class StatsDTO(BaseModel):
    read_total: int
    published_total: int
    saved_total: dict[str, int]  # за сховищами: mongo, es, neo4j
    failed_total: int
    write_rps: float
    queue_depths: dict[str, int]  # за чергами: recipes.mongo, recipes.es, recipes.neo4j
    recent_searches: list[SearchLogDTO]
    published_rps: float = 0.0  # середня швидкість за ~5 с, записів/с
    saved_rps: dict[str, float] = {}
    reads_total: int = 0  # фонове читання з MongoDB
    read_rps: float = 0.0
    repeat_share: float = 0.0
    chart: dict[str, list[float]] = {}  # швидкості за останню хвилину, точка на секунду


# ---------- Аналітика (завдання 14) ----------


class CuisineStatDTO(BaseModel):
    cuisine: str
    recipes: int
    avg_calories: float | None
    avg_cook_time_min: float | None
    max_calories: float | None


class ShardWorkDTO(BaseModel):
    shard: str
    docs_examined: int | None
    time_ms: int | None


class AggregationReportDTO(BaseModel):
    """Результат агрегації + як її виконав кластер (етап map на шардах, reduce на mongos)."""

    stats: list[CuisineStatDTO]
    total_ms: float
    split_pipeline: bool
    merge_type: str | None
    shards: list[ShardWorkDTO]
    shards_part: list[str]
    merger_part: list[str]
