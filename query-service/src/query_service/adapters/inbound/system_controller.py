"""Вхідний адаптер — блок «Стан системи» на головній сторінці.

GET /ui/system  — HTML-шматок, HTMX оновлює його кожні 2 с;
GET /api/system — те саме у JSON.
"""

from dataclasses import asdict

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from query_service.application.ports.inbound.system_use_case import SystemStatusUseCase


class SystemController:
    def __init__(self, system: SystemStatusUseCase, templates: Jinja2Templates) -> None:
        self._system = system
        self._templates = templates
        self.router = APIRouter(tags=["system"])
        self.router.add_api_route("/api/system", self.api_status, methods=["GET"])
        self.router.add_api_route(
            "/ui/system", self.status_html, methods=["GET"], response_class=HTMLResponse
        )

    async def api_status(self) -> dict:
        return asdict(await self._system.status())

    async def status_html(self, request: Request) -> HTMLResponse:
        status = await self._system.status()
        total = sum(s.docs for s in status.shards) or 1
        return self._templates.TemplateResponse(
            request, "partials/system.html", {"status": status, "total": total}
        )
