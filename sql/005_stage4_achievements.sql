-- 階段 4：成就系統
-- 需先執行 003、004；可重複執行。
--
-- 一般成就（8 種）
--   first_game   初出茅廬  遊玩一次                         students.games_played >= 1
--   first_wrong  人非聖賢  答錯一次（含超時）                students.total_wrong  >= 1
--   correct_5    小試牛刀  累計答對 5 題                     students.total_correct >= 5
--   correct_10   漸入佳境  累計答對 10 題                    students.total_correct >= 10
--   streak_5     一氣呵成  連續答對 5 題（可跨局）           students.best_streak >= 5
--   review_all   溫故知新  學習顧問室的錯題全部看過           未解決的錯題都 reviewed，且至少看過一題
--   all_types    面面俱到  四種題型都玩過                     scores 中 4 種 qtype 都有
--   all_perfect  金榜題名  四種題型都拿過滿分                 4 種 qtype 都有 score = total 的一局
-- 成就收集獎勵（4 種）：一般成就達到 2 / 4 / 6 / 8 種
--   collect_2 初露鋒芒、collect_4 小有成就、collect_6 出類拔萃、collect_8 爐火純青
--
-- 成就一旦解鎖就永久保留（存在 student_achievements），之後條件不成立也不會收回。

-- ── 1. 連續答對 ───────────────────────────────────────────────
ALTER TABLE students ADD COLUMN IF NOT EXISTS cur_streak  INTEGER NOT NULL DEFAULT 0;
ALTER TABLE students ADD COLUMN IF NOT EXISTS best_streak INTEGER NOT NULL DEFAULT 0;

-- ── 2. 錯題是否在學習顧問室看過 ───────────────────────────────
ALTER TABLE wrong_fixed ADD COLUMN IF NOT EXISTS reviewed BOOLEAN NOT NULL DEFAULT FALSE;

-- ── 3. 已解鎖成就 ─────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS student_achievements (
    student_id  BIGINT      NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    code        TEXT        NOT NULL,
    unlocked_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (student_id, code)
);
ALTER TABLE student_achievements ENABLE ROW LEVEL SECURITY;


-- ── 4. save_game：與 003 相同，另外計算連續答對、答錯時把錯題標回「未看過」 ──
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
    v_cur     INT;
    v_best    INT;
    v_res     TEXT;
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

    IF p_class_name IS NOT NULL THEN
        INSERT INTO students (class_name, seat_no, name)
        VALUES (p_class_name, p_seat_no, v_name)
        ON CONFLICT (class_name, seat_no, name) DO UPDATE SET name = EXCLUDED.name
        RETURNING id INTO v_student;
    END IF;

    INSERT INTO scores (student_id, qtype, class_name, seat_no, name, score, total, duration, grade)
    VALUES (v_student, p_qtype, p_class_name, p_seat_no, v_name,
            v_correct * 10, v_n * 10, GREATEST(COALESCE(p_duration, 0), 0), p_qtype)
    RETURNING id INTO v_score;

    IF v_student IS NULL THEN
        RETURN v_score;
    END IF;

    -- 錯題：答錯/超時 → 未解決、未看過
    INSERT INTO wrong_fixed (student_id, idiom, qtype, is_fixed, reviewed)
    SELECT DISTINCT v_student, btrim(e.v->>'idiom'), p_qtype, FALSE, FALSE
    FROM jsonb_array_elements(p_answers) e(v)
    WHERE e.v->>'result' <> 'correct'
    ON CONFLICT (student_id, idiom, qtype) DO UPDATE SET is_fixed = FALSE, reviewed = FALSE;

    UPDATE wrong_fixed wf SET is_fixed = TRUE
    FROM jsonb_array_elements(p_answers) e(v)
    WHERE wf.student_id = v_student AND wf.qtype = p_qtype
      AND wf.idiom = btrim(e.v->>'idiom') AND e.v->>'result' = 'correct'
      AND NOT wf.is_fixed;

    -- 連續答對：依作答順序，接續上一局的連對數
    SELECT cur_streak, best_streak INTO v_cur, v_best FROM students WHERE id = v_student;
    FOR v_res IN
        SELECT e.v->>'result' FROM jsonb_array_elements(p_answers) WITH ORDINALITY e(v, i) ORDER BY e.i
    LOOP
        IF v_res = 'correct' THEN
            v_cur  := v_cur + 1;
            v_best := GREATEST(v_best, v_cur);
        ELSE
            v_cur := 0;
        END IF;
    END LOOP;

    UPDATE students SET
        total_correct  = total_correct + v_correct,
        total_wrong    = total_wrong   + (v_n - v_correct),
        games_played   = games_played  + 1,
        cur_streak     = v_cur,
        best_streak    = v_best,
        fixed_mistakes = (SELECT COUNT(*) FROM wrong_fixed
                          WHERE student_id = v_student AND is_fixed)
    WHERE id = v_student;

    RETURN v_score;
END;
$$;

REVOKE EXECUTE ON FUNCTION save_game(TEXT, INT, TEXT, TEXT, INT, JSONB) FROM PUBLIC, anon, authenticated;
GRANT  EXECUTE ON FUNCTION save_game(TEXT, INT, TEXT, TEXT, INT, JSONB) TO service_role;


-- ── 5. mark_reviewed：在學習顧問室展開一題錯題 ────────────────
-- 回傳是否有更新（該學生沒有這筆錯題時回傳 false）
CREATE OR REPLACE FUNCTION mark_reviewed(
    p_class_name TEXT,
    p_seat_no    INT,
    p_name       TEXT,
    p_idiom      TEXT,
    p_qtype      TEXT
) RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = public
AS $$
DECLARE
    v_n INT;
