"""
db_graph.py
-----------
Траектория обучения: граф курсов по настоящим РУП (таблицы program, program_course, program_prereq).
Вершина — курс, стрелка «A → B» означает: A нужно пройти до B (пререквизит).
Здесь только данные и расчёты (без рисования): страницы и графики — в app.py и graph_ui.py.
"""

from db_core import fetch_all, fetch_one

STATUS_LABELS = {
    "done": "Пройден",
    "current": "Идёт сейчас",
    "available": "Можно брать",
    "locked": "Закрыт (нет пререквизитов)",
    "plain": "Курс программы",
}


# -------------------------------------------------------------- запросы ----

def list_programs():
    rows = fetch_all("SELECT program_id, code, name_en, name_ru FROM program ORDER BY code")
    return [{"program_id": r[0], "code": r[1], "name_en": r[2], "name_ru": r[3]} for r in rows]


def student_program_id(student_id):
    row = fetch_one("SELECT program_id FROM student_program WHERE student_id = %s", (student_id,))
    return row[0] if row else None


def student_year(student_id):
    row = fetch_one("SELECT course_year FROM student WHERE student_id = %s", (student_id,))
    return int(row[0]) if row and row[0] else 1


def load_program(program_id):
    """{'nodes': {code: {code, name, credits, semester}}, 'edges': [(prereq, code), ...]}"""
    rows = fetch_all(
        """
        SELECT pc.code, rc.name, pc.credits, pc.semester
        FROM program_course pc JOIN rup_course rc ON rc.code = pc.code
        WHERE pc.program_id = %s ORDER BY pc.semester, pc.code
        """, (program_id,))
    nodes = {r[0]: {"code": r[0], "name": r[1], "credits": r[2], "semester": r[3]} for r in rows}
    edges = [(r[0], r[1]) for r in fetch_all(
        "SELECT prereq_code, code FROM program_prereq WHERE program_id = %s ORDER BY code, prereq_code",
        (program_id,))]
    return {"nodes": nodes, "edges": edges}


def course_programs(code):
    """В каких программах есть курс (и в каком семестре)."""
    rows = fetch_all(
        """
        SELECT p.code, p.name_ru, pc.semester FROM program_course pc
        JOIN program p ON p.program_id = pc.program_id WHERE pc.code = %s ORDER BY p.code
        """, (code,))
    return [{"program_code": r[0], "program_name": r[1], "semester": r[2]} for r in rows]


# -------------------------------------------------------------- расчёты ----

def _adjacency(graph):
    pre = {c: [] for c in graph["nodes"]}      # курс -> его прямые пререквизиты
    nxt = {c: [] for c in graph["nodes"]}      # курс -> что он открывает
    for a, b in graph["edges"]:
        if a in pre and b in pre:
            pre[b].append(a)
            nxt[a].append(b)
    return pre, nxt


def _reach(start, adj):
    seen, stack = set(), list(adj.get(start, []))
    while stack:
        v = stack.pop()
        if v not in seen:
            seen.add(v)
            stack.extend(adj.get(v, []))
    return seen


def relations(graph, code):
    """Прямые и все косвенные пререквизиты курса и курсы, которые он открывает."""
    pre, nxt = _adjacency(graph)
    return {
        "direct_before": sorted(pre.get(code, [])), "direct_after": sorted(nxt.get(code, [])),
        "all_before": _reach(code, pre), "all_after": _reach(code, nxt),
    }


def compare(graph, a, b):
    """Как связаны два курса: цепочка между ними, общие корни и общее продолжение."""
    if a == b:
        return {"kind": "same"}
    ra, rb = relations(graph, a), relations(graph, b)
    out = {"kind": "none", "common_before": sorted(ra["all_before"] & rb["all_before"]),
           "common_after": sorted(ra["all_after"] & rb["all_after"]), "path": []}
    if b in ra["all_after"]:
        out["kind"], out["path"] = "a_before_b", _path(graph, a, b)
    elif a in rb["all_after"]:
        out["kind"], out["path"] = "b_before_a", _path(graph, b, a)
    elif out["common_before"] or out["common_after"]:
        out["kind"] = "related"
    return out


def _path(graph, src, dst):
    """Кратчайшая цепочка src -> ... -> dst (поиск в ширину)."""
    _pre, nxt = _adjacency(graph)
    prev, queue = {src: None}, [src]
    while queue:
        v = queue.pop(0)
        if v == dst:
            break
        for w in nxt.get(v, []):
            if w not in prev:
                prev[w] = v
                queue.append(w)
    if dst not in prev:
        return []
    path, v = [], dst
    while v is not None:
        path.append(v)
        v = prev[v]
    return path[::-1]


def student_statuses(graph, course_year):
    """
    Статус курса для студента по его курсу обучения (год 1–4):
    пройдены семестры до начала текущего года; «идёт сейчас» — осенний семестр этого года.
    Остальные: «можно брать» (все пререквизиты пройдены или идут) или «закрыт».
    """
    year = max(1, min(4, int(course_year or 1)))
    current_sem = 2 * year - 1
    status = {}
    for code, n in graph["nodes"].items():
        if n["semester"] < current_sem:
            status[code] = "done"
        elif n["semester"] == current_sem:
            status[code] = "current"
    pre, _nxt = _adjacency(graph)
    for code in graph["nodes"]:
        if code in status:
            continue
        ok = all(status.get(p) in ("done", "current") for p in pre[code])
        status[code] = "available" if ok else "locked"
    return status


def layout(graph):
    """
    Координаты вершин: колонка = семестр, порядок внутри колонки — по среднему положению пререквизитов,
    чтобы стрелки пересекались реже. Возвращает {code: (x, y)}; y растёт вниз (ось на графике перевёрнута).
    """
    pre, _nxt = _adjacency(graph)
    cols = {}
    for code, n in graph["nodes"].items():
        cols.setdefault(n["semester"], []).append(code)
    pos = {}
    for sem in sorted(cols):
        codes = cols[sem]
        if sem == min(cols):
            codes.sort(key=lambda c: (graph["nodes"][c]["name"]))
        else:
            def key(c):
                ys = [pos[p][1] for p in pre[c] if p in pos]
                return (sum(ys) / len(ys) if ys else 1e6, graph["nodes"][c]["name"])
            codes.sort(key=key)
        for i, c in enumerate(codes):
            pos[c] = (sem, float(i))
    return pos
