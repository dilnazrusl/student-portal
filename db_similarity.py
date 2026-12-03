"""
db_similarity.py
----------------
Граф сходства домашних работ для преподавателя + комментарии к работам.

Как это работает (и почему это не «доказательство»):
  * из каждой сданной работы берётся текст (PDF, DOCX, PPTX, TXT… — тот же разбор, что и для поиска);
  * два текста сравниваются по общим цепочкам из 3 слов подряд (коэффициент Жаккара, 0–100 %);
  * «списали друг у друга» — пары со сходством выше порога (по умолчанию 40 %);
  * «похоже на ответ ИИ» — сходство с эталонным ответом, который пишет Claude на это задание
    (по умолчанию от 30 %). Это эвристика: высокий процент — повод посмотреть работу, а не приговор.
  * работы, ни на что не похожие, считаются самостоятельными.
Доступ: только работающий преподаватель этого курса.
"""

import re

import doc_text
import storage
from db_core import fetch_all, fetch_one, transaction

COPY_THRESHOLD = 0.40
AI_THRESHOLD = 0.30
MIN_WORDS = 20            # короче этого — сравнивать нечего
SHINGLE = 3               # длина цепочки слов
PREVIEW_CHARS = 1500

_WORD = re.compile(r"\w+", re.UNICODE)


# ------------------------------------------------------------- сравнение ----

def words(text):
    return _WORD.findall((text or "").lower())


def shingles(ws, k=SHINGLE):
    if len(ws) < k:
        return set(ws)
    return {" ".join(ws[i:i + k]) for i in range(len(ws) - k + 1)}


def jaccard(a, b):
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def similarity(text_a, text_b):
    return jaccard(shingles(words(text_a)), shingles(words(text_b)))


# --------------------------------------------------------------- доступ ----

def _assignment(cur, instructor_id, assignment_id):
    cur.execute(
        """
        SELECT a.assignment_id, a.course_code, a.title, a.description, c.course_name
        FROM assignment a JOIN course c ON c.course_code = a.course_code
        JOIN teacher t ON t.course_code = a.course_code AND t.instructor_id = %s
        JOIN instructor i ON i.instructor_id = t.instructor_id AND i.status = 'Working'
        WHERE a.assignment_id = %s
        """, (instructor_id, assignment_id))
    row = cur.fetchone()
    if row is None:
        raise ValueError("Это задание не из твоих курсов (или у тебя статус не «Работает»).")
    return {"assignment_id": row[0], "course_code": row[1], "title": row[2],
            "description": row[3] or "", "course_name": row[4]}


def _submission_access(cur, instructor_id, submission_id):
    cur.execute(
        """
        SELECT s.submission_id, s.assignment_id, s.student_id FROM submission s
        JOIN assignment a ON a.assignment_id = s.assignment_id
        JOIN teacher t ON t.course_code = a.course_code AND t.instructor_id = %s
        JOIN instructor i ON i.instructor_id = t.instructor_id AND i.status = 'Working'
        WHERE s.submission_id = %s
        """, (instructor_id, submission_id))
    row = cur.fetchone()
    if row is None:
        raise ValueError("Нет доступа к этой работе.")
    return row


# ------------------------------------------------------------- эталон ИИ ----

def get_reference(assignment_id):
    row = fetch_one("SELECT body, source, created_at FROM assignment_reference WHERE assignment_id = %s",
                    (assignment_id,))
    return {"body": row[0], "source": row[1], "created_at": row[2]} if row else None


def save_reference(instructor_id, assignment_id, body, source="teacher"):
    body = (body or "").strip()
    if len(words(body)) < MIN_WORDS:
        raise ValueError("Эталон слишком короткий.")
    with transaction() as cur:
        _assignment(cur, instructor_id, assignment_id)
        cur.execute(
            """
            INSERT INTO assignment_reference (assignment_id, body, source) VALUES (%s, %s, %s)
            ON CONFLICT (assignment_id) DO UPDATE
               SET body = EXCLUDED.body, source = EXCLUDED.source,
                   created_at = timezone('UTC', now())
            """, (assignment_id, body, source))


def generate_reference(instructor_id, assignment_id):
    """Просит Claude написать типичный ИИ-ответ на задание и сохраняет его как эталон."""
    import db_ai
    with transaction() as cur:
        a = _assignment(cur, instructor_id, assignment_id)
    system = ("Ты — ИИ-ассистент, которого студент мог бы попросить выполнить домашнее задание. "
              "Напиши полный ответ на задание целиком, по-русски, 250–400 слов, связным текстом "
              "без списков и без markdown-разметки, так, как ответил бы типичный ИИ-ассистент.")
    prompt = (f"Курс: {a['course_name']}\nЗадание: {a['title']}\n"
              f"Описание: {a['description'] or '(нет)'}")
    body = db_ai._call(system, [{"role": "user", "content": prompt}], max_tokens=900)
    save_reference(instructor_id, assignment_id, body, source="claude")
    return body


# --------------------------------------------------------------- анализ ----

def _backfill_texts(rows):
    """Для работ, сданных до этого обновления, достаёт текст из файла и сохраняет его."""
    for r in rows:
        if r["text"] is not None:
            continue
        try:
            data = storage.get(r["backend"], r["key"], r["content"])
            text = doc_text.extract_text(r["file_name"], bytes(data)) or ""
        except Exception as exc:
            print(f"Не удалось достать текст работы {r['submission_id']}: {exc}")
            text = ""
        r["text"] = text
        with transaction() as cur:
            cur.execute("UPDATE stored_file SET content_text = %s WHERE file_id = %s", (text, r["file_id"]))


