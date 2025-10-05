import logging
from datetime import datetime, date
import calendar

import redis
import httpx
from aiogram import Router, F
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.filters import Command
from aiogram_dialog import (
    Dialog, DialogManager, Window, setup_dialogs, StartMode
)
from aiogram_dialog.widgets.input import TextInput
from aiogram_dialog.widgets.kbd import Button, Back, Cancel
from aiogram_dialog.widgets.text import Const
from aiogram.fsm.state import StatesGroup, State

# -------------------------------
# Настройка
# -------------------------------

new_task_router = Router()
redis_client = redis.Redis(host='redis', port=6379, decode_responses=True)


# -------------------------------
# FSM
# -------------------------------

class NewTaskSG(StatesGroup):
    title = State()
    description = State()
    remind_date = State()
    remind_time = State()
    status = State()
    tags = State()


# -------------------------------
# Логика шагов
# -------------------------------

async def on_title(message: Message, widget, manager: DialogManager, text: str):
    manager.dialog_data["title"] = text
    await manager.switch_to(NewTaskSG.description)


async def on_description(message: Message, widget, manager: DialogManager, text: str):
    manager.dialog_data["description"] = text
    await manager.switch_to(NewTaskSG.remind_date)


async def skip_description(c, b, m: DialogManager):
    m.dialog_data["description"] = None
    await m.switch_to(NewTaskSG.remind_date)


async def on_time(message: Message, widget, manager: DialogManager, text: str):
    try:
        valid_time = datetime.strptime(text, "%H:%M").time()
        remind_date = manager.dialog_data.get("remind_date")
        manager.dialog_data["remind_time"] = f"{remind_date}T{valid_time.strftime('%H:%M')}:00Z"
        await manager.switch_to(NewTaskSG.status)
    except ValueError:
        await message.answer("⏰ Неверный формат. Введите ЧЧ:ММ")


async def skip_time(c, b, m: DialogManager):
    m.dialog_data["remind_time"] = None
    await m.switch_to(NewTaskSG.status)


async def on_status(message: Message, widget, manager: DialogManager, text: str):
    manager.dialog_data["status"] = text
    await manager.switch_to(NewTaskSG.tags)


async def on_tags(message: Message, widget, manager: DialogManager, text: str):
    tags_list = [tag.strip() for tag in text.split(",")]
    manager.dialog_data["tags"] = tags_list
    await create_task(message, manager)


async def skip_tags(c, b, m: DialogManager):
    m.dialog_data["tags"] = []
    await create_task(m.event.message, m)


async def create_task(message: Message, manager: DialogManager):
    task_data = manager.dialog_data.copy()
    await message.answer("Создаю задачу...")
    url = "http://backend:8000"
    user_id = message.from_user.id
    access_token = redis_client.hget(f"tokens:{user_id}", "access")

    if not access_token:
        await message.answer("Вы не авторизованы. Используйте /login")
        await manager.done()
        return

    headers = {"Authorization": f"Bearer {access_token}"}
    try:
        async with httpx.AsyncClient() as client:
            res = await client.post(f"{url}/tasks/", headers=headers, json=task_data)
        if res.status_code == 201:
            await message.answer("✅ Задача успешно создана!")
        else:
            await message.answer(f"Ошибка при создании задачи: {res.status_code} {res.text}")
    except Exception as e:
        await message.answer(f"Ошибка HTTP: {e}")

    await manager.done()


# -------------------------------
# Календарь (без aiogram-calendar)
# -------------------------------

