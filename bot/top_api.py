import requests
import json
from datetime import datetime, timedelta, date


API_BASE = "https://msapi.top-academy.ru/api/v2"


# ============================================================
#                   АВТОРИЗАЦИЯ
# ============================================================

def get_access_token(username, password):
    url = f"{API_BASE}/auth/login"
    headers = {
        "accept": "application/json, text/plain, */*",
        "accept-language": "ru_RU, ru",
        "content-type": "application/json",
        "origin": "https://journal.top-academy.ru",
        "referer": "https://journal.top-academy.ru/",
        "user-agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
    }
    payload = {
        "application_key": "6a56a5df2667e65aab73ce76d1dd737f7d1faef9c52e8b8c55ac75f565d8e8a6",
        "id_city": None,
        "password": password,
        "username": username
    }
    r = requests.post(url, headers=headers, json=payload)
    if r.status_code != 200:
        raise Exception(f"Ошибка авторизации: {r.status_code} - {r.text}")
    data = r.json()
    token = data.get("token") or data.get("access_token")
    if not token:
        raise Exception(f"Не удалось найти токен в ответе: {data}")
    return token


def build_session(token):
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "ru_RU, ru",
        "user-agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/144.0.0.0 YaBrowser/26.3.0.0 Safari/537.36"
        ),
        "Origin": "https://journal.top-academy.ru",
        "Referer": "https://journal.top-academy.ru/"
    }
    s = requests.Session()
    s.headers.update(headers)
    return s


# ============================================================
#                   БАЗОВЫЙ GET
# ============================================================

def api_get(session, path, params=None, quiet=False):
    if not path.startswith("/"):
        path = "/" + path
    url = f"{API_BASE}{path}"
    try:
        r = session.get(url, params=params, timeout=20)
    except Exception as e:
        if not quiet:
            print(f"[!] Сетевая ошибка {path}: {e}")
        return None
    if r.status_code != 200:
        if not quiet:
            print(f"[!] {path} -> HTTP {r.status_code}")
        return None
    try:
        return r.json()
    except Exception:
        return None


# ============================================================
#                   УТИЛИТЫ
# ============================================================

def field(obj, *names, default=None):
    if not isinstance(obj, dict):
        return default
    for n in names:
        if n in obj and obj[n] is not None and obj[n] != "":
            return obj[n]
    return default


def extract_list(data, *keys):
    if data is None:
        return []
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for k in keys:
            v = data.get(k)
            if isinstance(v, list):
                return v
        for v in data.values():
            if isinstance(v, list):
                return v
    return []


# ============================================================
#                   USER-INFO / ГРУППЫ
# ============================================================

def get_user_info(session):
    return api_get(session, "/settings/user-info")


def get_current_group_id(session):
    ui = get_user_info(session) or {}
    return field(ui, "current_group_id", "group_id", "id_group")


def get_user_groups(session):
    ui = get_user_info(session) or {}
    raw_groups = ui.get("groups") or []

    result = []
    for g in raw_groups:
        gid = field(g, "id", "group_id")
        if gid is None:
            continue
        result.append({
            "id": gid,
            "name": field(g, "name", "group_name", "title", default=""),
            "is_primary": bool(field(g, "is_primary", default=False)),
            "raw": g,
        })

    if result:
        return result

    data = api_get(session, "/group-specs", {"include_planned": 1}, quiet=True)
    if not data:
        return []

    items = extract_list(data, "groups", "specs", "data", "items", "result", "list")
    for g in items:
        gid = field(g, "id", "group_id", "spec_id")
        if gid is None:
            continue
        result.append({
            "id": gid,
            "name": field(g, "name", "group_name", "spec_name", "title", default=""),
            "is_primary": bool(field(g, "is_primary", default=False)),
            "raw": g,
        })
    return result


