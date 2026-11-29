"""Helpers for managing BMW CarData containers."""

from __future__ import annotations

import asyncio
import logging
import hashlib
from dataclasses import dataclass
from typing import Any, cast
from collections.abc import Iterable

from .api import CardataApiError, async_request_json
from .const import (
    HV_BATTERY_CONTAINER_NAME,
    HV_BATTERY_CONTAINER_PURPOSE,
    HV_BATTERY_DESCRIPTORS,
)
from .debug import debug_enabled
from .descriptors import container_descriptors
from .rest import CardataQuotaError, RestGateway

_LOGGER = logging.getLogger(__name__)


class CardataContainerError(Exception):
    """Raised when BMW CarData container management fails."""

    def __init__(
        self, message: str, *, status: int | None = None, error_id: str | None = None
    ) -> None:
        super().__init__(message)
        self.status = status
        # BMW's ``CU-xxx`` code, e.g. CU-124 for "maximum number of containers".
        self.error_id = error_id


@dataclass(frozen=True)
class ContainerKind:
    """One of the integration's containers: what it holds and where its id is kept."""

    key: str
    name: str
    purpose: str
    descriptors: tuple[str, ...]
    # The config entry's keys for the container's id and descriptor signature.
    id_key: str
    signature_key: str
    # Names of containers this kind replaced, deleted with its own stale ones.
    retired_names: tuple[str, ...] = ()


# Everything BMW cannot stream (the container is those fields' only route into
# Home Assistant) plus the battery keys, so a fresh install shows values before
# the first stream message, and a restart's catch-up sees a charge's state.
# One GET returns the lot.
#
# BMW answers a container holding one field it won't serve with a bare
# ``CU-400`` for the whole request, naming no field. From 16 Oct 2026 it did so
# for ``conditionBasedServices`` for about a week (#130/#142), so v0.9.20 to
# v0.9.24 fetched that field from a container of its own. BMW has answered it
# since 23 Oct, and it is back in here.
FULL = ContainerKind(
    key="full",
    name=HV_BATTERY_CONTAINER_NAME,
    purpose=HV_BATTERY_CONTAINER_PURPOSE,
    descriptors=tuple(container_descriptors(HV_BATTERY_DESCRIPTORS)),
    id_key="hv_container_id",
    signature_key="hv_descriptor_signature",
    # v0.9.20-beta.6's fallback for a refused car, and the service items'
    # container of v0.9.20 to v0.9.24.
    retired_names=("BavarianData non-streamable", "BavarianData service items"),
)
KINDS = (FULL,)
# What v0.9.20-beta.6 kept in the entry for its fallback container, and
# v0.9.20 to v0.9.24 for the service items'.
RETIRED_ENTRY_KEYS = (
    "base_container_id",
    "base_descriptor_signature",
    "rest_base_vins",
    "service_container_id",
    "service_descriptor_signature",
)


