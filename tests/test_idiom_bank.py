"""教師成語頁：資料整理與頁面。不連 Supabase。執行：python -m pytest tests -q"""

import json
import re

from idiom import question_type
from idiom.idiom_bank import build_idiom_bank
from test_teacher_auth import _login, client, fake_db      # noqa: F401（共用 fixture）


def _q(kind):
    return {"question": f"{kind}題", "answer": "甲", "options": ["乙", "丙"]}


def _row(idiom, meaning="", teaching=None, kinds=("zhuyin", "typo", "application", "compose")):
    return {"idiom": idiom, "meaning": meaning, "teaching": teaching,
            "questions": {k: _q(k) for k in kinds}}


def test_single_column_dedupes_and_strips():
    bank = build_idiom_bank([_row("甲乙丙丁"), _row("惱羞成怒"), _row("惱羞成怒"), _row("雪上加霜 ")])
    assert [(c["label"], c["idioms"]) for c in bank["columns"]] == [
        ("題庫", ["甲乙丙丁", "惱羞成怒", "雪上加霜"])]


def test_learning_and_questions_per_idiom():
    teaching = {"example": "例句", "breakdown": [{"char": "惱", "meaning": "生氣"}]}
    bank = build_idiom_bank([_row("惱羞成怒", meaning="因羞愧而發怒", teaching=teaching, kinds=("zhuyin", "typo"))])
    assert bank["learning"] == {"惱羞成怒": {
        "meaning": "因羞愧而發怒", "example": "例句",
        "breakdown": [{"char": "惱", "meaning": "生氣"}]}}
    assert set(bank["questions"]["all"]["惱羞成怒"]) == {"zhuyin", "typo"}


def test_meaning_falls_back_to_teaching_plain():
    bank = build_idiom_bank([_row("前倨後恭", teaching={"plain": "白話"})])
    assert bank["learning"]["前倨後恭"]["meaning"] == "白話"


def test_real_json_data_builds():
    bank = build_idiom_bank(question_type.get_idioms())
    assert bank["columns"][0]["idioms"] == ["杞人憂天", "水落石出", "口若懸河", "別開生面", "不言而喻"]
    assert bank["learning"]["杞人憂天"]["example"]
    assert all(set(q) == {"zhuyin", "typo", "application", "compose"}
               for q in bank["questions"]["all"].values())


# ── 頁面 ──────────────────────────────────────────────────────
def test_idioms_page_requires_login(client):
    r = client.get("/teacher/idioms", headers={"Accept": "text/html"})
    assert r.status_code == 302 and "/teacher/login" in r.headers["Location"]


def test_idioms_page_lists_columns_and_embeds_safe_json(client, monkeypatch):
    data = [_row("惱羞成怒", meaning="</script><b>x</b>"), _row("雪上加霜")]
    monkeypatch.setattr(question_type, "get_idioms", lambda: data)
    _login(client, "admin@x.tw")
    html = client.get("/teacher/idioms").get_data(as_text=True)
    assert html.count('class="idiom-item"') == 2
    assert "</script><b>x</b>" not in html                             # tojson 會跳脫
    raw = re.search(r'<script id="idiom-data" type="application/json">(.*?)</script>', html, re.S).group(1)
    assert json.loads(raw)["learning"]["惱羞成怒"]["meaning"] == "</script><b>x</b>"
    assert 'class="active" aria-current="page">新增成語' in html


def test_nav_marks_scores_page_active(client):
    _login(client, "admin@x.tw")
    html = client.get("/teacher/").get_data(as_text=True)
    assert 'class="active" aria-current="page">學生成績' in html
    assert 'href="/teacher/idioms"' in html
