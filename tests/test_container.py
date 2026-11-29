"""The HV battery container manager.

Coverage reporting found this module at 0%: 130 statements, no Home Assistant
imports, and nothing exercising them. It matters more than its size suggests --
it is on the REST path, and REST is the resource this integration is poorest in
(50 requests per account per 24 h), so a container created twice, or deleted
before its replacement exists, is paid for in the user's daily budget.

The behaviour worth pinning is the ordering in ``async_reset_hv_container``:
the replacement is created *before* the old containers are deleted, so a
rejected creation leaves the working container in place rather than leaving the
entry with none.
"""

from __future__ import annotations

import asyncio

import pytest

from .conftest import FakeResponse, FakeSession, load_module
from .fake_account import gateway

container = load_module("container")
const = load_module("const")
debug = load_module("debug")
device_flow = load_module("device_flow")

CardataContainerManager = container.CardataContainerManager
CardataContainerError = container.CardataContainerError

NAME = const.HV_BATTERY_CONTAINER_NAME
PURPOSE = const.HV_BATTERY_CONTAINER_PURPOSE

TOKEN = "token-abc"


@pytest.fixture(autouse=True, params=[False, True], ids=["quiet", "debug"])
def _debug_logging(request):
    """Every path once with debug logging on: its log lines must not break it."""

    debug.set_debug_enabled(request.param, entry_id="test-container")
    yield
    debug.forget_entry("test-container")


def _manager(responses, *, container_id=None, token_error=None, descriptors=None):
    session = FakeSession(responses)
    manager = CardataContainerManager(
        rest=gateway(session, token=TOKEN, error=token_error),
        entry_id="entry1",
        initial_container_id=container_id,
        descriptors=descriptors,
    )
    return manager, session


def _run(coro):
    return asyncio.run(coro)


def _methods(session) -> list[str]:
    return [call["method"] for call in session.calls]


# --------------------------------------------------------------------------
# Signature
# --------------------------------------------------------------------------


def test_the_signature_ignores_order_and_duplicates():
    sig = CardataContainerManager.compute_signature
    assert sig(["b", "a"]) == sig(["a", "b"])
    assert sig(["a", "a", "b"]) == sig(["a", "b"])
    assert sig(["a"]) != sig(["b"])


# --------------------------------------------------------------------------
# Ensure
# --------------------------------------------------------------------------


def test_a_known_container_is_reused_without_spending_a_request():
    manager, session = _manager([], container_id="existing")
    assert _run(manager.async_ensure_hv_container()) == "existing"
    assert session.calls == [], "a cached container must cost no REST quota"


def test_without_a_token_nothing_is_requested():
    manager, session = _manager([], token_error=device_flow.CardataAuthError("no token"))
    with pytest.raises(device_flow.CardataAuthError):
        _run(manager.async_ensure_hv_container())
    assert session.calls == []


def test_a_missing_container_is_created_and_remembered():
    manager, session = _manager(
        [FakeResponse(200, {"containers": []}), FakeResponse(201, {"containerId": "new-1"})]
    )
    assert _run(manager.async_ensure_hv_container()) == "new-1"
    assert manager.container_id == "new-1"
    assert _methods(session) == ["GET", "POST"]


def test_a_new_entry_clears_the_containers_an_earlier_entry_left_behind():
    """Removing an entry never deleted its container, so each re-add leaked one.

    BMW refuses an account's eleventh or so (``CU-124``), so they are deleted
    before the new one is created: that also makes room on a full account.
    """

    manager, session = _manager(
        [
            FakeResponse(
                200,
                {
                    "containers": [
                        {"containerId": "left-1", "name": NAME, "state": "ACTIVE"},
                        {"containerId": "left-2", "purpose": PURPOSE, "state": "ACTIVE"},
                        {"containerId": "gone", "name": NAME, "state": "DELETED"},
                        {"containerId": "theirs", "name": "ioBroker", "purpose": "x"},
                    ]
                },
            ),
            FakeResponse(204, None),
            FakeResponse(204, None),
            FakeResponse(201, {"containerId": "new-1"}),
        ]
    )
    assert _run(manager.async_ensure_hv_container()) == "new-1"
    assert _methods(session) == ["GET", "DELETE", "DELETE", "POST"]
    deleted = [
        call["url"].rsplit("/", 1)[-1] for call in session.calls if call["method"] == "DELETE"
    ]
    assert deleted == ["left-1", "left-2"], "a deleted or foreign container is left alone"


