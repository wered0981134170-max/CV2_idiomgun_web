"""
achievements.py  ── 成就定義（解鎖條件在 sql/005 的 sync_achievements()）

progress_key / goal：前端畫進度條用，數值來自 sync_achievements 回傳的 progress。
收集獎勵的圖片放在 static/achievements/<n>_accomplishment.jpg。
"""

GENERAL = [
    # code,         名稱,       說明,                       progress_key,      goal
    ("first_game",  "初出茅廬", "遊玩一次",                 "games_played",    1),
    ("first_wrong", "人非聖賢", "答錯一次",                 "total_wrong",     1),
    ("correct_5",   "小試牛刀", "累計答對 5 題",            "total_correct",   5),
    ("correct_10",  "漸入佳境", "累計答對 10 題",           "total_correct",   10),
    ("streak_5",    "一氣呵成", "連續答對 5 題",            "best_streak",     5),
    ("review_all",  "溫故知新", "學習顧問室的錯題全部看過", None,              None),
    ("all_types",   "面面俱到", "四種題型都玩過",           "qtypes_played",   4),
    ("all_perfect", "金榜題名", "四種題型都拿過滿分",       "qtypes_perfect",  4),
]

COLLECTION = [
    ("collect_2", "初露鋒芒", 2),
    ("collect_4", "小有成就", 4),
    ("collect_6", "出類拔萃", 6),
    ("collect_8", "爐火純青", 8),
]

NAMES = {c[0]: c[1] for c in GENERAL} | {c[0]: c[1] for c in COLLECTION}


def build_view(synced: dict) -> dict:
    """把 sync_achievements 的結果整理成前端要的格式。"""
    unlocked = {u["code"]: u for u in synced.get("unlocked", [])}
    progress = synced.get("progress", {})
    general_done = sum(1 for c in GENERAL if c[0] in unlocked)

    def entry(code, name, desc, value, goal):
        u = unlocked.get(code)
        return {"code": code, "name": name, "desc": desc,
                "value": value, "goal": goal,
                "unlocked": u is not None,
                "unlocked_at": u["unlocked_at"] if u else None}

    general = []
    for code, name, desc, key, goal in GENERAL:
        if key is None:                       # 溫故知新：顯示還有幾題沒看
            left = progress.get("wrong_unreviewed", 0)
            desc = f"{desc}（還有 {left} 題沒看）" if left and code not in unlocked else desc
            general.append(entry(code, name, desc, None, None))
        else:
            general.append(entry(code, name, desc, min(progress.get(key, 0), goal), goal))

    collection = [
        {**entry(code, name, f"拿到 {n} 種成就", min(general_done, n), n),
         "image": f"/static/achievements/{n}_accomplishment.jpg"}
        for code, name, n in COLLECTION
    ]
    new = [{"code": u["code"], "name": NAMES.get(u["code"], u["code"])}
           for u in synced.get("unlocked", []) if u.get("is_new")]
    return {"general": general, "collection": collection, "new": new}
