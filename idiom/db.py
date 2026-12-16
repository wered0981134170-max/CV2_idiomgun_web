"""
db.py  ── Supabase 資料層（排行榜 + 學生身分）
"""

import os
from supabase import create_client, Client
from supabase.lib.client_options import ClientOptions

_client: Client | None = None


def _sb() -> Client:
    global _client
    if _client is None:
        url = os.environ["SUPABASE_URL"].strip() 
        key = os.environ["SUPABASE_KEY"].strip()  
        # 逾時設短一點：Supabase 連不上時，遊戲才能快速退回讀 JSON
        _client = create_client(url, key, options=ClientOptions(postgrest_client_timeout=8))
    return _client


# ── 排行榜 ────────────────────────────────────────────────────
def save_game(class_name: str | None, seat_no: int | None, name: str,
              qtype: str, duration: int, answers: list[dict]) -> int:
    res = _sb().rpc("save_game", {
        "p_class_name": class_name,
        "p_seat_no":    seat_no,
        "p_name":       name,
        "p_qtype":      qtype,
        "p_duration":   duration,
        "p_answers":    answers,
    }).execute()
    data = res.data
    if isinstance(data, list):
        data = data[0] if data else None
    if isinstance(data, dict):
        data = data.get("save_game")
    return int(data) if data is not None else None


# ── 成就（sql/005） ───────────────────────────────────────────
def _rpc_value(data, fn: str):
    if isinstance(data, list):
        data = data[0] if data else None
    if isinstance(data, dict) and fn in data and len(data) == 1:
        data = data[fn]
    return data


def sync_achievements(class_name: str, seat_no: int, name: str) -> dict:
    """檢查並寫入新解鎖的成就；回傳 {unlocked: [...], progress: {...}}。"""
    res = _sb().rpc("sync_achievements", {
        "p_class_name": class_name, "p_seat_no": seat_no, "p_name": name,
    }).execute()
    data = _rpc_value(res.data, "sync_achievements") or {}
    return {"unlocked": data.get("unlocked") or [], "progress": data.get("progress") or {}}


def mark_reviewed(class_name: str, seat_no: int, name: str, idiom: str, qtype: str) -> bool:
    res = _sb().rpc("mark_reviewed", {
        "p_class_name": class_name, "p_seat_no": seat_no, "p_name": name,
        "p_idiom": idiom, "p_qtype": qtype,
    }).execute()
    return bool(_rpc_value(res.data, "mark_reviewed"))


def _fmt(sec: int) -> str:
    m, s = divmod(max(0, sec), 60)
    return f"{m:02d}:{s:02d}"


def get_leaderboard(qtype: str, limit: int = 10) -> list[dict]:
    """某題型的排行榜：每位學生只列最高分那一局（sql/004 的 get_leaderboard()）。
    排序：分數高 → 用時短 → 先達成。"""
    res = _sb().rpc("get_leaderboard", {"p_qtype": qtype, "p_limit": limit}).execute()
    return [
        {
            "rank":         i + 1,
            "id":           r["score_id"],
            "class_name":   r["class_name"],
            "seat_no":      r["seat_no"],
            "name":         r["name"],
            "score":        r["score"],
            "total":        r["total"],
            "duration":     r["duration"],
            "duration_fmt": _fmt(r["duration"]),
            "time":         r["played_at"],
        }
        for i, r in enumerate(res.data or [])
    ]


def get_best_by_student(class_name: str, seat_no: int, name: str):
    res = (
        _sb().table("scores")
        .select("score, total, duration, created_at")
        .eq("class_name", class_name)
        .eq("seat_no",    seat_no)
        .eq("name",       name)
        .order("score", desc=True)
        .order("created_at", desc=False)
        .limit(1)
        .execute()
    )
    if not res.data:
        return None
    r = res.data[0]
    return {
        "score":        r["score"],
        "total":        r["total"],
        "duration":     r["duration"],
        "duration_fmt": _fmt(r["duration"]),
        "time":         r["created_at"],
    }


SCORES_PAGE_SIZE = 1000


def get_all_scores() -> list[dict]:
    rows, start = [], 0
    while True:
        res = (
            _sb().table("scores")
            .select("id, class_name, seat_no, name, score, total, duration, grade, created_at")
            .order("id")
            .range(start, start + SCORES_PAGE_SIZE - 1)
            .execute()
        )
        batch = res.data or []
        if not batch:
            return rows
        rows.extend(batch)
        start += len(batch)


def rename_class_name(old: str, new: str) -> None:
    _sb().table("scores").update({"class_name": new}).eq("class_name", old).execute()


# ── 成語題庫 ──────────────────────────────────────────────────
def get_published_idioms(grade: str) -> list[dict]:
    res = (
        _sb().table("idioms")
        .select("id, grade, idiom, meaning, explanation, questions")
        .eq("grade", grade)
        .eq("status", "published")
        .is_("school_id", "null")     
        .order("id")
        .execute()
    )
    return res.data or []


# ── 教師帳號 ──────────────────────────────────────────────────
_TEACHER_COLS = "id, email, password_hash, name, role, school_id, is_active"


def get_teacher_by_email(email: str):
    res = (_sb().table("teachers").select(_TEACHER_COLS)
           .eq("email", (email or "").strip().lower()).limit(1).execute())
    return res.data[0] if res.data else None


def get_teacher_by_id(teacher_id: int):
    res = (_sb().table("teachers").select(_TEACHER_COLS)
           .eq("id", teacher_id).limit(1).execute())
    return res.data[0] if res.data else None


def count_admins() -> int:
    res = (_sb().table("teachers").select("id", count="exact")
           .eq("role", "admin").limit(1).execute())
    return res.count or 0


def create_teacher(email: str, password_hash: str, name: str,
                   role: str = "teacher", school_id: int = None) -> dict:
    res = _sb().table("teachers").insert({
        "email": email.strip().lower(), "password_hash": password_hash,
        "name": name.strip(), "role": role, "school_id": school_id,
    }).execute()
    return res.data[0]


# ── 登入失敗限制 ──────────────────────────────────────────────
def count_login_failures(email: str, ip: str, since_iso: str) -> tuple[int, int]:
    """回傳 (此 email 的失敗次數, 此 IP 的失敗次數)；只算 since_iso 之後。"""
    t = _sb().table("login_attempts")
    by_email = (t.select("id", count="exact").eq("email", email).eq("success", False)
                .gte("created_at", since_iso).limit(1).execute()).count or 0
    by_ip = (_sb().table("login_attempts").select("id", count="exact").eq("ip", ip)
             .eq("success", False).gte("created_at", since_iso).limit(1).execute()).count or 0
    return by_email, by_ip


def record_login_attempt(email: str, ip: str, success: bool) -> None:
    _sb().table("login_attempts").insert(
        {"email": email, "ip": ip, "success": success}).execute()


def purge_old_login_attempts(before_iso: str) -> None:
    _sb().table("login_attempts").delete().lt("created_at", before_iso).execute()


def reset_table():
    _sb().table("scores").delete().neq("id", 0).execute()
