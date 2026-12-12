"""What a loaded account holds while it runs: ``entry.runtime_data``."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Any

import aiohttp
from homeassistant.config_entries import ConfigEntry

from .abrp_push import AbrpPush
from .account_rest import AccountRest
from .spritmonitor_push import SpritmonitorPush
from .bridge import VehicleBridge
from .container import (
    CardataContainerManager,
)
from .coordinator import CardataCoordinator
from .coverage_store import CoverageStore
from .history.backfill import StatisticsPublisher
from .history.store import HistoryStore
from .quota import QuotaManager
from .reauth import ReauthGate
from .rest import RestGateway, TokenKeeper
from .stream import CardataStreamManager
from .tyre_store import TyreStore

_LOGGER = logging.getLogger(__name__)


@dataclass
class CardataRuntimeData:
    """Everything a loaded config entry holds, on ``entry.runtime_data``.

    Built in order by ``async_setup_entry`` and taken apart by
    ``async_unload_entry``. The optional parts exist only when their feature
    is on.
    """

    stream: CardataStreamManager
    refresh_task: asyncio.Task[Any]
    session: aiohttp.ClientSession
    coordinator: CardataCoordinator
    # The entry's containers by ``ContainerKind.key`` (container.py).
    containers: dict[str, CardataContainerManager]
    # Set to have the token-refresh loop refresh now instead of at its next turn.
    refresh_wake: asyncio.Event
    # The way into BMW's REST API (rest.py): every request takes its token from
    # ``tokens`` and its quota slot through ``rest``.
    tokens: TokenKeeper
    rest: RestGateway
    history: HistoryStore | None = None
    statistics: StatisticsPublisher | None = None
    coverage: CoverageStore | None = None
    tyre: TyreStore | None = None
    bridge: VehicleBridge | None = None
    abrp: AbrpPush | None = None
    spritmonitor: SpritmonitorPush | None = None
    bootstrap_task: asyncio.Task[Any] | None = None
    quota_manager: QuotaManager | None = None
    telematic_task: asyncio.Task[Any] | None = None
    # Whether a reauth flow is open, and when we last tried (reauth.py).
    reauth: ReauthGate = field(default_factory=ReauthGate)
    # VINs whose basic data has been fetched (or attempted) since this entry
    # loaded, so a car that BMW answers nothing for cannot spend a quota
    # request on every stream message. See async_on_new_vehicle.
    basic_data_attempted: set[str] = field(default_factory=set)
    # Held while the container is checked and, if need be, created or replaced,
    # so two fetches at once cannot both create one.
    container_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    # The account's REST work (``account._account``): one per load, so what it
    # remembers for the run -- the containers it already remade -- holds.
    account_rest: AccountRest | None = None


# Per-entry runtime lives on ``entry.runtime_data`` (HA 2026.3+), so a typed
# ConfigEntry alias gives callers ``entry.runtime_data`` with the right type and
# removes the old ``hass.data[DOMAIN][entry.entry_id]`` lookups. Process-wide
# state (registered services, the shared vehicle-image cache) still lives on
# ``hass.data[DOMAIN]``.
CardataConfigEntry = ConfigEntry[CardataRuntimeData]
