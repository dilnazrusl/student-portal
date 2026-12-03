"""
graph_ui.py
-----------
Рисование двух графов на Plotly (без дополнительных компонентов Streamlit):
  * trajectory_figure — траектория курсов (колонка = семестр, стрелка = пререквизит);
  * similarity_figure — граф сходства домашек (самостоятельные — фиолетовым).
Клик по вершине возвращает её customdata — это обрабатывает app.py (st.plotly_chart(..., on_select="rerun")).
"""

import math

import plotly.graph_objects as go

import db_graph

# --- цвета ---
STATUS_COLORS = {"done": "#3FB27F", "current": "#FF5FA2", "available": "#5B9BF5",
                 "locked": "#B8B8C2", "plain": "#8FA3C7"}
STATUS_ORDER = ["done", "current", "available", "locked", "plain"]
CAT_COLORS = {"own": "#8E44AD", "copy": "#E5484D", "ai": "#2F80ED", "both": "#F2994A", "notext": "#A0A0A8"}
CAT_LABELS = {"own": "Самостоятельно", "copy": "Списали друг у друга", "ai": "Похоже на ответ ИИ",
              "both": "И списали, и похоже на ИИ", "notext": "Текста мало или нет"}
HUB_COLOR = "#1F3A93"
FONT = "Segoe UI, Arial, sans-serif"


def picked(event):
    """customdata кликнутой вершины или None."""
    try:
        pts = event["selection"]["points"]
    except (KeyError, TypeError):
        return None
    if not pts:
        return None
    cd = pts[0].get("customdata")
    return cd[0] if isinstance(cd, (list, tuple)) else cd


# ------------------------------------------------------------ траектория ----

def trajectory_figure(graph, status, selected=None, hide_isolated=False, ghost=None):
    """
    graph — из db_graph.load_program; status — {code: статус}; selected — выбранный курс.
    При выборе подсвечивается цепочка «до» и «после», остальное бледнеет.
    """
    nodes, edges = graph["nodes"], graph["edges"]
    linked = {a for a, _ in edges} | {b for _, b in edges}
    shown = {c for c in nodes if not hide_isolated or c in linked}
    sub = {"nodes": {c: nodes[c] for c in shown}, "edges": [(a, b) for a, b in edges if a in shown and b in shown]}
    pos = db_graph.layout(sub)

    hl = None
    if selected in shown:
        rel = db_graph.relations(sub, selected)
        hl = {selected} | rel["all_before"] | rel["all_after"]

    rows = max([y for _x, y in pos.values()] + [0]) + 1
    sx, sy = 150.0, 78.0          # примерные пиксели на единицу оси — для укорочения стрелок
    fig = go.Figure()

    # полосы по курсам обучения
    for year in range(1, 5):
        fig.add_shape(type="rect", xref="x", yref="paper", x0=2 * year - 1.5, x1=2 * year + 0.5, y0=0, y1=1,
                      fillcolor="#F6F6FA" if year % 2 else "#FFFFFF", line_width=0, layer="below")
        fig.add_annotation(x=2 * year - 0.5, y=1.0, xref="x", yref="paper", text=f"<b>{year} курс</b>",
                           showarrow=False, yanchor="bottom", font=dict(size=12, color="#777"))

    # рёбра: обычные и подсвеченные
    for lit in (False, True):
        xs, ys = [], []
        for a, b in sub["edges"]:
            on = hl is not None and a in hl and b in hl
            if on != lit:
                continue
            (x0, y0), (x1, y1) = pos[a], pos[b]
            xs += [x0, x1, None]
            ys += [y0, y1, None]
        if xs:
            dim = hl is not None and not lit
            fig.add_trace(go.Scatter(
                x=xs, y=ys, mode="lines", hoverinfo="skip", showlegend=False,
                line=dict(width=3 if lit else 1.2,
                          color="#E0458C" if lit else ("rgba(150,150,160,.25)" if dim else "rgba(110,110,125,.55)"))))
    # стрелки (наконечники) у вершины-«потомка»
    for a, b in sub["edges"]:
        on = hl is not None and a in hl and b in hl
        (x0, y0), (x1, y1) = pos[a], pos[b]
        dx, dy = (x1 - x0) * sx, (y1 - y0) * sy
        dist = math.hypot(dx, dy) or 1.0
        k = 20.0 / dist
        hx, hy = x1 - (x1 - x0) * k, y1 - (y1 - y0) * k
        fig.add_annotation(x=hx, y=hy, ax=hx - (x1 - x0) * 0.05, ay=hy - (y1 - y0) * 0.05, xref="x", yref="y",
                           axref="x", ayref="y", showarrow=True, arrowhead=2, arrowsize=1.6,
                           arrowwidth=1.2, arrowcolor="#E0458C" if on else
                           ("rgba(150,150,160,.3)" if hl is not None else "rgba(110,110,125,.7)"))

    # вершины по статусам (для легенды)
    for st in STATUS_ORDER:
        codes = [c for c in shown if status.get(c, "plain") == st]
        if not codes:
            continue
        fig.add_trace(go.Scatter(
            x=[pos[c][0] for c in codes], y=[pos[c][1] for c in codes], mode="markers+text",
            name=db_graph.STATUS_LABELS[st], text=codes, textposition="bottom center",
            textfont=dict(size=10, family=FONT, color="#444"),
            customdata=[[c] for c in codes],
            hovertext=[f"<b>{c}</b> {nodes[c]['name']}<br>{nodes[c]['credits']} кредитов · семестр {nodes[c]['semester']}"
                       for c in codes],
            hoverinfo="text",
            marker=dict(size=26, color=STATUS_COLORS[st],
                        line=dict(width=[4 if c == selected else 1.5 for c in codes],
                                  color=["#222" if c == selected else "white" for c in codes])),
            # подсветка цепочки: выбранные точки яркие, остальные бледные (так же ведёт себя Plotly при клике)
            selectedpoints=[i for i, c in enumerate(codes) if c in hl] if hl is not None else None,
            selected=dict(marker=dict(opacity=1)), unselected=dict(marker=dict(opacity=0.22))))

    fig.update_layout(
        height=int(110 + 80 * rows), margin=dict(l=10, r=10, t=36, b=10), plot_bgcolor="white", paper_bgcolor="white",
        xaxis=dict(range=[0.4, 8.6], showgrid=False, zeroline=False, tickmode="array", tickvals=list(range(1, 9)),
                   ticktext=[f"сем. {i}" for i in range(1, 9)], side="bottom", fixedrange=True),
        yaxis=dict(range=[rows - 0.4, -0.7], showgrid=False, zeroline=False, visible=False, fixedrange=True),
        legend=dict(orientation="h", y=-0.08, x=0, font=dict(size=11)), dragmode=False, clickmode="event+select",
        hoverlabel=dict(font=dict(family=FONT)))
    return fig


