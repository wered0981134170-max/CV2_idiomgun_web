"""
成就：build_view 整理格式、/achievements 路由、存一局回傳新成就。
解鎖條件本身在 sql/005（資料庫端），這裡用假的 sync_achievements 結果測。
"""

from idiom.achievements import build_view, GENERAL, COLLECTION
from test_teacher_auth import client, fake_db, GAME, _capture_save_game   # noqa: F401  (fixtures)

PROGRESS = {"games_played": 3, "total_wrong": 2, "total_correct": 7, "best_streak": 3,
            "qtypes_played": 2, "qtypes_perfect": 0, "wrong_open": 2, "wrong_unreviewed": 1}


def _synced(codes, new=()):
    return {"unlocked": [{"code": c, "unlocked_at": "2026-12-10T00:00:00Z", "is_new": c in new}
                         for c in codes],
            "progress": PROGRESS}


def _login(client):
    with client.session_transaction() as sess:
        sess["student"] = {"class_name": "三年二班", "seat_no": 5, "name": "小明"}


def test_definitions_are_complete():
    assert [c[1] for c in GENERAL] == ["初出茅廬", "人非聖賢", "小試牛刀", "漸入佳境",
                                       "一氣呵成", "溫故知新", "面面俱到", "金榜題名"]
    assert [(c[1], c[2]) for c in COLLECTION] == [("初露鋒芒", 2), ("小有成就", 4),
                                                  ("出類拔萃", 6), ("爐火純青", 8)]


def test_build_view_progress_and_images():
    v = build_view(_synced(["first_game", "first_wrong", "correct_5", "collect_2"], new=["correct_5"]))
    g = {a["code"]: a for a in v["general"]}
    assert g["first_game"]["unlocked"] and g["correct_5"]["unlocked"]
    assert not g["correct_10"]["unlocked"] and (g["correct_10"]["value"], g["correct_10"]["goal"]) == (7, 10)
    assert g["first_game"]["value"] == 1                          # 超過目標也只顯示到目標
    assert g["review_all"]["goal"] is None and "還有 1 題沒看" in g["review_all"]["desc"]
    assert (g["all_types"]["value"], g["all_types"]["goal"]) == (2, 4)

    c = {a["code"]: a for a in v["collection"]}
    assert c["collect_2"]["unlocked"] and not c["collect_4"]["unlocked"]
    assert c["collect_4"]["value"] == 3                            # 已解鎖 3 種一般成就
    assert c["collect_6"]["image"] == "/static/achievements/6_accomplishment.jpg"
    assert v["new"] == [{"code": "correct_5", "name": "小試牛刀"}]


def test_achievements_get_requires_identity(client):
    assert client.get("/achievements").status_code == 401


def test_achievements_get(client, monkeypatch):
    calls = []
    monkeypatch.setattr("idiom.routes.sync_achievements",
                        lambda *a: calls.append(a) or _synced(["first_game"]))
    _login(client)
    d = client.get("/achievements").get_json()
    assert d["ok"] and len(d["general"]) == 8 and len(d["collection"]) == 4
    assert calls == [("3年02班", 5, "小明")]


def test_achievements_get_db_error(client, monkeypatch):
    def boom(*a):
        raise RuntimeError("還沒跑 sql/005")
    monkeypatch.setattr("idiom.routes.sync_achievements", boom)
    _login(client)
    assert client.get("/achievements").status_code == 503


def test_leaderboard_post_returns_new_achievements(client, monkeypatch):
    _capture_save_game(monkeypatch)
    monkeypatch.setattr("idiom.routes.sync_achievements",
                        lambda *a: _synced(["first_game", "first_wrong", "collect_2"],
                                           new=["first_game", "collect_2"]))
    _login(client)
    d = client.post("/leaderboard", json=GAME).get_json()
    assert [a["name"] for a in d["new_achievements"]] == ["初出茅廬", "初露鋒芒"]


def test_leaderboard_post_still_saves_when_achievements_fail(client, monkeypatch):
    saved = _capture_save_game(monkeypatch)
    def boom(*a):
        raise RuntimeError("還沒跑 sql/005")
    monkeypatch.setattr("idiom.routes.sync_achievements", boom)
    _login(client)
    r = client.post("/leaderboard", json=GAME)
    assert r.status_code == 200 and r.get_json()["new_achievements"] == [] and len(saved) == 1


def test_review_maps_advisor_type_and_returns_new(client, monkeypatch):
    marked = []
    monkeypatch.setattr("idiom.routes.mark_reviewed", lambda *a: marked.append(a) or True)
    monkeypatch.setattr("idiom.routes.sync_achievements",
                        lambda *a: _synced(["review_all"], new=["review_all"]))
    _login(client)
    d = client.post("/achievements/review", json={"idiom": "杞人憂天", "type": "wrong"}).get_json()
    assert marked == [("3年02班", 5, "小明", "杞人憂天", "typo")]   # 顧問室的 wrong = 錯字題 typo
    assert d["new_achievements"] == [{"code": "review_all", "name": "溫故知新"}]


def test_review_validation(client):
    assert client.post("/achievements/review", json={"idiom": "杞人憂天", "type": "zhuyin"}).status_code == 401
    _login(client)
    for bad in ({"idiom": "杞人憂天", "type": "junior"}, {"idiom": "", "type": "zhuyin"},
                {"idiom": "字" * 21, "type": "zhuyin"}, {"type": "zhuyin"}):
        assert client.post("/achievements/review", json=bad).status_code == 400
