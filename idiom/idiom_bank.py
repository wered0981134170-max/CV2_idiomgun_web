"""
idiom_bank.py  ── 教師成語頁的資料整理（純函式，不碰資料庫）

build_idiom_bank([成語列]) 回傳：
  columns    [{"grade": "all", "label": "題庫", "idioms": [成語, ...]}]   ← 已不分難度，只有一欄
  learning   {成語: {"meaning", "breakdown", "example"}}
  questions  {"all": {成語: {"zhuyin", "typo", "application", "compose"}}}

成語列格式見 question_type.load_idioms()。
"""

BANK_KEY = "all"
BANK_LABEL = "題庫"
QUESTION_TYPES = ("zhuyin", "typo", "application", "compose")


def _learning(row: dict) -> dict:
    teaching = row.get("teaching") or {}
    return {
        "meaning":   row.get("meaning") or teaching.get("plain") or "",
        "breakdown": [{"char": b.get("char", ""), "meaning": b.get("meaning", "")}
                      for b in teaching.get("breakdown") or [] if isinstance(b, dict)],
        "example":   teaching.get("example") or "",
    }


def build_idiom_bank(rows: list) -> dict:
    names, learning, questions = [], {}, {}
    for row in rows or []:
        name = (row.get("idiom") or "").strip()
        if not name or name in learning:
            continue
        names.append(name)
        qs = row.get("questions") or {}
        questions[name] = {t: qs[t] for t in QUESTION_TYPES if qs.get(t)}
        learning[name] = _learning(row)
    return {
        "columns":   [{"grade": BANK_KEY, "label": BANK_LABEL, "idioms": names}],
        "learning":  learning,
        "questions": {BANK_KEY: questions},
    }
