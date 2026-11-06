import asyncio
import contextlib
import os
from datetime import datetime, date, timedelta

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    Message,
    ReplyKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardRemove,
)

import top_api as api


# ================= НАСТРОЙКИ =================
BOT_TOKEN = "8991205946:AAFbbmCtSS9CwX6WK9AxB5qit1LE8Ty0nG4"
# =============================================


if not BOT_TOKEN:
    raise RuntimeError("Не задан BOT_TOKEN. Укажи токен в переменной окружения BOT_TOKEN.")

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())


# ================= FSM =================
class Auth(StatesGroup):
    waiting_username = State()
    waiting_password = State()


# ================= ХРАНИЛИЩЕ СЕССИЙ =================
SESSIONS: dict[int, dict] = {}


def get_user_session(user_id: int):
    return SESSIONS.get(user_id)


def set_user_session(user_id: int, session, group_id=None, username=None, groups=None):
    SESSIONS[user_id] = {
        "session": session,
        "group_id": str(group_id) if group_id else None,
        "username": username,
        "groups": groups or [],
    }


def drop_user_session(user_id: int):
    SESSIONS.pop(user_id, None)


# ================= КЛАВИАТУРЫ =================
def main_keyboard() -> ReplyKeyboardMarkup:
    kb = [
        [KeyboardButton(text="📅 На сегодня"),      KeyboardButton(text="📅 На завтра")],
        [KeyboardButton(text="🗓 На неделю"),       KeyboardButton(text="🔔 Ближайшая пара")],
        [KeyboardButton(text="📊 Нагрузка"),        KeyboardButton(text="⏰ Домашки < 24ч")],
        [KeyboardButton(text="📚 Кол-во домашек"),  KeyboardButton(text="📖 Все домашки")],
        [KeyboardButton(text="📋 Мои группы"),      KeyboardButton(text="👤 Мой профиль")],
        [KeyboardButton(text="🚪 Выйти")],
    ]
    return ReplyKeyboardMarkup(
        keyboard=kb,
        resize_keyboard=True,
        input_field_placeholder="Выбери действие",
    )


def cancel_keyboard() -> ReplyKeyboardMarkup:
    kb = [[KeyboardButton(text="❌ Отмена")]]
    return ReplyKeyboardMarkup(keyboard=kb, resize_keyboard=True)


# ================= ОТМЕНА ВВОДА =================
@dp.message(Auth.waiting_username, F.text == "❌ Отмена")
@dp.message(Auth.waiting_password, F.text == "❌ Отмена")
async def cancel_auth(m: Message, state: FSMContext):
    await state.clear()
    await m.answer("Отменено. Чтобы начать заново — /start",
                   reply_markup=ReplyKeyboardRemove())


# ================= /start И АВТОРИЗАЦИЯ =================
@dp.message(Command("start"))
async def cmd_start(m: Message, state: FSMContext):
    await state.clear()
    if get_user_session(m.from_user.id):
        await m.answer("Ты уже вошёл. Выбирай действие:", reply_markup=main_keyboard())
        return

    await m.answer(
        "Привет! Давай авторизуемся в Top Academy.\n\nВведи логин:",
        reply_markup=cancel_keyboard(),
    )
    await state.set_state(Auth.waiting_username)


@dp.message(Auth.waiting_username)
async def process_username(m: Message, state: FSMContext):
    username = (m.text or "").strip()
    if not username:
        await m.answer("Пустой логин, попробуй ещё раз:")
        return
    await state.update_data(username=username)
    await m.answer(
        "Теперь введи пароль (сообщение с паролем я попробую удалить):",
        reply_markup=cancel_keyboard(),
    )
    await state.set_state(Auth.waiting_password)


@dp.message(Auth.waiting_password)
async def process_password(m: Message, state: FSMContext):
    password = (m.text or "").strip()

    with contextlib.suppress(Exception):
        await m.delete()

    data = await state.get_data()
    username = data.get("username")
    await state.clear()

    if not password:
        await m.answer("Пустой пароль. Начнём заново: /start",
                       reply_markup=ReplyKeyboardRemove())
        return

    await m.answer("Проверяю логин/пароль...")

    try:
        token = api.get_access_token(username, password)
        session = api.build_session(token)
    except Exception as e:
        await m.answer(
            f"❌ Не удалось войти: {e}\nПопробуй снова: /start",
            reply_markup=ReplyKeyboardRemove(),
        )
        return

    group_id = None
    groups = []
    try:
        group_id = api.get_current_group_id(session)
        groups = api.get_user_groups(session)
    except Exception:
        pass

    set_user_session(
        m.from_user.id, session,
        group_id=group_id,
        username=username,
        groups=groups,
    )

    tail = ""
    if group_id:
        tail = f"\ngroup_id: {group_id}"
        for g in groups:
            if str(g["id"]) == str(group_id):
                tail += f" ({g['name']})"
                break

    await m.answer(
        f"✅ Вошёл как {username}.{tail}\n\n"
        f"Найдено групп: {len(groups)}\n\n"
        "Выбирай действие кнопками ниже.",
        reply_markup=main_keyboard(),
    )


