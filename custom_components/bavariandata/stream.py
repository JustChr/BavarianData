"""Handle BMW CarData MQTT streaming."""

from __future__ import annotations

import asyncio
import concurrent.futures
import json
import logging
import random
import ssl
import threading
import time
from typing import Any, Protocol
from collections.abc import Awaitable, Callable, Coroutine

# ``paho-mqtt`` stays declared in ``manifest.json`` even though Home Assistant
# also ships it for its own ``mqtt`` integration. The official container image
# pre-installs every integration requirement, so it is already present there --
# but a Home Assistant Core (pip venv) install only installs a requirement when
# an integration that declares it is set up, and a user who never configures the
# built-in MQTT integration would have no paho at all. Core constrains the
# version to ``==2.1.0`` in ``package_constraints.txt``, which our ``>=2.1.0``
# resolves cleanly against, so declaring it can never pull a conflicting build.
import paho.mqtt.client as mqtt
from paho.mqtt.enums import CallbackAPIVersion
from paho.mqtt.properties import Properties
from paho.mqtt.reasoncodes import ReasonCode

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import DOMAIN
from .debug import debug_enabled
from .stream_health import REFUSED_RENEWED

_LOGGER = logging.getLogger(__name__)

# ``coordinator.async_handle_message``: one decoded stream message.
MessageCallback = Callable[[dict[str, Any]], Coroutine[Any, Any, None]]


class StatusCallback(Protocol):
    """``coordinator.async_handle_connection_event``: a status and, for a drop, why."""

    def __call__(self, status: str, *, reason: str | None = None) -> Coroutine[Any, Any, None]: ...


# BMW's MQTTv3 CONNACK/DISCONNECT numeric codes are surfaced by paho 2.x's
# VERSION2 callbacks as their MQTTv5 equivalents: 4 ("bad user name or
# password") -> 134 and 5 ("not authorized") -> 135. A clean disconnect is 0.
_RC_BAD_CREDENTIALS = 134
_RC_NOT_AUTHORIZED = 135
# How long to wait before trying again once a renewed token was refused as well.
# The login works then: BMW keeps the account's one stream for the client that
# holds it and refuses every other with rc=5 (measured 2026-11-20). Without this
# the stream would wait for the next token renewal, about 45 minutes, after the
# other client let go.
HELD_RETRY_S = 300.0
# BMW refuses a reconnect within this long of a disconnect with rc=5 on purpose
# (BMW support, 2026-11-02); such a refusal is retried, not taken as a login
# problem.
TRANSIENT_REFUSAL_S = 10.0


def _log_future_exception(future: concurrent.futures.Future[Any]) -> None:
    """Surface exceptions from coroutines scheduled off the MQTT network thread.

    ``run_coroutine_threadsafe`` hands back a future nobody awaits, so without
    this a regression in the message callback -- or any other scheduled
    coroutine -- would fail completely silently. This runs on the event loop
    once the coroutine finishes.
    """

    if future.cancelled():
        return
    exc = future.exception()
    if exc is not None:
        _LOGGER.error("BMW CarData stream task failed: %s", exc, exc_info=exc)


