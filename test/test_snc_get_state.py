import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from pysnc.record import GlideRecord
from pysnc.asyncio.record import AsyncGlideRecord
from pysnc.exceptions import NoRecordException, NotFoundException


@pytest.fixture(params=[False, True], ids=["sync", "async"])
def record(request):
    api = SimpleNamespace(
        get=AsyncMock() if request.param else Mock(),
        list=AsyncMock() if request.param else Mock(),
    )
    cls = AsyncGlideRecord if request.param else GlideRecord
    gr = cls(SimpleNamespace(table_api=api), "incident")

    def get(*args):
        result = gr.get(*args)
        return asyncio.run(result) if request.param else result

    return gr, api, get


@pytest.mark.parametrize("initialized", [False, True])
def test_missing_sys_id_clears_previous_record(record, initialized):
    gr, api, get = record
    if initialized:
        gr.initialize()
        gr.short_description = "old value"
    else:
        api.get.return_value = Mock(
            json=Mock(return_value={"result": {"sys_id": "old", "short_description": "old value"}})
        )
        assert get("old")
    api.get.side_effect = NotFoundException("not found")

    assert get("missing") is False
    assert len(gr) == 0
    assert gr.has_next() is False
    assert gr.is_new_record() is False
    with pytest.raises(NoRecordException):
        gr.get_value("short_description")


def test_empty_field_lookup_clears_previous_record(record):
    gr, api, get = record
    gr.initialize()
    gr.short_description = "old value"
    api.list.return_value = Mock(status_code=200, headers={"X-Total-Count": "0"},
                                 json=Mock(return_value={"result": []}))

    assert get("number", "missing") is False
    assert gr.has_next() is False
    assert len(gr) == 0
    with pytest.raises(NoRecordException):
        gr.get_value("short_description")


def test_successful_field_lookup_replaces_previous_record(record):
    gr, api, get = record
    gr.initialize()
    gr.short_description = "old value"
    api.list.return_value = Mock(status_code=200, headers={"X-Total-Count": "1"},
                                 json=Mock(return_value={"result": [{"sys_id": "new"}]}))

    assert get("number", "new") is True
    assert gr.get_value("sys_id") == "new"
    assert gr.get_value("short_description") is None
    assert len(gr) == 1
    assert gr.is_new_record() is False


def test_successful_lookup_after_missing_record(record):
    gr, api, get = record
    api.get.side_effect = [
        NotFoundException("not found"),
        Mock(json=Mock(return_value={"result": {"sys_id": "new"}})),
    ]
    assert get("missing") is False
    assert get("new") is True
    assert gr.get_value("sys_id") == "new"
    assert len(gr) == 1


def _call(operation, *args):
    result = operation(*args)
    return asyncio.run(result) if asyncio.iscoroutine(result) else result


def _page(*identifiers, total=None):
    return Mock(status_code=200, headers={"X-Total-Count": str(len(identifiers) if total is None else total)},
                json=Mock(return_value={"result": [{"sys_id": value} for value in identifiers]}))


def test_field_lookup_uses_its_condition_on_every_page_without_leaking_it(record):
    gr, api, get = record
    gr.batch_size = 1
    gr.add_query("active", "true")
    seen = []
    pages = iter([_page("a1", total=2), _page("a2", total=2), _page("b1"), _page("normal")])

    def list_records(current):
        params = current._parameters()
        seen.append((params["sysparm_query"], params["sysparm_offset"]))
        return next(pages)

    api.list.side_effect = list_records
    assert get("number", "A")
    assert _call(gr.next)
    assert gr.get_value("sys_id") == "a2"
    assert get("number", "B")
    assert gr.get_value("sys_id") == "b1"
    _call(gr.query)
    assert _call(gr.next)
    assert gr.get_value("sys_id") == "normal"
    assert seen == [
        ("active=true^number=A^ORDERBYsys_id", 0),
        ("active=true^number=A^ORDERBYsys_id", 1),
        ("active=true^number=B^ORDERBYsys_id", 0),
        ("active=true^ORDERBYsys_id", 0),
    ]


def test_repeated_query_replaces_results_and_starts_from_first_page(record):
    gr, api, _ = record
    api.list.side_effect = [_page("a", total=2), _page("b", total=2), _page()]
    gr.batch_size = 1
    first_offsets = []
    responses = iter(api.list.side_effect)

    def list_records(current):
        first_offsets.append(current._parameters()["sysparm_offset"])
        return next(responses)

    api.list.side_effect = list_records
    _call(gr.query)
    assert _call(gr.next)
    assert _call(gr.next)
    _call(gr.query)
    assert not _call(gr.next)
    assert len(gr) == 0
    assert first_offsets == [0, 1, 0]


def test_initialize_discards_lookup_result_and_pagination(record):
    gr, api, get = record
    api.list.return_value = _page("old", total=5)
    assert get("number", "old")
    gr.initialize()
    assert gr.is_new_record()
    assert len(gr) == 1
    assert not _call(gr.next)
    assert "number=old" not in gr.get_encoded_query()


def test_field_lookup_preserves_ui_operator_translation(record):
    gr, api, get = record
    gr.add_query("short_description", "CONTAINS", "sample")
    api.list.return_value = _page("matching")

    assert get("number", "A")
    api_query = gr.get_encoded_query()
    assert "short_descriptionCONTAINSsample" in api_query
    assert "number=A" in api_query
    ui_query = gr.get_encoded_query(ui=True)
    assert "short_descriptionLIKEsample" in ui_query
    assert "number=A" in ui_query
