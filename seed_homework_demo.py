"""
seed_homework_demo.py
---------------------
Тестовые данные для графа сходства домашек. Запускается один раз (как seed_documents.py):

    python seed_homework_demo.py            # создаст задания и 18 работ на каждое
    python seed_homework_demo.py --force    # повторить (создаст ещё одно задание-копию)

Что создаётся для курса C001 (если у него есть работающий преподаватель):
  * в курс записываются 18 активных студентов;
  * 2 задания («Нормализация до 3NF», «Транзакции и ACID») и по 18 работ на каждое:
      — две пары и одна тройка «списали друг у друга»,
      — 4 работы «похожи на ответ ИИ» (по эталону, сохранённому в assignment_reference, source='demo'),
      — остальные самостоятельные (разные тексты). Форматы: TXT, DOCX, PDF.
Настройки базы берутся так же, как в приложении (.streamlit/secrets.toml или переменные окружения).
"""

import random
import sys
from datetime import datetime, timedelta, timezone

import db_files
import seed_documents as docs
from db_core import fetch_all, fetch_one, transaction

COURSE = "C001"
FLAG = "seed_hw_demo_v7"

# --- генератор текстов -------------------------------------------------------

TOPICS = [
    {
        "title": "Нормализация таблицы до 3NF",
        "description": "Возьмите таблицу заказов и приведите её к 3NF. Опишите, какие аномалии были и как вы их устранили.",
        "t": "нормализацию таблицы",
        "concepts": ["первичный ключ", "функциональную зависимость", "транзитивную зависимость", "составной ключ",
                     "аномалию вставки", "аномалию удаления", "аномалию обновления", "внешний ключ",
                     "атомарность значений", "избыточность данных", "отдельную таблицу клиентов",
                     "таблицу товаров", "связь один ко многим", "суррогатный ключ", "потерю информации",
                     "декомпозицию без потерь", "нормальную форму Бойса-Кодда", "частичную зависимость"],
    },
    {
        "title": "Транзакции и ACID",
        "description": "Объясните свойства ACID на примере перевода денег между счетами и покажите, как работают COMMIT и ROLLBACK.",
        "t": "транзакции",
        "concepts": ["атомарность", "согласованность", "изоляцию", "долговечность", "команду COMMIT",
                     "команду ROLLBACK", "точку сохранения", "уровень изоляции", "грязное чтение",
                     "фантомное чтение", "потерянное обновление", "блокировку строки", "взаимную блокировку",
                     "журнал упреждающей записи", "перевод денег между счетами", "ограничение CHECK",
                     "повторную попытку после ошибки", "короткие транзакции"],
    },
]

TEMPLATES = [
    "Для начала нужно понять, что {t} связана с тем, как мы храним и используем {c}.",
    "На практике {t} часто сводится к вопросу о том, как правильно учитывать {c}.",
    "Если не учитывать {c}, то при работе с базой данных быстро появляются ошибки.",
    "Я считаю, что {c} — одна из самых важных идей в этой теме.",
    "В моём примере {c} помогает сделать данные понятнее и надёжнее.",
    "Чтобы показать {t}, я сначала рассмотрел {c}, а затем перешёл к остальному.",
    "Многие студенты забывают про {c}, хотя именно она влияет на результат.",
    "Отдельно стоит сказать про {c}: без неё остальные шаги теряют смысл.",
    "Когда я разбирал {t}, мне помогло внимательно посмотреть на {c}.",
    "Самое сложное в этой работе было правильно объяснить {c} простыми словами.",
    "После проверки запросов выяснилось, что {c} действительно влияет на итоговую таблицу.",
    "Важно не путать {c} с другими понятиями, которые мы проходили на лекциях.",
    "В реальных проектах {t} обсуждают вместе с командой, особенно когда речь идёт про {c}.",
    "Преподаватель на лекции подчёркивал, что {c} нужно проверять до сдачи работы.",
    "Мне кажется, что {c} лучше всего запоминается на небольшом практическом примере.",
    "Поэтому в выводах я отдельно отметил {c} и привёл короткий пример.",
    "Из этого видно, как {t} и {c} работают вместе в одной системе.",
    "Кроме того, я проверил свой вариант на тестовых данных и обратил внимание на {c}.",
    "Если сравнить два варианта решения, то разница заметнее всего именно в {c}.",
    "В конце работы я ещё раз вернулся к {c} и убедился, что всё согласуется.",
    "Сначала я записал основные шаги решения, а потом проверил, где в них участвует {c}.",
    "Одногруппники спрашивали меня про {c}, и я объяснил это на примере из жизни.",
    "Читая материалы курса, я заметил, что про {c} там сказано довольно коротко.",
    "Теперь мне понятно, почему при {t} так много внимания уделяют {c}.",
    "Моя схема получилась проще, чем в примере из лекции, но {c} в ней учтён.",
    "Работа над заданием заняла у меня два вечера, больше всего времени ушло на {c}.",
    "Если бы я делал задание заново, то начал бы именно с {c}.",
    "Скриншоты запросов я не стал прикладывать, но описал словами, как проявляется {c}.",
    "Интересно, что {c} можно заметить даже в самых простых учебных таблицах.",
    "Для проверки я придумал свой маленький пример, где ключевую роль играет {c}.",
    "В итоге {t} стала для меня понятнее, особенно когда речь заходит про {c}.",
    "Мне пришлось вернуться к конспекту, чтобы вспомнить, как устроена {c}.",
    "Есть мнение, что {c} можно не учитывать, но на практике это приводит к путанице.",
    "Мой друг советовал начать с {c}, и это оказалось полезным советом.",
    "Хочу добавить, что {c} хорошо видна на диаграмме, которую мы рисовали на практике.",
    "Подводя итог своими словами, скажу, что {t} без понимания {c} почти не работает.",
]

