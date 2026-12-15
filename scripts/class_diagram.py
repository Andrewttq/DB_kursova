"""Завдання 20: діаграми класів, побудовані автоматично з коду.

Для кожного сервісу скрипт імпортує всі модули, знаходить класи і малює:
  - рамки за шарами гексагональної архітектури (контролери, фасади, сервіси, порти,
    адаптери, домен);
  - суцільна стрілка з трикутником: клас реалізує порт (успадковує абстрактний клас);
  - пунктирна стрілка: клас отримує інший клас у конструкторі (залежність).
query-service великий, тому для нього окрема діаграма на кожну функцію сайту
(пошук, рецепти і шефи, моніторинг, логи, стан системи, аналітика): так кожну
можна прочитати за хвилину. Доменні класи (прості дані) не малюємо, щоб не захаращувати.
Результат: docs/diagrams/*.dot, а якщо встановлено Graphviz — ще .svg і .png.

Запуск:  uv run python scripts/class_diagram.py
"""

import importlib
import inspect
import pkgutil
import shutil
import subprocess
import typing
from pathlib import Path

OUT = Path("docs/diagrams")
# Діаграма -> (пакет, класи, з яких починаємо: від них ідемо по залежностях)
DIAGRAMS = {
    "ingest_service": ("ingest_service", ["IngestScheduler"]),
    "writer_service": ("writer_service", ["RabbitRecipeConsumer"]),
    "query_1_search": ("query_service", ["SearchController"]),
    "query_2_recipes_chefs": (
        "query_service",
        ["RecipePagesController", "RecipeController", "ChefController"],
    ),
    "query_3_monitoring": ("query_service", ["MonitoringController", "ShadowReader"]),
    "query_4_logs": ("query_service", ["LogsController"]),
    "query_5_system": ("query_service", ["SystemController"]),
    "query_6_analytics": ("query_service", ["AnalyticsController"]),
}

# Шар за шляхом модуля: (частина шляху, назва рамки, колір)
LAYERS = [
    ("adapters.inbound", "Вхідні адаптери (контролери, споживач черги)", "#fde2d2"),
    ("facades", "Фасади", "#fff1c1"),
    ("services", "Сервіси (логіка)", "#dff3e3"),
    ("ports.inbound", "Вхідні порти (інтерфейси)", "#e6e6fa"),
    ("ports.outbound", "Вихідні порти (інтерфейси)", "#e6e6fa"),
    ("adapters.outbound", "Вихідні адаптери (Mongo, ES, Neo4j, Redis, RabbitMQ)", "#dbe9fb"),
    ("domain", "Домен", "#f2f2f2"),
]
SKIP_MODULES = ("main", "settings", "dto", "mappers")


def layer_of(module: str) -> int | None:
    for i, (part, _, _) in enumerate(LAYERS):
        if f".{part}." in f".{module}." or module.endswith(f".{part}"):
            return i
    return None


def collect(package: str) -> dict[str, type]:
    """Усі класи, оголошені в пакеті сервісу (крім службових модулів)."""
    pkg = importlib.import_module(package)
    classes: dict[str, type] = {}
    for info in pkgutil.walk_packages(pkg.__path__, package + "."):
        if info.name.rsplit(".", 1)[-1] in SKIP_MODULES:
            continue
        module = importlib.import_module(info.name)
        for name, cls in inspect.getmembers(module, inspect.isclass):
            if cls.__module__ == info.name and layer_of(info.name) is not None:
                classes[name] = cls
    return classes


def dependencies(cls: type, known: dict[str, type]) -> set[str]:
    """Класи, які приходять у конструктор (за анотаціями типів)."""
    try:
        hints = typing.get_type_hints(cls.__init__)
    except Exception:  # noqa: BLE001 — анотацію не вдалося розібрати: пропускаємо
        return set()
    names = set()
    for hint in hints.values():
        for candidate in (hint, *typing.get_args(hint)):
            name = getattr(candidate, "__name__", "")
            if name in known and known[name] is not cls:
                names.add(name)
    return names


def reachable(seeds: list[str], classes: dict[str, type]) -> dict[str, type]:
    """Класи, до яких можна дійти від seeds: залежності, порти та їх реалізації."""
    domain = len(LAYERS) - 1
    keep: dict[str, type] = {}
    todo = [s for s in seeds if s in classes]
    while todo:
        name = todo.pop()
        if name in keep or layer_of(classes[name].__module__) == domain:
            continue
        cls = keep[name] = classes[name]
        todo += list(dependencies(cls, classes))
        todo += [b.__name__ for b in cls.__bases__ if b.__name__ in classes]
        # хто реалізує цей порт (адаптер для вихідного порту, фасад для вхідного)
        todo += [n for n, c in classes.items() if cls in c.__bases__]
    return keep


def to_dot(package: str, classes: dict[str, type]) -> str:
    lines = [
        "digraph G {",
        '  rankdir=LR; newrank=true; fontname="Helvetica"; nodesep=0.15; ranksep=1.2;',
        '  node [shape=box, style="rounded,filled", fillcolor=white,'
        ' fontname="Helvetica", fontsize=10];',
        '  edge [fontname="Helvetica", fontsize=9];',
        f'  label="{package}: діаграма класів (згенеровано з коду)\\n'
        "суцільна стрілка з трикутником — клас реалізує інтерфейс;"
        ' пунктирна — отримує інший клас у конструкторі"; labelloc=t; fontsize=14;',
    ]
    for i, (_, title, color) in enumerate(LAYERS):
        members = [n for n, c in classes.items() if layer_of(c.__module__) == i]
        if not members:
            continue
        lines.append(f'  subgraph cluster_{i} {{ label="{title}"; style=filled; color="{color}";')
        for name in sorted(members):
            lines.append(f'    "{name}";')
        lines.append("  }")
    for name, cls in classes.items():
        for base in cls.__bases__:
            if base.__name__ in classes:
                lines.append(f'  "{name}" -> "{base.__name__}" [arrowhead=empty];')
        for dep in sorted(dependencies(cls, classes)):
            lines.append(f'  "{name}" -> "{dep}" [style=dashed, color="#777777"];')
    lines.append("}")
    return "\n".join(lines)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    has_dot = shutil.which("dot") is not None
    for old in OUT.glob("*"):
        old.unlink()
    for diagram, (package, seeds) in DIAGRAMS.items():
        dot_file = OUT / f"{diagram}.dot"
        classes = reachable(seeds, collect(package))
        dot_file.write_text(to_dot(diagram, classes) + "\n", encoding="utf-8")
        if has_dot:
            for fmt in ("svg", "png"):
                subprocess.run(
                    [
                        "dot",
                        f"-T{fmt}",
                        "-Gdpi=110",
                        str(dot_file),
                        "-o",
                        str(dot_file.with_suffix(f".{fmt}")),
                    ],
                    check=True,
                )
        print(
            f"{diagram}: {dot_file}"
            + (" (+ svg, png)" if has_dot else " (Graphviz не встановлено)")
        )


if __name__ == "__main__":
    main()
