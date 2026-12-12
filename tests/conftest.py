"""Test fixtures / fakes for the BMW CarData integration.

These tests intentionally avoid importing Home Assistant so the core API/auth
helpers can be unit-tested in a lightweight environment. A minimal fake aiohttp
session is provided to drive ``api.py`` without real network access.
"""

from __future__ import annotations

import importlib
import importlib.util
import json
import pathlib
import sys
import types

import pytest
from typing import Any

_PKG = "custom_components.bavariandata"
_BASE = pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "bavariandata"


def _ensure_synthetic_package() -> None:
    """Register a synthetic package so HA-free submodules import in isolation.

    The real ``custom_components/bavariandata/__init__.py`` pulls in Home
    Assistant. We register lightweight namespace stand-ins with the correct
    ``__path__`` so ``from .const import ...`` style relative imports resolve to
    the real source files without executing the heavy package init.
    """

    if "custom_components" not in sys.modules:
        cc = types.ModuleType("custom_components")
        cc.__path__ = [str(_BASE.parent)]
        sys.modules["custom_components"] = cc
    if _PKG not in sys.modules:
        pkg = types.ModuleType(_PKG)
        pkg.__path__ = [str(_BASE)]
        sys.modules[_PKG] = pkg


def load_module(name: str):
    """Load ``custom_components.bavariandata.<name>`` in isolation.

    Dotted names address submodules of a subpackage (``history.models``); the
    intervening packages are registered synthetically too, so their relative
    imports resolve without running any real ``__init__``.
    """

    _ensure_synthetic_package()
    full = f"{_PKG}.{name}"
    if full in sys.modules:
        return sys.modules[full]

    parts = name.split(".")
    for depth in range(1, len(parts)):
        sub = f"{_PKG}.{'.'.join(parts[:depth])}"
        if sub not in sys.modules:
            mod = types.ModuleType(sub)
            mod.__path__ = [str(_BASE.joinpath(*parts[:depth]))]
            sys.modules[sub] = mod

    spec = importlib.util.spec_from_file_location(full, _BASE.joinpath(*parts).with_suffix(".py"))
    module = importlib.util.module_from_spec(spec)
    sys.modules[full] = module
    spec.loader.exec_module(module)
    return module


class FakeResponse:
    def __init__(self, status: int, body: Any, headers: dict[str, str] | None = None):
        self.status = status
        self._body = body
        self.headers = headers or {}

    async def __aenter__(self) -> FakeResponse:
        return self

    async def __aexit__(self, *exc) -> bool:
        return False

    async def text(self) -> str:
        if isinstance(self._body, (dict, list)):
            return json.dumps(self._body)
        if self._body is None:
            return ""
        if isinstance(self._body, bytes):
            return self._body.decode("utf-8", "ignore")
        return str(self._body)

    async def read(self) -> bytes:
        if isinstance(self._body, bytes):
            return self._body
        return (await self.text()).encode("utf-8")

    async def json(self, content_type: str | None = None) -> Any:
        """Mirror aiohttp's ``json()``; ``content_type`` is accepted and ignored."""

        if isinstance(self._body, (dict, list)):
            return self._body
        return json.loads(await self.text())


class FakeSession:
    """Records requests and replays a queue of FakeResponse objects."""

    def __init__(self, responses: list[FakeResponse]):
        self._responses = list(responses)
        self.calls: list[dict[str, Any]] = []

    def request(self, method, url, **kwargs):
        self.calls.append({"method": method, "url": url, **kwargs})
        return self._responses.pop(0)


@pytest.fixture(autouse=True)
def _close_open_harnesses():
    """Close every coordinator harness a test left open.

    Closing undoes the harness's patches and writes its trace (``trace.py``);
    a test that builds one without ``with`` would otherwise leave both behind.
    Looked up lazily so tests that never touch the harness don't import it.
    """

    yield
    harness = sys.modules.get(f"{__package__}.harness") if __package__ else None
    for open_harness in list(getattr(harness, "OPEN_HARNESSES", ())):
        open_harness.close()


def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "solo: asserts something account-wide (a count over every car), so twin "
        "mode (BAVARIANDATA_TWIN) leaves this test's account to its one car",
    )


@pytest.fixture(autouse=True)
def _solo_without_twin(request, monkeypatch):
    if request.node.get_closest_marker("solo") is not None:
        monkeypatch.delenv("BAVARIANDATA_TWIN", raising=False)


# The sensor platform and the modules its entity classes live in: the source
# checks that look for a sensor class read them as one.
SENSOR_FILES = (
    "sensor.py",
    "sensor_restore.py",
    "sensor_account.py",
    "sensor_charging.py",
    "sensor_history.py",
    "sensor_tyres.py",
)


def sensor_source() -> str:
    """The sensor modules' source, one after another (``ast.parse`` takes it whole)."""

    import pathlib

    package = pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "bavariandata"
    sources = [(package / name).read_text(encoding="utf-8") for name in SENSOR_FILES]
    return "\n".join(sources)