# ================= ПРОВЕРКА =================
def require_auth(m: Message):
    return get_user_session(m.from_user.id)


# ================= КОМАНДЫ =================
@dp.message(Command("menu"))
async def cmd_menu(m: Message):
    if not get_user_session(m.from_user.id):
        await m.answer("Сначала войди: /start")
        return
    await m.answer("Меню:", reply_markup=main_keyboard())


@dp.message(Command("today"))
async def cmd_today(m: Message):
    s = require_auth(m)
    if not s:
        await m.answer("Сначала войди: /start")
        return
    lessons = api.lessons_for_day(s["session"], date.today())
    if not lessons:
        await m.answer(f"На {date.today()} занятий нет.")
        return
    text = "\\n".join(api.format_lesson(l, i) for i, l in enumerate(lessons, 1))
    await m.answer(
        f"📅 РАСПИСАНИЕ НА СЕГОДНЯ\\n{date.today().strftime('%d.%m.%Y')}\\n\\n"
        f"{text}\\n\\n📚 Всего пар: {len(lessons)}"
    )


@dp.message(Command("tomorrow"))
async def cmd_tomorrow(m: Message):
    s = require_auth(m)
    if not s:
        await m.answer("Сначала войди: /start")
        return
    d = date.today() + timedelta(days=1)
    lessons = api.lessons_for_day(s["session"], d)
    if not lessons:
        await m.answer(f"На {d} занятий нет.")
        return
    text = "\\n".join(api.format_lesson(l, i) for i, l in enumerate(lessons, 1))
    await m.answer(
        f"📅 РАСПИСАНИЕ НА ЗАВТРА\\n{d.strftime('%d.%m.%Y')}\\n\\n"
        f"{text}\\n\\n📚 Всего пар: {len(lessons)}"
    )


@dp.message(Command("week"))
async def cmd_week(m: Message):
    s = require_auth(m)
    if not s:
        await m.answer("Сначала войди: /start")
        return
    lessons = api.lessons_for_week(s["session"])
    if not lessons:
        await m.answer("На эту неделю занятий нет.")
        return
    by_day = {}
    for l in lessons:
        d = api.field(l, "date", "date_lesson", "day", default="?")
        by_day.setdefault(d, []).append(l)
    lines = ["📅 Расписание на неделю:"]
    for d in sorted(by_day.keys()):
        lines.append(f"\n🗓 {d}:")
        for i, l in enumerate(by_day[d], 1):
            lines.append(api.format_lesson(l, i))
    await m.answer("\n".join(lines))


