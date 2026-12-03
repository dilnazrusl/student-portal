"""
app.py
------
Веб-версия Student Portal (Streamlit). Запуск локально:  streamlit run app.py

Это замена main.py + pages_*.py + ui.py (их можно оставить рядом — десктопная
версия на Tkinter по-прежнему работает). Вся работа с базой остаётся в db*.py,
цвета — в colors.py, списки — в constants.py: здесь только интерфейс.
"""

import html
import mimetypes
import os
import re
from datetime import date, datetime, time as dtime, timedelta, timezone

import streamlit as st

import colors as c
import db
import db_ai
import db_files
import db_finance
import db_graph
import db_hr
import db_it
import db_nlp
import db_registrar
import db_schedule
import db_similarity
import graph_ui
from constants import (ACTIVE_INSTRUCTOR, ALLOWED_TYPES, DEPARTMENTS, DEPARTMENTS_SHORT, FUNDING,
                       FUNDING_RU, KIND_LABELS, KIND_PLURAL, MAX_COURSES, MAX_FILE_MB,
                       PASSWORD_RULES_TEXT, PAYMENT_METHODS, RELATIONSHIP_RU, RELATIONSHIPS,
                       STATUSES, WEEKDAYS_RU, status_label)
from db_core import _get
from utils import current_semester, format_grade, get_academic_week, matches

st.set_page_config(page_title="Student Portal", page_icon="🎓", layout="centered",
                   initial_sidebar_state="collapsed")

ss = st.session_state
RELATIONSHIP_BY_RU = dict(RELATIONSHIPS)

# Время в журналах база хранит по UTC (Neon). Казахстан сейчас UTC+5.
TZ_OFFSET_HOURS = int(_get("TZ_OFFSET_HOURS", 5))

STAFF_START_PAGE = {"HR": "hr_home", "Registrar": "reg_list", "IT": "it_home", "Accounting": "acc_list"}
LIST_PAGE_BY_KIND = {"student": "it_students", "instructor": "it_instructors", "staff": "it_staff"}
PINK_PAGES = {"student_home", "instructor_home", "hr_home", "it_home", "status_role", "it_menu"}


# =============================================================== состояние ====

def _init():
    ss.setdefault("page", "login")
    ss.setdefault("user", None)
    ss.setdefault("role", None)
    ss.setdefault("ctx", {})
    ss.setdefault("_data", {})
    ss.setdefault("flash", None)
    ss.setdefault("confirm", None)


def go(page, **ctx):
    """Открывает страницу. Именованные аргументы сохраняются в ss.ctx (как раньше в Tkinter)."""
    ss.page = page
    ss.ctx.update(ctx)
    ss._data = {}
    ss.confirm = None


def logout():
    for key in list(ss.keys()):
        del ss[key]


def flash(kind, text):
    ss.flash = (kind, text)


def show_flash():
    if ss.flash:
        kind, text = ss.flash
        ss.flash = None
        {"success": st.success, "info": st.info, "warning": st.warning,
         "error": st.error}.get(kind, st.info)(text)


def set_confirm(value):
    ss.confirm = value


def clear_confirm():
    ss.confirm = None


def refresh():
    """Сбросить загруженные данные и перерисовать страницу."""
    ss._data = {}
    st.rerun()


def q(key, fn, *args, default=None):
    """Данные из базы. Загружаются один раз за открытие страницы (поиск не дёргает базу)."""
    if key in ss._data:
        return ss._data[key]
    try:
        ss._data[key] = fn(*args)
        return ss._data[key]
    except Exception as exc:
        st.error(f"Ошибка подключения к базе данных.\n\n{exc}")
        return default


# ============================================================== оформление ====

def esc(text):
    """Безопасный текст для HTML (и без случайных формул из знака $)."""
    return html.escape("" if text is None else str(text)).replace("$", "&#36;")


def md(text):
    """Экранирует текст для подписей кнопок и markdown."""
    out = "" if text is None else str(text)
    for ch in ("\\", "*", "_", "`", "$", "[", "]", "<", ">", "#"):
        out = out.replace(ch, "\\" + ch)
    return out


def fmt_dt(value):
    """Дата и время 14.10.2026 15:30 (с поправкой на часовой пояс)."""
    if not value:
        return "—"
    return (value + timedelta(hours=TZ_OFFSET_HOURS)).strftime("%d.%m.%Y %H:%M")


def utc_now():
    """Сейчас по UTC (так же, как хранятся даты в базе)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def kzt(value):
    """250000 -> '250 000 ₸'"""
    return f"{int(round(float(value))):,}".replace(",", " ") + " ₸"


def fmt_size(n):
    return f"{n / 1024:.0f} КБ" if n < 1024 * 1024 else f"{n / 1024 / 1024:.1f} МБ"


def chip(kind, text):
    """Цветная плашка: ok — зелёная, bad — красная, wait — серая."""
    return f'<span class="chip {kind}">{esc(text)}</span>'


def hw_status(deadline, submission_id, on_time):
    """Статус домашки: зелёный — сдано вовремя, красный — опоздал / просрочено."""
    if submission_id:
        return ("ok", "Сдано вовремя") if on_time else ("bad", "Сдано с опозданием")
    left = deadline - utc_now()
    if left.total_seconds() <= 0:
        return "bad", "Просрочено, не сдано"
    days, hours = left.days, left.seconds // 3600
    return "wait", "Не сдано · осталось " + (f"{days} д {hours} ч" if days else f"{hours} ч")


def upload_key(prefix):
    return f"{prefix}_{ss.get('_upl', 0)}"


def bump_upload():
    """После успешной загрузки поле выбора файла очищается."""
    ss["_upl"] = ss.get("_upl", 0) + 1


def file_button(label, key, opener, *args, file_name):
    """Кнопка «Скачать»: файл достаётся из хранилища только в момент нажатия."""
    def _data():
        try:
            return opener(*args)[2]
        except Exception:
            return b""
    st.download_button(label, data=_data, file_name=file_name, key=key,
                       mime=mimetypes.guess_type(file_name)[0] or "application/octet-stream")


def inject_css(pink):
    bg = c.PINK_BG if pink else c.WHITE
    sec_bg = c.WHITE if pink else c.GRAY_LIGHT
    st.markdown(f"""<style>
#MainMenu, footer, [data-testid="stToolbar"], [data-testid="stDecoration"],
[data-testid="stStatusWidget"] {{display:none !important;}}
header[data-testid="stHeader"] {{display:none !important; pointer-events:none !important;}}
.stApp, [data-testid="stApp"], [data-testid="stAppViewContainer"], [data-testid="stMain"],
section.main, .main {{background:{bg} !important;}}
.block-container, [data-testid="stMainBlockContainer"] {{
  max-width:640px; padding:3.5rem 1rem 3rem 1rem !important;}}
html, body, .stApp, .stMarkdown, label, p, li {{
  font-family:'Segoe UI', system-ui, -apple-system, Roboto, 'Helvetica Neue', Arial, sans-serif;
  color:{c.TEXT_DARK};}}
button[data-testid^="stBaseButton-primary"] {{
  background:{c.PINK_MAIN}; color:{c.TEXT_WHITE}; border:none; border-radius:10px;
  font-weight:700; padding:.7rem 1rem; width:100%;}}
button[data-testid^="stBaseButton-primary"]:hover, button[data-testid^="stBaseButton-primary"]:active {{
  background:{c.PINK_DARK}; color:{c.TEXT_WHITE};}}
button[data-testid^="stBaseButton-primary"] p {{color:{c.TEXT_WHITE} !important; font-weight:700;}}
button[data-testid^="stBaseButton-secondary"] {{
  background:{sec_bg}; color:{c.TEXT_DARK}; border:none; border-radius:10px;
  padding:.7rem 1rem; width:100%;}}
button[data-testid^="stBaseButton-secondary"]:hover {{background:{c.PINK_BG}; color:{c.TEXT_DARK};}}
button[data-testid^="stBaseButton-secondary"] p {{color:{c.TEXT_DARK} !important;}}
.st-key-backbar button, .st-key-logout button {{
  background:transparent !important; width:auto; padding:.2rem 0; font-weight:700;}}
.st-key-backbar button:hover, .st-key-logout button:hover {{background:transparent !important;}}
.st-key-backbar button p {{color:{c.TEXT_DARK} !important; font-weight:700;}}
.st-key-logout {{text-align:center;}}
.st-key-rows button {{
  background:{c.WHITE}; border:1px solid {c.GRAY_LINE}; justify-content:flex-start; text-align:left;
  padding:.6rem .8rem; border-radius:8px;}}
.st-key-rows button p {{white-space:normal; font-weight:400;}}
.st-key-rows button:hover {{background:{c.PINK_BG};}}
.ttl {{text-align:center; font-size:1.7rem; font-weight:700; margin:.4rem 0 .6rem; color:{c.TEXT_DARK};}}
.sub {{text-align:center; font-size:1.05rem; color:{c.TEXT_DARK}; margin-bottom:1.4rem;}}
.sub.gray {{color:{c.GRAY_TEXT}; font-size:.95rem; margin-bottom:.8rem;}}
.avatar {{width:120px; height:120px; border-radius:50%; background:{c.PINK_AVATAR}; color:{c.TEXT_WHITE};
  font-size:2.4rem; font-weight:700; display:flex; align-items:center; justify-content:center;
  margin:1.2rem auto .8rem;}}
.badge {{background:{c.PINK_BG}; color:{c.TEXT_DARK}; font-weight:700; text-align:center;
  padding:.6rem 1rem; border-radius:10px; margin:.2rem auto 1rem; width:fit-content;}}