AI_TEMPLATES = [
    "Рассмотрим {t} как фундаментальную концепцию, которая обеспечивает надёжность и целостность данных.",
    "Во-первых, необходимо определить ключевые понятия: {a}, {b} и {c}.",
    "Во-вторых, важно проанализировать, каким образом {a} влияет на {b} в реальных информационных системах.",
    "Таким образом, {t} позволяет минимизировать риски и повысить эффективность работы с данными.",
    "Рассмотрим практический пример, демонстрирующий, как {c} используется при проектировании базы данных.",
    "Следует отметить, что игнорирование {b} может привести к серьёзным проблемам при масштабировании системы.",
    "Кроме того, {a} играет ключевую роль в обеспечении согласованности и предсказуемости поведения системы.",
    "В заключение можно сказать, что {t} является неотъемлемой частью современных систем управления базами данных.",
    "Резюмируя вышесказанное, грамотное применение {a}, {b} и {c} обеспечивает устойчивость и надёжность решения.",
    "Подводя итог, комплексный подход к {t} формирует основу для построения качественных и масштабируемых приложений.",
]

FILLERS = ["также", "фактически", "в целом", "конечно", "обычно", "тогда", "именно"]


def own_text(topic, rng):
    """Самостоятельная работа: 9 случайных предложений из шаблонов с разными понятиями."""
    sents = []
    for tpl in rng.sample(TEMPLATES, 9):
        sents.append(tpl.format(t=topic["t"], c=rng.choice(topic["concepts"])))
    return sents


def ai_reference(topic, rng):
    cs = rng.sample(topic["concepts"], 3)
    return [tpl.format(t=topic["t"], a=cs[0], b=cs[1], c=cs[2]) for tpl in AI_TEMPLATES]


def perturb(sentences, rate, rng):
    """Слегка «переписывает» текст: убирает слова, меняет соседние и вставляет вводные слова."""
    out = []
    for sent in sentences:
        ws = sent.split()
        res, i = [], 0
        while i < len(ws):
            r = rng.random()
            if r < rate * 0.5:
                i += 1                                   # убрали слово
                continue
            if r < rate * 0.75 and i + 1 < len(ws):
                res.extend([ws[i + 1], ws[i]])            # поменяли местами
                i += 2
                continue
            if r < rate:
                res.append(rng.choice(FILLERS))           # вставили слово
            res.append(ws[i])
            i += 1
        out.append(" ".join(res))
    if len(out) > 3 and rng.random() < 0.6:
        k = rng.randrange(len(out) - 1)
        out[k], out[k + 1] = out[k + 1], out[k]
    return out