def test_a_failed_listing_still_creates_the_container():
    manager, session = _manager(
        [FakeResponse(500, "boom"), FakeResponse(201, {"containerId": "n"})]
    )
    assert _run(manager.async_ensure_hv_container()) == "n"
    assert _methods(session) == ["GET", "POST"]


def test_a_creation_response_without_an_id_is_an_error():
    manager, _ = _manager([FakeResponse(200, []), FakeResponse(201, {"nothing": "useful"})])
    with pytest.raises(CardataContainerError):
        _run(manager.async_ensure_hv_container())


def test_sync_from_entry_adopts_the_stored_id():
    manager, _ = _manager([])
    manager.sync_from_entry("from-entry")
    assert manager.container_id == "from-entry"


# --------------------------------------------------------------------------
# Reset
# --------------------------------------------------------------------------


def test_the_replacement_is_created_before_anything_is_deleted():
    """Deleting first would leave the entry with no container if BMW says no."""

    manager, session = _manager(
        [
            FakeResponse(200, [{"containerId": "old-1", "purpose": PURPOSE}]),
            FakeResponse(201, {"containerId": "new-1"}),
            FakeResponse(204, None),
        ]
    )
    assert _run(manager.async_reset_hv_container()) == "new-1"
    assert _methods(session) == ["GET", "POST", "DELETE"], "the POST must precede the DELETE"


def test_the_new_container_is_never_deleted():
    manager, session = _manager(
        [
            FakeResponse(200, [{"containerId": "new-1", "purpose": PURPOSE}]),
            FakeResponse(201, {"containerId": "new-1"}),
        ]
    )
    assert _run(manager.async_reset_hv_container()) == "new-1"
    assert "DELETE" not in _methods(session)


def test_containers_belonging_to_someone_else_are_left_alone():
    manager, session = _manager(
        [
            FakeResponse(200, [{"containerId": "other", "purpose": "something-else"}]),
            FakeResponse(201, {"containerId": "new-1"}),
        ]
    )
    _run(manager.async_reset_hv_container())
    assert "DELETE" not in _methods(session)


def test_a_container_that_cannot_be_deleted_does_not_stop_the_rest():
    manager, session = _manager(
        [
            FakeResponse(
                200,
                [
                    {"containerId": "old-1", "purpose": PURPOSE},
                    {"containerId": "old-2", "name": NAME},
                ],
            ),
            FakeResponse(201, {"containerId": "new-1"}),
            FakeResponse(500, "boom"),
            FakeResponse(204, None),
        ]
    )
    assert _run(manager.async_reset_hv_container()) == "new-1"
    assert _methods(session) == ["GET", "POST", "DELETE", "DELETE"]


def test_a_container_already_gone_is_not_an_error():
    manager, session = _manager(
        [
            FakeResponse(200, [{"containerId": "old-1", "purpose": PURPOSE}]),
            FakeResponse(201, {"containerId": "new-1"}),
            FakeResponse(404, "gone"),
        ]
    )
    assert _run(manager.async_reset_hv_container()) == "new-1"


def test_a_container_already_set_for_deletion_is_done_not_failed():
    """BMW answers a second DELETE with 208 ``CU-122`` (seen live 2026-11-14)."""

    manager, session = _manager(
        [
            FakeResponse(200, [{"containerId": "old-1", "purpose": PURPOSE}]),
            FakeResponse(201, {"containerId": "new-1"}),
            FakeResponse(
                208,
                {"exveErrorId": "CU-122", "exveErrorMsg": "Container already set for deletion"},
            ),
        ]
    )
    assert _run(manager.async_reset_hv_container()) == "new-1"
    outcomes = manager._rest.outcomes.as_dict()
    assert outcomes["failed"] == 0 and outcomes["last_failure"] is None


def test_only_an_active_container_is_deleted():
    manager, session = _manager(
        [
            FakeResponse(
                200,
                [
                    {"containerId": "a", "name": NAME, "state": "ACTIVE"},
                    {"containerId": "b", "name": NAME},
                    {"containerId": "c", "name": NAME, "state": "DELETED"},
                    {"containerId": "d", "name": NAME, "state": "PENDING_DELETION"},
                ],
            ),
            FakeResponse(201, {"containerId": "new-1"}),
            FakeResponse(204, None),
            FakeResponse(204, None),
        ]
    )
    _run(manager.async_reset_hv_container())
    deleted = [c["url"].rsplit("/", 1)[-1] for c in session.calls if c["method"] == "DELETE"]
    assert deleted == ["a", "b"]