def debug_groups(session):
    ui = get_user_info(session) or {}
    specs = api_get(session, "/group-specs", {"include_planned": 1}, quiet=True)
    return {
        "user_info_keys": sorted(ui.keys()) if isinstance(ui, dict) else None,
        "has_groups_key": "groups" in ui if isinstance(ui, dict) else False,
        "groups_from_user_info": ui.get("groups") if isinstance(ui, dict) else None,
        "current_group_id": ui.get("current_group_id") if isinstance(ui, dict) else None,
        "group_name": ui.get("group_name") if isinstance(ui, dict) else None,
        "group_specs_type": type(specs).__name__ if specs is not None else None,
        "group_specs": specs,
    }


# ============================================================
#                   РАСПИСАНИЕ
# ============================================================

def get_schedule_month(session, any_date_in_month):
    d = any_date_in_month.isoformat() if hasattr(any_date_in_month, "isoformat") else str(any_date_in_month)
    return api_get(session, "/schedule/operations/get-month", {"date_filter": d})


def get_schedule_by_date(session, when):
    d = when.isoformat() if hasattr(when, "isoformat") else str(when)
    return api_get(session, "/schedule/operations/get-by-date", {"date_filter": d})


def _lessons_of(data):
    return extract_list(
        data,
        "lessons", "schedule", "data", "items", "days", "result",
        "days_lessons", "lessons_list"
    )


def _display_value(value):
    """Преобразует простые и вложенные значения API в читаемый текст."""
    if value is None or value == "":
        return ""
    if isinstance(value, dict):
        return str(field(value, "name", "title", "fio", "full_name", "value", default=""))
    if isinstance(value, list):
        parts = [_display_value(x) for x in value]
        return ", ".join(x for x in parts if x)
    return str(value)


def _short_time(value):
    if value is None or value == "":
        return ""
    value = str(value)
    # API может вернуть как HH:MM, так и дату-время ISO.
    if "T" in value:
        value = value.split("T", 1)[1]
    return value[:5]


def format_lesson(lesson, number=None):
    """Красивый многострочный вывод одной пары (без HTML-разметки)."""
    subj = _display_value(field(
        lesson, "subject_name", "spec_name", "subject", "name",
        "discipline_name", "lesson_name", default="Предмет не указан"
    )) or "Предмет не указан"

    ts = _short_time(field(
        lesson, "started_at", "time_start", "start_time", "begin_time",
        "date_start", "start", default=""
    ))
    te = _short_time(field(
        lesson, "finished_at", "time_end", "end_time", "finish_time",
        "date_end", "end", default=""
    ))
    time_text = f"{ts or '??:??'} – {te or '??:??'}"

    teacher = _display_value(field(
        lesson, "teacher_name", "fio_teach", "prepod", "teacher",
        "teachers", "teacher_fio", default=""
    ))
    room = _display_value(field(
        lesson, "room_name", "auditory_name", "room", "cabinet",
        "classroom", "auditory", default=""
    ))
    pair_no = field(lesson, "lesson", "lesson_number", "number", "num")
    label_no = pair_no if pair_no not in (None, "") else number
    title = f"{label_no}. {subj}" if label_no else subj

    lines = [
        "━━━━━━━━━━━━━━━━━━",
        f"📘 {title}",
        f"🕒 {time_text}",
        f"👨‍🏫 Преподаватель: {teacher or 'не указан'}",
        f"🚪 Кабинет: {room or 'не указан'}",
    ]
    return "\\n".join(lines)


def _lesson_sort_key(lesson):
    raw = field(lesson, "started_at", "time_start", "start_time", "begin_time", default="99:99")
    return _short_time(raw) or "99:99"


def lessons_for_day(session, when=None):
    when = when or date.today()
    data = get_schedule_by_date(session, when)
    return _lessons_of(data)


def lessons_for_week(session, start=None):
    start = start or date.today()
    start = start - timedelta(days=start.weekday())
    end = start + timedelta(days=6)

    data = get_schedule_month(session, start)
    lessons = _lessons_of(data)

    result = []
    for l in lessons:
        d = field(l, "date", "date_lesson", "day", default="")
        if not d:
            continue
        try:
            ld = datetime.strptime(str(d)[:10], "%Y-%m-%d").date()
        except Exception:
            continue
        if start <= ld <= end:
            result.append(l)
    return result


