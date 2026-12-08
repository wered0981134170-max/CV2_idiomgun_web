-- 階段 3：學生名冊 students、單局成績 scores（沿用既有表）、錯題解決 wrong_fixed
-- 只在 dev 專案執行；可重複執行。需要 PostgreSQL 15+。
-- 後端使用 service_role key，所有表開 RLS 但不設 policy（與 001、002 相同）。
--
-- ⚠ 執行前先跑：python -m scripts.normalize_class_names --apply
--   這樣舊紀錄的班級文字已經統一，同一位學生才會被歸成同一筆 students。

-- ── 1. students（學生名冊）───────────────────────────────────
CREATE TABLE IF NOT EXISTS students (
    id             BIGSERIAL PRIMARY KEY,
    class_name     TEXT    NOT NULL,                 -- 統一格式，例如 3年02班
    seat_no        INTEGER NOT NULL CHECK (seat_no BETWEEN 1 AND 99),
    name           TEXT    NOT NULL CHECK (name = btrim(name) AND name <> ''),
    total_correct  INTEGER NOT NULL DEFAULT 0 CHECK (total_correct  >= 0),
    total_wrong    INTEGER NOT NULL DEFAULT 0 CHECK (total_wrong    >= 0),   -- 含超時
    games_played   INTEGER NOT NULL DEFAULT 0 CHECK (games_played   >= 0),
    fixed_mistakes INTEGER NOT NULL DEFAULT 0 CHECK (fixed_mistakes >= 0),   -- wrong_fixed 中 is_fixed = true 的數量
    UNIQUE (class_name, seat_no, name)
);

-- ── 2. scores（單局成績）：表已存在，只補欄位 ───────────────────
-- 排行榜、教師成績頁、訪客遊玩都還在用舊欄位（name、total、duration、grade），所以先不刪。
-- played_at 就是既有的 created_at，不另外開欄位。
ALTER TABLE scores ADD COLUMN IF NOT EXISTS student_id BIGINT REFERENCES students(id) ON DELETE SET NULL;
ALTER TABLE scores ADD COLUMN IF NOT EXISTS qtype TEXT;
ALTER TABLE scores DROP CONSTRAINT IF EXISTS scores_qtype_check;
ALTER TABLE scores ADD CONSTRAINT scores_qtype_check
    CHECK (qtype IS NULL OR qtype IN ('zhuyin', 'typo', 'application', 'compose'));
CREATE INDEX IF NOT EXISTS idx_scores_student_id ON scores (student_id, created_at);

-- ── 3. wrong_fixed（錯題解決）────────────────────────────────
CREATE TABLE IF NOT EXISTS wrong_fixed (
    id         BIGSERIAL PRIMARY KEY,
    student_id BIGINT  NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    idiom      TEXT    NOT NULL,
    qtype      TEXT    NOT NULL CHECK (qtype IN ('zhuyin', 'typo', 'application', 'compose')),
    is_fixed   BOOLEAN NOT NULL DEFAULT FALSE,
    UNIQUE (student_id, idiom, qtype)                -- 同一個成語同一種題型只有一筆
);

ALTER TABLE students    ENABLE ROW LEVEL SECURITY;
ALTER TABLE wrong_fixed ENABLE ROW LEVEL SECURITY;


-- ── 舊資料搬進來（重複執行不會重複新增）────────────────────────
-- 舊題型存在 grade 欄位；舊的難度值（elementary_low 等）不是題型，留 NULL
UPDATE scores SET qtype = grade
WHERE qtype IS NULL AND grade IN ('zhuyin', 'typo', 'application', 'compose');

-- 有班級、座號、姓名的舊紀錄 → 建立學生名冊並連起來
INSERT INTO students (class_name, seat_no, name)
SELECT DISTINCT class_name, seat_no, btrim(name)
FROM scores
WHERE class_name IS NOT NULL AND seat_no BETWEEN 1 AND 99 AND btrim(name) <> ''
ON CONFLICT (class_name, seat_no, name) DO NOTHING;

UPDATE scores sc SET student_id = st.id
FROM students st
WHERE sc.student_id IS NULL
  AND st.class_name = sc.class_name AND st.seat_no = sc.seat_no AND st.name = btrim(sc.name);

-- 舊紀錄沒有逐題對錯，只補得回遊玩場數
UPDATE students st SET games_played = sub.n
FROM (SELECT student_id, COUNT(*) AS n FROM scores WHERE student_id IS NOT NULL GROUP BY student_id) sub
WHERE st.id = sub.student_id AND st.games_played < sub.n;