.sect {{font-weight:700; margin:1.2rem 0 .3rem;}}
table.info {{border-collapse:collapse; width:100%; margin:.3rem 0 .8rem;}}
table.info td {{padding:.45rem .3rem; vertical-align:top; border-bottom:1px solid {c.GRAY_LINE};}}
table.info td.k {{color:{c.GRAY_TEXT}; width:42%;}}
table.info td.v {{font-weight:700; word-break:break-word;}}
.tbl-wrap {{overflow-x:auto; margin-bottom:1rem;}}
table.grid {{border-collapse:collapse; width:100%; font-size:.95rem;}}
table.grid th {{background:{c.PINK_BG}; text-align:left; padding:.5rem .5rem; white-space:nowrap;}}
table.grid td {{padding:.5rem .5rem; border-bottom:1px solid {c.GRAY_LINE}; vertical-align:top;}}
.chip {{display:inline-block; padding:.15rem .65rem; border-radius:999px; font-weight:700; font-size:.85rem;}}
.chip.ok {{background:#DDF4E4; color:#1B7A43;}}
.chip.bad {{background:#FDE2E2; color:#B3261E;}}
.chip.wait {{background:{c.GRAY_LIGHT}; color:{c.GRAY_TEXT};}}
.detail {{white-space:pre-wrap; background:{c.GRAY_FIELD}; padding:.7rem .8rem; border-radius:8px;}}
div[data-testid="stForm"] {{border:none; padding:0; background:transparent;}}
</style>""", unsafe_allow_html=True)


def title(text):
    st.markdown(f'<div class="ttl">{esc(text)}</div>', unsafe_allow_html=True)


def subtitle(lines, gray=False):
    if isinstance(lines, str):
        lines = [lines]
    cls = "sub gray" if gray else "sub"
    st.markdown(f'<div class="{cls}">{"<br>".join(esc(x) for x in lines)}</div>',
                unsafe_allow_html=True)


def badge(text):
    st.markdown(f'<div class="badge">{esc(text)}</div>', unsafe_allow_html=True)


def section(text):
    st.markdown(f'<div class="sect">{esc(text)}</div>', unsafe_allow_html=True)


def avatar(name):
    parts = (name or "").split()
    initials = "".join(p[0].upper() for p in parts[:2]) if parts else "?"
    st.markdown(f'<div class="avatar">{esc(initials)}</div>', unsafe_allow_html=True)


def info_table(rows):
    body = "".join(
        f'<tr><td class="k">{esc(k)}</td><td class="v">{esc(v).replace(chr(10), "<br>")}</td></tr>'
        for k, v in rows)
    st.markdown(f'<table class="info">{body}</table>', unsafe_allow_html=True)


def grid_table(headers, rows, raw=()):
    """raw — номера колонок, где лежит готовый HTML (плашки); остальное экранируется."""
    head = "".join(f"<th>{esc(h)}</th>" for h in headers)
    body = "".join(
        "<tr>" + "".join(f"<td>{v if i in raw else esc(v)}</td>" for i, v in enumerate(r)) + "</tr>"
        for r in rows)
    st.markdown(f'<div class="tbl-wrap"><table class="grid"><thead><tr>{head}</tr></thead>'
                f'<tbody>{body}</tbody></table></div>', unsafe_allow_html=True)


def back_bar(text, page=None, **ctx):
    with st.container(key="backbar"):
        if page is None:
            st.button(text, key="back_btn", on_click=logout)
        else:
            st.button(text, key="back_btn", on_click=go, args=(page,), kwargs=ctx)


def search_box():
    return st.text_input("Поиск", placeholder="🔍 Поиск по ID или имени", key="search",
                         label_visibility="collapsed")


def row_list(items):
    """items: [(метка, страница, ctx), ...] — нажимаемые строки."""
    with st.container(key="rows"):
        for i, (label, page, ctx) in enumerate(items):
            st.button(label, key=f"row_{i}", on_click=go, args=(page,), kwargs=ctx)


def home(name, lines, buttons):
    """Розовый экран: аватарка, имя, подпись и кнопки (как BaseHomeFrame)."""
    avatar(name)
    title(name)
    subtitle(lines)
    for text, page in buttons:
        st.button(text, key=f"nav_{page}", on_click=go, args=(page,))
    st.write("")
    with st.container(key="logout"):
        st.button("Выйти", key="logout_btn", on_click=logout)


def show_error(exc):
    """ValueError — понятная подсказка, остальное — ошибка базы."""
    if isinstance(exc, ValueError):
        st.warning(str(exc))
    else:
        st.error(f"Не получилось выполнить действие.\n\n{exc}")


# ================================================================== вход =====

def p_login():
    title("Student Portal")
    st.write("")
    with st.form("login"):
        role = st.radio("Роль", ["student", "instructor", "staff"], horizontal=True,
                        format_func=lambda r: {"student": "Студент", "instructor": "Преподаватель",
                                               "staff": "Сотрудник"}[r])
        user_id = st.text_input("ID")
        password = st.text_input("Пароль", type="password")
        submitted = st.form_submit_button("REGISTRATION", type="primary")

    if not submitted:
        return
    user_id = user_id.strip()
    if not user_id or not password:
        st.warning("Заполни оба поля: ID и пароль.")
        return

    verify = {"student": db.verify_student, "instructor": db.verify_instructor,
              "staff": db.verify_staff}[role]
    try:
        user = verify(user_id, password)
    except Exception as exc:
        st.error(f"Не получилось подключиться к базе данных.\n\n{exc}")
        return
    if user is None:
        st.error("Неверный ID или пароль.")
        return

    id_key = {"student": "student_id", "instructor": "instructor_id", "staff": "staff_id"}[role]
    try:
        db.log_login(role, user[id_key], user["name"])
    except Exception as exc:
        print("Не удалось записать вход в журнал:", exc)

    ss.user, ss.role = user, role
    go({"student": "student_home", "instructor": "instructor_home"}.get(
        role) or STAFF_START_PAGE[user["department"]])
    st.rerun()


# ============================================================== студент ======

def p_student_home():
    u = ss.user
    home(u["name"], [f"Текущая учебная неделя: {get_academic_week()}"],
         [("Личная информация", "student_info"), ("Оценки", "student_grades"),
          ("Материалы курсов", "student_materials"), ("Домашние задания", "student_homework"),
          ("Финансы", "student_finance"), ("Расписание", "student_schedule"),
          ("Траектория обучения", "student_trajectory"), ("Умный поиск", "student_search")])


def p_student_info():
    u = ss.user
    back_bar("← Назад", "student_home")
    title("Личная информация")
    status = q("status", db.get_student_status, u["student_id"], default=u.get("status"))
    contact = q("contact", db.get_emergency_contact, u["student_id"])
    year = u.get("course_year")
    info_table([
        ("ID студента", u["student_id"]),
        ("Имя и фамилия", u["name"]),
        ("Курс обучения", f"{year} курс" if year else "не указан"),
        ("Статус", status_label("student", status)),
    ])
    section("Экстренный контакт")
    if contact:
        info_table([
            ("Контактное лицо", contact["contact_name"]),
            ("Кем приходится", RELATIONSHIP_RU.get(contact["relationship"], contact["relationship"])),
            ("Телефон", contact["phone"]),
        ])
    else:
        info_table([("Контактное лицо", "—"), ("Кем приходится", "—"), ("Телефон", "—")])


def p_student_grades():
    back_bar("← Назад", "student_home")
    title("Оценки")
    grades = q("grades", db.get_grades, ss.user["student_id"], default=[])
    if not grades:
        badge("Средний балл: —")
        subtitle("Нет данных об оценках.", gray=True)
        return
    numeric = [float(g["grade"]) for g in grades if g["grade"] is not None]
    badge(f"Средний балл: {sum(numeric) / len(numeric):.1f}" if numeric else "Средний балл: —")
    grid_table(["Курс", "Семестр", "Оценка"],
               [(g["course_name"], g["semester"], format_grade(g["grade"])) for g in grades])


# ========================================================== преподаватель ====

def p_instructor_home():
    u = ss.user
    today = date.today()
    home(u["name"], [f"Текущая учебная неделя: {get_academic_week(today)}",
                     f"Сегодня: {WEEKDAYS_RU[today.weekday()]}"],
         [("Личная информация", "instructor_info"), ("Предмет", "instructor_subject"),
          ("Материалы курса", "instructor_materials"), ("Домашние задания", "instructor_homework"),
          ("Расписание", "instructor_schedule"), ("Траектория курсов", "instructor_trajectory"),
          ("Граф домашек", "instructor_graph"), ("Умный поиск", "instructor_search")])


def p_instructor_info():
    u = ss.user
    back_bar("← Назад", "instructor_home")
    title("Личная информация")
    info_table([("Почта", u["email"]), ("Департамент", u["department"])])


def p_instructor_subject():
    ins = ss.user
    back_bar("← Назад", "instructor_home")
    title("Предмет")
    courses = q("courses", db.get_instructor_courses, ins["instructor_id"], default=[])
    status = q("istatus", db.get_instructor_status, ins["instructor_id"], default=ins.get("status"))
    can_edit = status == ACTIVE_INSTRUCTOR
    if not courses:
        subtitle("У вас пока нет предметов.", gray=True)
        return

    labels = [f"{x['course_code']} — {x['course_name']}" for x in courses]
    choice = st.selectbox("Предмет", labels, key="subj_course")
    code = courses[labels.index(choice)]["course_code"]

    if can_edit:
        subtitle("Выбери студента ниже, чтобы изменить оценку", gray=True)
    else:
        subtitle(f"Статус: {status_label('instructor', status)}. "
                 f"Режим просмотра — оценки менять нельзя.", gray=True)

    students = q(f"students_{code}", db.get_course_students, ins["instructor_id"], code, default=[])
    if not students:
        subtitle("На этом предмете пока нет студентов.", gray=True)
        return
    grid_table(["ID", "Имя и фамилия", "Курс", "Семестр", "Оценка"],
               [(s["student_id"], s["name"],
                 f"{s['course_year']} курс" if s["course_year"] else "—",
                 s["semester"], format_grade(s["grade"])) for s in students])
    if not can_edit:
        return

    section("Изменить оценку")
    idx = st.selectbox(
        "Студент", range(len(students)), key=f"subj_student_{code}",
        format_func=lambda k: f"{students[k]['student_id']} · {students[k]['name']} · "
                              f"{students[k]['semester']} · {format_grade(students[k]['grade'])}")
    s = students[idx]
    current = float(s["grade"]) if s["grade"] is not None else None
    with st.form(f"grade_{code}_{s['student_id']}_{s['semester']}"):
        new_grade = st.number_input("Новая оценка в процентах (0–100)", min_value=0.0,
                                    max_value=100.0, value=current, step=0.5, format="%.2f")
        saved = st.form_submit_button("Сохранить", type="primary")
    if not saved:
        return
    if new_grade is None:
        st.warning("Введи оценку от 0 до 100.")
        return
    try:
        changed = db.update_grade(ins["instructor_id"], s["student_id"], code, s["semester"],
                                  round(float(new_grade), 2))
    except Exception as exc:
        st.error(f"Не удалось сохранить оценку.\n\n{exc}")
        return
    if changed == 0:
        flash("error", "Оценку изменить нельзя: статус не «Работает» или это не ваш предмет.")
    else:
        flash("success", f"Оценка сохранена: {s['name']} — {format_grade(round(float(new_grade), 2))}.")
    refresh()


# ==================================================================== HR =====

def p_hr_home():
    staff = ss.user
    home(staff["name"], [DEPARTMENTS.get(staff["department"], staff["department"]),
                         f"Текущая учебная неделя: {get_academic_week()}"],
         [("Добавить студента", "hr_add_student"), ("Добавить преподавателя", "hr_add_instructor"),
          ("Изменить статус", "status_role")])


def _next_id_text(table, id_col):
    try:
        return f"{db_hr.peek_next_id(table, id_col)}  (присваивается автоматически)"
    except Exception:
        return "присваивается автоматически"


def p_hr_add_student():
    back_bar("← Главное меню", "hr_home")
    title("Новый студент")
    next_id = q("next_id", _next_id_text, "student", "student_id")
    with st.form("add_student"):
        first = st.text_input("Имя")
        last = st.text_input("Фамилия")
        iin = st.text_input("ИИН (12 цифр)", max_chars=12)
        year = st.selectbox("Курс обучения", [1, 2, 3, 4], index=None, placeholder="Выбери курс")
        funding_ru = st.selectbox("Форма обучения", [ru for _, ru in FUNDING], index=0)
        st.text_input("ID студента", value=next_id, disabled=True)
        st.text_input("Почта", value="создаётся автоматически", disabled=True)
        st.text_input("Пароль", value="********", disabled=True)
        section("Экстренный контакт")
        contact_name = st.text_input("Имя и фамилия контакта")
        relation = st.selectbox("Кем приходится", [ru for ru, _ in RELATIONSHIPS], index=None,
                                placeholder="Выбери из списка")
        phone = st.text_input("Телефон", placeholder="+7-701-123-4567")
        col1, col2 = st.columns(2)
        save = col1.form_submit_button("Сохранить", type="primary")
        cancel = col2.form_submit_button("Отменить")

    if cancel:
        go("hr_home")
        st.rerun()
    if not save:
        return
    try:
        result = db_hr.create_student(ss.user, first, last, iin.strip(), year, contact_name,
                                      RELATIONSHIP_BY_RU.get(relation), phone)
    except Exception as exc:
        show_error(exc)
        return
    note = (" Экстренный контакт с таким именем уже был в системе — студент привязан к нему."
            if result["contact_reused"] else "")
    funding = next(v for v, ru in FUNDING if ru == funding_ru)
    if funding != "paid":
        try:
            db_finance.set_funding(ss.user, result["student_id"], funding)
            note += f" Форма обучения: {funding_ru}."
        except Exception as exc:
            note += f" Не удалось записать форму обучения ({exc}) — измени её в «Изменить статус»."
    flash("success", f"Студент добавлен: {md(result['name'])} · ID {result['student_id']} · "
                     f"почта {md(result['email'])}. Пароль создан автоматически "
                     f"(его видит только IT-департамент).{note}")
    go("hr_home")
    st.rerun()


def p_hr_add_instructor():
    back_bar("← Главное меню", "hr_home")
    title("Новый преподаватель")
    departments = q("deps", db_hr.get_academic_departments, default=[])
    courses = q("all_courses", db_hr.get_all_courses, default=[])
    next_id = q("next_id", _next_id_text, "instructor", "instructor_id")
    labels = [f"{code} — {name}" for code, name in courses]
    with st.form("add_instructor"):
        first = st.text_input("Имя")
        last = st.text_input("Фамилия")
        department = st.selectbox("Департамент", departments, index=None, placeholder="Выбери департамент")
        course = st.selectbox("Предмет", range(len(courses)), index=None, placeholder="Выбери предмет",
                              format_func=lambda k: labels[k])
        st.text_input("ID преподавателя", value=next_id, disabled=True)
        st.text_input("Почта", value="создаётся автоматически", disabled=True)
        st.text_input("Пароль", value="********", disabled=True)
        col1, col2 = st.columns(2)
        save = col1.form_submit_button("Сохранить", type="primary")
        cancel = col2.form_submit_button("Отменить")

    if cancel:
        go("hr_home")
        st.rerun()
    if not save:
        return
    course_code = courses[course][0] if course is not None else None
    try:
        result = db_hr.create_instructor(ss.user, first, last, department, course_code)
    except Exception as exc:
        show_error(exc)
        return
    flash("success", f"Преподаватель добавлен: {md(result['name'])} · ID {result['instructor_id']} · "
                     f"почта {md(result['email'])}. Пароль создан автоматически "
                     f"(его видит только IT-департамент).")
    go("hr_home")
    st.rerun()


def p_status_role():
    back_bar("← Главное меню", "hr_home")
    title("Изменить статус")
    subtitle("Кого выбрать?")
    for text, kind in (("Студент", "student"), ("Преподаватель", "instructor")):
        st.button(text, key=f"kind_{kind}", on_click=go, args=("status_list",),
                  kwargs={"status_kind": kind})


def p_status_list():
    kind = ss.ctx.get("status_kind", "student")
    back_bar("← Назад", "status_role")
    title(KIND_PLURAL[kind])
    people = q(f"people_{kind}", db_hr.list_people_for_status, kind, default=[])
    query = search_box()
    found = [p for p in people if matches(query, p[0], p[1])]
    if not found:
        subtitle("Никого не найдено.", gray=True)
        return
    row_list([(f"{md(name)}  ·  ID {pid}  ·  {status_label(kind, status)}", "status_edit",
               {"status_person": {"kind": kind, "id": pid, "name": name}})
              for pid, name, status in found])


def p_status_edit():
    ctx = ss.ctx.get("status_person")
    back_bar("← Назад", "status_list")
    if not ctx:
        return
    kind = ctx["kind"]
    person = q("person", db_hr.get_person, kind, ctx["id"])
    if person is None:
        st.warning("Такой записи уже нет в базе.")
        return

    title(person["name"])
    subtitle(f"ID {person['id']} · {'Студент' if kind == 'student' else 'Преподаватель'}", gray=True)
    badge(f"Сейчас: {status_label(kind, person['status'])}")

    values = [value for value, _ in STATUSES[kind]]
    labels = [ru for _, ru in STATUSES[kind]]
    current = values.index(person["status"]) if person["status"] in values else None
    pick = st.selectbox("Новый статус", range(len(values)), index=current,
                        format_func=lambda k: labels[k], key=f"status_sel_{kind}_{person['id']}",
                        placeholder="Выбери статус")
    if st.button("Сохранить", key="status_save", type="primary"):
        if pick is None:
            st.warning("Выбери статус из списка.")
        else:
            try:
                changed = db_hr.change_status(ss.user, kind, person["id"], values[pick])
            except Exception as exc:
                show_error(exc)
            else:
                if not changed:
                    st.info("Этот статус уже установлен.")
                else:
                    flash("success", f"Статус изменён: {labels[pick]}.")
                    go("status_list")
                    st.rerun()

    if kind != "student":          # преподавателей удалять нельзя — только менять статус
        return

    section("Форма обучения")
    cur_f = q("funding", db_finance.get_funding, person["id"])
    f_values = [v for v, _ in FUNDING]
    f_pick = st.selectbox("Форма обучения", range(len(FUNDING)), index=f_values.index(cur_f) if cur_f in f_values else None,
                          format_func=lambda k: FUNDING[k][1], key=f"funding_sel_{person['id']}",
                          label_visibility="collapsed")
    if st.button("Сохранить форму обучения", key="funding_save"):
        try:
            changed = db_finance.set_funding(ss.user, person["id"], f_values[f_pick])
        except Exception as exc:
            show_error(exc)
        else:
            if changed:
                flash("success", f"Форма обучения изменена: {FUNDING_RU[f_values[f_pick]]}.")
                refresh()
            else:
                st.info("Эта форма обучения уже установлена.")
    if ss.confirm == ("delete", person["id"]):
        st.warning(f"Удалить студента {person['name']} (ID {person['id']}) из системы?\n\n"
                   f"Вместе с ним удалятся его записи на курсы и оценки. "
                   f"Действие запишется в журнал и его нельзя отменить.")
        col1, col2 = st.columns(2)
        if col1.button("Да, удалить", key="del_yes", type="primary"):
            try:
                db_files.purge_student_objects(person["id"])
                db_hr.delete_student(ss.user, person["id"])
            except Exception as exc:
                show_error(exc)
            else:
                flash("success", f"Студент {md(person['name'])} удалён из системы.")
                go("status_list")
                st.rerun()
        col2.button("Отмена", key="del_no", on_click=clear_confirm)
    else:
        st.button("Удалить студента", key="del_ask", on_click=set_confirm,
                  args=(("delete", person["id"]),))


# ============================================================ регистратор ====

def p_reg_list():
    staff = ss.user
    back_bar("← Выйти")
    title("Студенты")
    subtitle(f"{staff['name']} · {DEPARTMENTS.get(staff['department'], staff['department'])}", gray=True)
    students = q("students", db_registrar.list_students, default=[])
    query = search_box()
    found = [s for s in students if matches(query, s[0], s[1])]
    if not found:
        subtitle("Никого не найдено.", gray=True)
        return
    row_list([(f"{sid}  ·  {md(name)}", "reg_student", {"reg_student": {"id": sid, "name": name}})
              for sid, name in found])


def p_reg_student():
    student = ss.ctx.get("reg_student")
    back_bar("← Назад", "reg_list")
    if not student:
        return
    title(student["name"])
    subtitle(f"ID {student['id']}", gray=True)

    courses = q("courses", db_registrar.get_student_courses, student["id"], default=[])
    available = q("available", db_registrar.get_available_courses, student["id"], default=[])
    prices = q("prices", db_finance.get_course_prices, default={})
    badge(f"Курсы: {len(courses)} из {MAX_COURSES}")
    st.button("Расписание и регистрация", key="go_sched", type="primary", on_click=go,
              args=("reg_schedule",))

    pending = ss.confirm
    if pending and pending[0] == "remove":
        _, code, sem = pending
        item = next((x for x in courses if x["course_code"] == code and x["semester"] == sem), None)
        if item:
            st.warning(f"Отключить студента {student['name']} от курса "
                       f"{code} — {item['course_name']} ({sem})?\n\n"
                       f"Запись об оценке по этому курсу тоже исчезнет.")
            col1, col2 = st.columns(2)
            if col1.button("Да, удалить", key="rm_yes", type="primary"):
                try:
                    db_registrar.remove_course(ss.user, student["id"], code, sem)
                except Exception as exc:
                    show_error(exc)
                else:
                    flash("success", "Курс удалён.")
                    ss.confirm = None
                    refresh()
            col2.button("Отмена", key="rm_no", on_click=clear_confirm)

    if not courses:
        subtitle("Пока нет ни одного курса.", gray=True)
    for it in courses:
        with st.container(border=True):
            price = prices.get(it["course_code"])
            st.markdown(f"**{md(it['course_code'])}** — {md(it['course_name'])}  \n{md(it['semester'])}"
                        + (f" · {kzt(price[1])}" if price else ""))
            st.button("Удалить", key=f"rm_{it['course_code']}_{it['semester']}", on_click=set_confirm,
                      args=(("remove", it["course_code"], it["semester"]),))

    section("Добавить курс")
    pick = st.selectbox("Курс", range(len(available)), index=None, placeholder="Выбери курс",
                        format_func=lambda k: f"{available[k][0]} — {available[k][1]}" + (
                            f" · {prices[available[k][0]][0]} кр. · {kzt(prices[available[k][0]][1])}"
                            if available[k][0] in prices else ""),
                        key=f"add_course_{student['id']}", label_visibility="collapsed")
    if st.button("Добавить", key="add_course_btn", type="primary"):
        if pick is None:
            st.warning("Выбери курс из списка.")
        else:
            try:
                db_registrar.add_course(ss.user, student["id"], available[pick][0])
            except ValueError as exc:
                st.warning(str(exc))
            except Exception as exc:
                st.error(str(exc))
            else:
                flash("success", "Курс добавлен.")
                refresh()


# ==================================================================== IT =====

def p_it_home():
    staff = ss.user
    home(staff["name"], [DEPARTMENTS.get(staff["department"], staff["department"]),
                         f"Текущая учебная неделя: {get_academic_week()}"],
         [("Студенты", "it_students"), ("Преподаватели", "it_instructors"), ("Сотрудники", "it_staff"),
          ("AI-помощник", "it_assistant")])


def _it_row_label(kind, p):
    if kind == "student":
        return f"{p['id']}  ·  {md(p['name'])}  ·  вход: {fmt_dt(p['last_login'])}"
    if kind == "instructor":
        return (f"{p['id']}  ·  {md(p['name'])}  ·  вход: {fmt_dt(p['last_login'])}  ·  "
                f"оценка изменена: {fmt_dt(p['last_change'])}")
    dep = DEPARTMENTS_SHORT.get(p["department"], p["department"])
    return (f"{p['id']}  ·  {md(p['name'])}  ·  {dep}  ·  {md(p['last_action'] or '—')}  ·  "
            f"{fmt_dt(p['last_action_time'])}")


def p_it_list(kind):
    back_bar("← Главное меню", "it_home")
    title(KIND_PLURAL[kind])
    subtitle("Поиск по ID или имени. Нажми на имя, чтобы открыть профиль или историю.", gray=True)
    people = q(f"people_{kind}", db_it.list_people, kind, default=[])
    query = search_box()
    found = [p for p in people if matches(query, p["id"], p["name"])]
    if not found:
        subtitle("Никого не найдено.", gray=True)
        return
    row_list([(_it_row_label(kind, p), "it_menu",
               {"it_person": {"kind": kind, "id": p["id"], "name": p["name"]}}) for p in found])


def p_it_menu():
    person = ss.ctx.get("it_person")
    if not person:
        go("it_home")
        st.rerun()
    back_bar("← Назад", LIST_PAGE_BY_KIND[person["kind"]])
    avatar(person["name"])
    title(person["name"])
    subtitle(f"ID {person['id']} · {KIND_LABELS[person['kind']]}")
    st.button("Профиль", key="it_profile_btn", on_click=go, args=("it_profile",))
    st.button("История", key="it_history_btn", on_click=go, args=("it_history",))


def p_it_profile():
    person = ss.ctx.get("it_person")
    back_bar("← Назад", "it_menu")
    if not person:
        return
    kind = person["kind"]
    profile = q("profile", db_it.get_profile, kind, person["id"])
    title("Профиль")
    if profile is None:
        subtitle("Запись не найдена (возможно, её удалили).", gray=True)
        return
    person["name"] = profile["name"]

    rows = [("ID", profile["id"]), ("Имя", profile["name"]), ("Почта", profile["email"])]
    if kind == "student":
        rows += [("ИИН", profile["iin"]), ("Курс обучения", f"{profile['course_year']} курс"),
                 ("Статус", profile["status"]), ("Пароль", profile["password"]),
                 ("Экстренный контакт", profile["contact"] or "—"),
                 ("Курсы", "\n".join(profile["courses"]) or "нет")]
    elif kind == "instructor":
        rows += [("Департамент", profile["department"]), ("Статус", profile["status"]),
                 ("Пароль", profile["password"]),
                 ("Предмет", "\n".join(profile["courses"]) or "нет"),
                 ("Количество студентов", profile["student_count"])]
    else:
        rows += [("Департамент", profile["department"]), ("Пароль", profile["password"]),
                 ("Действий в журнале", profile["actions"])]
    info_table(rows)

    if kind == "instructor":
        st.button("Студенты преподавателя", key="it_students_btn", on_click=go, args=("it_inst_students",))

    with st.expander("Изменить имя"):
        with st.form("edit_name"):
            new_name = st.text_input("Правильное имя и фамилия", value=profile["name"])
            ok = st.form_submit_button("Сохранить имя", type="primary")
        if ok:
            try:
                changed = db_it.update_name(ss.user, kind, person["id"], new_name)
            except Exception as exc:
                show_error(exc)
            else:
                if changed:
                    flash("success", "Имя исправлено. Изменение записано в журнал.")
                refresh()

    with st.expander("Изменить пароль"):
        st.caption(PASSWORD_RULES_TEXT)
        with st.form("edit_password"):
            new_pw = st.text_input(f"Новый пароль для {profile['name']}")
            ok = st.form_submit_button("Сохранить пароль", type="primary")
        if ok:
            try:
                db_it.change_password(ss.user, kind, person["id"], new_pw.strip())
            except Exception as exc:
                show_error(exc)
            else:
                flash("success", "Пароль изменён. Действие записано в журнал.")
                refresh()


def p_it_history():
    person = ss.ctx.get("it_person")
    back_bar("← Назад", "it_menu")
    if not person:
        return
    title("История")
    subtitle(f"{person['name']} · {KIND_LABELS[person['kind']]} · нажми на строку, чтобы увидеть всё",
             gray=True)
    events = q("history", db_it.get_history, person["kind"], person["id"], default=[])
    if not events:
        subtitle("Пока нет записей.", gray=True)
        return
    for i, e in enumerate(events):
        label = f"{fmt_dt(e['time'])} — {md(e['title'])}" + (f" · {md(e['short'])}" if e["short"] else "")
        with st.expander(label):
            st.markdown(f'<div class="detail">{esc(e["details"])}</div>', unsafe_allow_html=True)


def p_it_inst_students():
    person = ss.ctx.get("it_person")
    back_bar("← Назад", "it_profile")
    if not person:
        return
    title("Студенты преподавателя")
    students = q("inst_students", db_it.get_instructor_students, person["id"], default=[])
    subtitle(f"{person['name']} · всего студентов: {len({s['id'] for s in students})}", gray=True)
    if not students:
        subtitle("У этого преподавателя пока нет студентов.", gray=True)
        return
    grid_table(["ID", "Имя и фамилия", "Курс обучения", "Предмет"],
               [(s["id"], s["name"], f"{s['course_year']} курс" if s["course_year"] else "—", s["course"])
                for s in students])


# ============================================== финансы (общий кусок) ==========

def render_finance(fin):
    """Финансовый кабинет: цена кредита, курсы, итоги, оплаты. Один вид для студента и бухгалтера."""
    paid_form = fin["funding"] == "paid"
    subtitle(f"1 кредит = {kzt(fin['credit_price'])}. Стоимость курса = кредиты × цена кредита.", gray=True)
    badge(f"Форма обучения: {FUNDING_RU.get(fin['funding'], fin['funding'])}")
    if fin["courses"]:
        grid_table(["Код", "Курс", "Кредиты", "Стоимость", "Семестр"],
                   [(x["course_code"], x["course_name"], x["credits"], kzt(x["price"]), x["semester"])
                    for x in fin["courses"]])
    else:
        subtitle("Пока нет курсов.", gray=True)

    if not paid_form:
        info_table([("Стоимость курсов", kzt(fin["total"])), ("Покрывается грантом", kzt(fin["total"])),
                    ("К оплате", kzt(0))])
        st.markdown(chip("ok", "Оплата не требуется"), unsafe_allow_html=True)
        return
    info_table([("Стоимость курсов", kzt(fin["total"])), ("Оплачено", kzt(fin["paid"])),
                ("Остаток к оплате", kzt(fin["debt"]))])
    st.markdown(chip("ok", "Всё оплачено") if fin["debt"] == 0 and fin["total"] > 0
                else chip("bad", f"Долг: {kzt(fin['debt'])}") if fin["debt"] > 0
                else chip("wait", "Курсов пока нет"), unsafe_allow_html=True)
    section("Оплаты")
    if fin["payments"]:
        grid_table(["Дата", "Сумма", "Способ", "Комментарий"],
                   [(fmt_dt(p["paid_at"]), kzt(p["amount"]), p["method"], p["note"] or "—")
                    for p in fin["payments"]])
    else:
        subtitle("Оплат пока нет.", gray=True)


# =============================================== студент: файлы и финансы ====

def p_student_materials():
    sid = ss.user["student_id"]
    back_bar("← Назад", "student_home")
    title("Материалы курсов")
    subtitle("Здесь только файлы тех курсов, на которые ты записан.", gray=True)
    items = q("mats", db_files.list_student_materials, sid, default=[])
    if not items:
        subtitle("Пока преподаватели ничего не загрузили.", gray=True)
        return
    by_course = {}
    for m in items:
        by_course.setdefault((m["course_code"], m["course_name"]), []).append(m)
    for (code, name), mats in by_course.items():
        with st.expander(f"{md(code)} — {md(name)} · файлов: {len(mats)}", expanded=True):
            for m in mats:
                st.markdown(f"**{md(m['title'])}**  \n{md(m['file_name'])} · {fmt_size(m['size'])} · "
                            f"{fmt_dt(m['uploaded_at'])} · {md(m['instructor'])}")
                file_button("Скачать", f"dl_m_{m['material_id']}", db_files.open_material,
                            "student", sid, m["material_id"], file_name=m["file_name"])


def p_student_homework():
    sid = ss.user["student_id"]
    back_bar("← Назад", "student_home")
    title("Домашние задания")
    subtitle(f"Зелёный — сдано вовремя, красный — опоздал или срок прошёл. "
             f"Файл до {MAX_FILE_MB} МБ.", gray=True)
    status = q("sstatus", db.get_student_status, sid, default=ss.user.get("status"))
    items = q("hw", db_files.list_student_assignments, sid, default=[])
    if not items:
        subtitle("Заданий пока нет.", gray=True)
        return
    if status != "Active":
        st.info("Сдавать работы можно только при статусе «Активный».")
    comments = q("hw_comments", db_similarity.student_comments, sid, default={})
    for a in items:
        kind, text = hw_status(a["deadline"], a["submission_id"], a["on_time"])
        with st.container(border=True):
            st.markdown(f'<div><b>{esc(a["title"])}</b><br><span style="color:{c.GRAY_TEXT}">'
                        f'{esc(a["course_code"])} — {esc(a["course_name"])}</span></div>'
                        f'<div style="margin:.4rem 0">Срок: <b>{esc(fmt_dt(a["deadline"]))}</b> &nbsp; '
                        f'{chip(kind, text)}</div>', unsafe_allow_html=True)
            if a["description"]:
                st.markdown(f'<div class="detail">{esc(a["description"])}</div>', unsafe_allow_html=True)
            if a["submission_id"]:
                st.caption(f"Сдано: {fmt_dt(a['submitted_at'])} · {a['file_name']}")
                file_button("Скачать мою работу", f"dl_s_{a['submission_id']}", db_files.open_submission,
                            "student", sid, a["submission_id"], file_name=a["file_name"])
                for cm in comments.get(a["submission_id"], []):
                    st.markdown(f'<div class="detail"><b>Комментарий преподавателя</b> · {esc(cm["author"])} · '
                                f'{esc(fmt_dt(cm["created_at"]))}<br>{esc(cm["body"])}</div>',
                                unsafe_allow_html=True)
            if status == "Active":
                with st.form(f"hw_form_{a['assignment_id']}"):
                    up = st.file_uploader(f"Файл ({', '.join(ALLOWED_TYPES['homework'])})",
                                          type=ALLOWED_TYPES["homework"],
                                          key=upload_key(f"hw_{a['assignment_id']}"))
                    sent = st.form_submit_button("Заменить работу" if a["submission_id"] else "Сдать",
                                                 type="primary")
                if sent:
                    if up is None:
                        st.warning("Сначала выбери файл.")
                    else:
                        try:
                            db_files.submit_homework(sid, a["assignment_id"], up.name, up.getvalue())
                        except Exception as exc:
                            show_error(exc)
                        else:
                            flash("success", "Работа сдана." if not a["submission_id"] else "Работа заменена.")
                            bump_upload()
                            refresh()


def p_student_finance():
    sid = ss.user["student_id"]
    back_bar("← Назад", "student_home")
    title("Финансы")
    fin = q("fin", db_finance.student_finance, sid)
    if fin is None:
        return
    render_finance(fin)
    if fin["funding"] != "paid":
        return

    section("Чеки об оплате")
    subtitle(f"Приложи чек (pdf, png, jpg, до {MAX_FILE_MB} МБ) — бухгалтерия его увидит.", gray=True)
    with st.form("receipt_form"):
        up = st.file_uploader("Файл чека", type=ALLOWED_TYPES["receipt"], key=upload_key("receipt"))
        sent = st.form_submit_button("Прикрепить чек", type="primary")
    if sent:
        if up is None:
            st.warning("Сначала выбери файл.")
        else:
            try:
                db_finance.add_receipt(sid, up.name, up.getvalue())
            except Exception as exc:
                show_error(exc)
            else:
                flash("success", "Чек прикреплён.")
                bump_upload()
                refresh()
    receipts = q("receipts", db_finance.list_receipts, sid, default=[])
    for r in receipts:
        with st.container(border=True):
            st.markdown(f"**{md(r['file_name'])}** · {fmt_size(r['size'])} · {fmt_dt(r['uploaded_at'])}  \n"
                        + ("✅ учтён бухгалтерией" if r["used"] else "⏳ ждёт проверки"))
            file_button("Скачать", f"dl_r_{r['receipt_id']}", db_finance.open_receipt,
                        "student", sid, r["receipt_id"], file_name=r["file_name"])
            if not r["used"]:
                if st.button("Удалить чек", key=f"del_r_{r['receipt_id']}"):
                    try:
                        db_finance.delete_receipt(sid, r["receipt_id"])
                    except Exception as exc:
                        show_error(exc)
                    else:
                        refresh()


# ========================================== преподаватель: файлы и задания ====

def _instructor_course_picker(key):
    """Общая шапка: список курсов преподавателя + можно ли ему менять данные."""
    ins = ss.user
    courses = q("courses", db.get_instructor_courses, ins["instructor_id"], default=[])
    status = q("istatus", db.get_instructor_status, ins["instructor_id"], default=ins.get("status"))
    can_edit = status == ACTIVE_INSTRUCTOR
    if not courses:
        subtitle("У вас пока нет предметов.", gray=True)
        return None, can_edit, status
    labels = [f"{x['course_code']} — {x['course_name']}" for x in courses]
    choice = st.selectbox("Предмет", labels, key=key)
    return courses[labels.index(choice)]["course_code"], can_edit, status


def p_instructor_materials():
    ins = ss.user
    back_bar("← Назад", "instructor_home")
    title("Материалы курса")
    code, can_edit, status = _instructor_course_picker("mat_course")
    if code is None:
        return
    if can_edit:
        subtitle(f"Файлы увидят только студенты этого курса. До {MAX_FILE_MB} МБ.", gray=True)
        with st.form("material_form"):
            name = st.text_input("Название материала", placeholder="Например: Лекция 2 — SQL")
            up = st.file_uploader(f"Файл ({', '.join(ALLOWED_TYPES['material'])})",
                                  type=ALLOWED_TYPES["material"], key=upload_key("material"))
            sent = st.form_submit_button("Загрузить", type="primary")
        if sent:
            if up is None:
                st.warning("Сначала выбери файл.")
            else:
                try:
                    db_files.add_material(ins["instructor_id"], code, name, up.name, up.getvalue())
                except Exception as exc:
                    show_error(exc)
                else:
                    flash("success", "Материал загружен.")
                    bump_upload()
                    refresh()
    else:
        subtitle(f"Статус: {status_label('instructor', status)}. Режим просмотра — загружать нельзя.", gray=True)

    mats = q(f"mats_{code}", db_files.list_course_materials, code, default=[])
    if not mats:
        subtitle("Материалов пока нет.", gray=True)
        return
    pending = ss.confirm
    for m in mats:
        with st.container(border=True):
            st.markdown(f"**{md(m['title'])}**  \n{md(m['file_name'])} · {fmt_size(m['size'])} · "
                        f"{fmt_dt(m['uploaded_at'])}")
            file_button("Скачать", f"dl_m_{m['material_id']}", db_files.open_material,
                        "instructor", ins["instructor_id"], m["material_id"], file_name=m["file_name"])
            if can_edit:
                if pending == ("mdel", m["material_id"]):
                    st.warning("Удалить этот файл у всех студентов?")
                    col1, col2 = st.columns(2)
                    if col1.button("Да, удалить", key=f"mdel_yes_{m['material_id']}", type="primary"):
                        try:
                            db_files.delete_material(ins["instructor_id"], m["material_id"])
                        except Exception as exc:
                            show_error(exc)
                        else:
                            ss.confirm = None
                            refresh()
                    col2.button("Отмена", key=f"mdel_no_{m['material_id']}", on_click=clear_confirm)
                else:
                    st.button("Удалить", key=f"mdel_{m['material_id']}", on_click=set_confirm,
                              args=(("mdel", m["material_id"]),))


def p_instructor_homework():
    ins = ss.user
    back_bar("← Назад", "instructor_home")
    title("Домашние задания")
    code, can_edit, status = _instructor_course_picker("hw_course")
    if code is None:
        return

    if can_edit:
        with st.expander("Новое задание"):
            with st.form("assignment_form"):
                name = st.text_input("Название задания")
                desc = st.text_area("Описание (необязательно)")
                local_now = utc_now() + timedelta(hours=TZ_OFFSET_HOURS)
                day = st.date_input("Срок сдачи — дата", value=local_now.date() + timedelta(days=7))
                hour = st.time_input("Срок сдачи — время", value=dtime(23, 59))
                sent = st.form_submit_button("Создать задание", type="primary")
            if sent:
                deadline_utc = datetime.combine(day, hour) - timedelta(hours=TZ_OFFSET_HOURS)
                try:
                    db_files.create_assignment(ins["instructor_id"], code, name, desc, deadline_utc)
                except Exception as exc:
                    show_error(exc)
                else:
                    flash("success", "Задание создано.")
                    refresh()
    else:
        subtitle(f"Статус: {status_label('instructor', status)}. Режим просмотра.", gray=True)

    items = q(f"asg_{code}", db_files.list_course_assignments, ins["instructor_id"], code, default=[])
    if not items:
        subtitle("Заданий по этому курсу пока нет.", gray=True)
        return
    idx = st.selectbox("Задание", range(len(items)), key=f"asg_pick_{code}",
                       format_func=lambda k: f"{items[k]['title']} · срок {fmt_dt(items[k]['deadline'])}")
    a = items[idx]
    badge(f"Сдали: {a['submitted']} из {a['students']} · вовремя: {a['on_time']}")
    if a["description"]:
        st.markdown(f'<div class="detail">{esc(a["description"])}</div>', unsafe_allow_html=True)

    rows = q(f"ov_{a['assignment_id']}", db_files.assignment_overview, ins["instructor_id"],
             a["assignment_id"], default=[])
    table = []
    for r in rows:
        if r["submission_id"]:
            kind, text = hw_status(a["deadline"], r["submission_id"], r["on_time"])
        elif a["deadline"] <= utc_now():
            kind, text = "bad", "Не сдал"
        else:
            kind, text = "wait", "Ожидается"
        table.append((r["student_id"], r["name"], chip(kind, text), fmt_dt(r["submitted_at"])))
    if table:
        grid_table(["ID", "Студент", "Статус", "Когда сдал"], table, raw=(2,))
    done = [r for r in rows if r["submission_id"]]
    if done:
        who = st.selectbox("Скачать работу студента", range(len(done)), key=f"dl_pick_{a['assignment_id']}",
                           format_func=lambda k: f"{done[k]['student_id']} · {done[k]['name']} · "
                                                 f"{done[k]['file_name']}")
        r = done[who]
        file_button("Скачать работу", f"dl_s_{r['submission_id']}", db_files.open_submission,
                    "instructor", ins["instructor_id"], r["submission_id"], file_name=r["file_name"])
    if can_edit:
        if ss.confirm == ("adel", a["assignment_id"]):
            st.warning("Удалить задание вместе со всеми сданными работами?")
            col1, col2 = st.columns(2)
            if col1.button("Да, удалить", key="adel_yes", type="primary"):
                try:
                    db_files.delete_assignment(ins["instructor_id"], a["assignment_id"])
                except Exception as exc:
                    show_error(exc)
                else:
                    ss.confirm = None
                    refresh()
            col2.button("Отмена", key="adel_no", on_click=clear_confirm)
        else:
            st.button("Удалить задание", key="adel", on_click=set_confirm, args=(("adel", a["assignment_id"]),))


# ================================================================ бухгалтерия ====

def p_acc_list():
    staff = ss.user
    back_bar("← Выйти")
    title("Студенты")
    subtitle(f"{staff['name']} · {DEPARTMENTS.get(staff['department'], staff['department'])}", gray=True)
    st.button("AI-помощник", key="nav_acc_ai", on_click=go, args=("acc_assistant",))
    students = q("fin_list", db_finance.list_students_finance, default=[])
    query = search_box()
    found = [s for s in students if matches(query, s["id"], s["name"])]
    if not found:
        subtitle("Никого не найдено.", gray=True)
        return
    row_list([(f"{s['id']}  ·  {md(s['name'])}  ·  {FUNDING_RU.get(s['funding'])}"
               + (f"  ·  долг {kzt(s['debt'])}" if s["funding"] == "paid" and s["debt"] > 0 else ""),
               "acc_student", {"acc_student": {"id": s["id"], "name": s["name"]}}) for s in found])


def p_acc_student():
    staff = ss.user
    student = ss.ctx.get("acc_student")
    back_bar("← Назад", "acc_list")
    if not student:
        return
    fin = q("fin", db_finance.student_finance, student["id"])
    if fin is None:
        st.warning("Студент не найден.")
        return
    title(fin["name"])
    subtitle(f"ID {fin['student_id']}", gray=True)
    render_finance(fin)
    if fin["funding"] != "paid":
        return

    receipts = q("receipts", db_finance.list_receipts, student["id"], default=[])
    section("Чеки студента")
    if not receipts:
        subtitle("Студент пока не прикладывал чеки.", gray=True)
    for r in receipts:
        with st.container(border=True):
            st.markdown(f"**{md(r['file_name'])}** · {fmt_size(r['size'])} · {fmt_dt(r['uploaded_at'])}  \n"
                        + ("✅ учтён" if r["used"] else "⏳ ещё не учтён"))
            file_button("Скачать", f"dl_r_{r['receipt_id']}", db_finance.open_receipt,
                        "staff", staff["staff_id"], r["receipt_id"], staff["department"],
                        file_name=r["file_name"])

    section("Записать оплату")
    with st.form(f"payment_form_{student['id']}"):
        amount = st.number_input("Сумма, ₸", min_value=0.0, step=1000.0, format="%.0f",
                                 value=float(fin["debt"]) if fin["debt"] else None)
        method = st.selectbox("Способ оплаты", range(len(PAYMENT_METHODS)),
                              format_func=lambda k: PAYMENT_METHODS[k][1])
        free = [r for r in receipts if not r["used"]]
        pick = st.selectbox("Привязать чек (необязательно)", range(-1, len(free)), index=0,
                            format_func=lambda k: "— без чека —" if k < 0 else
                            f"{free[k]['file_name']} · {fmt_dt(free[k]['uploaded_at'])}")
        note = st.text_input("Комментарий (необязательно)")
        sent = st.form_submit_button("Записать оплату", type="primary")
    if sent:
        if not amount:
            st.warning("Введи сумму оплаты.")
        else:
            try:
                db_finance.add_payment(staff, student["id"], amount, PAYMENT_METHODS[method][0], note,
                                       free[pick]["receipt_id"] if pick >= 0 else None)
            except Exception as exc:
                show_error(exc)
            else:
                flash("success", f"Оплата записана: {kzt(amount)}.")
                refresh()


# ============================================================== маршрутизация ==

# ================================================= умный поиск и AI-помощник ====

AI_QUESTION_LIMIT = 30      # вопросов к AI за один вход (защита от лишних расходов)

SEARCH_CSS = f"""<style>
.hit {{background:{c.WHITE}; border:1px solid {c.GRAY_LINE}; border-radius:10px;
  padding:.7rem .9rem; margin-bottom:.6rem;}}
.hit .t {{font-weight:700; margin:.25rem 0 .1rem;}}
.hit .m {{color:{c.GRAY_TEXT}; font-size:.88rem;}}
.hit .b {{font-size:.92rem; margin-top:.2rem;}}
.hit mark {{background:{c.PINK_BG}; color:{c.TEXT_DARK}; padding:0 .1rem; border-radius:3px;}}
.ai-ans {{background:{c.WHITE}; border-left:4px solid {c.PINK_MAIN}; border-radius:8px;
  padding:.7rem .9rem; margin:.4rem 0 .8rem;}}
</style>"""


def _hl(text, words):
    """Экранирует текст и подсвечивает слова запроса."""
    text = text or ""
    if not words:
        return esc(text)
    rx = re.compile("(" + "|".join(re.escape(w) + r"\w*" for w in words) + ")", re.IGNORECASE)
    return "".join(f"<mark>{esc(p)}</mark>" if i % 2 else esc(p) for i, p in enumerate(rx.split(text)))


def render_search(back_page):
    uid = ss.user["student_id"] if ss.role == "student" else ss.user["instructor_id"]
    back_bar("← Назад", back_page)
    title("Умный поиск")
    subtitle("Ищи по курсам, материалам и заданиям. Понимает формы слов, опечатки и синонимы: "
             "например, «базы данных» найдёт Database Systems.", gray=True)
    query = st.text_input("Поиск", placeholder="🔍 Например: базы данных, задание, алгоритмы",
                          key="nlp_q", label_visibility="collapsed").strip()
    if len(query) < 2:
        return
    results = q(f"nlp:{query}", db_nlp.search, query, ss.role, uid, default=[])
    if not results:
        subtitle("Ничего не нашлось. Попробуй другое слово.", gray=True)
        return
    words = db_nlp.highlight_words(query)
    st.markdown(SEARCH_CSS, unsafe_allow_html=True)
    cards = []
    for r in results:
        body = r["snippet"]
        note = "" if r["mine"] else " · не твой курс"
        cards.append(
            f'<div class="hit">{chip("wait", r["label"])}'
            f'<div class="t">{_hl(r["title"], words)}</div>'
            f'<div class="m">{esc(r["course_code"])} · {esc(r["course_name"])}{note}</div>'
            + (f'<div class="b">{_hl(body, words)}</div>' if body else "") + "</div>")
    st.markdown(f"**Найдено: {len(results)}**")
    st.markdown("".join(cards), unsafe_allow_html=True)


def _cell(v):
    return "—" if v is None else (f"{float(v):g}" if hasattr(v, "as_tuple") else str(v))


def _is_num(v):
    return isinstance(v, (int, float)) or hasattr(v, "as_tuple")


def _show_ai_item(item):
    res = item["res"]
    st.markdown(f"**{md(item['q'])}**")
    st.markdown(f'<div class="ai-ans">{esc(res["answer"])}</div>', unsafe_allow_html=True)
    cols, rows = res["columns"], res["rows"]
    if rows:
        grid_table(cols, [[_cell(v) for v in r] for r in rows[:50]])
        if len(rows) > 50:
            st.caption(f"Показаны первые 50 из {len(rows)} строк.")
        if len(cols) == 2 and 2 <= len(rows) <= 30 and all(_is_num(r[1]) for r in rows if r[1] is not None):
            import pandas as pd
            df = pd.DataFrame({cols[1]: [float(r[1]) if r[1] is not None else 0 for r in rows]},
                              index=[str(r[0]) for r in rows])
            st.bar_chart(df, color=c.PINK_MAIN)
    with st.expander("Показать SQL-запрос"):
        st.code(res["sql"], language="sql")


def render_assistant(back_page):
    dep = ss.user["department"]
    back_bar("← Назад", back_page)
    title("AI-помощник")
    subtitle("Спроси обычными словами, помощник сам составит запрос к базе. "
             "Он только читает данные и не видит паролей и ИИН.", gray=True)
    if not db_ai.available(dep):
        subtitle("Для твоего отдела помощник не подключён.", gray=True)
        return
    ss.setdefault("ai_hist", [])
    ss.setdefault("ai_count", 0)
    with st.form("ai_form", clear_on_submit=True):
        question = st.text_input("Вопрос", placeholder="Например: " + db_ai.examples(dep)[0],
                                 label_visibility="collapsed")
        sent = st.form_submit_button("Спросить", type="primary")
    if not ss.ai_hist:
        subtitle(["Примеры вопросов:"] + ["• " + e for e in db_ai.examples(dep)], gray=True)
    if sent and question.strip():
        if ss.ai_count >= AI_QUESTION_LIMIT:
            st.warning(f"Лимит {AI_QUESTION_LIMIT} вопросов за один вход. Войди заново, чтобы продолжить.")
        else:
            with st.spinner("Думаю…"):
                try:
                    res = db_ai.ask(dep, question)
                    ss.ai_count += 1
                    ss.ai_hist.insert(0, {"q": question.strip(), "res": res})
                except Exception as exc:
                    show_error(exc)
    st.markdown(SEARCH_CSS, unsafe_allow_html=True)
    for item in ss.ai_hist[:5]:
        _show_ai_item(item)


def p_student_search():
    render_search("student_home")


def p_instructor_search():
    render_search("instructor_home")


def p_it_assistant():
    render_assistant("it_home")


def p_acc_assistant():
    render_assistant("acc_list")


# =============================================== расписание и регистрация ====

TT_CSS = f"""<style>
table.tt {{width:100%; border-collapse:collapse; table-layout:fixed; font-size:.72rem; margin:.4rem 0 1rem;}}
table.tt th {{background:{c.PINK_MAIN}; color:{c.TEXT_WHITE}; padding:.35rem .1rem; font-weight:700;}}
table.tt td {{border:1px solid {c.GRAY_LINE}; background:{c.WHITE}; vertical-align:top;
  padding:.15rem .2rem; height:3rem; overflow:hidden;}}
table.tt td.h {{width:2.6rem; text-align:center; color:{c.GRAY_TEXT}; background:{c.GRAY_FIELD};
  vertical-align:middle;}}
table.tt .lec {{background:{c.PINK_BG}; border-radius:5px; padding:.1rem .2rem; margin-bottom:2px;}}
table.tt .pra {{background:#E4EEFF; border-radius:5px; padding:.1rem .2rem; margin-bottom:2px;}}
table.tt .held {{outline:2px dashed {c.PINK_DARK};}}
table.tt small {{color:{c.GRAY_TEXT};}}
.st-key-slotgrid [data-testid="stHorizontalBlock"] {{flex-wrap:nowrap !important; gap:.2rem !important;}}
.st-key-slotgrid [data-testid="stColumn"] {{min-width:0 !important; flex:1 1 0 !important;}}
.st-key-slotgrid button {{font-size:.68rem !important; padding:.25rem .05rem !important;
  min-height:2.3rem !important; line-height:1.1 !important;}}
.st-key-slotgrid .hd {{text-align:center; font-weight:700; font-size:.75rem;}}
.st-key-slotgrid .hr {{text-align:center; font-size:.72rem; color:{c.GRAY_TEXT}; padding-top:.5rem;}}
</style>"""


def timetable_html(items, kind_key="kind", extra=None):
    """items: [{'weekday','hour','course_code','kind','room', 'status'?, 'students'?}] -> HTML-таблица недели."""
    cells = {}
    for it in items:
        cells.setdefault((it["weekday"], it["hour"]), []).append(it)
    head = "<th></th>" + "".join(f"<th>{d}</th>" for d in db_schedule.DAYS)
    rows = []
    for h in db_schedule.HOURS:
        tds = [f'<td class="h">{h}:00</td>']
        for d in range(1, 6):
            parts = []
            for it in cells.get((d, h), []):
                cls = "lec" if it["kind"] == "lecture" else "pra"
                if it.get("status") == "held":
                    cls += " held"
                note = ""
                if it.get("students") is not None:
                    note = f' · {it["students"]} чел.'
                elif it.get("status") == "held":
                    note = " · ждёт подтверждения"
                parts.append(f'<div class="{cls}"><b>{esc(it["course_code"])}</b> '
                             f'{db_schedule.KIND_SHORT[it["kind"]]}<br>'
                             f'<small>{esc(it["room"])}{esc(note)}</small></div>')
            tds.append("<td>" + "".join(parts) + "</td>")
        rows.append("<tr>" + "".join(tds) + "</tr>")
    st.markdown(TT_CSS + f'<table class="tt"><thead><tr>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table>',
                unsafe_allow_html=True)
    st.caption("Л — лекция, П — практика. Занятия с пунктирной рамкой ещё не подтверждены.")


def render_timetable_page(student_id, back_page, register_page, who):
    """Расписание студента + кнопка регистрации (для самого студента и для регистратора)."""
    back_bar("← Назад", back_page)
    title("Расписание")
    subtitle(who, gray=True)
    st.button("Зарегистрироваться на курс", key="go_register", type="primary", on_click=go,
              args=(register_page,))
    items = q("timetable", db_schedule.student_timetable, student_id, default=[])
    if not items:
        subtitle("Пока нет ни одного занятия. Нажми «Зарегистрироваться на курс».", gray=True)
    timetable_html(items)
    return items


def p_student_schedule():
    u = ss.user
    render_timetable_page(u["student_id"], "student_home", "student_register", u["name"])


def _toggle_slot(student_id, slot_id, mine):
    try:
        if mine:
            db_schedule.release_slot(student_id, slot_id)
        else:
            db_schedule.hold_slot(student_id, slot_id)
        ss.sched_msg = None
    except Exception as exc:
        ss.sched_msg = str(exc) if isinstance(exc, ValueError) else f"Ошибка: {exc}"


@st.fragment(run_every="4s")
def _slot_grid(student_id, code):
    """Сетка выбора времени. Обновляется сама каждые 4 секунды: так видно, что время заняли другие."""
    plan = db_schedule.get_plan(code)
    slots = db_schedule.course_slots(student_id, code)
    holds = db_schedule.course_holds(student_id, code)
    cap = db_schedule.get_settings()["capacity"]
    by_cell = {(s["weekday"], s["hour"]): s for s in slots}

    st.markdown(f"**Выбрано:** лекций {holds['lectures']} из {plan['lectures']}, "
                f"практик {holds['practices']} из {plan['practices']}")
    if holds["seconds_left"] is not None:
        m, s = divmod(max(holds["seconds_left"], 0), 60)
        st.caption(f"Выбранное время закреплено за тобой ещё {m}:{s:02d}. "
                   f"Если не подтвердить, оно освободится для других.")
    if ss.get("sched_msg"):
        st.warning(ss.sched_msg)

    with st.container(key="slotgrid"):
        cols = st.columns([0.9] + [1] * 5)
        cols[0].markdown("&nbsp;")
        for i, d in enumerate(db_schedule.DAYS):
            cols[i + 1].markdown(f'<div class="hd">{d}</div>', unsafe_allow_html=True)
        for h in db_schedule.HOURS:
            cols = st.columns([0.9] + [1] * 5)
            cols[0].markdown(f'<div class="hr">{h}:00</div>', unsafe_allow_html=True)
            for d in range(1, 6):
                sl = by_cell.get((d, h))
                if sl is None:
                    cols[d].write("")
                    continue
                short = f'{db_schedule.KIND_SHORT[sl["kind"]]} · {sl["room"].replace("Room ", "")}'
                key = f"slot_{sl['slot_id']}"
                if sl["mine"]:
                    cols[d].button("✓ " + short, key=key, type="primary", use_container_width=True,
                                   on_click=_toggle_slot, args=(student_id, sl["slot_id"], True))
                elif sl["used"] >= cap:
                    cols[d].button("Занято", key=key, disabled=True, use_container_width=True)
                elif sl["conflict"]:
                    cols[d].button("Пересеч.", key=key, disabled=True, use_container_width=True)
                else:
                    cols[d].button(short, key=key, use_container_width=True,
                                   on_click=_toggle_slot, args=(student_id, sl["slot_id"], False))
    st.caption("Л — лекция, П — практика, число — аудитория. Нажми на время, чтобы выбрать; "
               "ещё раз — чтобы снять выбор.")


def _finish_registration(student_id, code, back_page, staff):
    try:
        db_schedule.confirm_course(student_id, code, staff)
    except Exception as exc:
        ss.sched_msg = str(exc) if isinstance(exc, ValueError) else f"Ошибка: {exc}"
        return
    ss.sched_msg = None
    ss.ctx["sched_course"] = None
    flash("success", "Регистрация подтверждена: курс добавлен в расписание.")
    go(back_page)


def _cancel_registration(student_id, code):
    try:
        db_schedule.cancel_registration(student_id, code)
    except Exception as exc:
        ss.sched_msg = f"Ошибка: {exc}"
        return
    ss.sched_msg = None
    ss.ctx["sched_course"] = None


def _pick_course(student_id, code):
    ss.ctx["sched_course"] = {"student": student_id, "code": code}
    ss.sched_msg = None


def render_registration(student_id, back_page, staff=None):
    back_bar("← Назад", back_page)
    title("Регистрация на курс")
    stg = q("sched_settings", db_schedule.get_settings, default={"capacity": 1, "hold_minutes": 5})
    chosen = ss.ctx.get("sched_course")
    if not chosen or chosen.get("student") != student_id:
        chosen = None

    if chosen is None:
        subtitle(f"Найди курс и выбери время занятий. На каждое время — не больше "
                 f"{stg['capacity']} студ.; пока ты выбираешь, оно закреплено за тобой "
                 f"{stg['hold_minutes']} мин.", gray=True)
        query = st.text_input("Курс", placeholder="🔍 Название курса, например: базы данных",
                              key=f"reg_q_{student_id}", label_visibility="collapsed").strip()
        courses = q(f"reg_courses:{query}", db_schedule.search_courses, student_id, query, default=[])
        if not courses:
            subtitle("Подходящих курсов не найдено (или студент уже записан на все).", gray=True)
        for cr in courses:
            with st.container(border=True):
                st.markdown(f"**{md(cr['course_code'])}** — {md(cr['course_name'])}  \n"
                            f"{cr['credits']} кр. · {cr['lectures']} лекц. + {cr['practices']} практ. в неделю")
                st.button("Выбрать", key=f"pick_{cr['course_code']}", type="primary",
                          on_click=_pick_course, args=(student_id, cr["course_code"]))
        return

    code = chosen["code"]
    plan = q(f"plan:{code}", db_schedule.get_plan, code)
    if plan is None:
        ss.ctx["sched_course"] = None
        st.rerun()
    subtitle(f"{plan['course_code']} — {plan['course_name']}", gray=True)
    subtitle(f"В неделю нужно: лекций — {plan['lectures']}, практик — {plan['practices']}.", gray=True)
    _slot_grid(student_id, code)
    col1, col2 = st.columns(2)
    col1.button("Подтвердить регистрацию", key="reg_confirm", type="primary", use_container_width=True,
                on_click=_finish_registration, args=(student_id, code, back_page, staff))
    col2.button("Отмена", key="reg_cancel", use_container_width=True,
                on_click=_cancel_registration, args=(student_id, code))


def p_student_register():
    render_registration(ss.user["student_id"], "student_schedule")


def p_instructor_schedule():
    u = ss.user
    back_bar("← Назад", "instructor_home")
    title("Расписание")
    subtitle(u["name"], gray=True)
    items = q("itimetable", db_schedule.instructor_timetable, u["instructor_id"], default=[])
    if not items:
        subtitle("У тебя пока нет занятий в расписании.", gray=True)
    timetable_html(items)


def p_reg_schedule():
    student = ss.ctx.get("reg_student")
    if not student:
        back_bar("← Назад", "reg_list")
        return
    items = render_timetable_page(student["id"], "reg_student", "reg_register",
                                  f"{student['name']} · ID {student['id']}")
    courses = {}
    for it in items:
        if it["status"] == "confirmed":
            courses[it["course_code"]] = it["course_name"]
    if courses:
        section("Курсы в расписании")
    pending = ss.confirm
    for code, cname in courses.items():
        with st.container(border=True):
            st.markdown(f"**{md(code)}** — {md(cname)}")
            if pending == ("drop", code):
                st.warning("Удалить студента из расписания этого курса? Курс и оценка по нему тоже будут удалены.")
                col1, col2 = st.columns(2)
                if col1.button("Да, удалить", key=f"drop_yes_{code}", type="primary"):
                    try:
                        db_registrar.remove_course(ss.user, student["id"], code, current_semester())
                    except Exception as exc:
                        show_error(exc)
                    else:
                        flash("success", "Студент удалён из расписания курса.")
                        ss.confirm = None
                        refresh()
                col2.button("Отмена", key=f"drop_no_{code}", on_click=clear_confirm)
            else:
                st.button("Удалить из расписания", key=f"drop_{code}", on_click=set_confirm,
                          args=(("drop", code),))


def p_reg_register():
    student = ss.ctx.get("reg_student")
    if not student:
        back_bar("← Назад", "reg_list")
        return
    st.caption(f"Регистрация от имени студента: {student['name']} (ID {student['id']})")
    render_registration(student["id"], "reg_schedule", staff=ss.user)



# ================================================ траектория и граф домашек ====

def wide_page():
    """Графам нужно больше места, чем узкой колонке остальных страниц."""
    st.markdown('<style>.block-container, [data-testid="stMainBlockContainer"] '
                '{max-width:1180px !important;}</style>', unsafe_allow_html=True)


def _jump(key, value):
    ss[key] = value


def _on_traj_click():
    code = graph_ui.picked(ss.get("traj_chart"))
    if code:
        ss["traj_pick"] = code


def _chain_text(graph, codes):
    return " → ".join(f"{k} ({graph['nodes'][k]['name']})" for k in codes if k in graph["nodes"])


def render_trajectory(student_id=None):
    wide_page()
    title("Траектория обучения" if student_id else "Траектория курсов")
    subtitle("Стрелка «A → B» значит: курс A нужно пройти до курса B. Нажми на курс на графике или выбери его "
             "в списке — подсветятся все курсы «до» и «после». Данные из РУП КБТУ 2026–2027.", gray=True)
    programs = q("programs", db_graph.list_programs, default=[])
    if not programs:
        st.info("Программы ещё не загружены: выполни SQL-обновление №7 в Neon (файл neon_update_7.sql).")
        return
    own = q("own_prog", db_graph.student_program_id, student_id) if student_id else None
    ids = [p["program_id"] for p in programs]
    k = st.selectbox("Образовательная программа", range(len(programs)),
                     index=ids.index(own) if own in ids else 0, key="traj_prog",
                     format_func=lambda i: f"{programs[i]['code']} · {programs[i]['name_ru']}")
    prog = programs[k]
    graph = q(f"graph_{prog['program_id']}", db_graph.load_program, prog["program_id"], default=None)
    if not graph or not graph["nodes"]:
        st.info("В этой программе пока нет курсов.")
        return

    if student_id and prog["program_id"] == own:
        year = q("year", db_graph.student_year, student_id, default=1)
        status = db_graph.student_statuses(graph, year)
        st.caption(f"Цвета показывают твой прогресс ({year} курс): зелёный — пройден, розовый — идёт сейчас, "
                   "синий — можно брать, серый — пока закрыт.")
    else:
        status = {c_: "plain" for c_ in graph["nodes"]}
        if student_id:
            st.caption("Это не твоя программа, поэтому прогресс не показывается.")

    hide = st.checkbox("Скрыть курсы без связей (языки, физкультура, практики)", value=True, key="traj_hide")
    codes = sorted(graph["nodes"], key=lambda x: (graph["nodes"][x]["semester"], x))
    options = [""] + codes
    if ss.get("traj_pick") not in options:
        ss["traj_pick"] = ""
    st.selectbox("Выбрать курс", options, key="traj_pick",
                 format_func=lambda x: "— не выбран —" if not x else
                 f"{x} · {graph['nodes'][x]['name']} (сем. {graph['nodes'][x]['semester']})")
    pick = ss.get("traj_pick") or None
    fig = graph_ui.trajectory_figure(graph, status, selected=pick, hide_isolated=hide)
    st.plotly_chart(fig, width="stretch", key="traj_chart", on_select=_on_traj_click,
                    selection_mode="points", config={"displayModeBar": False})

    if pick:
        n = graph["nodes"][pick]
        rel = db_graph.relations(graph, pick)
        with st.container(border=True):
            st.markdown(f"**{pick} — {n['name']}**  \n{n['credits']} кредитов · {n['semester']} семестр"
                        + (f" · статус: {db_graph.STATUS_LABELS[status[pick]]}" if status[pick] != "plain" else ""))
            cols = st.columns(2)
            with cols[0]:
                st.markdown("**Нужно пройти до этого курса**")
                if not rel["direct_before"]:
                    st.caption("Пререквизитов нет — можно начинать.")
                for x in rel["direct_before"]:
                    st.button(f"← {x} · {graph['nodes'][x]['name']}", key=f"pre_{x}", on_click=_jump,
                              args=("traj_pick", x))
                deeper = rel["all_before"] - set(rel["direct_before"])
                if deeper:
                    st.caption("Ещё глубже по цепочке: " + ", ".join(sorted(deeper)))
            with cols[1]:
                st.markdown("**Этот курс открывает**")
                if not rel["direct_after"]:
                    st.caption("Дальше по плану ничего не открывает.")
                for x in rel["direct_after"]:
                    st.button(f"{x} · {graph['nodes'][x]['name']} →", key=f"nxt_{x}", on_click=_jump,
                              args=("traj_pick", x))
                later = rel["all_after"] - set(rel["direct_after"])
                if later:
                    st.caption("Дальше по цепочке: " + ", ".join(sorted(later)))
            where = q(f"where_{pick}", db_graph.course_programs, pick, default=[])
            if len(where) > 1:
                st.caption("Курс есть в программах: " + "; ".join(
                    f"{w['program_code']} (сем. {w['semester']})" for w in where))

    with st.expander("Сравнить два курса"):
        ca, cb = st.columns(2)
        fmt = lambda x: f"{x} · {graph['nodes'][x]['name']}"
        a = ca.selectbox("Курс A", codes, key="cmp_a", format_func=fmt)
        b = cb.selectbox("Курс B", codes, index=min(1, len(codes) - 1), key="cmp_b", format_func=fmt)
        res = db_graph.compare(graph, a, b)
        if res["kind"] == "same":
            st.info("Выбран один и тот же курс.")
        elif res["kind"] in ("a_before_b", "b_before_a"):
            first, second = (a, b) if res["kind"] == "a_before_b" else (b, a)
            st.success(f"{first} нужно пройти до {second}. Цепочка: {_chain_text(graph, res['path'])}.")
        elif res["kind"] == "related":
            st.info("Прямой цепочки между курсами нет, но они пересекаются.")
        else:
            st.warning("В этой программе курсы не связаны друг с другом.")
        if res.get("common_before"):
            st.write("Общие предшественники: " + ", ".join(res["common_before"]))
        if res.get("common_after"):
            st.write("Общее продолжение: " + ", ".join(res["common_after"]))


def p_student_trajectory():
    back_bar("← Назад", "student_home")
    render_trajectory(ss.user["student_id"])


def p_instructor_trajectory():
    back_bar("← Назад", "instructor_home")
    render_trajectory(None)


def _on_sim_click():
    sid = graph_ui.picked(ss.get("sim_chart"))
    if sid is not None:
        ss["sim_pick"] = sid


def _category_text(s, partners, result):
    cat = s["category"]
    if cat == "own":
        return "Работа не похожа ни на одну другую и на эталон ИИ — похоже, сделана самостоятельно."
    if cat == "notext":
        return "В файле слишком мало текста (или текст не извлёкся), сравнить нечего."
    parts = []
    if cat in ("copy", "both"):
        close = [f"{n} ({round(sc * 100)}%)" for n, sc, _sid in partners if sc >= result["copy_threshold"]]
        parts.append("Высокое сходство с работами: " + ", ".join(close) + ".")
    if cat in ("ai", "both"):
        parts.append(f"Похоже на эталонный ответ ИИ: {round(s['ai_score'] * 100)}%.")
    return " ".join(parts)


def _reference_panel(ins, aid, ref, can_edit):
    if ref is None:
        st.info("Эталонного ответа ИИ пока нет, поэтому метка «похоже на ИИ» не работает.")
    src = {"claude": "Claude", "demo": "учебный пример", "teacher": "преподаватель"}
    with st.expander("Эталонный ответ ИИ" + (f" (источник: {src.get(ref['source'], ref['source'])})" if ref else "")):
        if ref:
            st.write(ref["body"])
        st.caption("Работы, похожие на этот текст, получают метку «похоже на ответ ИИ». Это эвристика, а не доказательство.")
        c1, c2 = st.columns(2)
        if c1.button("Создать эталон через Claude" if not ref else "Создать заново через Claude",
                     key=f"ref_gen_{aid}", disabled=not can_edit):
            try:
                with st.spinner("Claude пишет эталонный ответ…"):
                    db_similarity.generate_reference(ins["instructor_id"], aid)
            except Exception as exc:
                show_error(exc)
            else:
                flash("success", "Эталон создан.")
                refresh()
        with st.form(f"ref_form_{aid}"):
            own_text = st.text_area("Или вставь свой эталон", height=120)
            if st.form_submit_button("Сохранить мой эталон", disabled=not can_edit):
                try:
                    db_similarity.save_reference(ins["instructor_id"], aid, own_text, "teacher")
                except Exception as exc:
                    show_error(exc)
                else:
                    flash("success", "Эталон сохранён.")
                    refresh()


def _student_panel(ins, result, sid, can_edit):
    by_id = {x["student_id"]: x for x in result["students"]}
    s = by_id[sid]
    d = q(f"sub_{s['submission_id']}", db_similarity.submission_detail, ins["instructor_id"], s["submission_id"])
    if d is None:
        return
    partners = sorted(
        [(by_id[p["b" if p["a"] == sid else "a"]]["name"], p["score"], p["b" if p["a"] == sid else "a"])
         for p in result["pairs"] if sid in (p["a"], p["b"]) and p["score"] >= 0.25],
        key=lambda t: -t[1])
    with st.container(border=True):
        st.markdown(f"**{s['name']}** (ID {sid}) · {s['file_name']} · сдано {fmt_dt(s['submitted_at'])}")
        st.write(_category_text(s, partners, result))
        if partners:
            st.caption("Перейти к студенту со схожей работой:")
            for n, sc, other in partners:
                st.button(f"→ {n} · {round(sc * 100)}%", key=f"jump_{sid}_{other}", on_click=_jump,
                          args=("sim_pick", other))
        file_button("Скачать работу", f"dl_sim_{s['submission_id']}", db_files.open_submission,
                    "instructor", ins["instructor_id"], s["submission_id"], file_name=s["file_name"])
        if d["preview"]:
            with st.expander("Текст работы (начало)"):
                st.text(d["preview"])
        st.markdown("**Комментарии преподавателя**")
        comments = q(f"cmts_{s['submission_id']}", db_similarity.list_comments, ins["instructor_id"],
                     s["submission_id"], default=[])
        if not comments:
            st.caption("Пока нет комментариев.")
        for cm in comments:
            st.markdown(f'<div class="detail"><b>{esc(cm["author"])}</b> · {esc(fmt_dt(cm["created_at"]))}'
                        f'<br>{esc(cm["body"])}</div>', unsafe_allow_html=True)
        with st.form(f"cmt_form_{s['submission_id']}", clear_on_submit=True):
            text = st.text_area("Новый комментарий (студент увидит его в своих домашках)", height=90)
            sent = st.form_submit_button("Отправить комментарий", type="primary", disabled=not can_edit)
        if sent:
            try:
                db_similarity.add_comment(ins["instructor_id"], s["submission_id"], text)
            except Exception as exc:
                show_error(exc)
            else:
                flash("success", "Комментарий отправлен.")
                refresh()


def p_instructor_graph():
    ins = ss.user
    back_bar("← Назад", "instructor_home")
    wide_page()
    title("Граф домашних работ")
    subtitle("Фиолетовые — работают самостоятельно, красные — списали друг у друга, синие — работа похожа на ответ "
             "ИИ. Это сходство текстов, а не доказательство: решение принимает преподаватель.", gray=True)
    code, can_edit, status = _instructor_course_picker("sim_course")
    if code is None:
        return
    items = q(f"asg_{code}", db_files.list_course_assignments, ins["instructor_id"], code, default=[])
    if not items:
        subtitle("Заданий по этому курсу пока нет.", gray=True)
        return
    idx = st.selectbox("Задание", range(len(items)), key=f"sim_asg_{code}",
                       format_func=lambda i: f"{items[i]['title']} · сдали {items[i]['submitted']}")
    a = items[idx]
    aid = a["assignment_id"]
    if ss.get("sim_loaded") != aid:
        ss["sim_loaded"] = aid
        ss["sim_pick"] = ""
    with st.expander("Пороги сходства"):
        copy_thr = st.slider("«Списали друг у друга» — от, %", 20, 90, 40, key="sim_copy") / 100
        ai_thr = st.slider("«Похоже на ответ ИИ» — от, %", 10, 90, 30, key="sim_ai") / 100

    result = q(f"sim_{aid}_{copy_thr}_{ai_thr}", db_similarity.analyze, ins["instructor_id"], aid,
               copy_thr, ai_thr)
    if result is None:
        return
    _reference_panel(ins, aid, result["reference"], can_edit)
    studs = result["students"]
    if not studs:
        st.info("По этому заданию ещё никто не сдал работу.")
        return
    cnt = {}
    for x in studs:
        cnt[x["category"]] = cnt.get(x["category"], 0) + 1
    badge(" · ".join(f"{graph_ui.CAT_LABELS[k_]}: {v}" for k_, v in cnt.items()))

    pick = ss.get("sim_pick")
    valid = {x["student_id"] for x in studs} | {"AI", ""}
    if pick not in valid:
        pick = ss["sim_pick"] = ""
    st.plotly_chart(graph_ui.similarity_figure(result, selected=pick if isinstance(pick, int) else None),
                    width="stretch", key="sim_chart", on_select=_on_sim_click,
                    selection_mode="points", config={"displayModeBar": False})
    options = ["", "AI"] + [x["student_id"] for x in studs]
    names = {x["student_id"]: x["name"] for x in studs}
    st.selectbox("Открыть работу студента", options, key="sim_pick",
                 format_func=lambda v: "— не выбран —" if v == "" else
                 ("ИИ-агент (эталон)" if v == "AI" else f"{names[v]} (ID {v})"))
    pick = ss.get("sim_pick")
    if pick == "AI":
        with st.container(border=True):
            st.markdown("**ИИ-агент (эталон)**")
            st.write(result["reference"]["body"] if result["reference"] else "Эталона пока нет.")
            near = sorted([x for x in studs if x["ai_score"] >= 0.1], key=lambda x: -x["ai_score"])
            if near:
                st.caption("Сходство работ с эталоном:")
                for x in near:
                    st.button(f"→ {x['name']} · {round(x['ai_score'] * 100)}%", key=f"ai_jump_{x['student_id']}",
                              on_click=_jump, args=("sim_pick", x["student_id"]))
    elif pick != "":
        _student_panel(ins, result, pick, can_edit)
    if result["pairs"]:
        with st.expander("Все пары со сходством от 25%"):
            rows = [(names[p["a"]], names[p["b"]], f"{round(p['score'] * 100)}%")
                    for p in result["pairs"] if p["score"] >= 0.25]
            grid_table(["Студент", "Студент", "Сходство"], rows)


PAGES = {
    "login": p_login,
    "student_home": p_student_home, "student_info": p_student_info, "student_grades": p_student_grades,
    "student_materials": p_student_materials, "student_homework": p_student_homework,
    "student_finance": p_student_finance, "student_search": p_student_search,
    "student_trajectory": p_student_trajectory, "instructor_trajectory": p_instructor_trajectory,
    "instructor_graph": p_instructor_graph,
    "instructor_search": p_instructor_search, "it_assistant": p_it_assistant,
    "acc_assistant": p_acc_assistant,
    "student_schedule": p_student_schedule, "student_register": p_student_register,
    "instructor_schedule": p_instructor_schedule, "reg_schedule": p_reg_schedule,
    "reg_register": p_reg_register,
    "instructor_home": p_instructor_home, "instructor_info": p_instructor_info,
    "instructor_subject": p_instructor_subject, "instructor_materials": p_instructor_materials,
    "instructor_homework": p_instructor_homework,
    "acc_list": p_acc_list, "acc_student": p_acc_student,
    "hr_home": p_hr_home, "hr_add_student": p_hr_add_student, "hr_add_instructor": p_hr_add_instructor,
    "status_role": p_status_role, "status_list": p_status_list, "status_edit": p_status_edit,
    "reg_list": p_reg_list, "reg_student": p_reg_student,
    "it_home": p_it_home,
    "it_students": lambda: p_it_list("student"),
    "it_instructors": lambda: p_it_list("instructor"),
    "it_staff": lambda: p_it_list("staff"),
    "it_menu": p_it_menu, "it_profile": p_it_profile, "it_history": p_it_history,
    "it_inst_students": p_it_inst_students,
}


def allowed(page):
    """Страница доступна только своей роли (и своему департаменту у сотрудников)."""
    if page == "login":
        return True
    if ss.user is None:
        return False
    if page.startswith("student_"):
        return ss.role == "student"
    if page.startswith("instructor_"):
        return ss.role == "instructor"
    dep = {"hr_": "HR", "status_": "HR", "reg_": "Registrar", "it_": "IT", "acc_": "Accounting"}
    for prefix, department in dep.items():
        if page.startswith(prefix):
            return ss.role == "staff" and ss.user["department"] == department
    return False


def main():
    _init()
    if ss.page not in PAGES or not allowed(ss.page):
        ss.page = "login"
    inject_css(ss.page in PINK_PAGES)
    show_flash()
    PAGES[ss.page]()


main()
