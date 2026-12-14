"""Зворотний тиск (backpressure): генератор чекає, коли черги переповнені.

Навіщо. Генератор може публікувати швидше, ніж writer-service записує в бази
(MongoDB на ноутбуці пише ~400–600 записів/с). Тоді черга recipes.mongo росте без
кінця: RabbitMQ займає все більше пам'яті й диска, а машина працює на межі.
Тому, коли найдовша черга перевищує `high`, генератор ставиться на паузу і
продовжує, лише коли writer'и розберуть її до `low`. Дані не губляться: рецепти
просто читаються з CSV пізніше. Фактична швидкість тоді дорівнює швидкості запису
найповільнішої бази, і це видно на панелі моніторингу.

Два пороги (гістерезис), а не один: з одним порогом генератор вмикався б і
вимикався кожну секунду на межі 30 000.
"""

from collections.abc import Callable


class Backpressure:
    def __init__(
        self,
        high: int,
        low: int,
        check_every_sec: float = 1.0,
        clock: Callable[[], float] | None = None,
    ) -> None:
        if low >= high:
            raise ValueError("low має бути меншим за high")
        self.high = high
        self.low = low
        self._check_every_sec = check_every_sec
        self._clock = clock
        self._last_check: float | None = None
        self.paused = False

    def due(self) -> bool:
        """Чи час знову спитати глибину черг (не частіше ніж раз на check_every_sec)."""
        if self._clock is None:
            return True
        now = self._clock()
        if self._last_check is None or now - self._last_check >= self._check_every_sec:
            self._last_check = now
            return True
        return False

    def update(self, depth: int) -> bool:
        """Нова глибина найдовшої черги -> чи треба стояти на паузі."""
        if not self.paused and depth >= self.high:
            self.paused = True
        elif self.paused and depth <= self.low:
            self.paused = False
        return self.paused