class CardataContainerManager:
    """Ensure one of the integration's containers exists.

    Every request goes through the account's :class:`~.rest.RestGateway`, so it
    carries a valid token and spends one of the day's requests. Raises
    ``CardataAuthError`` when no token can be had, and
    :class:`CardataContainerError` for anything else.
    """

    def __init__(
        self,
        *,
        rest: RestGateway,
        entry_id: str,
        initial_container_id: str | None = None,
        kind: ContainerKind = FULL,
        descriptors: Iterable[str] | None = None,
    ) -> None:
        self._rest = rest
        self._entry_id = entry_id
        self.kind = kind
        self._container_id: str | None = initial_container_id
        self._lock = asyncio.Lock()
        # ``descriptors`` widens the kind's own set (the entry's data groups);
        # the kind's set stays the fallback BMW is known to accept.
        self._desired_descriptors = tuple(descriptors) if descriptors else kind.descriptors
        self._descriptor_signature = self.compute_signature(self._desired_descriptors)

    @property
    def container_id(self) -> str | None:
        """Return the currently known container identifier."""

        return self._container_id

    @property
    def descriptor_signature(self) -> str:
        """Return the signature for the desired descriptor set."""

        return self._descriptor_signature

    @staticmethod
    def compute_signature(descriptors: Iterable[str]) -> str:
        """Return a stable signature for a descriptor collection."""

        normalized = sorted(dict.fromkeys(descriptors))
        joined = "|".join(normalized)
        return hashlib.sha1(joined.encode("utf-8")).hexdigest()

    def sync_from_entry(self, container_id: str | None) -> None:
        """Synchronize the known container id with stored config data."""

        self._container_id = container_id

    async def async_ensure_hv_container(self) -> str:
        """Ensure the container exists.

        An entry without a container is new, or was removed and added again.
        Removing an entry never deleted its container, so before creating one
        this clears the integration's containers an earlier entry left behind:
        each re-add used to leave one more against BMW's limit of about ten
        (``CU-124``). BMW's listing names no container's fields, so telling a
        reusable one apart would cost a request of its own; a fresh one costs
        the same. Deleting first is safe here, as this entry has none to lose,
        and frees room if the account is already full.
        """

        async with self._lock:
            if self._container_id:
                if debug_enabled():
                    _LOGGER.debug(
                        "[%s] Using cached HV container %s without validation",
                        self._entry_id,
                        self._container_id,
                    )
                return self._container_id

            try:
                containers = await self._list_containers()
            except CardataContainerError as err:
                # Not worth failing the setup over; the leftovers just stay.
                _LOGGER.warning(
                    "[%s] Could not list containers before creating one: %s", self._entry_id, err
                )
                containers = []
            await self._delete_own(containers, keep=None)

            created_id = await self._create_container()
            self._container_id = created_id
            _LOGGER.info(
                "[%s] Created the %s container %s", self._entry_id, self.kind.key, created_id
            )
            return created_id

    async def async_reset_hv_container(self) -> str:
        """Replace this kind's containers with a fresh one."""

        async with self._lock:
            containers = await self._list_containers()

            # Create before deleting. The reverse order would leave the entry
            # with no container at all if BMW rejects the new one (e.g. a
            # descriptor it no longer accepts), and the old one is still a
            # working fallback until the replacement exists.
            new_id = await self._create_container()
            self._container_id = new_id
            _LOGGER.info(
                "[%s] Replaced the %s container; new container id %s",
                self._entry_id,
                self.kind.key,
                new_id,
            )

            await self._delete_own(containers, keep=new_id)
            return new_id

    async def _delete_own(self, containers: list[dict[str, Any]], *, keep: str | None) -> None:
        """Delete the integration's containers in ``containers``, except ``keep``.

        One that cannot be deleted is logged and skipped; the rest still go.
        """

        deleted_ids: list[str] = []
        for container in containers:
            container_id = container.get("containerId")
            if not isinstance(container_id, str) or container_id == keep:
                continue
            # BMW lists a container for a while after accepting its deletion,
            # and deleting it again still costs a request; only an active one
            # (or one listed without a state) is worth it.
            if container.get("state") not in (None, "ACTIVE"):
                continue
            if not self._matches_hv_container(container):
                continue
            try:
                await self._delete_container(container_id)
            except CardataContainerError as err:
                _LOGGER.warning(
                    "[%s] Failed to delete container %s: %s",
                    self._entry_id,
                    container_id,
                    err,
                )
                continue
            deleted_ids.append(container_id)

        if deleted_ids:
            _LOGGER.info(
                "[%s] Deleted %s stale %s container(s)",
                self._entry_id,
                len(deleted_ids),
                self.kind.key,
            )

    async def _create_container(self) -> str:
        try:
            return await self._post_container(self._desired_descriptors)
        except CardataContainerError as err:
            # One key BMW stops accepting fails the whole creation (CU-402).
            # The wide set is the one at risk: fall back to the kind's own,
            # so the daily refresh keeps its fields until a release drops it.
            if err.error_id != "CU-402" or self._desired_descriptors == self.kind.descriptors:
                raise
            _LOGGER.warning(
                "[%s] BMW refused a field of the %s container (%s); "
                "using the smaller set it is known to accept",
                self._entry_id,
                self.kind.key,
                err,
            )
            return await self._post_container(self.kind.descriptors)

    async def _post_container(self, descriptors: Iterable[str]) -> str:
        payload = {
            "name": self.kind.name,
            "purpose": self.kind.purpose,
            "technicalDescriptors": list(descriptors),
        }
        response = await self._request("POST", "/customers/containers", json_body=payload)
        container_id = response.get("containerId") if isinstance(response, dict) else None
        if not container_id:
            raise CardataContainerError("Container creation response missing containerId")
        return cast(str, container_id)

    async def _list_containers(self) -> list[dict[str, Any]]:
        response = await self._request("GET", "/customers/containers")
        if isinstance(response, list):
            containers = [item for item in response if isinstance(item, dict)]
        elif isinstance(response, dict):
            possible = response.get("containers")
            if isinstance(possible, list):
                containers = [item for item in possible if isinstance(item, dict)]
            else:
                containers = []
        else:
            containers = []
        return containers

    def _matches_hv_container(self, container: dict[str, Any]) -> bool:
        if not isinstance(container, dict):
            return False
        purpose = container.get("purpose")
        name = container.get("name")
        descriptors = container.get("technicalDescriptors")
        signature = None
        if isinstance(descriptors, list):
            signature = self.compute_signature(
                [item for item in descriptors if isinstance(item, str)]
            )
        return any(
            [
                isinstance(purpose, str) and purpose == self.kind.purpose,
                isinstance(name, str) and name in (self.kind.name, *self.kind.retired_names),
                signature == self._descriptor_signature,
            ]
        )

    async def _delete_container(self, container_id: str) -> None:
        try:
            await self._request("DELETE", f"/customers/containers/{container_id}")
        except CardataContainerError as err:
            if err.status == 404:
                if debug_enabled():
                    _LOGGER.debug(
                        "[%s] Container %s already deleted",
                        self._entry_id,
                        container_id,
                    )
                return
            raise

    async def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
    ) -> Any:
        async def send(session: Any, access_token: str) -> Any:
            if debug_enabled():
                _LOGGER.debug("[%s] %s %s", self._entry_id, method, path)
            return await async_request_json(
                session, method, path, access_token, json_body=json_body
            )

        # Container calls count against the daily quota like any other
        # CarData request: BMW's limit covers "the use of the CarData APIs".
        try:
            return await self._rest.call(send, what=f"{method} containers")
        except CardataQuotaError as err:
            raise CardataContainerError(f"Request not sent: {err}") from err
        except CardataApiError as err:
            raise CardataContainerError(str(err), status=err.status, error_id=err.error_id) from err