def find_next_lesson(session, days_ahead=14):
    today = date.today()
    data = get_schedule_month(session, today)
    lessons = _lessons_of(data)
    if not lessons:
        return None

    now = datetime.now()
    limit = today + timedelta(days=days_ahead)
    upcoming = []
    for l in lessons:
        d = field(l, "date", "date_lesson", "day")
        ts = field(l, "started_at", "time_start", "start_time", "begin_time")
        if not d or not ts:
            continue
        try:
            dt = datetime.strptime(f"{str(d)[:10]} {ts[:5]}", "%Y-%m-%d %H:%M")
        except Exception:
            continue
        if now <= dt <= datetime.combine(limit, datetime.max.time()):
            upcoming.append((dt, l))
    if not upcoming:
        return None
    upcoming.sort(key=lambda x: x[0])
    return upcoming[0]


# ============================================================
#                   ДОМАШКИ
# ============================================================

def get_homework_count(session, group_id, hw_type=0):
    return api_get(session, "/count/homework", {"type": hw_type, "group_id": group_id})


def get_homework_list(session, group_id, page=1, status=0, hw_type=0):
    """
    Точный эндпоинт: /list?page=1&status=&type=&group_id=
    """
    return api_get(session, "/list", {
        "page": page,
        "status": status,
        "type": hw_type,
        "group_id": group_id,
    })


def homework_with_deadlines(session, group_id, hours_before=72):
    """
    Возвращает список домашек с дедлайном в пределах N часов.
    Элемент: (deadline_datetime, hw_dict, hours_left)
    Проходит по статусам 3 (активные), 2 (на проверке), 0 (новые).
    """
    now = datetime.now()
    soon = []

    for status in (3, 2, 0):
        data = get_homework_list(session, group_id, status=status)
        items = extract_list(data, "homework", "items", "data", "tasks", "result")

        for hw in items:
            deadline_str = hw.get("completion_time") or hw.get("overdue_time")
            if not deadline_str:
                continue
            try:
                dt = datetime.strptime(str(deadline_str)[:10], "%Y-%m-%d").replace(
                    hour=23, minute=59
                )
            except Exception:
                continue

            delta_h = (dt - now).total_seconds() / 3600
            if 0 <= delta_h <= hours_before:
                soon.append((dt, hw, delta_h))

    # убираем дубликаты по id
    seen = set()
    unique = []
    for dt, hw, dh in soon:
        hwid = hw.get("id")
        if hwid in seen:
            continue
        seen.add(hwid)
        unique.append((dt, hw, dh))

    unique.sort(key=lambda x: x[0])
    return unique


def all_homework(session, group_id, status=4):
    """
    Все домашки (status=4 — «Все»).
    Возвращает список элементов из API.
    """
    data = get_homework_list(session, group_id, status=status)
    return extract_list(data, "items", "data", "result", "homework", "tasks")


# ============================================================
#                   ПОСЕЩАЕМОСТЬ / НАГРУЗКА
# ============================================================

def get_visits(session):
    return api_get(session, "/progress/operations/student-visits") or []


def student_load_by_subject(json_data):
    subjects = {}
    for l in json_data:
        name = l.get("spec_name") or "—"
        subjects.setdefault(name, {"total": 0, "visited": 0})
        subjects[name]["total"] += 1
        if l.get("status_was"):
            subjects[name]["visited"] += 1
    return subjects


def attendance_for_subject(json_data, subject_name):
    q = subject_name.lower()
    lessons = [l for l in json_data if q in (l.get("spec_name") or "").lower()]
    if not lessons:
        return None
    all_count = len(lessons)
    visit_count = sum(1 for l in lessons if l.get("status_was"))
    return {
        "subject": subject_name,
        "total": all_count,
        "visited": visit_count,
        "percent": round(visit_count / all_count * 100, 1) if all_count else 0,
    }