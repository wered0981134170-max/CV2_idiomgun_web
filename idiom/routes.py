"""
routes.py  ── 所有 Flask 路由（純前端主導架構）

後端只做三件事：
  1. 提供首頁 HTML
  2. /get_all_questions?type=<題型>  一次吐出該題型的所有題目給前端
  3. /leaderboard        GET ?qtype= 分題型排行榜；POST 呼叫 save_game 存一局（必須已確認身分）
  4. /achievements      GET 個人成就；/achievements/review POST 學習顧問室看過錯題
遊戲狀態（進度、分數、計時）全部由前端 JavaScript 管理。
"""

from flask import Blueprint, render_template, jsonify, request, session

from .question_type import QUESTION_TYPES, get_questions_by_type
from .db import save_game, get_leaderboard, reset_table, sync_achievements, mark_reviewed
from .achievements import build_view
from .class_name import normalize_class_name
from .teacher_auth import admin_required

main_bp = Blueprint('main', __name__)


# ── 網頁路由 ─────────────────────────────────────
@main_bp.route("/")
def index():
    return render_template("index.html")


# ── 題目 API（一次全給） ─────────────────────────
@main_bp.route("/get_all_questions", methods=["GET"])
def get_all_questions():
    qtype = request.args.get("type", "zhuyin")
    if qtype not in QUESTION_TYPES:
        qtype = "zhuyin"

    try:
        n = int(request.args.get("n", 5))
    except (TypeError, ValueError):
        n = 5
    n = max(1, min(n, 10))

    questions = get_questions_by_type(qtype, n=n)

    keys = ["type", "idiom", "display", "options", "answer",
            "correct_char", "target_index", "hint", "meaning", "teaching"]
    return jsonify({
        "total": len(questions),
        "questions": [{k: q.get(k) for k in keys} for q in questions],
    })


# ── 排行榜 ─────────────────────────────────────
@main_bp.route("/leaderboard", methods=["GET"])
def leaderboard_get():
    """GET /leaderboard?qtype=zhuyin&n=10 → 該題型排行榜（每位學生只列最高分那一局）。"""
    qtype = request.args.get("qtype")
    if qtype not in QUESTION_TYPES:
        return jsonify({"error": "unknown qtype"}), 400
    try:
        n = max(1, min(int(request.args.get("n", 10)), 50))
    except (TypeError, ValueError):
        n = 10
    try:
        return jsonify(get_leaderboard(qtype, n))
    except Exception:
        return jsonify([]), 200


@main_bp.route("/leaderboard", methods=["POST"])
def leaderboard_post():
    data    = request.json or {}
    student = session.get("student")

    # 強制登入：沒有確認身分就不存（已取消訪客模式）
    if not student:
        return jsonify({"ok": False, "error": "請先確認身分"}), 401
    class_name = normalize_class_name(student["class_name"]) or student["class_name"]
    seat_no    = student["seat_no"]
    name       = student["name"]

    qtype   = data.get("qtype")
    answers = _clean_answers(data.get("answers"))
    if qtype not in QUESTION_TYPES or answers is None:
        return jsonify({"ok": False, "error": "invalid payload"}), 400
    try:
        duration = max(0, min(int(data.get("duration", 0)), 86400))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "invalid payload"}), 400

    # 分數依答對數計算
    score_id = save_game(class_name, seat_no, name, qtype, duration, answers)
    new = []
    try:
        new = build_view(sync_achievements(class_name, seat_no, name))["new"]
    except Exception:
        pass                                   # 成就失敗不影響存分
    return jsonify({"ok": True, "entry": {"id": score_id, "name": name}, "new_achievements": new})


def _student():
    """目前已確認身分的學生 (class_name, seat_no, name)；沒有則 None。"""
    st = session.get("student")
    if not st:
        return None
    return (normalize_class_name(st["class_name"]) or st["class_name"], st["seat_no"], st["name"])


# ── 成就 ─────────────────────────────────────
@main_bp.route("/achievements", methods=["GET"])
def achievements_get():
    who = _student()
    if not who:
        return jsonify({"ok": False, "error": "請先確認身分"}), 401
    try:
        return jsonify({"ok": True, **build_view(sync_achievements(*who))})
    except Exception:
        return jsonify({"ok": False, "error": "成就暫時讀不到"}), 503


# 學習顧問室的題型代號 → 資料庫題型
_ADVISOR_QTYPE = {"zhuyin": "zhuyin", "wrong": "typo", "typo": "typo",
                  "application": "application", "compose": "compose"}


@main_bp.route("/achievements/review", methods=["POST"])
def achievements_review():
    """學習顧問室展開一題錯題 → 標記為看過；回傳新解鎖的成就。"""
    who = _student()
    if not who:
        return jsonify({"ok": False, "error": "請先確認身分"}), 401
    data  = request.json or {}
    idiom = data.get("idiom")
    qtype = _ADVISOR_QTYPE.get(data.get("type"))
    if not isinstance(idiom, str) or not idiom.strip() or len(idiom) > 20 or not qtype:
        return jsonify({"ok": False, "error": "invalid payload"}), 400
    try:
        mark_reviewed(*who, idiom.strip(), qtype)
        return jsonify({"ok": True, "new_achievements": build_view(sync_achievements(*who))["new"]})
    except Exception:
        return jsonify({"ok": False, "error": "暫時無法記錄"}), 503


ANSWER_RESULTS = ("correct", "wrong", "timeout")


def _clean_answers(raw):
    """[{idiom, result}, ...]：1～10 筆、result 只能是 correct / wrong / timeout；不合格回傳 None。"""
    if not isinstance(raw, list) or not 1 <= len(raw) <= 10:
        return None
    out = []
    for a in raw:
        if not isinstance(a, dict):
            return None
        idiom, result = a.get("idiom"), a.get("result")
        if not isinstance(idiom, str) or not idiom.strip() or len(idiom) > 20 or result not in ANSWER_RESULTS:
            return None
        out.append({"idiom": idiom.strip(), "result": result})
    return out


@main_bp.route("/leaderboard/reset", methods=["POST"])
@admin_required
def leaderboard_reset():
    reset_table()
    return jsonify({"ok": True})