@dp.message(Command("next"))
async def cmd_next(m: Message):
    s = require_auth(m)
    if not s:
        await m.answer("Сначала войди: /start")
        return
    pair = api.find_next_lesson(s["session"])
    if not pair:
        await m.answer("Ближайших пар в ближайшие 14 дней нет.")
        return
    dt, l = pair
    mins = int((dt - datetime.now()).total_seconds() // 60)
    h, mm = divmod(mins, 60)
    await m.answer(
        f"🔔 Ближайшая пара:\n{api.format_lesson(l)}\n\n⏳ До начала: {h} ч {mm} мин"
    )


@dp.message(Command("load"))
async def cmd_load(m: Message):
    s = require_auth(m)
    if not s:
        await m.answer("Сначала войди: /start")
        return
    visits = api.get_visits(s["session"])
    subjects = api.student_load_by_subject(visits)
    if not subjects:
        await m.answer("Нет данных о посещениях.")
        return
    lines = ["📊 Нагрузка по предметам:"]
    total = 0
    for name, st in sorted(subjects.items()):
        total += st["total"]
        pct = round(st["visited"] / st["total"] * 100, 1) if st["total"] else 0
        lines.append(f"{name}: {st['visited']}/{st['total']} ({pct}%)")
    lines.append(f"\nВсего занятий: {total}")
    await m.answer("\n".join(lines))


@dp.message(Command("att"))
async def cmd_att(m: Message):
    s = require_auth(m)
    if not s:
        await m.answer("Сначала войди: /start")
        return
    parts = (m.text or "").split(maxsplit=1)
    if len(parts) < 2:
        await m.answer("Использование: /att <предмет>")
        return
    subject = parts[1].strip()
    visits = api.get_visits(s["session"])
    res = api.attendance_for_subject(visits, subject)
    if not res:
        await m.answer(f"По предмету '{subject}' ничего не найдено.")
        return
    await m.answer(
        f"📊 {res['subject']}: {res['visited']}/{res['total']} → {res['percent']}%"
    )


@dp.message(Command("count"))
async def cmd_count(m: Message):
    s = require_auth(m)
    if not s:
        await m.answer("Сначала войди: /start")
        return
    if not s["group_id"]:
        await m.answer("Не известен group_id. Выбери группу: /groups")
        return

    data = api.get_homework_count(s["session"], s["group_id"])

    labels = {
        0: "Просрочено",
        1: "Проверено",
        2: "На проверке",
        3: "Активные",
        4: "Все",
        5: "Удалено",
    }

    if not isinstance(data, list):
        await m.answer(f"📚 Ответ сервера: {data}")
        return

    counters = {}
    for item in data:
        t = item.get("counter_type")
        c = item.get("counter", 0)
        counters[t] = c

    lines = ["📚 Домашки по статусам:"]
    if 4 in counters:
        lines.append(f"  Всего: {counters[4]}")
    for t in (3, 2, 1, 0, 5):
        if t in counters:
            lines.append(f"  {labels[t]}: {counters[t]}")

    await m.answer("\n".join(lines))


@dp.message(Command("hw"))
async def cmd_hw(m: Message):
    s = require_auth(m)
    if not s:
        await m.answer("Сначала войди: /start")
        return
    if not s["group_id"]:
        await m.answer("Не известен group_id. Выбери группу: /groups")
        return

    soon = api.homework_with_deadlines(s["session"], s["group_id"], hours_before=72)
    if not soon:
        await m.answer("Нет домашек с дедлайном в ближайшие 72 ч.")
        return

    lines = [f"⏰ Домашки с дедлайном в ближайшие 72 ч ({len(soon)}):"]
    for dt, hw, dh in soon:
        subj = hw.get("name_spec") or "—"
        theme = hw.get("theme") or "—"
        teacher = hw.get("fio_teach") or ""

        if dh < 1:
            left = f"{int(dh * 60)} мин"
        elif dh < 24:
            left = f"{int(dh)} ч"
        else:
            left = f"{int(dh / 24)} дн"

        line = f"\n📌 {subj}"
        line += f"\n   {theme[:80]}"
        line += f"\n   до {dt.strftime('%Y-%m-%d')} — осталось {left}"
        if teacher:
            line += f"\n   {teacher}"
        lines.append(line)

    await m.answer("\n".join(lines))


@dp.message(Command("hw_all"))
async def cmd_hw_all(m: Message):
    s = require_auth(m)
    if not s:
        await m.answer("Сначала войди: /start")
        return
    if not s["group_id"]:
        await m.answer("Не известен group_id. Выбери группу: /groups")
        return

    items = api.all_homework(s["session"], s["group_id"], status=4)

    if not items:
        await m.answer("Домашек не найдено.")
        return

    lines = [f"📖 Все домашки ({len(items)}):"]
    for hw in items[:20]:
        subj = hw.get("name_spec") or "—"
        theme = hw.get("theme") or "—"
        dl = hw.get("completion_time") or "—"
        lines.append(f"\n📌 {subj}\n   {theme[:80]}\n   до {dl}")

    if len(items) > 20:
        lines.append(f"\n…и ещё {len(items) - 20}")

    await m.answer("\n".join(lines))


@dp.message(Command("whoami"))
async def cmd_whoami(m: Message):
    s = require_auth(m)
    if not s:
        await m.answer("Сначала войди: /start")
        return
    ui = api.get_user_info(s["session"])
    await m.answer(str(ui)[:3500])


@dp.message(Command("groups"))
async def cmd_groups(m: Message):
    s = require_auth(m)
    if not s:
        await m.answer("Сначала войди: /start")
        return

    try:
        groups = api.get_user_groups(s["session"])
        s["groups"] = groups
    except Exception as e:
        await m.answer(f"Ошибка при получении групп: {e}")
        return

    if not groups:
        await m.answer("Групп не найдено. Проверь /debug_groups.")
        return

    lines = ["📋 Твои группы:"]
    current = str(s.get("group_id"))
    for i, g in enumerate(groups, 1):
        mark = " ← текущая" if str(g["id"]) == current else ""
        primary = " (основная)" if g.get("is_primary") else ""
        lines.append(f"{i}. [{g['id']}] {g['name']}{primary}{mark}")
    lines.append("\nПереключить: /setgroup <номер>")
    await m.answer("\n".join(lines))


@dp.message(Command("setgroup"))
async def cmd_setgroup(m: Message):
    s = require_auth(m)
    if not s:
        await m.answer("Сначала войди: /start")
        return

    parts = (m.text or "").split(maxsplit=1)
    if len(parts) < 2:
        await m.answer("Использование: /setgroup <номер> (см. /groups)")
        return

    arg = parts[1].strip()
    groups = s.get("groups") or []
    if not groups:
        await m.answer("Список групп пуст. Сначала /groups")
        return

    chosen = None
    if arg.isdigit() and 1 <= int(arg) <= len(groups):
        chosen = groups[int(arg) - 1]
    else:
        chosen = next((g for g in groups if str(g["id"]) == arg), None)

    if not chosen:
        await m.answer("Не нашёл такую группу. Список: /groups")
        return

    s["group_id"] = str(chosen["id"])
    await m.answer(
        f"✅ Активная группа: [{chosen['id']}] {chosen['name']}\n\n"
        "Теперь /count, /hw и /hw_all будут считать по этой группе."
    )


@dp.message(Command("debug_groups"))
async def cmd_debug_groups(m: Message):
    s = require_auth(m)
    if not s:
        await m.answer("Сначала войди: /start")
        return
    info = api.debug_groups(s["session"])
    await m.answer(str(info)[:3900])


@dp.message(Command("logout"))
async def cmd_logout(m: Message, state: FSMContext):
    await state.clear()
    drop_user_session(m.from_user.id)
    await m.answer("Вышел. Чтобы войти заново — /start",
                   reply_markup=ReplyKeyboardRemove())


# ================= КНОПКИ =================
@dp.message(F.text == "📅 На сегодня")
async def btn_today(m: Message):
    await cmd_today(m)


@dp.message(F.text == "📅 На завтра")
async def btn_tomorrow(m: Message):
    await cmd_tomorrow(m)


@dp.message(F.text == "🗓 На неделю")
async def btn_week(m: Message):
    await cmd_week(m)


@dp.message(F.text == "🔔 Ближайшая пара")
async def btn_next(m: Message):
    await cmd_next(m)


@dp.message(F.text == "📊 Нагрузка")
async def btn_load(m: Message):
    await cmd_load(m)


@dp.message(F.text == "⏰ Домашки < 24ч")
async def btn_hw(m: Message):
    await cmd_hw(m)


@dp.message(F.text == "📚 Кол-во домашек")
async def btn_count(m: Message):
    await cmd_count(m)


@dp.message(F.text == "📖 Все домашки")
async def btn_hw_all(m: Message):
    await cmd_hw_all(m)


@dp.message(F.text == "📋 Мои группы")
async def btn_groups(m: Message):
    await cmd_groups(m)


@dp.message(F.text == "👤 Мой профиль")
async def btn_whoami(m: Message):
    await cmd_whoami(m)


@dp.message(F.text == "🚪 Выйти")
async def btn_logout(m: Message, state: FSMContext):
    await cmd_logout(m, state)


# ================= FALLBACK =================
@dp.message()
async def fallback(m: Message):
    if get_user_session(m.from_user.id):
        await m.answer(
            "Не понял. Используй кнопки ниже или команды /today, /week, /next, "
            "/load, /hw, /hw_all, /count, /groups, /whoami.",
            reply_markup=main_keyboard(),
        )
    else:
        await m.answer("Сначала войди: /start")


# ================= ЗАПУСК =================
async def main():
    me = await bot.get_me()
    print(f"Бот запущен: @{me.username}")
    try:
        await dp.start_polling(bot)
    except asyncio.CancelledError:
        pass
    finally:
        await bot.session.close()
        print("Бот остановлен.")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nОстановлено пользователем.")