def build_roles(student_ids, rng):
    """18 студентов: пара, тройка, пара, 4 «как ИИ», остальные сами."""
    ids = list(student_ids)
    rng.shuffle(ids)
    roles = {}
    groups = [("copyA", 2), ("copyB", 3), ("copyC", 2), ("ai", 4)]
    for name, n in groups:
        for _ in range(n):
            roles[ids.pop()] = name
    for sid in ids:
        roles[sid] = "own"
    return roles


# --- запись в базу ------------------------------------------------------------

def _file_for(sid, title, sentences, rng):
    """Случайный формат: TXT / DOCX / PDF."""
    kind = rng.choices(["txt", "docx", "pdf"], weights=[3, 4, 3])[0]
    text = " ".join(sentences)
    if kind == "txt":
        return f"homework_{sid}.txt", text.encode("utf-8")
    paras = sentences
    if kind == "docx":
        return f"homework_{sid}.docx", docs.BUILDERS["docx"](title, paras)
    return f"homework_{sid}.pdf", docs.BUILDERS["pdf"](title, paras)


def _teacher(cur):
    cur.execute("SELECT t.instructor_id FROM teacher t JOIN instructor i USING (instructor_id) "
                "WHERE t.course_code = %s AND i.status = 'Working' ORDER BY 1 LIMIT 1", (COURSE,))
    row = cur.fetchone()
    if row is None:
        raise SystemExit(f"У курса {COURSE} нет работающего преподавателя.")
    return row[0]


def run(force=False):
    if not force and fetch_one("SELECT 1 FROM app_setting WHERE setting_key = %s", (FLAG,)):
        print(f"Демо-домашки уже созданы ({FLAG}). Для повтора: --force")
        return
    rng = random.Random(7 if not force else random.randrange(10**6))

    students = [r[0] for r in fetch_all(
        "SELECT student_id FROM student WHERE status = 'Active' ORDER BY student_id LIMIT 18")]
    if len(students) < 18:
        raise SystemExit("Нужно не меньше 18 активных студентов.")
    with transaction() as cur:
        instructor = _teacher(cur)
        for sid in students:        # записываем студентов в курс
            cur.execute("INSERT INTO enrollment (student_id, course_code, semester) VALUES (%s, %s, 'Fall2025') "
                        "ON CONFLICT DO NOTHING", (sid, COURSE))

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    for topic in TOPICS:
        title = topic["title"] + (" (копия)" if force else "")
        deadline = now - timedelta(days=2)
        db_files.create_assignment(instructor, COURSE, title, topic["description"], deadline)
        aid = fetch_one("SELECT assignment_id FROM assignment WHERE course_code = %s AND title = %s "
                        "ORDER BY assignment_id DESC LIMIT 1", (COURSE, title[:150]))[0]

        ref_sent = ai_reference(topic, rng)
        with transaction() as cur:
            cur.execute("INSERT INTO assignment_reference (assignment_id, body, source) VALUES (%s, %s, 'demo') "
                        "ON CONFLICT (assignment_id) DO NOTHING", (aid, " ".join(ref_sent)))

        roles = build_roles(students, rng)
        base = {g: own_text(topic, rng) for g in ("copyA", "copyB", "copyC")}
        sources = {}
        for sid in students:
            role = roles[sid]
            if role in base:                       # списали: первый — оригинал, остальные — с мелкими правками
                if role not in sources:
                    sources[role] = sid
                    sents = base[role]
                else:
                    sents = perturb(base[role], 0.07, rng)
            elif role == "ai":                     # переписали ответ ИИ
                sents = perturb(ref_sent, 0.14, rng)
            else:
                sents = own_text(topic, rng)
            name, data = _file_for(sid, title, sents, rng)
            submitted = deadline - timedelta(hours=rng.randint(1, 120))
            with transaction() as cur:
                file_id, _stored = db_files._insert_file(cur, "homework", name, data, "student", sid)
                cur.execute(
                    "INSERT INTO submission (assignment_id, student_id, file_id, submitted_at) "
                    "VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING", (aid, sid, file_id, submitted))
        print(f"Задание «{title}»: {len(students)} работ.")

    with transaction() as cur:
        cur.execute("INSERT INTO app_setting (setting_key, setting_value) VALUES (%s, 'done') "
                    "ON CONFLICT (setting_key) DO UPDATE SET setting_value = 'done'", (FLAG,))
    print("Готово. Открой кабинет преподавателя курса C001 → «Граф домашек».")


if __name__ == "__main__":
    run(force="--force" in sys.argv)