class CardataStreamManager:
    """Manage the MQTT connection to BMW CarData."""

    def __init__(
        self,
        *,
        hass: HomeAssistant,
        client_id: str,
        gcid: str,
        id_token: str,
        host: str,
        port: int,
        keepalive: int,
        config_entry: ConfigEntry,
        error_callback: Callable[[str], Awaitable[None]] | None = None,
    ) -> None:
        self.hass = hass
        self._config_entry = config_entry
        self._client_id = client_id
        self._gcid = gcid
        self._password = id_token
        self._host = host
        self._port = port
        self._keepalive = keepalive
        self._client: mqtt.Client | None = None
        self._message_callback: MessageCallback | None = None
        self._error_callback = error_callback
        self._reauth_notified = False
        self._unauthorized_retry_in_progress = False
        self._awaiting_new_credentials = False
        # The retry while another client holds the stream (``HELD_RETRY_S``).
        self._held_retry_task: asyncio.Task[Any] | None = None
        self._status_callback: StatusCallback | None = None
        # Retry delays: equal jitter on a ceiling that doubles per failed attempt
        # from _min_reconnect_interval up to _max_backoff. The attempt count only
        # starts over once a connection has stayed up for _stable_after seconds.
        self._backoff_attempt = 0
        # Failed attempts in the current outage: its first failure and its
        # recovery are logged, the attempts in between only at debug level.
        self._connect_failures = 0
        self._max_backoff = 120.0
        self._stable_after = 60.0
        self._connected_at: float | None = None
        self._last_disconnect: float | None = None
        self._disconnect_future: asyncio.Future[None] | None = None
        self._retry_task: asyncio.Task[Any] | None = None
        # Bumped by every stop. A retry scheduled before a stop must not outlive
        # it, or a reload would end up with two streams for one account.
        self._stop_generation = 0
        # Set once by async_shutdown (unloading the entry); nothing connects after.
        self._closed = False
        self._min_reconnect_interval = 10.0
        self._connect_lock = asyncio.Lock()
        # Guards ``_client`` between paho's network thread and the loop's executor.
        self._client_lock = threading.Lock()

    async def async_start(self) -> None:
        async with self._connect_lock:
            await self._async_start_locked()

    async def _async_start_locked(self) -> None:
        self._disconnect_future = None
        if self._last_disconnect is not None:
            elapsed = time.monotonic() - self._last_disconnect
            delay = self._min_reconnect_interval - elapsed
            if delay > 0:
                if debug_enabled():
                    _LOGGER.debug(
                        "Waiting %.1fs before starting BMW MQTT client",
                        delay,
                    )
                await asyncio.sleep(delay)
        await self.hass.async_add_executor_job(self._start_client)

    async def async_stop(self) -> None:
        async with self._connect_lock:
            await self._async_stop_locked()

    async def async_shutdown(self) -> None:
        """Stop for good when the entry unloads: no retry may connect afterwards."""

        self._closed = True
        self._cancel_held_retry()
        await self.async_stop()

    async def _async_connect_if_idle(self) -> None:
        """Connect, unless something else settled the stream while this waited.

        Every retry that opens a client goes through here, and the decision is
        taken under ``_connect_lock``, which every stop and credential update
        holds as well. A client another path already opened, a shutdown, or a
        refused login still waiting for new credentials all mean: do not connect.
        BMW allows one stream per account, so connecting anyway would open a
        second client. (A stop also cancels the pending retry, and a retry
        scheduled before a stop is dropped when it would be spawned.)
        """

        async with self._connect_lock:
            if self._closed or self._client is not None or self._awaiting_new_credentials:
                return
            await self._async_start_locked()

    async def _async_stop_locked(self) -> None:
        disconnect_future: asyncio.Future[None] | None = None
        client = self._client
        self._client = None
        if client is not None:
            loop = asyncio.get_running_loop()
            disconnect_future = loop.create_future()
            self._disconnect_future = disconnect_future
            userdata = getattr(client, "_userdata", None)
            if isinstance(userdata, dict):
                userdata["reconnect"] = False
            try:
                client.disconnect()
            except Exception as err:  # pragma: no cover - defensive logging
                if debug_enabled():
                    _LOGGER.debug("Error disconnecting BMW MQTT client: %s", err)
            if disconnect_future is not None:
                try:
                    await asyncio.wait_for(disconnect_future, timeout=5)
                except TimeoutError:
                    if debug_enabled():
                        _LOGGER.debug("Timeout waiting for BMW MQTT disconnect acknowledgement")
                finally:
                    self._disconnect_future = None
            try:
                # ``loop_stop`` joins paho's network thread: never on the event
                # loop, which it held up to the thread's next turn (review C7).
                await self.hass.async_add_executor_job(client.loop_stop)
            except Exception as err:  # pragma: no cover - defensive logging
                if debug_enabled():
                    _LOGGER.debug("Error stopping BMW MQTT loop: %s", err)
            self._last_disconnect = time.monotonic()
        self._stop_generation += 1
        self._cancel_retry()

    @property
    def client(self) -> mqtt.Client | None:
        return self._client

    def set_message_callback(self, callback: MessageCallback) -> None:
        self._message_callback = callback

    def set_status_callback(self, callback: StatusCallback) -> None:
        self._status_callback = callback

    def _run_coro(self, coro: Coroutine[Any, Any, Any]) -> concurrent.futures.Future[Any]:
        """Schedule a coroutine from the MQTT thread and log any exception.

        paho's callbacks run on its own network thread, so everything that
        touches the event loop is bounced across with
        ``run_coroutine_threadsafe``. Attaching a done-callback is what keeps a
        failure in (say) ``_message_callback`` from vanishing unnoticed.
        """

        future = asyncio.run_coroutine_threadsafe(coro, self.hass.loop)
        future.add_done_callback(_log_future_exception)
        return future

    @property
    def debug_info(self) -> dict[str, str | int | bool]:
        """Return connection parameters for diagnostics."""

        # NOTE: never expose the id_token here. This dict is surfaced as
        # Home Assistant entity attributes (see CardataDiagnosticsSensor), so any
        # secret placed here becomes readable from the UI/state machine.
        return {
            "client_id": self._client_id,
            "gcid": self._gcid,
            "host": self._host,
            "port": self._port,
            "keepalive": self._keepalive,
            "topic": f"{self._gcid}/+",
            "clean_session": True,
            "protocol": "MQTTv311",
            "id_token_present": bool(self._password),
        }

    def _start_client(self) -> None:
        client_id = self._gcid
        client = mqtt.Client(
            # paho 2.x defaults to the deprecated VERSION1 callback API and warns;
            # VERSION2 is the supported one and the only one paho 3.x will ship.
            callback_api_version=CallbackAPIVersion.VERSION2,
            client_id=client_id,
            clean_session=True,
            # Subscribe only to direct VIN topics. Do not modify this unless BMW changes the stream contract.
            userdata={"topic": f"{self._gcid}/+"},
            protocol=mqtt.MQTTv311,
            transport="tcp",
        )
        if debug_enabled():
            _LOGGER.debug(
                "Initializing MQTT client: client_id=%s host=%s port=%s",
                client_id,
                self._host,
                self._port,
            )
        client.username_pw_set(username=self._gcid, password=self._password)
        if debug_enabled():
            _LOGGER.debug(
                "MQTT credentials set for GCID %s (token length=%s)",
                self._gcid,
                len(self._password or ""),
            )
        client.on_connect = self._handle_connect
        client.on_subscribe = self._handle_subscribe
        client.on_message = self._handle_message
        client.on_disconnect = self._handle_disconnect
        context = ssl.create_default_context()
        # BMW's broker only negotiates TLS 1.3, so what has to be guarded against
        # is a handshake capped *below* it ("tlsv1 alert protocol version"), not
        # a weak floor. Hence a floor and never a ceiling: ``maximum_version`` is
        # deliberately left alone. The floor stays at the default 1.2 rather than
        # 1.3 -- raising it would gain nothing today and would lock us out if BMW
        # ever offers 1.2.
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        client.tls_set_context(context)
        client.tls_insecure_set(False)
        client.reconnect_delay_set(min_delay=5, max_delay=60)

        try:
            client.connect(self._host, self._port, keepalive=self._keepalive)
        except Exception as err:
            # The caller reports failed attempts, once per outage.
            if debug_enabled():
                _LOGGER.debug("Unable to connect to BMW MQTT: %s", err)
            client.loop_stop()
            raise
        # Install it before its network loop starts: paho can deliver the
        # CONNACK the moment the loop runs, and a refusal handled before this
        # assignment would find a client that is not ours yet and leave it here.
        with self._client_lock:
            self._client = client
        client.loop_start()

    def _handle_connect(
        self,
        client: mqtt.Client,
        userdata: Any,
        flags: mqtt.ConnectFlags,
        reason_code: ReasonCode,
        properties: Properties | None = None,
    ) -> None:
        if reason_code == 0:
            topic = userdata.get("topic")
            if topic:
                result = client.subscribe(topic)
                if debug_enabled():
                    _LOGGER.debug("Subscribed to %s result=%s", topic, result)
            if self._reauth_notified:
                self._reauth_notified = False
                self._awaiting_new_credentials = False
                self._run_coro(self._notify_recovered())
            # This runs on paho's network thread; the retry task has to be
            # cancelled on the event loop, or the cancel can strand it.
            self.hass.loop.call_soon_threadsafe(self._cancel_retry)
            self._last_disconnect = None
            self._connected_at = time.monotonic()
            if self._connect_failures:
                _LOGGER.info(
                    "BMW MQTT reconnected after %d failed attempts", self._connect_failures
                )
                self._connect_failures = 0
            if self._status_callback:
                self._run_coro(self._status_callback("connected"))
        elif reason_code.value in (_RC_BAD_CREDENTIALS, _RC_NOT_AUTHORIZED):
            # Forget the refused client first, and only if it is still ours.
            # This runs on paho's network thread, and the refusal is about to be
            # handed to the event loop, which may renew the token and open the
            # next client before this thread gets to run again. Clearing after
            # that orphaned the live successor, and the refused client's
            # disconnect then found the stream idle and opened a second one --
            # two streams on one account.
            self._release_client(client)
            now = time.monotonic()
            if (
                reason_code.value == _RC_NOT_AUTHORIZED
                and self._last_disconnect is not None
                and now - self._last_disconnect < TRANSIENT_REFUSAL_S
            ):
                if debug_enabled():
                    _LOGGER.debug(
                        "BMW MQTT connection refused shortly after disconnect; scheduling retry"
                    )
                # From paho's own thread this only ends its loop; paho 2.x's
                # loop_stop takes no arguments (a ``force=True`` here raised and
                # killed the thread before the retry below was scheduled).
                client.loop_stop()
                self._schedule_retry()
                return
            _LOGGER.error("BMW MQTT connection failed: rc=%s", reason_code)
            # Stop its loop before the loop thread can act on the refusal, so the
            # next client never starts while this one's network loop still runs.
            client.loop_stop()
            self._run_coro(self._handle_unauthorized())
            return
        elif self._status_callback:
            self._run_coro(self._status_callback("connection_failed", reason=str(reason_code)))

    def _release_client(self, client: mqtt.Client) -> None:
        """Drop ``client`` as the stream's client -- unless it was already replaced.

        Called from paho's network thread. The lock makes the check and the
        clear one step against the loop installing a successor in
        ``_start_client``.
        """

        with self._client_lock:
            if self._client is client:
                self._client = None

    def _handle_subscribe(
        self,
        client: mqtt.Client,
        userdata: Any,
        mid: int,
        reason_code_list: list[ReasonCode],
        properties: Properties | None = None,
    ) -> None:
        if debug_enabled():
            _LOGGER.debug("BMW MQTT subscribed mid=%s qos=%s", mid, reason_code_list)

    def _handle_message(self, client: mqtt.Client, userdata: Any, msg: mqtt.MQTTMessage) -> None:
        payload = msg.payload.decode(errors="ignore")
        if debug_enabled():
            _LOGGER.debug("BMW MQTT message on %s: %s", msg.topic, payload)
        if not self._message_callback:
            return
        try:
            data = json.loads(payload)
        except json.JSONDecodeError:
            return
        if self._message_callback is not None:
            self._run_coro(self._message_callback(data))

    def _handle_disconnect(
        self,
        client: mqtt.Client,
        userdata: Any,
        disconnect_flags: mqtt.DisconnectFlags,
        reason_code: ReasonCode,
        properties: Properties | None = None,
    ) -> None:
        reason = str(reason_code)
        is_clean = reason_code == 0
        # A clean, self-initiated disconnect (e.g. reconnect on credential
        # refresh) is routine, so keep it at debug. Anything else is unexpected.
        if is_clean:
            if debug_enabled():
                _LOGGER.debug("BMW MQTT disconnected rc=%s (%s)", reason_code, reason)
        else:
            _LOGGER.warning("BMW MQTT disconnected rc=%s (%s)", reason_code, reason)
        self._last_disconnect = time.monotonic()
        disconnect_future = self._disconnect_future
        if disconnect_future and not disconnect_future.done():

            def _set_disconnect() -> None:
                if not disconnect_future.done():
                    disconnect_future.set_result(None)

            self.hass.loop.call_soon_threadsafe(_set_disconnect)
        should_reconnect = True
        if isinstance(userdata, dict):
            should_reconnect = userdata.get("reconnect", True)
            userdata["reconnect"] = True
        if reason_code.value in (_RC_BAD_CREDENTIALS, _RC_NOT_AUTHORIZED):
            now = time.monotonic()
            if (
                reason_code.value == _RC_NOT_AUTHORIZED
                and self._last_disconnect is not None
                and now - self._last_disconnect < TRANSIENT_REFUSAL_S
            ):
                if debug_enabled():
                    _LOGGER.debug("Ignoring transient MQTT rc=5; scheduling retry instead")
                self._schedule_retry()
                return
            self._run_coro(self._handle_unauthorized())
            if self._status_callback:
                self._run_coro(self._status_callback("unauthorized", reason=reason))
        else:
            if should_reconnect:
                self._run_coro(self._async_reconnect(client))
            if self._status_callback:
                self._run_coro(self._status_callback("disconnected", reason=reason))

    async def _async_reconnect(self, client: mqtt.Client | None) -> None:
        """Recover from ``client`` losing its connection."""

        async with self._connect_lock:
            if self._client is not None and self._client is not client:
                # This runs after paho's callback, by which time a credential
                # update may already have replaced the dropped client. Stopping
                # now would tear down the healthy connection that took its place.
                return
            # Release the dropped client (paho would otherwise reconnect it on
            # its own), then recover through the retry path like any failure.
            await self._async_stop_locked()
        self._schedule_retry()

    def _connect_failed(self, err: Exception) -> None:
        """A connection attempt failed: report the outage once and keep trying."""

        if self._connect_failures == 0:
            _LOGGER.warning("BMW MQTT unavailable, retrying with backoff: %s", err)
        elif debug_enabled():
            _LOGGER.debug(
                "BMW MQTT connection attempt %d failed: %s", self._connect_failures + 1, err
            )
        self._connect_failures += 1
        self._schedule_retry()

    async def _handle_unauthorized(self) -> None:
        if self._unauthorized_retry_in_progress:
            return
        self._unauthorized_retry_in_progress = True
        try:
            self._awaiting_new_credentials = True
            reason = "MQTT rc=5"
            if not self._reauth_notified:
                self._reauth_notified = True
                await self._notify_error("unauthorized")
            else:
                # Refused again with the token renewed after the first refusal
                # (or signed in anew): the login works, so another client holds
                # the account's one stream. Try again now and then rather than
                # only with the next token, which may be 45 minutes away.
                await self.async_stop()
                self._schedule_held_retry()
                reason = REFUSED_RENEWED
            if self._status_callback:
                await self._status_callback("unauthorized", reason=reason)
        finally:
            self._unauthorized_retry_in_progress = False

    def _schedule_held_retry(self) -> None:
        """Try the stream again in ``HELD_RETRY_S``, unless something else settles it.

        Not tied to ``_stop_generation`` like the outage retries: paho follows
        the refused CONNACK with a disconnect, whose reconnect stops the stream
        once more. What settles it instead is checked when it is due -- a new
        token (which connects at once and clears the wait), a connect, a
        shutdown -- and a newer refusal replaces it.
        """

        self._cancel_held_retry()
        self._held_retry_task = self._config_entry.async_create_background_task(
            self.hass, self._async_held_retry(), f"{DOMAIN}_mqtt_held_retry"
        )

    def _cancel_held_retry(self) -> None:
        if self._held_retry_task and not self._held_retry_task.done():
            self._held_retry_task.cancel()
        self._held_retry_task = None

    async def _async_held_retry(self) -> None:
        await asyncio.sleep(HELD_RETRY_S)
        async with self._connect_lock:
            if self._closed or self._client is not None or not self._awaiting_new_credentials:
                return
            if debug_enabled():
                _LOGGER.debug("Trying the BMW stream again; another client may still hold it")
            self._awaiting_new_credentials = False
            try:
                await self._async_start_locked()
            except Exception as err:
                self._connect_failed(err)

    async def _notify_error(self, reason: str) -> None:
        await self.async_stop()
        if self._error_callback:
            await self._error_callback(reason)

    async def _notify_recovered(self) -> None:
        if self._error_callback:
            await self._error_callback("recovered")

    async def async_update_credentials(
        self,
        *,
        gcid: str | None = None,
        id_token: str | None = None,
    ) -> None:
        if not gcid and not id_token:
            return

        reconnect_required = False

        if gcid and gcid != self._gcid:
            _LOGGER.debug("Updating MQTT GCID from %s to %s", self._gcid, gcid)
            self._gcid = gcid
            reconnect_required = True

        if id_token and id_token != self._password:
            self._password = id_token
            reconnect_required = True

        if not reconnect_required:
            if not self._awaiting_new_credentials:
                return
            self._awaiting_new_credentials = False
            if self._client is not None:
                return

        async with self._connect_lock:
            if self._closed:
                return
            if self._client is not None:
                _LOGGER.debug("Updating MQTT credentials; reconnecting")
            # Stop and start as one step under the lock. The stop also ends any
            # pending retry, so no other attempt can open a client in between.
            await self._async_stop_locked()
            self._awaiting_new_credentials = False
            try:
                await self._async_start_locked()
            except Exception as err:
                self._connect_failed(err)

    async def async_update_token(self, id_token: str | None) -> None:
        await self.async_update_credentials(id_token=id_token)

    def _cancel_retry(self) -> None:
        if self._retry_task and not self._retry_task.done():
            self._retry_task.cancel()
        self._retry_task = None

    def _schedule_retry(self) -> None:
        """Schedule the next connection attempt. Safe to call from any thread."""

        # paho calls this from its network thread, so only the generation is
        # read here. The task is created on the event loop, where a stop that
        # happened in between has already bumped the generation.
        generation = self._stop_generation
        self.hass.loop.call_soon_threadsafe(self._spawn_retry_task, generation)

    def _spawn_retry_task(self, generation: int) -> None:
        # On the loop thread (the authoritative one): drop the retry if the
        # stream was stopped since it was scheduled, or another retry is already
        # pending. A stale retry must not take the slot of the next real one.
        if generation != self._stop_generation or (
            self._retry_task is not None and not self._retry_task.done()
        ):
            return
        now = time.monotonic()
        if self._connected_at is not None:
            if now - self._connected_at >= self._stable_after:
                self._backoff_attempt = 0
            self._connected_at = None
        ceiling = min(
            self._max_backoff,
            self._min_reconnect_interval * 2 ** min(self._backoff_attempt, 16),
        )
        # Equal jitter spreads out installations that lost the broker at the same
        # moment, without ever retrying sooner than BMW accepts a reconnect.
        delay = max(self._min_reconnect_interval, ceiling / 2 + random.uniform(0, ceiling / 2))
        self._backoff_attempt += 1
        self._last_disconnect = now
        # Registered against the config entry, so unloading cancels it.
        self._retry_task = self._config_entry.async_create_background_task(
            self.hass, self._async_retry(delay), f"{DOMAIN}_mqtt_retry"
        )

    async def _async_retry(self, delay: float) -> None:
        try:
            await asyncio.sleep(delay)
            if self._disconnect_future is not None and not self._disconnect_future.done():
                try:
                    await asyncio.wait_for(self._disconnect_future, timeout=10)
                except TimeoutError:
                    if debug_enabled():
                        _LOGGER.debug(
                            "Timed out waiting for previous BMW MQTT disconnect before retry"
                        )
                finally:
                    self._disconnect_future = None
            await self._async_connect_if_idle()
        except asyncio.CancelledError:
            return
        except Exception as err:
            # A failed attempt must not end recovery; a stop ends the chain.
            self._connect_failed(err)