BEGIN
    UPDATE wrong_fixed wf SET reviewed = TRUE
    FROM students st
    WHERE st.id = wf.student_id
      AND st.class_name = p_class_name AND st.seat_no = p_seat_no AND st.name = btrim(p_name)
      AND wf.idiom = btrim(p_idiom) AND wf.qtype = p_qtype;
    GET DIAGNOSTICS v_n = ROW_COUNT;
    RETURN v_n > 0;
END;
$$;

REVOKE EXECUTE ON FUNCTION mark_reviewed(TEXT, INT, TEXT, TEXT, TEXT) FROM PUBLIC, anon, authenticated;
GRANT  EXECUTE ON FUNCTION mark_reviewed(TEXT, INT, TEXT, TEXT, TEXT) TO service_role;


-- ── 6. sync_achievements：檢查條件、寫入新解鎖的成就、回傳全部狀態 ─────
-- 回傳 JSONB：
--   { "unlocked": [{"code","unlocked_at","is_new"}...],
--     "progress": {"games_played","total_wrong","total_correct","best_streak",
--                  "qtypes_played","qtypes_perfect","wrong_open","wrong_unreviewed"} }
-- 學生不存在（還沒玩過）時 unlocked 為空、progress 全 0。
CREATE OR REPLACE FUNCTION sync_achievements(
    p_class_name TEXT,
    p_seat_no    INT,
    p_name       TEXT
) RETURNS JSONB
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = public
AS $$
DECLARE
    v_st        students%ROWTYPE;
    v_played    INT;
    v_perfect   INT;
    v_open      INT;
    v_unrev     INT;
    v_seen      INT;
    v_codes     TEXT[] := '{}';
    v_general   INT;
    v_now       TIMESTAMPTZ := now();
BEGIN
    SELECT * INTO v_st FROM students
    WHERE class_name = p_class_name AND seat_no = p_seat_no AND name = btrim(p_name);

    IF NOT FOUND THEN
        RETURN jsonb_build_object(
            'unlocked', '[]'::jsonb,
            'progress', jsonb_build_object(
                'games_played', 0, 'total_wrong', 0, 'total_correct', 0, 'best_streak', 0,
                'qtypes_played', 0, 'qtypes_perfect', 0, 'wrong_open', 0, 'wrong_unreviewed', 0));
    END IF;

    SELECT COUNT(DISTINCT qtype) INTO v_played FROM scores
    WHERE student_id = v_st.id AND qtype IN ('zhuyin', 'typo', 'application', 'compose');

    SELECT COUNT(DISTINCT qtype) INTO v_perfect FROM scores
    WHERE student_id = v_st.id AND qtype IN ('zhuyin', 'typo', 'application', 'compose')
      AND total > 0 AND score = total;

    SELECT COUNT(*) FILTER (WHERE NOT is_fixed),
           COUNT(*) FILTER (WHERE NOT is_fixed AND NOT reviewed),
           COUNT(*) FILTER (WHERE reviewed)
      INTO v_open, v_unrev, v_seen
    FROM wrong_fixed WHERE student_id = v_st.id;

    IF v_st.games_played  >= 1  THEN v_codes := v_codes || 'first_game'::TEXT;  END IF;
    IF v_st.total_wrong   >= 1  THEN v_codes := v_codes || 'first_wrong'::TEXT; END IF;
    IF v_st.total_correct >= 5  THEN v_codes := v_codes || 'correct_5'::TEXT;   END IF;
    IF v_st.total_correct >= 10 THEN v_codes := v_codes || 'correct_10'::TEXT;  END IF;
    IF v_st.best_streak   >= 5  THEN v_codes := v_codes || 'streak_5'::TEXT;    END IF;
    IF v_seen >= 1 AND v_unrev = 0 THEN v_codes := v_codes || 'review_all'::TEXT; END IF;
    IF v_played  = 4 THEN v_codes := v_codes || 'all_types'::TEXT;   END IF;
    IF v_perfect = 4 THEN v_codes := v_codes || 'all_perfect'::TEXT; END IF;

    INSERT INTO student_achievements (student_id, code, unlocked_at)
    SELECT v_st.id, c, v_now FROM unnest(v_codes) c
    ON CONFLICT DO NOTHING;

    -- 收集獎勵依「已解鎖」的一般成就數（含以前解鎖、現在條件不成立的）
    SELECT COUNT(*) INTO v_general FROM student_achievements
    WHERE student_id = v_st.id AND code NOT LIKE 'collect_%';

    INSERT INTO student_achievements (student_id, code, unlocked_at)
    SELECT v_st.id, 'collect_' || k, v_now FROM unnest(ARRAY[2, 4, 6, 8]) k
    WHERE v_general >= k
    ON CONFLICT DO NOTHING;

    RETURN jsonb_build_object(
        'unlocked', COALESCE((
            SELECT jsonb_agg(jsonb_build_object(
                       'code', code, 'unlocked_at', unlocked_at, 'is_new', unlocked_at = v_now)
                   ORDER BY unlocked_at, code)
            FROM student_achievements WHERE student_id = v_st.id), '[]'::jsonb),
        'progress', jsonb_build_object(
            'games_played',     v_st.games_played,
            'total_wrong',      v_st.total_wrong,
            'total_correct',    v_st.total_correct,
            'best_streak',      v_st.best_streak,
            'qtypes_played',    v_played,
            'qtypes_perfect',   v_perfect,
            'wrong_open',       v_open,
            'wrong_unreviewed', v_unrev));
END;
$$;

REVOKE EXECUTE ON FUNCTION sync_achievements(TEXT, INT, TEXT) FROM PUBLIC, anon, authenticated;
GRANT  EXECUTE ON FUNCTION sync_achievements(TEXT, INT, TEXT) TO service_role;