# -------------------------------------------------------------- сходство ----

def _components(students, copy_pairs, ai_ids):
    """Группы связанных студентов: через списывание и через общий ИИ-узел."""
    parent = {s["student_id"]: s["student_id"] for s in students}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        parent[find(a)] = find(b)

    for p in copy_pairs:
        union(p["a"], p["b"])
    ai_list = sorted(ai_ids)
    for other in ai_list[1:]:
        union(ai_list[0], other)
    groups = {}
    for s in students:
        groups.setdefault(find(s["student_id"]), []).append(s["student_id"])
    return list(groups.values())


def similarity_figure(result, selected=None):
    """Граф для одного задания: кластеры «списали», ИИ-узел в центре своей группы, самостоятельные — отдельно."""
    students = result["students"]
    by_id = {s["student_id"]: s for s in students}
    copy_pairs = result["copy_pairs"]
    ai_ids = {s["student_id"] for s in students if s["category"] in ("ai", "both")}
    linked = {p["a"] for p in copy_pairs} | {p["b"] for p in copy_pairs} | ai_ids
    comps = [c for c in _components(students, copy_pairs, ai_ids) if any(x in linked for x in c)]
    singles = [s["student_id"] for s in students if s["student_id"] not in linked]

    pos, shapes, hub_pos = {}, [], None
    cx = 0.0
    for comp in sorted(comps, key=lambda c: -len(c)):
        has_ai = any(x in ai_ids for x in comp)
        n = len(comp) + (1 if has_ai else 0)
        radius = max(1.0, 0.55 * n)
        center = (cx + radius, 0.0)
        members = sorted(comp)
        if has_ai:
            hub_pos = center
            ring = members
            for i, sid in enumerate(ring):
                ang = 2 * math.pi * i / len(ring) + math.pi / 2
                pos[sid] = (center[0] + radius * math.cos(ang), center[1] + radius * math.sin(ang))
        else:
            for i, sid in enumerate(members):
                ang = 2 * math.pi * i / len(members) + math.pi / 2
                pos[sid] = (center[0] + radius * math.cos(ang), center[1] + radius * math.sin(ang))
        shapes.append(dict(type="circle", xref="x", yref="y", x0=center[0] - radius - 0.7, x1=center[0] + radius + 0.7,
                           y0=center[1] - radius - 0.7, y1=center[1] + radius + 0.7,
                           fillcolor="rgba(229,72,77,.06)" if not has_ai else "rgba(47,128,237,.07)",
                           line=dict(color="rgba(150,150,160,.4)", width=1, dash="dot"), layer="below"))
        cx += 2 * radius + 2.2

    total_w = max(cx, 8.0)
    # самостоятельные — сетка внизу, отдельным островом
    cols = max(1, min(6, int(total_w // 1.9)))
    y0 = -(max([1.0] + [0.55 * (len(c) + 1) for c in comps]) + 3.0)
    for i, sid in enumerate(sorted(singles)):
        pos[sid] = (1.0 + (i % cols) * 1.9, y0 - (i // cols) * 1.7)
    if singles:
        rows_n = (len(singles) - 1) // cols + 1
        shapes.append(dict(type="rect", xref="x", yref="y", x0=0.2, x1=1.0 + (cols - 1) * 1.9 + 0.8,
                           y0=y0 - (rows_n - 1) * 1.7 - 0.9, y1=y0 + 0.9, fillcolor="rgba(142,68,173,.06)",
                           line=dict(color="rgba(142,68,173,.35)", width=1, dash="dot"), layer="below"))

    fig = go.Figure()
    # рёбра «списали»
    for p in copy_pairs:
        (xa, ya), (xb, yb) = pos[p["a"]], pos[p["b"]]
        fig.add_trace(go.Scatter(x=[xa, xb], y=[ya, yb], mode="lines", hoverinfo="skip", showlegend=False,
                                 line=dict(color="rgba(229,72,77,.75)", width=1.5 + 7 * p["score"])))
        fig.add_annotation(x=(xa + xb) / 2, y=(ya + yb) / 2, text=f"{round(p['score'] * 100)}%", showarrow=False,
                           font=dict(size=10, color="#B02A30"), bgcolor="rgba(255,255,255,.8)")
    # рёбра «ИИ»
    if hub_pos:
        for sid in ai_ids:
            if sid not in pos:
                continue
            xa, ya = pos[sid]
            fig.add_trace(go.Scatter(x=[hub_pos[0], xa], y=[hub_pos[1], ya], mode="lines", hoverinfo="skip",
                                     showlegend=False,
                                     line=dict(color="rgba(47,128,237,.6)", width=1.5 + 7 * by_id[sid]["ai_score"],
                                               dash="dash")))
            fig.add_annotation(x=(hub_pos[0] + xa) / 2, y=(hub_pos[1] + ya) / 2,
                               text=f"{round(by_id[sid]['ai_score'] * 100)}%", showarrow=False,
                               font=dict(size=10, color="#1F5FBF"), bgcolor="rgba(255,255,255,.8)")
        fig.add_trace(go.Scatter(
            x=[hub_pos[0]], y=[hub_pos[1]], mode="markers+text", name="ИИ-агент (эталон)",
            text=["ИИ-агент"], textposition="middle center", textfont=dict(size=10, color="white", family=FONT),
            customdata=[["AI"]], hovertext=["Эталонный ответ ИИ на это задание"], hoverinfo="text",
            marker=dict(size=62, symbol="diamond", color=HUB_COLOR, line=dict(width=2, color="white"))))

    for cat in ["own", "copy", "ai", "both", "notext"]:
        ids = [s["student_id"] for s in students if s["category"] == cat]
        if not ids:
            continue
        fig.add_trace(go.Scatter(
            x=[pos[i][0] for i in ids], y=[pos[i][1] for i in ids], mode="markers+text",
            name=f"{CAT_LABELS[cat]} ({len(ids)})",
            text=[_short(by_id[i]["name"]) for i in ids], textposition="bottom center",
            textfont=dict(size=10, family=FONT, color="#333"),
            customdata=[[i] for i in ids],
            hovertext=[f"<b>{by_id[i]['name']}</b> (ID {i})<br>сходство с ИИ-эталоном: "
                       f"{round(by_id[i]['ai_score'] * 100)}%<br>слов в работе: {by_id[i]['words']}" for i in ids],
            hoverinfo="text",
            marker=dict(size=30, color=CAT_COLORS[cat],
                        line=dict(width=[4 if i == selected else 1.5 for i in ids],
                                  color=["#222" if i == selected else "white" for i in ids]))))

    if singles:
        fig.add_annotation(x=0.3, y=y0 + 0.75, xref="x", yref="y", xanchor="left", showarrow=False,
                           text="<b>Работают самостоятельно</b>", font=dict(size=12, color="#8E44AD"))
    all_x = [p[0] for p in pos.values()] + ([hub_pos[0]] if hub_pos else [])
    all_y = [p[1] for p in pos.values()] + ([hub_pos[1]] if hub_pos else [])
    fig.update_layout(
        height=int(max(420, 120 + 62 * (max(all_y) - min(all_y) + 3))), margin=dict(l=10, r=10, t=10, b=10),
        plot_bgcolor="white", paper_bgcolor="white", shapes=shapes,
        xaxis=dict(visible=False, range=[min(all_x) - 2, max(all_x) + 2], fixedrange=True, scaleanchor="y"),
        yaxis=dict(visible=False, range=[min(all_y) - 2, max(all_y) + 2], fixedrange=True),
        legend=dict(orientation="h", y=-0.02, x=0, font=dict(size=11)), dragmode=False, clickmode="event+select",
        hoverlabel=dict(font=dict(family=FONT)))
    return fig


def _short(name):
    parts = (name or "").split()
    if len(parts) >= 2:
        return f"{parts[0]} {parts[1][0]}."
    return name or ""
