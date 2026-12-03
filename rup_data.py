"""
rup_data.py
-----------
Настоящие рабочие учебные планы (РУП) КБТУ на 2026–2027 учебный год, набор 2026 (по присланным PDF).
Из них собирается граф траектории: курс -> какие курсы он открывает.

Формат строки:  (семестр, код, кредиты, [пререквизиты])
Не вошли в данные: дисциплины по выбору (у них нет кода), повторы одного и того же курса в соседних
семестрах (иностранный язык, казахский/русский язык, физкультура — показаны в первом семестре)
и условия «Диагностический тест» / «Не требуется» (это не курсы).
Файл превращается в SQL командой:  python rup_data.py > sql/_rup_data.sql  (см. sql/06_update_db_7.sql)
"""

PROGRAMS = [
    ("6B06101", "Information Systems", "Информационные системы"),
    ("6B06102", "Computer Systems and Software", "Вычислительная техника и программное обеспечение"),
    ("6B06107", "Game Development", "Разработка игр"),
    ("6B06110", "Data Science and Artificial Intelligence", "Наука о данных и искусственный интеллект"),
    ("6B07114", "Robotics and Mechatronics", "Робототехника и мехатроника"),
    ("6B07103", "Automation and Control", "Автоматизация и управление"),
]

NAMES = {
    "CSCI1103": "Programming Principles 1", "CSCI1204": "Programming Principles 2",
    "MAT1245": "Calculus 1", "MAT1246": "Calculus 2",
    "LAN1194": "Foreign language (English A0-C1)", "LAN1115": "Kazakh (Russian) language (A0-C2)",
    "HUM1101": "History of Kazakhstan", "HUM1141": "Module of socio-political knowledge",
    "MATH1203": "Linear Algebra for Engineers", "INFT1101": "Information and Communication Technologies",
    "CSCI1102": "Discrete Structures", "FUN1105": "Physics 1", "FUN1202": "Physics 2",
    "PHE108": "Physical Education", "CSCI3115": "Computer Architecture", "CSCI2104": "Databases",
    "CSCI2105": "Algorithms and Data Structures", "CSCI2106": "Object-Oriented Programming and Design",
    "INFT2205": "Web Development", "INFT2102": "IT Infrastructure and Computer Networks",
    "STAT2201": "Statistics", "CSCI3237": "Introduction to Machine Learning",
    "CSCI2208": "Software Engineering", "INFT3106": "Fundamentals of Business for Information Systems",
    "INFT3107": "Basics of Information Systems", "INFT3105": "Cyber Security Fundamentals",
    "HUM1102": "Philosophy", "INFT3210": "Field Projects for Information Systems",
    "INFT2204": "Introduction to Business Management", "HUM1203": "Sustainable Development and Public Safety",
    "INFT3108": "IT Project Management", "INFT4139": "System Design",
    "CSCI4102": "Research Tools and Methods", "PRA334": "Industrial Internship",
    "PRA437": "Pre-diploma Internship", "IA1504": "Final Attestation",
    "MATH2111": "Differential Equations", "MATH2110": "Differential Equations (Game Development)",
    "CEEN2101": "Foundations of Electrical Engineering 1", "CSCI3112": "Operating Systems and System Programming",
    "CEEN2215": "Electronics and Digital Design", "CSE364": "Introduction to Artificial Intelligence",
    "MAT1211": "Theory of Probability and Math Statistics", "CSCI1216": "Python for Machine Learning",
    "CSCI1217": "Machine Learning 1", "CSCI1225": "Data Analysis", "CSCI1218": "Machine Learning 2",
    "CSCI1219": "Neural Networks", "CSE345": "Natural Language Processing",
    "CSCI3252": "Data Collection and Preparation", "CSCI1220": "Computer Vision",
    "CSCI3241": "Deep Learning", "CSCI1221": "Artificial Intelligence System Design",
    "CSCI1222": "Project and Product Management in AI", "CSCI1223": "AI Ethics",
    "CSCI1310": "Data Visualisation", "INFT1305": "Introduction to Game Development",
    "CSCI1302": "Game Programming Principles", "CSCI1303": "Introduction to Game Engines",
    "CSCI1304": "Artificial Intelligence in Game Development", "CSCI1403": "Game Design 1",
    "INFT1401": "Introduction to Graphics Programming", "PRA230": "Academic Internship",
    "CSCI1305": "Game Programming Patterns", "CSCI1408": "Product Analytics", "CSCI1407": "Game Design 2",
    "CSCI1306": "Game Systems Design", "CEEN1201": "Introduction to Networks",
    "ITMA1304": "Entrepreneurship in Game Industry", "CSCI1307": "Game Engine Architecture",
    "MATH2206": "Theoretical Mechanics", "RMEE1301": "Microcontrollers in Robotics",
    "CEEN3106": "Theory of Linear Control Systems", "RMEE1201": "Computer Aided Design and Manufacturing",
    "RMEE1302": "Actuators, Sensors and Signals", "RMEE2202": "Introduction to Robotics and Mechatronics",
    "RMEE3215": "Robotic Vision", "RMEE1303": "Robotics and AI", "RMEE3213": "Robotics in Manufacturing 1",
    "RMEE1305": "Research and Design of Robotics Systems", "RMEE4119": "Robotics in Manufacturing 2",
    "RMEE1304": "Drones and Unmanned Systems", "CEEN2203": "Foundations of Electrical Engineering 2",
    "CEEN2102": "Metrology and Measurements", "CEEN2205": "Automation Components and Devices",
    "CEEN3210": "Theory of Non-Linear Control Systems", "CEEN3107": "Introduction to Microcontrollers",
    "CEEN3313": "Automation of Standard Technological Processes and Manufacturing",
    "CEEN1307": "Research and Design of Automation Systems", "CEEN1308": "Applied AI for Industrial Systems",
}

