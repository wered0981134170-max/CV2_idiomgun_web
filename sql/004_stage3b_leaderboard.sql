-- 階段 3b：分題型排行榜（每位學生只列最高分那一局）
-- 只在 dev 專案執行；可重複執行。需先執行 003_stage3_students.sql（students、scores.student_id、scores.qtype）。
--
-- 排名規則（同一位學生挑「最好的那一局」也用同一套）：
--   1. 分數高的在前
--   2. 同分：用時短的在前
--   3. 再同：先達成（created_at 早）的在前
-- 只列已確認身分的學生（student_id 不是 NULL）；訪客的舊紀錄不上榜。

CREATE OR REPLACE FUNCTION get_leaderboard(p_qtype TEXT, p_limit INT DEFAULT 10)
RETURNS TABLE (
    score_id   BIGINT,
    student_id BIGINT,
    class_name TEXT,
    seat_no    INT,
    name       TEXT,
    score      INT,
    total      INT,
    duration   INT,
    played_at  TIMESTAMPTZ
)
LANGUAGE sql
STABLE
SECURITY INVOKER
SET search_path = public
AS $$
    SELECT b.id, b.student_id, b.class_name, b.seat_no, b.name,
           b.score, b.total, b.duration, b.created_at
    FROM (
        SELECT DISTINCT ON (sc.student_id)
               sc.id, sc.student_id, st.class_name, st.seat_no, st.name,
               sc.score, sc.total, sc.duration, sc.created_at
        FROM scores sc
        JOIN students st ON st.id = sc.student_id
        WHERE sc.qtype = p_qtype
        ORDER BY sc.student_id, sc.score DESC, sc.duration ASC, sc.created_at ASC, sc.id ASC
    ) b
    ORDER BY b.score DESC, b.duration ASC, b.created_at ASC, b.id ASC
    LIMIT LEAST(GREATEST(COALESCE(p_limit, 10), 1), 50);
$$;

-- 與 save_game 相同：只給後端（service_role）呼叫
REVOKE EXECUTE ON FUNCTION get_leaderboard(TEXT, INT) FROM PUBLIC, anon, authenticated;
GRANT  EXECUTE ON FUNCTION get_leaderboard(TEXT, INT) TO service_role;

-- 試跑：SELECT * FROM get_leaderboard('zhuyin', 10);
