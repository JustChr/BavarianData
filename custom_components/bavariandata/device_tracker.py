"""Device tracker for BMW CarData vehicles."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

from homeassistant.components.device_tracker import SourceType, TrackerEntity
from homeassistant.components.http.auth import async_sign_path
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_HOME
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.util import dt as dt_util

from .const import DOMAIN, SIGNAL_VEHICLE_IMAGE
from .coordinator import CardataCoordinator
from .entity import CardataEntity
from .gps_fix import FixGate

PARALLEL_UPDATES = 0

_LOGGER = logging.getLogger(__name__)

LOCATION_DESCRIPTORS = (
    "vehicle.cabin.infotainment.navigation.currentLocation.latitude",
    "vehicle.cabin.infotainment.navigation.currentLocation.longitude",
    "vehicle.trip.segment.end.vehicleLocation.gpsPosition.latitude",
    "vehicle.trip.segment.end.vehicleLocation.gpsPosition.longitude",
)
# What the tracker shows: the car's live position (the segment's end only
# creates a tracker, above).
DESC_LAT, DESC_LON = LOCATION_DESCRIPTORS[0], LOCATION_DESCRIPTORS[1]

# The car's picture on Home Assistant's map is the image entity's own address,
# signed: the map loads it without a login header. The image entity's token
# changes every 5 minutes, and following it would write the tracker's state as
# often; a signature lasts PICTURE_VALID and is renewed every PICTURE_RENEW, so
# the tracker writes its state for the picture twice a week. HA forgets its
# signing key on a restart, and the tracker signs again when it starts.
PICTURE_VALID = timedelta(days=7)
PICTURE_RENEW = timedelta(days=3)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the BMW CarData tracker from config entry."""
    runtime_data = getattr(config_entry, "runtime_data", None)
    if not runtime_data:
        return

    coordinator: CardataCoordinator = runtime_data.coordinator
    trackers: dict[str, CardataDeviceTracker] = {}

    def ensure_tracker(vin: str) -> None:
        if vin in trackers:
            return
        tracker = CardataDeviceTracker(coordinator, vin)
        trackers[vin] = tracker
        async_add_entities([tracker])
        _LOGGER.debug("Created device tracker for VIN: %s", vin)

    # Re-create trackers the registry already knows about, rather than waiting
    # for BMW to stream a location again -- which can take hours. Without this a
    # tracker restored after a restart stays an unavailable ghost until the next
    # GPS push; the entity has to exist for RestoreEntity to seed its position.
    entity_registry = er.async_get(hass)
    for entity_entry in er.async_entries_for_config_entry(entity_registry, config_entry.entry_id):
        if entity_entry.disabled_by is not None:
            continue
        if entity_entry.domain == "device_tracker" and entity_entry.unique_id.endswith("_tracker"):
            ensure_tracker(entity_entry.unique_id[: -len("_tracker")])

    for vin in coordinator.data.keys():
        ensure_tracker(vin)

    def handle_location(vin: str, _descriptor: str) -> None:
        ensure_tracker(vin)

    # Any car's first fix creates its tracker.
    config_entry.async_on_unload(
        coordinator.router.subscribe(None, LOCATION_DESCRIPTORS, handle_location)
    )