PLANS = {
    "6B06101": [  # Information Systems
        (1, "CSCI1103", 6, []), (1, "MAT1245", 5, []), (1, "LAN1194", 5, []), (1, "HUM1101", 5, []),
        (1, "MATH1203", 5, []), (1, "INFT1101", 5, []),
        (2, "CSCI1204", 6, ["CSCI1103"]), (2, "MAT1246", 5, ["MAT1245"]), (2, "HUM1141", 8, []),
        (2, "CSCI1102", 5, []),
        (3, "CSCI3115", 5, []), (3, "CSCI2104", 5, ["CSCI1102"]), (3, "CSCI2105", 5, ["CSCI1103", "CSCI1102"]),
        (3, "CSCI2106", 5, ["CSCI1103"]), (3, "LAN1115", 5, []), (3, "PHE108", 4, []),
        (4, "INFT2205", 6, ["CSCI2104"]), (4, "INFT2102", 6, ["CSCI3115"]), (4, "STAT2201", 5, ["CSCI1102"]),
        (4, "CSCI3237", 5, ["CSCI1204", "MAT1246"]),
        (5, "CSCI2208", 5, []), (5, "INFT3106", 5, []), (5, "INFT3107", 5, []), (5, "INFT3105", 5, []),
        (6, "HUM1102", 5, []), (6, "INFT3210", 5, ["INFT3107"]), (6, "INFT2204", 5, []), (6, "HUM1203", 5, []),
        (7, "INFT3108", 5, ["INFT2204"]), (7, "INFT4139", 5, ["CSCI2208"]), (7, "CSCI4102", 4, []),
        (7, "PRA334", 5, []),
        (8, "PRA437", 8, []), (8, "IA1504", 8, []),
    ],
    "6B06102": [  # Computer Systems and Software
        (1, "CSCI1103", 6, []), (1, "MAT1245", 5, []), (1, "LAN1194", 5, []), (1, "HUM1141", 8, []),
        (1, "MATH1203", 5, []),
        (2, "CSCI1204", 6, ["CSCI1103"]), (2, "MAT1246", 5, ["MAT1245"]), (2, "HUM1101", 5, []),
        (2, "CSCI1102", 5, []), (2, "INFT1101", 5, []),
        (3, "CSCI3115", 5, []), (3, "CSCI2104", 5, ["CSCI1102"]), (3, "CSCI2105", 5, ["CSCI1103", "CSCI1102"]),
        (3, "FUN1105", 5, []), (3, "LAN1115", 5, []), (3, "PHE108", 4, []),
        (4, "INFT2205", 6, ["CSCI2104"]), (4, "STAT2201", 5, ["CSCI1102"]), (4, "CSCI2106", 5, ["CSCI1103"]),
        (4, "INFT2102", 6, ["CSCI3115"]),
        (5, "HUM1102", 5, []), (5, "MATH2111", 4, ["MAT1246"]), (5, "CSCI2208", 5, []),
        (5, "CEEN2101", 5, ["MAT1245", "FUN1105"]), (5, "CSCI3237", 5, ["CSCI1204", "MAT1246"]),
        (6, "CSCI3112", 6, ["CSCI3115"]), (6, "HUM1203", 5, []), (6, "CEEN2215", 5, ["CEEN2101"]),
        (7, "INFT3105", 5, []), (7, "INFT4139", 5, ["CSCI2208"]), (7, "CSCI4102", 4, []), (7, "PRA334", 5, []),
        (8, "PRA437", 8, []), (8, "IA1504", 8, []),
    ],
    "6B06107": [  # Game Development
        (1, "CSCI1103", 6, []), (1, "MAT1245", 5, []), (1, "LAN1194", 5, []), (1, "HUM1141", 8, []),
        (1, "INFT1305", 5, []),
        (2, "CSCI1302", 6, ["CSCI1103"]), (2, "MAT1246", 5, ["MAT1245"]), (2, "HUM1101", 5, []),
        (2, "CSCI1102", 5, []), (2, "INFT1101", 5, []),
        (3, "STAT2201", 5, ["CSCI1102"]), (3, "MATH1203", 5, []), (3, "CSCI1303", 6, []),
        (3, "CSCI2208", 5, []), (3, "LAN1115", 5, []), (3, "PHE108", 4, []),
        (4, "CSCI3115", 5, []), (4, "CSCI1304", 6, []), (4, "CSCI2106", 5, ["CSCI1103"]),
        (4, "CSCI2105", 5, ["CSCI1103", "CSCI1102"]),
        (5, "MATH2110", 4, ["MAT1246"]), (5, "CSCI1403", 5, []), (5, "INFT1401", 5, ["MATH1203"]),
        (5, "PRA230", 5, []),
        (6, "CSCI1305", 6, ["CSCI2106"]), (6, "CSCI1408", 5, ["STAT2201"]), (6, "CSCI1407", 5, ["CSCI1403"]),
        (7, "CSCI1306", 5, ["CSCI1403"]), (7, "CEEN1201", 3, []), (7, "HUM1102", 5, []),
        (7, "ITMA1304", 5, []), (7, "PRA334", 5, []),
        (8, "HUM1203", 5, []), (8, "CSCI4102", 4, []), (8, "CSCI1307", 5, ["INFT1401"]), (8, "IA1504", 8, []),
    ],
    "6B06110": [  # Data Science and AI
        (1, "CSCI1103", 6, []), (1, "MAT1245", 5, []), (1, "LAN1194", 5, []), (1, "HUM1101", 5, []),
        (1, "MATH1203", 5, []), (1, "INFT1101", 5, []),
        (2, "CSCI1216", 6, ["CSCI1103"]), (2, "MAT1246", 5, ["MAT1245"]), (2, "HUM1141", 8, []),
        (2, "CSCI1102", 5, []),
        (3, "CSE364", 5, []), (3, "CSCI2104", 5, ["CSCI1102"]), (3, "CSCI2105", 5, ["CSCI1103", "CSCI1102"]),
        (3, "MAT1211", 5, []), (3, "LAN1115", 5, []), (3, "PHE108", 4, []),
        (4, "CSCI1217", 6, ["CSCI1216"]), (4, "CSCI1225", 6, ["CSCI1216"]), (4, "CSCI2106", 5, ["CSCI1103"]),
        (4, "HUM1203", 5, []),
        (5, "CSCI1218", 5, ["CSCI1217"]), (5, "CSCI1219", 5, ["CSCI1217"]), (5, "CSE345", 5, ["CSCI1216"]),
        (5, "CSCI3252", 5, ["CSCI2104"]),
        (6, "HUM1102", 5, []), (6, "CSCI1220", 5, ["CSCI1219"]), (6, "CSCI3241", 5, ["CSCI1219"]),
        (6, "CSCI1221", 5, ["CSE364"]),
        (7, "CSCI1222", 5, ["CSE364"]), (7, "CSCI1223", 5, []), (7, "CSCI4102", 4, []),
        (7, "CSCI1310", 5, ["CSCI1103"]), (7, "PRA334", 5, []),
        (8, "PRA437", 8, []), (8, "IA1504", 8, []),
    ],
    "6B07114": [  # Robotics and Mechatronics
        (1, "CSCI1103", 6, []), (1, "MAT1245", 5, []), (1, "LAN1194", 5, []), (1, "HUM1141", 8, []),
        (1, "MATH1203", 5, []),
        (2, "CSCI1204", 6, ["CSCI1103"]), (2, "MAT1246", 5, ["MAT1245"]), (2, "HUM1101", 5, []),
        (2, "CSCI1102", 5, []), (2, "FUN1105", 5, []),
        (3, "MATH2111", 4, ["MAT1246"]), (3, "CEEN2101", 5, ["MAT1245", "FUN1105"]),
        (3, "CSCI2105", 5, ["CSCI1103", "CSCI1102"]), (3, "STAT2201", 5, ["CSCI1102"]),
        (3, "LAN1115", 5, []), (3, "PHE108", 4, []),
        (4, "MATH2206", 3, ["MAT1246"]), (4, "INFT1101", 5, []), (4, "RMEE1301", 5, ["CSCI1204", "CEEN2101"]),
        (4, "CEEN2215", 5, ["CEEN2101"]), (4, "HUM1203", 5, []),
        (5, "HUM1102", 5, []), (5, "CEEN3106", 5, ["MATH2111"]), (5, "RMEE1201", 5, []),
        (5, "RMEE1302", 5, ["CEEN2215", "RMEE1301"]), (5, "RMEE2202", 6, ["CEEN2101", "MATH2206"]),
        (6, "RMEE3215", 4, ["MATH1203", "CSCI1204"]), (6, "RMEE1303", 5, ["STAT2201", "CSCI1204"]),
        (6, "RMEE3213", 5, ["RMEE2202"]),
        (7, "RMEE1305", 5, ["RMEE2202", "RMEE1302"]), (7, "RMEE4119", 5, ["RMEE3213", "RMEE1302"]),
        (7, "PRA334", 5, []),
        (8, "RMEE1304", 4, ["RMEE2202"]), (8, "PRA437", 8, []), (8, "IA1504", 8, []),
    ],
    "6B07103": [  # Automation and Control
        (1, "CSCI1103", 6, []), (1, "MAT1245", 5, []), (1, "LAN1194", 5, []), (1, "HUM1141", 8, []),
        (1, "MATH1203", 5, []),
        (2, "CSCI1204", 6, ["CSCI1103"]), (2, "MAT1246", 5, ["MAT1245"]), (2, "HUM1101", 5, []),
        (2, "CSCI1102", 5, []), (2, "FUN1105", 5, []),
        (3, "MATH2111", 4, ["MAT1246"]), (3, "CEEN2101", 5, ["MAT1245", "FUN1105"]),
        (3, "CSCI2105", 5, ["CSCI1103", "CSCI1102"]), (3, "FUN1202", 5, ["FUN1105"]),
        (3, "LAN1115", 5, []), (3, "PHE108", 4, []), (3, "CEEN1201", 3, []),
        (4, "MATH2206", 3, ["MAT1246"]), (4, "CEEN2203", 4, ["CEEN2101"]), (4, "CEEN2102", 3, ["CEEN2101"]),
        (4, "CEEN2215", 5, ["CEEN2101"]), (4, "HUM1203", 5, []),
        (5, "HUM1102", 5, []), (5, "CEEN3106", 5, ["MATH2111"]), (5, "CSCI2106", 5, ["CSCI1103"]),
        (5, "STAT2201", 5, ["CSCI1102"]), (5, "CEEN2205", 5, ["CEEN2215"]),
        (6, "INFT1101", 5, []), (6, "CEEN3210", 5, ["CEEN3106"]), (6, "CEEN3107", 5, ["CEEN2205"]),
        (6, "INFT3105", 5, []),
        (7, "CEEN3313", 5, ["CEEN3210"]), (7, "PRA334", 5, []),
        (8, "CEEN1307", 5, ["CEEN3313"]), (8, "CEEN1308", 4, ["CSCI2105", "MAT1246"]),
        (8, "PRA437", 8, []), (8, "IA1504", 8, []),
    ],
}