def test_resetting_without_a_token_keeps_the_container():
    manager, session = _manager(
        [], container_id="existing", token_error=device_flow.CardataAuthError("no token")
    )
    with pytest.raises(device_flow.CardataAuthError):
        _run(manager.async_reset_hv_container())
    assert session.calls == [] and manager.container_id == "existing"


# --------------------------------------------------------------------------
# Listing and matching
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "body",
    [
        [{"containerId": "a"}],  # a bare list
        {"containers": [{"containerId": "a"}]},  # wrapped in an object
        {"containers": "not a list"},  # wrapped, but not a list
        {"containers": [1, 2, "three"]},  # a list of non-objects
        123,  # valid JSON, wrong type
        "null",  # JSON null
    ],
)
def test_the_listing_survives_every_json_shape_bmw_could_return(body):
    """Wrong *shape* is handled; a body that is not JSON at all is aiohttp's to reject."""

    manager, _ = _manager([FakeResponse(200, body), FakeResponse(201, {"containerId": "n"})])
    assert _run(manager.async_reset_hv_container()) == "n"


def test_a_container_matches_on_purpose_name_or_descriptor_signature():
    manager, _ = _manager([])
    assert manager._matches_hv_container({"purpose": PURPOSE})
    assert manager._matches_hv_container({"name": NAME})
    assert not manager._matches_hv_container({"purpose": "x", "name": "y"})
    assert not manager._matches_hv_container({})
    assert not manager._matches_hv_container(["not", "a", "container"])
    own = {"technicalDescriptors": [*reversed(manager.kind.descriptors), 7]}
    assert manager._matches_hv_container(own)


# --------------------------------------------------------------------------
# Transport
# --------------------------------------------------------------------------


def test_an_http_error_carries_its_status():
    manager, _ = _manager([FakeResponse(200, []), FakeResponse(403, "forbidden")])
    with pytest.raises(CardataContainerError) as excinfo:
        _run(manager.async_ensure_hv_container())
    assert excinfo.value.status == 403
    assert "403" in str(excinfo.value)


def test_the_request_is_authorised_and_versioned():
    manager, session = _manager([FakeResponse(200, []), FakeResponse(201, {"containerId": "n"})])
    _run(manager.async_ensure_hv_container())
    headers = session.calls[-1]["headers"]
    assert headers["Authorization"] == f"Bearer {TOKEN}"
    assert headers["x-version"] == const.API_VERSION


# --------------------------------------------------------------------------
# The entry's wider set
# --------------------------------------------------------------------------

WIDE = (*container.FULL.descriptors, "vehicle.drivetrain.internalCombustionEngine.engine.ect")
INVALID_KEY = {
    "exveErrorId": "CU-402",
    "exveErrorMsg": "Telematic key is invalid",
}


def _posted(session) -> list[list[str]]:
    return [
        call["json"]["technicalDescriptors"] for call in session.calls if call["method"] == "POST"
    ]


def test_the_wider_set_is_what_the_container_holds_and_signs():
    manager, session = _manager(
        [FakeResponse(200, []), FakeResponse(201, {"containerId": "n"})], descriptors=WIDE
    )
    _run(manager.async_ensure_hv_container())
    assert _posted(session) == [list(WIDE)]
    assert manager.descriptor_signature == CardataContainerManager.compute_signature(WIDE)


def test_a_refused_key_falls_back_to_the_set_bmw_accepts():
    """CU-402 on one key must not leave the account without its daily fetch."""

    manager, session = _manager(
        [
            FakeResponse(200, []),
            FakeResponse(400, INVALID_KEY),
            FakeResponse(201, {"containerId": "narrow"}),
        ],
        descriptors=WIDE,
    )
    assert _run(manager.async_ensure_hv_container()) == "narrow"
    assert _posted(session) == [list(WIDE), list(container.FULL.descriptors)]


def test_the_fallback_is_not_retried_on_its_own_refusal():
    manager, session = _manager([FakeResponse(200, []), FakeResponse(400, INVALID_KEY)])
    with pytest.raises(CardataContainerError) as excinfo:
        _run(manager.async_ensure_hv_container())
    assert excinfo.value.error_id == "CU-402"
    assert len(_posted(session)) == 1


def test_another_refusal_is_not_taken_for_a_bad_key():
    manager, session = _manager(
        [FakeResponse(200, []), FakeResponse(400, {"exveErrorId": "CU-124"})], descriptors=WIDE
    )
    with pytest.raises(CardataContainerError):
        _run(manager.async_ensure_hv_container())
    assert len(_posted(session)) == 1