-- ── save_game：遊戲結束時呼叫一次，所有表在同一個交易裡更新 ─────────
-- p_answers：[{"idiom":"杞人憂天","result":"correct"}, {"idiom":"水落石出","result":"wrong"}, ...]
--            result 為 correct / wrong / timeout（timeout 算錯）
-- p_class_name 為 NULL 時當作訪客：只存 scores，不碰 students、wrong_fixed
-- 回傳新的 scores.id（結算頁標示「◀ 你」用）
CREATE OR REPLACE FUNCTION save_game(
    p_class_name TEXT,
    p_seat_no    INT,
    p_name       TEXT,
    p_qtype      TEXT,
    p_duration   INT,
    p_answers    JSONB
) RETURNS BIGINT
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = public
AS $$
DECLARE
    v_student BIGINT;
    v_score   BIGINT;
    v_name    TEXT := COALESCE(NULLIF(btrim(p_name), ''), '匿名');
    v_n       INT;
    v_correct INT;
BEGIN
    IF jsonb_typeof(p_answers) IS DISTINCT FROM 'array' THEN
        RAISE EXCEPTION 'p_answers 必須是陣列';
    END IF;
    v_n := jsonb_array_length(p_answers);
    IF v_n < 1 OR v_n > 10 THEN
        RAISE EXCEPTION '題數不合理：%', v_n;
    END IF;
    IF EXISTS (SELECT 1 FROM jsonb_array_elements(p_answers) e(v)
               WHERE e.v->>'result' IS NULL OR e.v->>'result' NOT IN ('correct', 'wrong', 'timeout')
                  OR COALESCE(btrim(e.v->>'idiom'), '') = '') THEN
        RAISE EXCEPTION '作答資料格式錯誤';
    END IF;

    SELECT COUNT(*) INTO v_correct FROM jsonb_array_elements(p_answers) e(v)
    WHERE e.v->>'result' = 'correct';

    -- 已確認身分：找到或建立學生
    IF p_class_name IS NOT NULL THEN
        INSERT INTO students (class_name, seat_no, name)
        VALUES (p_class_name, p_seat_no, v_name)
        ON CONFLICT (class_name, seat_no, name) DO UPDATE SET name = EXCLUDED.name
        RETURNING id INTO v_student;
    END IF;

    -- 單局成績（分數由答對數算，不採用前端送的分數；舊欄位一起寫，排行榜與成績頁不用改）
    INSERT INTO scores (student_id, qtype, class_name, seat_no, name, score, total, duration, grade)
    VALUES (v_student, p_qtype, p_class_name, p_seat_no, v_name,
            v_correct * 10, v_n * 10, GREATEST(COALESCE(p_duration, 0), 0), p_qtype)
    RETURNING id INTO v_score;

    IF v_student IS NULL THEN
        RETURN v_score;                                   -- 訪客到此為止
    END IF;

    -- 錯題：答錯/超時 → 記為未解決（已解決的又錯了，也改回未解決）
    INSERT INTO wrong_fixed (student_id, idiom, qtype, is_fixed)
    SELECT DISTINCT v_student, btrim(e.v->>'idiom'), p_qtype, FALSE
    FROM jsonb_array_elements(p_answers) e(v)
    WHERE e.v->>'result' <> 'correct'
    ON CONFLICT (student_id, idiom, qtype) DO UPDATE SET is_fixed = FALSE;

    -- 錯題：之前錯過、這次答對 → 已解決（沒錯過的題目不會新增）
    UPDATE wrong_fixed wf SET is_fixed = TRUE
    FROM jsonb_array_elements(p_answers) e(v)
    WHERE wf.student_id = v_student AND wf.qtype = p_qtype
      AND wf.idiom = btrim(e.v->>'idiom') AND e.v->>'result' = 'correct'
      AND NOT wf.is_fixed;

    -- 名冊累計
    UPDATE students SET
        total_correct  = total_correct + v_correct,
        total_wrong    = total_wrong   + (v_n - v_correct),
        games_played   = games_played  + 1,
        fixed_mistakes = (SELECT COUNT(*) FROM wrong_fixed
                          WHERE student_id = v_student AND is_fixed)
    WHERE id = v_student;

    RETURN v_score;
END;
$$;

-- public 的函式預設 anon 也能透過 /rpc 呼叫，收回來只給後端
REVOKE EXECUTE ON FUNCTION save_game(TEXT, INT, TEXT, TEXT, INT, JSONB) FROM PUBLIC, anon, authenticated;
GRANT  EXECUTE ON FUNCTION save_game(TEXT, INT, TEXT, TEXT, INT, JSONB) TO service_role;


-- ── 常用查詢（不用執行，貼到 SQL Editor 試）───────────────────
-- 全班名冊：
--   SELECT seat_no, name, games_played, total_correct, total_wrong, fixed_mistakes
--   FROM students WHERE class_name = '3年02班' ORDER BY seat_no;
-- 某位學生還沒解決的錯題：
--   SELECT idiom, qtype FROM wrong_fixed
--   WHERE student_id = 1 AND NOT is_fixed ORDER BY qtype, idiom;
-- 某位學生的每一局：
--   SELECT qtype, score, total, created_at AS played_at FROM scores
--   WHERE student_id = 1 ORDER BY created_at;