def check():
    """Проверка данных: все курсы названы, пререквизиты есть в той же программе и стоят раньше."""
    for pcode, plan in PLANS.items():
        sem = {code: s for s, code, _cr, _pre in plan}
        assert len(sem) == len(plan), f"{pcode}: повтор кода"
        for s, code, cr, pre in plan:
            assert code in NAMES, f"{pcode}: нет названия {code}"
            for p in pre:
                assert p in sem, f"{pcode}: {code} требует {p}, которого нет в программе"
                assert sem[p] < s, f"{pcode}: {p} (сем. {sem[p]}) должен быть раньше {code} (сем. {s})"


def q(text):
    return "'" + text.replace("'", "''") + "'"


def to_sql():
    out = []
    out.append("INSERT INTO program (code, name_en, name_ru) VALUES")
    out.append(",\n".join(f"  ({q(c)}, {q(en)}, {q(ru)})" for c, en, ru in PROGRAMS))
    out.append("ON CONFLICT (code) DO NOTHING;\n")
    used = sorted({code for plan in PLANS.values() for _s, code, _c, _p in plan})
    out.append("INSERT INTO rup_course (code, name) VALUES")
    out.append(",\n".join(f"  ({q(c)}, {q(NAMES[c])})" for c in used))
    out.append("ON CONFLICT (code) DO NOTHING;\n")
    for pcode, plan in PLANS.items():
        out.append(f"-- {pcode}")
        out.append("INSERT INTO program_course (program_id, code, semester, credits)")
        out.append("SELECT p.program_id, v.code, v.sem, v.cr FROM program p, (VALUES")
        out.append(",\n".join(f"  ({q(code)}, {s}, {cr})" for s, code, cr, _p in plan))
        out.append(f") AS v(code, sem, cr) WHERE p.code = {q(pcode)}\nON CONFLICT DO NOTHING;")
        pre_rows = [(code, p) for _s, code, _c, pre in plan for p in pre]
        out.append("INSERT INTO program_prereq (program_id, code, prereq_code)")
        out.append("SELECT p.program_id, v.code, v.pre FROM program p, (VALUES")
        out.append(",\n".join(f"  ({q(c)}, {q(p)})" for c, p in pre_rows))
        out.append(f") AS v(code, pre) WHERE p.code = {q(pcode)}\nON CONFLICT DO NOTHING;\n")
    return "\n".join(out)


if __name__ == "__main__":
    check()
    print(to_sql())
