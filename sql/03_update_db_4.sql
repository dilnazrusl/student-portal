-- =========================================================================
-- ОБНОВЛЕНИЕ БАЗЫ №4: оценки по мидтермам, нормализация, GPA, умный поиск (NLP)
-- и безопасная схема "ai" для AI-помощника.
-- Запускать в Neon SQL Editor ПОСЛЕ update_db_neon.sql и update_db_3.sql
-- (повторный запуск безопасен).
--
--   1) assessment          — оценки за midterm / endterm / final по каждому курсу
--   2) gpa_points()        — перевод процентов в баллы 4.0-шкалы
--   3) v_student_gpa       — GPA студента по семестрам (взвешен по кредитам)
--   4) v_assessment_norm   — нормализация: отклонение от среднего по курсу и z-score
--   5) NLP-поиск           — pg_trgm + полнотекстовый поиск (рус/англ) + синонимы
--   6) схема ai            — безопасные представления без паролей/ИИН + роли только на чтение
-- =========================================================================

CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- ---------- 1. Оценки за мидтермы / финалы ----------
CREATE TABLE IF NOT EXISTS assessment (
    student_id  INTEGER       NOT NULL,
    course_code VARCHAR(10)   NOT NULL,
    semester    VARCHAR(20)   NOT NULL,
    kind        VARCHAR(10)   NOT NULL CHECK (kind IN ('midterm', 'endterm', 'final')),
    score       NUMERIC(5,2)  NOT NULL CHECK (score BETWEEN 0 AND 100),
    PRIMARY KEY (student_id, course_code, semester, kind),
    FOREIGN KEY (student_id, course_code, semester)
        REFERENCES enrollment (student_id, course_code, semester)
        ON UPDATE CASCADE ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_assessment_course ON assessment (course_code, semester, kind);

-- ---------- 2. GPA ----------
CREATE OR REPLACE FUNCTION gpa_points(g NUMERIC) RETURNS NUMERIC
LANGUAGE sql IMMUTABLE AS $$
    SELECT CASE WHEN g IS NULL THEN NULL
                WHEN g >= 95 THEN 4.00 WHEN g >= 90 THEN 3.67 WHEN g >= 85 THEN 3.33
                WHEN g >= 80 THEN 3.00 WHEN g >= 75 THEN 2.67 WHEN g >= 70 THEN 2.33
                WHEN g >= 65 THEN 2.00 WHEN g >= 60 THEN 1.67 WHEN g >= 55 THEN 1.33
                WHEN g >= 50 THEN 1.00 ELSE 0 END
$$;

CREATE OR REPLACE VIEW v_student_gpa AS
SELECT e.student_id, e.semester,
       round(sum(gpa_points(e.grade) * c.credits) / NULLIF(sum(c.credits), 0), 2) AS gpa,
       round(avg(e.grade), 1) AS avg_grade,
       sum(c.credits)         AS credits
FROM enrollment e JOIN course c ON c.course_code = e.course_code
WHERE e.grade IS NOT NULL
GROUP BY e.student_id, e.semester;

-- ---------- 3. Нормализация оценок ----------
-- diff_from_avg: насколько балл выше/ниже среднего по этому курсу и этому виду работы
-- z_score:       то же в «стандартных отклонениях» (сравнимо между разными курсами)
CREATE OR REPLACE VIEW v_assessment_norm AS
SELECT t.student_id, t.course_code, t.semester, t.kind, t.score,
       round(t.course_avg, 2) AS course_avg,
       round(t.score - t.course_avg, 1) AS diff_from_avg,
       CASE WHEN t.course_sd > 0
            THEN round((t.score - t.course_avg) / t.course_sd, 2) ELSE 0 END AS z_score
FROM (SELECT a.*,
             avg(a.score)        OVER w AS course_avg,
             stddev_pop(a.score) OVER w AS course_sd
      FROM assessment a
      WINDOW w AS (PARTITION BY a.course_code, a.semester, a.kind)) t;

-- ---------- 4. Тестовые оценки (один раз) ----------
INSERT INTO app_setting (setting_key, setting_value)
SELECT 'seed_v4', 'done' WHERE NOT EXISTS (SELECT 1 FROM app_setting WHERE setting_key = 'seed_v4');

INSERT INTO assessment (student_id, course_code, semester, kind, score)
SELECT e.student_id, e.course_code, e.semester, k.kind,
       least(100, greatest(0, e.grade +
            ((abs(hashtext(e.student_id::text || e.course_code || k.kind)) % 25) - 12)::numeric))
FROM enrollment e
CROSS JOIN (VALUES ('midterm'), ('endterm'), ('final')) AS k(kind)
WHERE e.grade IS NOT NULL
  AND (SELECT count(*) FROM assessment) = 0          -- только при первой загрузке
ON CONFLICT DO NOTHING;

-- ---------- 5. NLP-поиск ----------
-- Синонимы: слово пользователя -> слово в названии (запрос на русском находит курсы на английском)
CREATE TABLE IF NOT EXISTS search_synonym (
    term  VARCHAR(60) NOT NULL,     -- что вводит пользователь (строчными)
    alias VARCHAR(60) NOT NULL,     -- что искать вместо него
    PRIMARY KEY (term, alias)
);
INSERT INTO search_synonym (term, alias) VALUES
    ('базы данных', 'database'), ('база данных', 'database'), ('бд', 'database'), ('sql', 'database'),
    ('программирование', 'programming'), ('питон', 'programming'), ('python', 'programming'),
    ('алгоритм', 'algorithms'), ('структуры данных', 'data structures'),
    ('операционные системы', 'operating systems'), ('ос', 'operating systems'),
    ('сети', 'networks'), ('сеть', 'networks'),
    ('искусственный интеллект', 'ai'), ('ии', 'ai'), ('нейросети', 'machine learning'),
    ('машинное обучение', 'machine learning'), ('ml', 'machine learning'),
    ('веб', 'web'), ('сайт', 'web'), ('сайты', 'web'),
    ('статистика', 'statistics'), ('математика', 'mathematics'),
    ('линейная алгебра', 'linear algebra'), ('матан', 'calculus'), ('анализ', 'calculus'),
    ('экономика', 'economics'), ('микроэкономика', 'microeconomics'), ('макроэкономика', 'macroeconomics'),
    ('маркетинг', 'marketing'), ('аналитика', 'analytics'), ('бизнес', 'business'),
    ('разработка', 'software engineering'), ('дискретная математика', 'discrete')
ON CONFLICT DO NOTHING;

CREATE OR REPLACE VIEW v_search_docs AS
SELECT 'course'::text AS doc_type, c.course_code, c.course_name AS title,
       ''::text AS body, 0 AS ref_id
FROM course c
UNION ALL
SELECT 'material', m.course_code, m.title, f.file_name, m.material_id
FROM course_material m JOIN stored_file f ON f.file_id = m.file_id
UNION ALL
SELECT 'assignment', a.course_code, a.title, coalesce(a.description, ''), a.assignment_id
FROM assignment a;

-- Поиск: стемминг (русский + английский), опечатки (триграммы), синонимы, ранжирование.
-- codes — коды курсов, которые этому человеку разрешено видеть.
CREATE OR REPLACE FUNCTION search_docs(q TEXT, codes TEXT[], lim INTEGER DEFAULT 20)
RETURNS TABLE (doc_type TEXT, course_code VARCHAR, title TEXT, body TEXT, ref_id INTEGER, score REAL)
LANGUAGE sql STABLE AS $$
    WITH d AS (
        SELECT s.doc_type, s.course_code, s.title, s.body, s.ref_id,
               to_tsvector('russian', s.title || ' ' || s.body) AS v_ru,
               to_tsvector('english', s.title || ' ' || s.body) AS v_en
        FROM v_search_docs s
        WHERE s.course_code = ANY (codes)
    ), x AS (
        SELECT d.*,
               EXISTS (SELECT 1 FROM search_synonym y
                       WHERE position(y.term IN lower(q)) > 0
                         AND d.v_en @@ phraseto_tsquery('english', y.alias)) AS syn,
               word_similarity(lower(q), lower(d.title)) AS sim
        FROM d
    )
    SELECT x.doc_type, x.course_code, x.title, x.body, x.ref_id,
           (ts_rank(x.v_ru, websearch_to_tsquery('russian', q))
          + ts_rank(x.v_en, websearch_to_tsquery('english', q))
          + x.sim
          + CASE WHEN x.syn THEN 0.5 ELSE 0 END
          + CASE x.doc_type WHEN 'course' THEN 0.2 ELSE 0 END)::real AS score
    FROM x
    WHERE x.v_ru @@ websearch_to_tsquery('russian', q)
       OR x.v_en @@ websearch_to_tsquery('english', q)
       OR x.syn OR x.sim > 0.45
    ORDER BY score DESC, x.title
    LIMIT lim
$$;

-- ---------- 6. Схема ai: то, что видит AI-помощник ----------
-- Без паролей, ИИН и файлов. Помощник работает от имени ролей, у которых есть
-- ТОЛЬКО право SELECT на эти представления — записать или удалить он ничего не сможет.
CREATE SCHEMA IF NOT EXISTS ai;

CREATE OR REPLACE VIEW ai.student AS
    SELECT student_id, name, email, course_year, status, funding FROM public.student;
CREATE OR REPLACE VIEW ai.instructor AS
    SELECT instructor_id, name, email, department, status FROM public.instructor;
CREATE OR REPLACE VIEW ai.course AS
    SELECT course_code, course_name, credits, price_kzt FROM public.v_course_price;
CREATE OR REPLACE VIEW ai.teacher AS
    SELECT instructor_id, course_code FROM public.teacher;
CREATE OR REPLACE VIEW ai.enrollment AS
    SELECT student_id, course_code, semester, grade FROM public.enrollment;
CREATE OR REPLACE VIEW ai.assessment AS
    SELECT student_id, course_code, semester, kind, score, course_avg, diff_from_avg, z_score
    FROM public.v_assessment_norm;
CREATE OR REPLACE VIEW ai.gpa AS
    SELECT student_id, semester, gpa, avg_grade, credits FROM public.v_student_gpa;
CREATE OR REPLACE VIEW ai.payment AS
    SELECT payment_id, student_id, amount, method, note, paid_at FROM public.payment;
CREATE OR REPLACE VIEW ai.balance AS
    SELECT student_id, name, funding, total_kzt, paid_kzt,
           CASE WHEN funding = 'paid' THEN greatest(total_kzt - paid_kzt, 0) ELSE 0 END AS debt_kzt
    FROM public.v_student_balance;
CREATE OR REPLACE VIEW ai.assignment AS
    SELECT assignment_id, course_code, instructor_id, title, deadline FROM public.assignment;
CREATE OR REPLACE VIEW ai.submission AS
    SELECT s.submission_id, s.assignment_id, s.student_id, s.submitted_at,
           (s.submitted_at <= a.deadline) AS on_time
    FROM public.submission s JOIN public.assignment a ON a.assignment_id = s.assignment_id;

DO $roles$
DECLARE r TEXT;
BEGIN
    FOREACH r IN ARRAY ARRAY['portal_ai_it', 'portal_ai_acc'] LOOP
        IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('CREATE ROLE %I NOLOGIN', r);
        END IF;
        EXECUTE format('GRANT USAGE ON SCHEMA ai TO %I', r);
        BEGIN
            EXECUTE format('GRANT %I TO %I', r, current_user);
        EXCEPTION WHEN OTHERS THEN
            RAISE NOTICE 'Не удалось выдать роль % пользователю % (%).', r, current_user, SQLERRM;
        END;
    END LOOP;
EXCEPTION WHEN insufficient_privilege THEN
    RAISE NOTICE 'Нет прав создавать роли: AI-помощник будет работать только со встроенной проверкой запросов.';
END
$roles$;

DO $grants$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'portal_ai_it') THEN
        GRANT SELECT ON ai.student, ai.instructor, ai.course, ai.teacher, ai.enrollment, ai.assessment,
                        ai.gpa, ai.payment, ai.balance, ai.assignment, ai.submission TO portal_ai_it;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'portal_ai_acc') THEN
        GRANT SELECT ON ai.student, ai.course, ai.payment, ai.balance TO portal_ai_acc;
    END IF;
EXCEPTION WHEN insufficient_privilege THEN
    RAISE NOTICE 'Нет прав выдать SELECT ролям AI.';
END
$grants$;
