"""Спільне логування всіх сервісів у Redis (завдання 19).

Кожен сервіс, крім файлу й консолі, пише свої логи в один потік Redis
`logs:stream` (тип даних Stream). Сайт (query-service) читає цей потік
і показує логи всіх сервісів в одному вікні, з фільтром і пошуком.

Рівень логів кожного сервісу можна змінити з сайту: сайт записує його
в ключ `logs:level:<сервіс>`, а сервіс раз на 2 секунди цей ключ перечитує.

Чому через чергу (QueueHandler): запис у Redis — мережевий виклик. Якби кожен
logger.info() чекав на Redis, логування гальмувало б сервіс. Тому запис у лог
лише кладе рядок у чергу в пам'яті, а окремий потік відправляє його в Redis.
Якщо Redis недоступний, рядок просто не потрапить у вікно на сайті —
у файлі й консолі він все одно буде, і сервіс не впаде.
"""

import logging
import logging.handlers
import queue
import threading
import time

import redis

STREAM_KEY = "logs:stream"
STREAM_MAX_LEN = 5000  # зберігаємо лише останні ~5000 рядків
LEVEL_KEY_PREFIX = "logs:level:"
SERVICES_KEY = "logs:services"
LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR")


class RedisStreamHandler(logging.Handler):
    """Відправляє записи логу в Redis Stream командою XADD."""

    def __init__(self, client: redis.Redis, service: str) -> None:
        super().__init__()
        self._client = client
        self._service = service
        self._failed_at = 0.0

    def emit(self, record: logging.LogRecord) -> None:
        # Redis недавно був недоступний — 5 с не пробуємо, щоб не гальмувати.
        if time.monotonic() - self._failed_at < 5:
            return
        try:
            message = record.getMessage()
            if record.exc_info:
                message += "\n" + logging.Formatter().formatException(record.exc_info)
            self._client.xadd(
                STREAM_KEY,
                {
                    "ts": f"{record.created:.3f}",
                    "service": self._service,
                    "level": record.levelname,
                    "logger": record.name,
                    "msg": message,
                },
                maxlen=STREAM_MAX_LEN,
                approximate=True,
            )
        except Exception:  # noqa: BLE001 — логування ніколи не повинно ламати сервіс
            self._failed_at = time.monotonic()


def _watch_level(client: redis.Redis, service: str, package: str, stop: threading.Event) -> None:
    """Раз на 2 с читає рівень з Redis і застосовує його до логера сервісу."""
    logger = logging.getLogger(package)
    while not stop.wait(2.0):
        try:
            client.sadd(SERVICES_KEY, service)
            raw = client.get(LEVEL_KEY_PREFIX + service)
            if raw is None:
                # Ключа ще немає: записуємо поточний рівень, щоб сайт його показав.
                client.set(LEVEL_KEY_PREFIX + service, logging.getLevelName(logger.level))
                continue
            level = raw.decode()
            if level in LEVELS and logging.getLevelName(logger.level) != level:
                logger.setLevel(level)
                logger.warning("Рівень логів змінено на %s", level)
        except Exception:  # noqa: BLE001 — Redis недоступний: спробуємо пізніше
            continue


def setup_redis_logging(service: str, package: str, redis_url: str) -> None:
    """Підключити логи сервісу до Redis.

    service — назва у вікні логів (query-service, writer-mongo, ...);
    package — головний логер сервісу (query_service, writer_service, ingest_service),
    саме його рівень змінюється з сайту.
    """
    client = redis.Redis.from_url(redis_url, socket_timeout=1, socket_connect_timeout=1)
    log_queue: queue.Queue = queue.Queue()
    listener = logging.handlers.QueueListener(log_queue, RedisStreamHandler(client, service))
    listener.start()
    logging.getLogger().addHandler(logging.handlers.QueueHandler(log_queue))

    stop = threading.Event()
    threading.Thread(
        target=_watch_level, args=(client, service, package, stop), daemon=True
    ).start()
