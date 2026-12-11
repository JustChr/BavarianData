"""Every handler given to Home Assistant's dispatcher or timers runs on the loop.

Home Assistant runs a plain function it is handed (``async_dispatcher_connect``,
``async_track_time_change``, ``async_call_later`` ...) in its executor unless it
is marked ``@callback`` or is a coroutine function. A handler run there reads
the coordinator from a worker thread while the loop writes it, once per
heartbeat or reading of every car (review 2026-12-05 C10, 2026-12-11 N2).
``descriptor_router`` calls its subscribers itself, on the loop, so it is not
one of these.

Read from the source, so it needs no Home Assistant.
"""

from __future__ import annotations

import ast
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1] / "custom_components" / "bavariandata"

# Helper -> the position of the handler among its arguments.
HANDLER_AT = {
    "async_dispatcher_connect": 2,
    "async_track_time_change": 1,
    "async_track_time_interval": 1,
    "async_track_point_in_time": 1,
    "async_track_point_in_utc_time": 1,
    "async_track_state_change_event": 2,
    "async_call_later": 2,
    "async_at_started": 1,
    "async_listen": 1,
    "async_listen_once": 1,
}


def _name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def _is_callback(func: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    if isinstance(func, ast.AsyncFunctionDef):
        return True
    return any(_name(d) == "callback" for d in func.decorator_list)


class _Finder(ast.NodeVisitor):
    """The helper calls, each with the functions in scope where it is made."""

    def __init__(self) -> None:
        self.found: list[tuple[int, str, ast.AST, dict[str, ast.AST], dict[str, ast.AST]]] = []
        self._scopes: list[dict[str, ast.AST]] = [{}]
        self._methods: list[dict[str, ast.AST]] = [{}]

    def visit_Module(self, node: ast.Module) -> None:
        self._scopes[0] = _defs(node.body)
        self.generic_visit(node)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self._methods.append(_defs(node.body))
        self.generic_visit(node)
        self._methods.pop()

    def _visit_func(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        self._scopes.append(_defs(node.body))
        self.generic_visit(node)
        self._scopes.pop()

    visit_FunctionDef = _visit_func
    visit_AsyncFunctionDef = _visit_func

    def visit_Call(self, node: ast.Call) -> None:
        helper = _name(node.func)
        at = HANDLER_AT.get(helper or "")
        if at is not None and len(node.args) > at:
            scope: dict[str, ast.AST] = {}
            for level in self._scopes:
                scope.update(level)
            self.found.append((node.lineno, helper, node.args[at], scope, self._methods[-1]))
        self.generic_visit(node)


def _defs(body: list[ast.stmt]) -> dict[str, ast.AST]:
    """The functions defined in ``body``, inside its ``if``/``for``/``with``/``try`` too."""

    found: dict[str, ast.AST] = {}
    for stmt in body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            found[stmt.name] = stmt
        elif not isinstance(stmt, ast.ClassDef):
            for field in ("body", "orelse", "finalbody", "handlers"):
                inner = getattr(stmt, field, None)
                if isinstance(inner, list):
                    found.update(
                        _defs([s for s in inner if isinstance(s, ast.stmt)])
                        if field != "handlers"
                        else {k: v for h in inner for k, v in _defs(h.body).items()}
                    )
    return found


# Home Assistant's own entity methods, marked @callback there.
HA_CALLBACKS = frozenset({"async_write_ha_state"})

# Stands for a handler already marked where it is passed.
_MARKED = ast.Pass()


def _resolve(handler: ast.AST, scope: dict, methods: dict) -> ast.AST | None:
    if isinstance(handler, ast.Call) and _name(handler.func) == "partial" and handler.args:
        return _resolve(handler.args[0], scope, methods)
    if isinstance(handler, ast.Call) and _name(handler.func) == "callback":
        # Wrapped at the call: ``callback(due)`` marks it there.
        return _MARKED
    if isinstance(handler, ast.Attribute) and handler.attr in HA_CALLBACKS:
        return _MARKED
    if isinstance(handler, ast.Attribute) and _name(handler.value) == "self":
        return methods.get(handler.attr)
    if isinstance(handler, ast.Name):
        return scope.get(handler.id)
    return None


def _handlers() -> tuple[list[str], list[str]]:
    off_loop: list[str] = []
    unresolved: list[str] = []
    for path in sorted(PACKAGE.rglob("*.py")):
        finder = _Finder()
        finder.visit(ast.parse(path.read_text(encoding="utf-8")))
        where = path.relative_to(PACKAGE).as_posix()
        for line, helper, handler, scope, methods in finder.found:
            func = _resolve(handler, scope, methods)
            label = f"{where}:{line} {helper}({ast.unparse(handler)})"
            if isinstance(handler, ast.Lambda) or func is None:
                unresolved.append(label)
            elif func is not _MARKED and not _is_callback(func):  # type: ignore[arg-type]
                off_loop.append(label)
    return off_loop, unresolved


def test_every_handler_runs_on_the_loop():
    off_loop, _unresolved = _handlers()
    assert off_loop == [], "mark these @callback (or make them async):\n" + "\n".join(off_loop)


def test_every_handler_can_be_checked():
    # A handler this test can't find (a lambda, one passed in from elsewhere)
    # would escape the rule above; resolve it to a named, decorated function.
    _off_loop, unresolved = _handlers()
    assert unresolved == [], "\n".join(unresolved)
