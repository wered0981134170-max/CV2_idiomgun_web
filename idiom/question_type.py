"""
question_type.py  ── 題型管理（單一題庫，玩家選一種題型來玩）

data/ 資料夾：
  1_zhuyin.json       注音題
  2_typo.json         錯字題
  3_application.json  應用題
  4_compose.json      成語題（把字拼成成語）
  5_teaching.json     教學卡內容（答錯時顯示）
各檔以 id 對應同一個成語。

選項規則（注音、錯字、應用）：JSON 的 options 放「錯的選項」，
程式會把正確答案接在最後組成完整選項，再打亂顯示位置。
"""

import json
import logging
import pathlib as pl
import random
from typing import Dict, List, Optional

from .validators import strip_strings

log = logging.getLogger(__name__)

DATA_DIR = pl.Path(__file__).parent.parent / "data"

# 題型 key → (檔名, 顯示名稱)；順序即開始畫面的按鈕順序
QUESTION_TYPES = {
    "zhuyin":      ("1_zhuyin.json",      "注音題"),
    "typo":        ("2_typo.json",        "錯字題"),
    "application": ("3_application.json", "應用題"),
    "compose":     ("4_compose.json",     "成語題"),
}
TEACHING_FILE = "5_teaching.json"


def _read(filename: str) -> list:
    path = DATA_DIR / filename
    if not path.exists():
        log.warning("找不到檔案 %s", path)
        return []
    with open(path, "r", encoding="utf-8") as f:
        return strip_strings(json.load(f))


def load_idioms() -> List[Dict]:
    """把五個檔案依 id 合併成：[{id, idiom, meaning, questions: {題型: 題目}, teaching}]"""
    merged: Dict = {}

    def entry(row):
        key = row.get("id", row.get("idiom"))
        return merged.setdefault(key, {"id": key, "idiom": "", "meaning": "",
                                       "questions": {}, "teaching": None})

    for row in _read(TEACHING_FILE):
        e = entry(row)
        e["teaching"] = row.get("teaching")
        e["idiom"] = row.get("idiom") or (e["teaching"] or {}).get("idiom", "")
        e["meaning"] = (e["teaching"] or {}).get("plain", "")

    for qtype, (filename, _) in QUESTION_TYPES.items():
        rows = _read(filename)
        log.info("已載入 %s: %d 題", filename, len(rows))
        for row in rows:
            q = (row.get("questions") or {}).get(qtype)
            if not q:
                continue
            e = entry(row)
            e["questions"][qtype] = q
            e["idiom"] = e["idiom"] or row.get("idiom", "")

    return [e for e in merged.values() if e["idiom"]]


idioms_data = load_idioms()


def get_idioms() -> List[Dict]:
    return idioms_data


def _full_options(q: Dict) -> List[str]:
    """錯的選項（去掉重複、去掉誤放的正確答案）＋ 正確答案放最後，再打亂。"""
    answer = q["answer"]
    wrong = []
    for o in q.get("options") or []:
        if o != answer and o not in wrong:
            wrong.append(o)
    opts = wrong[:3] + [answer]
    random.shuffle(opts)
    return opts


def _build(qtype: str, item: Dict) -> Optional[Dict]:
    q = item["questions"][qtype]
    common = {
        "idiom":    item["idiom"],
        "meaning":  item.get("meaning", ""),
        "teaching": item.get("teaching"),
    }

    if qtype == "zhuyin":
        # 題目格式「杞_人憂天」：「_」前面那個字就是要考注音的字
        raw = q["question"]
        pos = raw.find("_")
        if pos < 1:
            log.warning("注音題格式錯誤（%s）：%s", item["idiom"], raw)
            return None
        return {
            **common,
            "type":         "zhuyin",
            "display":      raw.replace("_", "", 1),
            "target_index": pos - 1,
            "answer":       q["answer"],
            "options":      _full_options(q),
            "hint":         "選出綠色字的正確注音",
        }

    if qtype == "typo":
        correct_char = q["answer"]
        wrong = [o for o in q.get("options") or [] if o != correct_char]
        if not wrong:
            log.warning("錯字題沒有錯字選項（%s）", item["idiom"])
            return None
        inserted = random.choice(wrong)
        return {
            **common,
            "type":         "wrong",          # 前端與錯題本沿用 'wrong'
            "display":      q["question"].replace("_", inserted, 1),
            "answer":       inserted,
            "correct_char": correct_char,
            "options":      _full_options(q),
            "hint":         "找出成語中的錯字",
        }

    if qtype == "application":
        return {
            **common,
            "type":    "application",
            "display": q["question"],
            "answer":  q["answer"],
            "options": _full_options(q),
            "hint":    "選擇正確的成語填入空格",
        }

    # compose
    opts = list(q.get("options") or [])
    random.shuffle(opts)
    return {
        **common,
        "type":    "compose",
        "display": q["question"],
        "answer":  q["answer"],
        "options": opts,
        "hint":    "將字拼成正確的成語",
    }


def get_questions_by_type(qtype: str, n: int = 5) -> List[Dict]:
    """從題庫抽 n 個有此題型的成語，各出一題該題型的題目（順序隨機）。"""
    if qtype not in QUESTION_TYPES:
        raise ValueError(f"未知的題型: {qtype}")
    pool = [d for d in idioms_data if qtype in d["questions"]]
    if not pool:
        log.warning("題庫沒有 %s 題型的題目", qtype)
        return []
    selected = random.sample(pool, min(n, len(pool)))
    return [q for q in (_build(qtype, d) for d in selected) if q]


# ==================== 測試 ====================
if __name__ == "__main__":
    for t, (_, label) in QUESTION_TYPES.items():
        print(f"=== {label} ===")
        for i, q in enumerate(get_questions_by_type(t), 1):
            print(f"[{i}] {q['display'][:30]:30} → {q['answer']}  {q['options']}")
