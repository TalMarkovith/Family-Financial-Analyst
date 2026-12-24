"""Tests for tools/action_items.py. All content is synthetic."""
import json
from datetime import date

import pandas as pd
import pytest

from tools.action_items import agent_message, clean_items, load_items, save_items
from tools.investments_editor import EditError


def test_missing_file_is_empty_and_first_save_creates_it(tmp_path):
    p = tmp_path / "action_items.json"
    assert load_items(p) == ([], "")
    assert save_items(p, "", [{"text": "a", "due": date(2030, 1, 2)}]) is True
    items, version = load_items(p)
    assert version and items == [{"text": "a", "topic": "", "kind": "question", "status": "open",
                                  "urgent": False, "due": "2030-01-02", "answer": ""}]


def test_unchanged_save_writes_nothing_and_change_keeps_backup(tmp_path):
    p = tmp_path / "action_items.json"
    save_items(p, "", [{"text": "a"}])
    items, v = load_items(p)
    before = p.read_bytes()
    assert save_items(p, v, items) is False
    assert save_items(p, v, [{**items[0], "status": "done"}]) is True
    assert (tmp_path / "action_items.backup.json").read_bytes() == before


def test_stale_version_is_refused(tmp_path):
    p = tmp_path / "action_items.json"
    save_items(p, "", [{"text": "a"}])
    with pytest.raises(EditError) as e:
        save_items(p, "", [{"text": "b"}])
    assert e.value.code == "e_conflict" and load_items(p)[0][0]["text"] == "a"


def test_editor_blanks_and_sorting():
    nan = float("nan")
    rows = [{"text": "done", "status": "done", "urgent": True}, {"text": "late", "due": "2030-05-01"},
            {"text": "soon", "due": pd.Timestamp(2030, 1, 1), "urgent": nan}, {"text": "now", "urgent": True},
            {"text": None, "topic": nan, "due": pd.NaT}]
    assert [i["text"] for i in clean_items(rows)] == ["now", "soon", "late", "done"]


@pytest.mark.parametrize("row,code", [
    ({"topic": "x"}, "a_text"), ({"text": "x" * 401}, "a_long"), ({"text": "x", "kind": "z"}, "a_choice"),
    ({"text": "x", "due": "soon"}, "a_due"), ({"text": "policy 12345678"}, "a_number"),
    ({"text": "x", "answer": "call 050-000 0000"}, "a_number")])
def test_bad_rows_are_refused(row, code):
    with pytest.raises(EditError) as e:
        clean_items([row])
    assert e.value.code == code


def test_amounts_and_dates_are_not_mistaken_for_account_numbers():
    assert clean_items([{"text": "₪1,234,567 by 31/01/2030, 2030-01-31"}])


def test_broken_file_is_reported(tmp_path):
    p = tmp_path / "action_items.json"
    p.write_text(json.dumps({"items": [{"text": "a", "status": "?"}]}))
    with pytest.raises(EditError) as e:
        load_items(p)
    assert e.value.code == "a_source"


def test_message_has_only_open_items_for_the_agent():
    items = clean_items([{"text": "q", "topic": "T"}, {"text": "r", "kind": "reminder"},
                         {"text": "m", "kind": "mine"}, {"text": "s", "status": "sent"}])
    assert agent_message(items, "Hi", {"question": "Q", "reminder": "R"}) == "Hi\n\nQ\n1. T: q\n\nR\n2. r"
    assert agent_message([], "Hi", {}) == ""
