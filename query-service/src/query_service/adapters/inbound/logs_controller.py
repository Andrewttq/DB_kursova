"""Вхідний адаптер — сторінка логів (завдання 19).

/logs           — сторінка: вікно логів усіх сервісів, фільтри, пошук, рівні.
/ui/logs        — HTML-шматок з рядками; HTMX оновлює його щосекунди.
/ui/logs/levels — таблиця рівнів; POST змінює рівень сервісу.
/api/logs       — те саме у JSON (для скриптів і тестів).
"""

from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, Form, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from query_service.application.ports.inbound.log_use_cases import LogsUseCase
from query_service.domain.logs import LEVELS


class LogsController:
    def __init__(self, logs: LogsUseCase, templates: Jinja2Templates) -> None:
        self._logs = logs
        self._templates = templates
        self.router = APIRouter(tags=["logs"])
        self.router.add_api_route("/api/logs", self.api_logs, methods=["GET"])
        html = {"response_class": HTMLResponse}
        self.router.add_api_route("/logs", self.page, methods=["GET"], **html)
        self.router.add_api_route("/ui/logs", self.lines, methods=["GET"], **html)
        self.router.add_api_route("/ui/logs/levels", self.levels, methods=["GET"], **html)
        self.router.add_api_route("/ui/logs/levels", self.set_level, methods=["POST"], **html)

    async def api_logs(
        self,
        level: str = "DEBUG",
        service: str | None = None,
        q: str | None = None,
        limit: Annotated[int, Query(ge=1, le=1000)] = 200,
    ) -> list[dict]:
        entries = await self._logs.search(level, service or None, q, limit)
        return [asdict(e) for e in entries]

    async def page(self, request: Request) -> HTMLResponse:
        services = sorted(await self._logs.levels())
        return self._templates.TemplateResponse(
            request, "logs.html", {"levels": LEVELS, "services": services}
        )

    async def lines(
        self,
        request: Request,
        level: str = "INFO",
        service: str = "",
        q: str = "",
        limit: Annotated[int, Query(ge=1, le=1000)] = 200,
    ) -> HTMLResponse:
        entries = await self._logs.search(level, service or None, q, limit)
        return self._templates.TemplateResponse(
            request, "partials/log_lines.html", {"entries": entries, "q": q}
        )

    async def levels(self, request: Request) -> HTMLResponse:
        return self._render_levels(request, await self._logs.levels())

    async def set_level(
        self,
        request: Request,
        service: Annotated[str, Form()],
        level: Annotated[str, Form()],
    ) -> HTMLResponse:
        await self._logs.set_level(service, level)
        return self._render_levels(request, await self._logs.levels())

    def _render_levels(self, request: Request, current: dict[str, str]) -> HTMLResponse:
        return self._templates.TemplateResponse(
            request, "partials/log_levels.html", {"current": current, "levels": LEVELS}
        )