def build_calendar(year: int, month: int) -> InlineKeyboardMarkup:
    kb = []
    # Заголовок месяца
    kb.append([InlineKeyboardButton(f"{calendar.month_name[month]} {year}", callback_data="ignore")])
    # Дни недели
    kb.append([InlineKeyboardButton(day, callback_data="ignore") for day in ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"]])
    # Сетка дней
    month_calendar = calendar.monthcalendar(year, month)
    for week in month_calendar:
        row = []
        for day in week:
            if day == 0:
                row.append(InlineKeyboardButton(" ", callback_data="ignore"))
            else:
                row.append(InlineKeyboardButton(str(day), callback_data=f"day:{year}-{month:02d}-{day:02d}"))
        kb.append(row)
    # Добавим кнопки навигации по месяцам
    kb.append([
        InlineKeyboardButton("◀️", callback_data=f"prev_month:{year}-{month:02d}"),
        InlineKeyboardButton("▶️", callback_data=f"next_month:{year}-{month:02d}")
    ])
    return InlineKeyboardMarkup(inline_keyboard=kb)


async def on_calendar_click(callback: CallbackQuery, widget, manager: DialogManager, *args):
    # Эта функция будет обрабатывать колбэки от кнопок, в том числе и календаря
    if callback.data.startswith("day:"):
        _, date_str = callback.data.split(":")
        manager.dialog_data["remind_date"] = date_str
        await manager.switch_to(NewTaskSG.remind_time)
        await callback.message.edit_text(f"✅ Дата выбрана: {date_str}")
    elif callback.data.startswith("prev_month:"):
        _, current_date_str = callback.data.split(":")
        current_date = datetime.strptime(current_date_str, "%Y-%m").date()
        new_date = current_date.replace(day=1) - date.resolution
        await callback.message.edit_text(
            "📅 Выберите дату:",
            reply_markup=build_calendar(new_date.year, new_date.month)
        )
    elif callback.data.startswith("next_month:"):
        _, current_date_str = callback.data.split(":")
        current_date = datetime.strptime(current_date_str, "%Y-%m").date()
        if current_date.month == 12:
            new_date = current_date.replace(year=current_date.year + 1, month=1)
        else:
            new_date = current_date.replace(month=current_date.month + 1)
        await callback.message.edit_text(
            "📅 Выберите дату:",
            reply_markup=build_calendar(new_date.year, new_date.month)
        )


async def show_calendar_widget(c, widget, m: DialogManager):
    today = date.today()
    await c.message.edit_text("📅 Выберите дату:", reply_markup=build_calendar(today.year, today.month))


async def skip_date(c, b, m: DialogManager):
    m.dialog_data["remind_date"] = None
    await m.switch_to(NewTaskSG.remind_time)


# -------------------------------
# Окна
# -------------------------------

title_window = Window(
    Const("Введите название задачи:"),
    TextInput(id="title_input", on_success=on_title),
    Cancel(Const("❌ Отмена")),
    state=NewTaskSG.title,
)

description_window = Window(
    Const("Введите описание задачи (или нажмите Пропустить):"),
    TextInput(id="desc_input", on_success=on_description),
    Button(Const("⏭ Пропустить"), id="skip_desc", on_click=skip_description),
    Back(Const("⬅ Назад")),
    Cancel(Const("❌ Отмена")),
    state=NewTaskSG.description,
)

date_window = Window(
    Const("Выберите дату (или Пропустить):"),
    Button(
        Const("📅 Открыть календарь"),
        id="calendar_btn",
        on_click=show_calendar_widget
    ),
    Button(Const("⏭ Пропустить"), id="skip_date", on_click=skip_date),
    Back(Const("⬅ Назад")),
    Cancel(Const("❌ Отмена")),
    state=NewTaskSG.remind_date,
)

time_window = Window(
    Const("Введите время (чч:мм) или нажмите Пропустить:"),
    TextInput(id="time_input", on_success=on_time),
    Button(Const("⏭ Пропустить"), id="skip_time", on_click=skip_time),
    Back(Const("⬅ Назад")),
    Cancel(Const("❌ Отмена")),
    state=NewTaskSG.remind_time,
)

status_window = Window(
    Const("Введите статус (например, To Do):"),
    TextInput(id="status_input", on_success=on_status),
    Back(Const("⬅ Назад")),
    Cancel(Const("❌ Отмена")),
    state=NewTaskSG.status,
)

tags_window = Window(
    Const("Введите теги через запятую (или нажмите Пропустить):"),
    TextInput(id="tags_input", on_success=on_tags),
    Button(Const("⏭ Пропустить"), id="skip_tags", on_click=skip_tags),
    Back(Const("⬅ Назад")),
    Cancel(Const("❌ Отмена")),
    state=NewTaskSG.tags,
)

# -------------------------------
# Диалог
# -------------------------------

task_dialog = Dialog(
    title_window,
    description_window,
    date_window,
    time_window,
    status_window,
    tags_window,
)

new_task_router.include_router(task_dialog)
setup_dialogs(new_task_router)


# -------------------------------
# Команда запуска
# -------------------------------

@new_task_router.message(Command("new_task"))
async def start_task(message: Message, dialog_manager: DialogManager):
    await dialog_manager.start(NewTaskSG.title, mode=StartMode.RESET_STACK)
