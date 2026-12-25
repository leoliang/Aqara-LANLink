"""Offline inventory tests using sanitized list/detail captures and synthetic pages."""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from custom_components.aqara_lanlink.hub.cloud_client import (
    AqaraAuthError,
    AqaraCloudAuthError,
    AqaraCloudClient,
)


def _fixture(name):
    return json.loads((Path(__file__).parents[1] / "fixtures" / name).read_text())


def _page(devices, count=None):
    result = {"devices": devices}
    if count is not None:
        result["count"] = count
    return {"code": 0, "result": result}


def _client(*responses):
    client = AqaraCloudClient(region="CN")
    client._signed_request = AsyncMock(side_effect=responses)
    return client


async def test_signed_offsets_count_raw_rows_and_preserve_unique_devices():
    devices = [{"did": f"lumi.{n}"} for n in range(302)]
    client = _client(
        _page(devices[:300], 302),
        _page([devices[299], devices[300]], 302),
        _page([devices[301]], 302),
    )
    assert await client.query_device_list("token") == devices
    calls = client._signed_request.await_args_list
    assert len(calls) == 3
    for call, offset in zip(calls, [0, 300, 302], strict=True):
        query = f"size=300&startIndex={offset}"
        assert call.args[0] == "GET"
        assert call.args[1].endswith(f"/position/device/query?{query}")
        assert call.kwargs == {"sign_source": query, "token": "token"}


async def test_inventory_includes_301st_device_without_extra_detail_requests():
    devices = [
        {"did": f"lumi.{n}", "real1": "home", "real2": "room", "positionName": "Office"}
        for n in range(301)
    ]
    client = _client(_page(devices[:300], 301), _page(devices[300:], 301))
    inventory = await client.query_household_inventory("token")
    assert len(inventory) == 301
    assert inventory[-1] == {**devices[-1], "homeId": "home", "positionId": "room"}
    assert client._signed_request.await_count == 2


async def test_unknown_count_ends_on_empty_page_after_full_batch():
    devices = [{"did": f"lumi.{n}"} for n in range(300)]
    client = _client(_page(devices), _page([]))
    assert await client.query_device_list("token") == devices
    assert client._signed_request.await_count == 2


async def test_empty_account():
    assert await _client(_page([], 0)).query_household_inventory("token") == []


@pytest.mark.parametrize("second_page", [
    _page([], 2),
    _page([{"did": "first"}], 2),
    _page([{"did": "second"}], 3),
    _page([{"model": "missing_did"}], 2),
    _page([None], 2),
    {"code": 0, "result": {}},
    {"code": 0, "result": None},
    AqaraAuthError("request interrupted"),
])
async def test_incomplete_pagination_never_returns_a_partial_list(second_page):
    client = _client(_page([{"did": "first"}], 2), second_page)
    with pytest.raises(AqaraAuthError):
        await client.query_device_list("token")
    assert client._signed_request.await_count == 2


@pytest.mark.parametrize("count", [-1, 0, "invalid", True])
async def test_invalid_or_inconsistent_count_is_not_treated_as_completion(count):
    client = _client(_page([{"did": "first"}], count))
    with pytest.raises(AqaraAuthError):
        await client.query_device_list("token")


async def test_captured_inventory_inherits_home_from_hub_but_keeps_child_room():
    capture = _fixture("cloud_device_list.json")
    before = json.loads(json.dumps(capture))
    client = _client(capture)
    devices = await client.query_household_inventory("token")
    assert len(devices) == capture["result"]["count"]
    assert {d["homeId"] for d in devices} == {"real1.TESTPOSITION0001"}
    assert {d["positionName"] for d in devices} == {"Office", "Default Room"}
    assert all("homeName" not in d for d in devices)
    assert capture == before
    assert client._signed_request.await_count == 1


async def test_room_and_home_labels_never_join_by_name_or_room_id_alone():
    devices = [
        {"did": "child", "parentDeviceId": "hub", "positionId": "room"},
        {"did": "hub", "homeId": "a", "homeName": "A", "positionId": "room",
         "positionName": "Office"},
        {"did": "other", "homeId": "b", "homeName": "B", "positionId": "room",
         "positionName": "Hall"},
        {"did": "same_name", "homeId": "b", "positionId": "other",
         "positionName": "Office"},
    ]
    client = _client(_page(devices))
    child, _, other, same_name = await client.query_household_inventory("token")
    assert (child["homeId"], child["homeName"], child["positionName"]) == ("a", "A", "Office")
    assert other["positionName"] == "Hall"
    assert same_name["homeName"] == "B"
    assert client._signed_request.await_count == 1


async def test_detail_fills_location_only_and_keeps_list_name():
    detail = _fixture("cloud_dev_query_detail.json")
    row = {"did": detail["result"][0]["did"], "deviceName": "My name"}
    client = _client(_page([row]), detail)
    [record] = await client.query_household_inventory("token")
    assert record == {
        **row, "homeId": "real1.TESTPOSITION0001",
        "positionId": "real2.TESTROOM00000001", "positionName": "Default Room",
    }
    query = f'area=CN&dids=["{row["did"]}"]'
    assert client._signed_request.await_args.args[1].endswith(f"/dev/query/detail?{query}")
    assert client._signed_request.await_args.kwargs["sign_source"] == query


async def test_missing_detail_keeps_unassigned_device_without_guessing():
    device = {"did": "a", "model": "lumi.unknown"}
    client = _client(_page([device]), {"code": 0, "result": []})
    assert await client.query_household_inventory("token") == [device]


async def test_one_hub_detail_can_complete_a_child_and_supply_home_name():
    records = [
        {"did": "child", "parentDeviceId": "hub", "positionId": "room"},
        {"did": "hub", "positionId": "room"},
    ]
    detail = {
        "did": "hub", "homeId": "a", "homeName": "House",
        "positionId": "room", "positionName": "Office",
    }
    client = _client(_page(records), {"code": 0, "result": [detail]})
    child, hub = await client.query_household_inventory("token")
    assert [child["did"], hub["did"]] == ["child", "hub"]
    assert child["homeName"] == hub["homeName"] == "House"
    assert child["positionName"] == hub["positionName"] == "Office"
    assert client._signed_request.await_count == 2


@pytest.mark.parametrize("detail", [
    {"homeId": "b"}, {"positionId": "new"}, {"positionName": ["invalid"]},
])
async def test_detail_metadata_must_be_consistent_with_device_list(detail):
    device = {"did": "child", "real1": "a", "positionId": "old"}
    client = _client(
        _page([device]), {"code": 0, "result": [{"did": "child", **detail}]},
    )
    with pytest.raises(AqaraAuthError):
        await client.query_household_inventory("token")


@pytest.mark.parametrize(("response", "expected"), [
    (AqaraAuthError("interrupted"), AqaraAuthError),
    ({"code": 108}, AqaraCloudAuthError),
    ({"code": 0, "result": [{"did": "wrong"}]}, AqaraAuthError),
    ({"code": 0, "result": None}, AqaraAuthError),
])
async def test_detail_failure_does_not_masquerade_as_unassigned(response, expected):
    client = _client(_page([{"did": "a"}]), response)
    with pytest.raises(expected):
        await client.query_household_inventory("token")
