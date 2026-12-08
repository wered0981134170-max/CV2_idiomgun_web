"""題型出題：讀 data/ 的真實 JSON。執行：python -m pytest tests -q"""

import pytest

from idiom import question_type as qt
from test_teacher_auth import client, fake_db      # noqa: F401（共用 fixture）


def test_every_idiom_has_all_types_and_teaching():
    idioms = qt.get_idioms()
    assert len(idioms) == 5
    for d in idioms:
        assert set(d["questions"]) == set(qt.QUESTION_TYPES), d["idiom"]
        assert d["teaching"] and d["meaning"]


@pytest.mark.parametrize("qtype", list(qt.QUESTION_TYPES))
def test_one_type_per_game(qtype):
    qs = qt.get_questions_by_type(qtype, n=5)
    assert len(qs) == 5
    assert len({q["idiom"] for q in qs}) == 5
    expected = "wrong" if qtype == "typo" else qtype
    assert all(q["type"] == expected for q in qs)


def test_zhuyin_question():
    for q in qt.get_questions_by_type("zhuyin", n=5):
        assert q["display"] == q["idiom"]                       # 「_」已拿掉
        target = q["idiom"][q["target_index"]]
        assert q["teaching"]["zhuyin_answer"][target] == q["answer"]
        assert q["options"].count(q["answer"]) == 1             # 正確注音只出現一次
        assert 2 <= len(q["options"]) <= 4


def test_full_options_appends_answer_and_drops_duplicates():
    opts = qt._full_options({"answer": "ㄑㄧˇ", "options": ["ㄑㄧˇ", "ㄐㄧˊ", "ㄐㄧˊ", "ㄐㄧˇ"]})
    assert sorted(opts) == sorted(["ㄐㄧˊ", "ㄐㄧˇ", "ㄑㄧˇ"])


def test_application_options_include_answer():
    for q in qt.get_questions_by_type("application", n=5):
        assert q["answer"] in q["options"] and len(q["options"]) == 4


def test_typo_inserts_a_wrong_char():
    for q in qt.get_questions_by_type("typo", n=5):
        assert q["answer"] != q["correct_char"]
        assert q["display"] != q["idiom"] and q["answer"] in q["display"]


def test_unknown_type_raises():
    with pytest.raises(ValueError):
        qt.get_questions_by_type("junior")


def test_api_returns_requested_type(client):
    data = client.get("/get_all_questions?type=zhuyin&n=5").get_json()
    assert data["total"] == 5
    assert {q["type"] for q in data["questions"]} == {"zhuyin"}
    assert all(isinstance(q["target_index"], int) for q in data["questions"])


def test_api_falls_back_to_zhuyin_for_unknown_type(client):
    data = client.get("/get_all_questions?type=junior").get_json()
    assert {q["type"] for q in data["questions"]} == {"zhuyin"}
