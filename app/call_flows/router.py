from __future__ import annotations

import importlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from app.call_flows.core.models import SessionContext
from app.logger import logger

RoutePredicate = Callable[[SessionContext], bool]


@dataclass(frozen=True)
class Route:
    name: str
    session: type[Any]
    predicate: RoutePredicate
    priority: int = 100


_routes: dict[str, Route] = {}
_discovered = False


def register_route(name: str, *, predicate: RoutePredicate, priority: int = 100):
    def decorator(session: type[Any]):
        _routes[name] = Route(
            name=name,
            session=session,
            predicate=predicate,
            priority=priority,
        )
        return session

    return decorator


def discover_call_flows() -> None:
    global _discovered
    if _discovered:
        return

    flows_package = f"{__name__.rsplit('.', 1)[0]}.flows"
    flows_dir = Path(__file__).parent / "flows"
    for path in flows_dir.glob("*.py"):
        if path.stem == "__init__":
            continue
        try:
            importlib.import_module(f"{flows_package}.{path.stem}")
        except Exception:
            logger.exception("Failed to import call-flow module %s", path.stem)
    _discovered = True


def match_route(ctx: SessionContext) -> Route | None:
    discover_call_flows()
    for route in sorted(_routes.values(), key=lambda item: item.priority):
        try:
            if route.predicate(ctx):
                return route
        except Exception:
            logger.exception("Route predicate failed for %s", route.name)
    return None


def list_routes() -> list[Route]:
    discover_call_flows()
    return sorted(_routes.values(), key=lambda item: item.priority)