def analyze(instructor_id, assignment_id, copy_threshold=COPY_THRESHOLD, ai_threshold=AI_THRESHOLD):
    with transaction() as cur:
        a = _assignment(cur, instructor_id, assignment_id)
    rows = fetch_all(
        """
        SELECT s.submission_id, st.student_id, st.name, f.file_id, f.file_name, f.content_text,
               f.storage_backend, f.storage_key, f.content, s.submitted_at
        FROM submission s JOIN student st ON st.student_id = s.student_id
        JOIN stored_file f ON f.file_id = s.file_id
        WHERE s.assignment_id = %s ORDER BY st.student_id
        """, (assignment_id,))
    subs = [{"submission_id": r[0], "student_id": r[1], "name": r[2], "file_id": r[3], "file_name": r[4],
             "text": r[5], "backend": r[6], "key": r[7], "content": r[8], "submitted_at": r[9]}
            for r in rows]
    _backfill_texts(subs)

    ref = get_reference(assignment_id)
    ref_sh = shingles(words(ref["body"])) if ref else set()
    for s in subs:
        ws = words(s["text"])
        s["words"] = len(ws)
        s["has_text"] = len(ws) >= MIN_WORDS
        s["sh"] = shingles(ws) if s["has_text"] else set()
        s["ai_score"] = jaccard(s["sh"], ref_sh) if (s["has_text"] and ref) else 0.0

    pairs = []
    ok = [s for s in subs if s["has_text"]]
    for i in range(len(ok)):
        for j in range(i + 1, len(ok)):
            score = jaccard(ok[i]["sh"], ok[j]["sh"])
            if score > 0.05:
                pairs.append({"a": ok[i]["student_id"], "b": ok[j]["student_id"], "score": score})
    pairs.sort(key=lambda p: -p["score"])

    copy_pairs = [p for p in pairs if p["score"] >= copy_threshold]
    copy_ids = {p["a"] for p in copy_pairs} | {p["b"] for p in copy_pairs}
    ai_ids = {s["student_id"] for s in ok if ref and s["ai_score"] >= ai_threshold}

    students = []
    for s in subs:
        sid = s["student_id"]
        if not s["has_text"]:
            cat = "notext"
        elif sid in copy_ids and sid in ai_ids:
            cat = "both"
        elif sid in copy_ids:
            cat = "copy"
        elif sid in ai_ids:
            cat = "ai"
        else:
            cat = "own"
        students.append({"student_id": sid, "name": s["name"], "submission_id": s["submission_id"],
                         "file_name": s["file_name"], "words": s["words"], "ai_score": s["ai_score"],
                         "category": cat, "submitted_at": s["submitted_at"]})
    return {"assignment": a, "reference": ref, "students": students, "pairs": pairs,
            "copy_pairs": copy_pairs, "copy_threshold": copy_threshold, "ai_threshold": ai_threshold}


# --------------------------------------------------- работа студента + комментарии ----

def submission_detail(instructor_id, submission_id):
    with transaction() as cur:
        _submission_access(cur, instructor_id, submission_id)
    row = fetch_one(
        """
        SELECT s.submission_id, s.assignment_id, st.student_id, st.name, f.file_name, f.content_text,
               s.submitted_at, a.title, a.deadline
        FROM submission s JOIN student st ON st.student_id = s.student_id
        JOIN stored_file f ON f.file_id = s.file_id JOIN assignment a ON a.assignment_id = s.assignment_id
        WHERE s.submission_id = %s
        """, (submission_id,))
    text = (row[5] or "").strip()
    return {"submission_id": row[0], "assignment_id": row[1], "student_id": row[2], "name": row[3],
            "file_name": row[4], "preview": text[:PREVIEW_CHARS] + ("…" if len(text) > PREVIEW_CHARS else ""),
            "submitted_at": row[6], "title": row[7], "deadline": row[8]}


def list_comments(instructor_id, submission_id):
    with transaction() as cur:
        _submission_access(cur, instructor_id, submission_id)
    rows = fetch_all(
        """
        SELECT c.comment_id, i.name, c.body, c.created_at FROM submission_comment c
        JOIN instructor i ON i.instructor_id = c.instructor_id
        WHERE c.submission_id = %s ORDER BY c.created_at, c.comment_id
        """, (submission_id,))
    return [{"comment_id": r[0], "author": r[1], "body": r[2], "created_at": r[3]} for r in rows]


def add_comment(instructor_id, submission_id, body):
    body = (body or "").strip()
    if not body:
        raise ValueError("Напиши текст комментария.")
    if len(body) > 2000:
        raise ValueError("Комментарий слишком длинный (до 2000 символов).")
    with transaction() as cur:
        _submission_access(cur, instructor_id, submission_id)
        cur.execute("INSERT INTO submission_comment (submission_id, instructor_id, body) VALUES (%s, %s, %s)",
                    (submission_id, instructor_id, body))


def student_comments(student_id):
    """Комментарии преподавателей к работам студента: {submission_id: [комментарии]}."""
    rows = fetch_all(
        """
        SELECT c.submission_id, i.name, c.body, c.created_at FROM submission_comment c
        JOIN submission s ON s.submission_id = c.submission_id
        JOIN instructor i ON i.instructor_id = c.instructor_id
        WHERE s.student_id = %s ORDER BY c.created_at, c.comment_id
        """, (student_id,))
    out = {}
    for r in rows:
        out.setdefault(r[0], []).append({"author": r[1], "body": r[2], "created_at": r[3]})
    return out