class CardataDeviceTracker(CardataEntity, TrackerEntity):
    """BMW CarData device tracker."""

    _attr_translation_key = "car"
    _attr_name = None
    # A signed address doesn't belong in the database, and it is renewed anyway.
    _unrecorded_attributes = frozenset({"entity_picture"})

    def __init__(self, coordinator: CardataCoordinator, vin: str) -> None:
        """Initialize the tracker."""
        super().__init__(coordinator, vin, "device_tracker")
        self._attr_unique_id = f"{vin}_tracker"
        self._fix = FixGate()
        self._picture: str | None = None
        self._picture_of: str | None = None  # the image entity it shows

    @property
    def force_update(self) -> bool:
        """Write only what changed.

        Home Assistant's tracker forces every write into the state machine
        when it isn't polled (``_attr_force_update`` doesn't reach it), and BMW
        repeats an unchanged position several times a minute while the car is
        awake: 94 % of the i5's tracker rows were copies of the one before.
        """
        return False

    async def async_added_to_hass(self) -> None:
        """Handle entity added to Home Assistant."""
        await super().async_added_to_hass()
        await self._async_restore_location()
        self._offer_fix()
        self._picture = self._signed_picture()
        self.async_on_remove(
            self._coordinator.router.subscribe(self.vin, (DESC_LAT, DESC_LON), self._handle_update)
        )
        self.async_on_remove(
            async_dispatcher_connect(self.hass, SIGNAL_VEHICLE_IMAGE, self._handle_image)
        )
        self.async_on_remove(
            async_track_time_interval(self.hass, self._renew_picture, PICTURE_RENEW)
        )
        # The image entity registered after the tracker, renamed or turned off.
        self.async_on_remove(
            self.hass.bus.async_listen(er.EVENT_ENTITY_REGISTRY_UPDATED, self._handle_registry)
        )

    def _image_entity(self) -> str | None:
        """The car's image entity, unless it is missing or turned off."""
        registry = er.async_get(self.hass)
        entity_id = registry.async_get_entity_id("image", DOMAIN, f"{self._vin}_vehicle_image")
        entry = registry.async_get(entity_id) if entity_id else None
        if entry is None or entry.disabled_by is not None:
            return None
        return entry.entity_id

    def _signed_picture(self) -> str | None:
        """The car's picture for the map, or ``None`` without an image entity."""
        self._picture_of = entity_id = self._image_entity()
        if entity_id is None:
            return None
        return async_sign_path(
            self.hass, f"/api/image_proxy/{entity_id}", PICTURE_VALID, use_content_user=True
        )

    @callback
    def _renew_picture(self, _now: datetime | None = None) -> None:
        picture = self._signed_picture()
        if picture is None and self._picture is None:
            return
        self._picture = picture
        self.async_write_ha_state()

    @callback
    def _handle_registry(self, event: Event[er.EventEntityRegistryUpdatedData]) -> None:
        if event.data["entity_id"].startswith("image.") and (
            self._image_entity() != self._picture_of
        ):
            self._renew_picture()

    @callback
    def _handle_image(self, vin: str) -> None:
        """A new picture (or the image entity's first): a new address busts the cache."""
        if vin == self._vin:
            self._renew_picture()

    @property
    def entity_picture(self) -> str | None:
        """The car's picture, which Home Assistant's map shows as the marker."""
        return self._picture

    async def _async_restore_location(self) -> None:
        """Show where the car was last left instead of "unknown" after a restart.

        BMW only streams a location occasionally, so without this the map point
        would blank on every restart until the next GPS push (potentially hours).
        Seed the coordinator so the ``latitude``/``longitude`` properties resolve
        the restored position unchanged, and only until live data supersedes it.
        """
        lat_desc, lon_desc = DESC_LAT, DESC_LON
        if self._coordinator.get_state(self._vin, lat_desc) is not None:
            return  # A live location already arrived; nothing to restore.
        last_state = await self.async_get_last_state()
        if not last_state or last_state.state in ("unknown", "unavailable"):
            return
        lat = last_state.attributes.get("latitude")
        lon = last_state.attributes.get("longitude")
        if lat is None or lon is None:
            return
        timestamp = last_state.last_changed.isoformat() if last_state.last_changed else None
        self._coordinator.restore_descriptor_state(self._vin, lat_desc, lat, None, timestamp)
        self._coordinator.restore_descriptor_state(self._vin, lon_desc, lon, None, timestamp)

    def _offer_fix(self) -> bool:
        """Hand the newest halves to the gate; True when the position moved."""
        lat = self._coordinator.get_state(self._vin, DESC_LAT)
        lon = self._coordinator.get_state(self._vin, DESC_LON)
        return self._fix.offer(
            lat.value if lat else None,
            lat.timestamp if lat else None,
            lon.value if lon else None,
            lon.timestamp if lon else None,
            dt_util.utcnow(),
        )

    def _handle_update(self, _vin: str, _descriptor: str) -> None:
        """A new half of a fix for this car (the router hands it only those)."""
        if self._offer_fix():
            self.schedule_update_ha_state()

    @property
    def state(self) -> str | None:
        """Home Assistant's answer, with the account's own home zone as ``home``.

        With a home zone other than Home Assistant's Home (#382), the car is
        ``home`` inside that zone, and HA's Home is just a place by its name.
        """
        state = super().state
        places = self._coordinator.places
        if state is None or not places.home_is_custom():
            return state
        if state == STATE_HOME:
            ha_home = self.hass.states.get("zone.home")
            return ha_home.name if ha_home is not None else state
        home = places.home_state()
        if home is not None and state == home.name:
            return STATE_HOME
        return state

    @property
    def source_type(self) -> SourceType:
        """Return the source type of the device."""
        return SourceType.GPS

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return entity specific state attributes."""
        return self._basic_data_attributes()

    @property
    def latitude(self) -> float | None:
        """Return latitude value of the device (a whole fix only, see ``gps_fix``)."""
        position = self._fix.position
        return position[0] if position else None

    @property
    def longitude(self) -> float | None:
        """Return longitude value of the device (a whole fix only, see ``gps_fix``)."""
        position = self._fix.position
        return position[1] if position else None
