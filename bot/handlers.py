import logging
from datetime import datetime

import httpx
import redis
from aiogram import Router, F
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import StatesGroup, State
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram_calendar import SimpleCalendar, SimpleCalendarCallback

task_router = Router()
redis_client = redis.Redis(host='redis', port=6379, decode_responses=True)


class NewTaskForm(StatesGroup):
    title = State()
    description = State()
    remind_date = State()
    remind_time = State()
    status = State()
    tags = State()
    finish = State()


class DeleteTaskForm(StatesGroup):
    task_id = State()


def task_inline_keyboard(task_id: str) -> InlineKeyboardMarkup:
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(
                text="✏️ Редактировать",
                callback_data=f"edit_task:{task_id}"
            ),
            InlineKeyboardButton(
                text="🗑 Удалить",
                callback_data=f"delete_task:{task_id}"
            ),
        ]
    ])
    return keyboard


def nav_inline_keyboard(skip=False, back=False) -> InlineKeyboardMarkup:
    keyboard = [[]]
    if back:
        keyboard[0].append(InlineKeyboardButton(text='Назад', callback_data='back'))
    if skip:
        keyboard[0].append(InlineKeyboardButton(text='Пропустить', callback_data='skip'))
    keyboard.append([InlineKeyboardButton(text='Закрыть', callback_data='exit')])
    return InlineKeyboardMarkup(inline_keyboard=keyboard)


STATE_MESSAGES = {
    NewTaskForm.title.state: "Введите название задачи",
    NewTaskForm.description.state: "Введите описание задачи",
    NewTaskForm.remind_date.state: "Выберите дату:",
    NewTaskForm.remind_time.state: "Теперь введите время (чч:мм):",
    NewTaskForm.status.state: "Введите статус (например, 'To Do')",
    NewTaskForm.tags.state: "Введите теги через запятую (например, 'work, urgent, project')",
}

STATE_MARKUPS = {
    NewTaskForm.title.state: nav_inline_keyboard(),
    NewTaskForm.description.state: nav_inline_keyboard(skip=True, back=True),
    NewTaskForm.remind_date.state: nav_inline_keyboard(skip=True, back=True),
    NewTaskForm.remind_time.state: nav_inline_keyboard(back=True),
    NewTaskForm.status.state: nav_inline_keyboard(skip=True, back=True),
    NewTaskForm.tags.state: nav_inline_keyboard(skip=True, back=True),
}

task_steps = [
    NewTaskForm.title.state,
    NewTaskForm.description.state,
    NewTaskForm.remind_date.state,
    NewTaskForm.remind_time.state,
    NewTaskForm.status.state,
    NewTaskForm.tags.state,
    NewTaskForm.finish.state,
]


async def send_state_message(callback: CallbackQuery, state: FSMContext, step_name: str):
    data = await state.get_data()
    mode = data.get('mode')

    if step_name == NewTaskForm.title.state and mode == 'edit':
        value = data.get(step_name.split(":")[-1])
        if value:
            await callback.message.answer(f'Текущее значение: {value}')

        await callback.message.answer(
            STATE_MESSAGES.get(step_name, "Неизвестное состояние"),
            reply_markup=nav_inline_keyboard(skip=True)
        )
    elif step_name == NewTaskForm.remind_date.state:
        if mode == 'edit':
            remind_time_str = data.get("remind_time")
            if remind_time_str:
                try:
                    dt = datetime.fromisoformat(remind_time_str)
                    remind_text = dt.strftime("%d.%m.%Y %H:%M")
                except Exception:
                    remind_text = remind_time_str
            else:
                remind_text = "не указано"
            await callback.message.answer(f'Текущее значение: {remind_text}')

        await callback.message.answer(
            "Теперь выберите дату или пропустите:",
            reply_markup=nav_inline_keyboard(skip=True, back=True)
        )
        await callback.message.answer(
            STATE_MESSAGES[NewTaskForm.remind_date.state],
            reply_markup=await SimpleCalendar().start_calendar()
        )
    elif step_name == NewTaskForm.finish.state:
        await approve_task(callback.message, state)
    else:
        if mode == 'edit':
            value = data.get(step_name.split(":")[-1])
            if value:
                await callback.message.answer(f'Текущее значение: {value}')

        await callback.message.answer(
            STATE_MESSAGES.get(step_name, "Неизвестное состояние"),
            reply_markup=STATE_MARKUPS.get(step_name)
        )

@task_router.callback_query(F.data == 'skip')
async def skip_step(callback: CallbackQuery, state: FSMContext):
    current = await state.get_state()
    idx = task_steps.index(current)

    if idx < len(task_steps) - 1:
        next_state = task_steps[idx + 1]
        if current == NewTaskForm.remind_date.state:
            next_state = NewTaskForm.status.state

        await state.set_state(next_state)
        await send_state_message(callback, state, next_state)
        await callback.answer()
    else:
        await callback.answer('Невозможно пропустить последний шаг')

@task_router.callback_query(F.data == 'back')
async def back_step(callback: CallbackQuery, state: FSMContext):
    current = await state.get_state()
    idx = task_steps.index(current)
    if idx > 0:
        prev_state = task_steps[idx - 1]
        await state.set_state(prev_state)

        await send_state_message(callback, state, prev_state)

        await callback.answer()
    else:
        await callback.answer('Невозможно вернуться назад с первого шага')


@task_router.callback_query(F.data == 'exit')
async def exit_step(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.answer('Вы вышли в главное меню')
    await callback.answer()


async def fetch_tasks(user_id: int):
    url = "http://backend:8000"
    access_token = redis_client.hget(f"tokens:{user_id}", "access")
    refresh_token = redis_client.hget(f"tokens:{user_id}", "refresh")

    if not refresh_token:
        return None, "Вы не авторизованы. Используйте /login"

    headers = {"Authorization": f"Bearer {access_token}"}
    async with httpx.AsyncClient() as client:
        res = await client.get(f"{url}/tasks/", headers=headers)

    if res.status_code == 401:  # access устарел
        async with httpx.AsyncClient() as client:
            new_res = await client.post(f"{url}/auth/refresh/", json={"refresh": refresh_token})
        if new_res.status_code == 200:
            access_token = new_res.json().get("access")
            redis_client.hset(f"tokens:{user_id}", "access", access_token)
            headers = {"Authorization": f"Bearer {access_token}"}
            async with httpx.AsyncClient() as client:
                res = await client.get(f"{url}/tasks/", headers=headers)
        else:
            return None, "Авторизуйтесь заново через /login"

    if res.status_code == 200:
        return res.json(), None
    return None, f"Ошибка {res.status_code}: {res.text}"


async def send_tasks(tasks, target):
    if not tasks:
        await target.answer("У вас нет задач") if isinstance(target, CallbackQuery) else await target.answer(
            "У вас нет задач")
        return

    for task in tasks:
        remind_time_str = task.get('remind_time')
        created_at = datetime.fromisoformat(task['created_at'])

        remind_text = "нет"
        if remind_time_str:
            remind_time = datetime.fromisoformat(remind_time_str)
            remind_text = remind_time.strftime("%d.%m.%Y %H:%M")

        text = (
            f"{task['title']}\n"
            f"{task['description']}\n"
            f"Теги: {', '.join(task.get('tags_read_only', [])) or 'нет'}\n"
            f"Статус: {task.get('status_read_only', 'нет')}\n"
            f"Напоминание: {remind_text}\n"
            f"Создано: {created_at.strftime('%d.%m.%Y %H:%M')}\n"
        )
        if isinstance(target, CallbackQuery):
            await target.message.answer(text, reply_markup=task_inline_keyboard(task['id']))
        else:
            await target.answer(text, reply_markup=task_inline_keyboard(task['id']))


@task_router.message(Command("tasks"))
async def get_tasks_cmd(message: Message):
    tasks, error = await fetch_tasks(message.from_user.id)
    if error:
        await message.answer(error)
    else:
        await send_tasks(tasks, message)


@task_router.callback_query(F.data == "get_tasks")
async def get_tasks_cb(callback: CallbackQuery):
    tasks, error = await fetch_tasks(callback.from_user.id)
    if error:
        await callback.message.answer(error)
    else:
        await send_tasks(tasks, callback)
    await callback.answer()


@task_router.callback_query(F.data.startswith('delete_task:'))
async def delete_task(callback: CallbackQuery):
    task_id = callback.data.split(':')[1]

    url = f"http://backend:8000/tasks/{task_id}/"
    access_token = redis_client.hget(f"tokens:{callback.from_user.id}", "access")
    headers = {"Authorization": f"Bearer {access_token}"}

    async with httpx.AsyncClient() as client:
        res = await client.delete(f"{url}", headers=headers)

    if res.status_code == 204:
        await callback.message.delete()
        await callback.answer(f"Задача удалена")
    else:
        await callback.answer("Ошибка при удалении")


@task_router.callback_query(F.data.startswith('edit_task:'))
async def edit_task(callback: CallbackQuery, state: FSMContext):
    task_id = callback.data.split(':')[1]
    url = f"http://backend:8000/tasks/{task_id}/"
    access_token = redis_client.hget(f"tokens:{callback.from_user.id}", "access")
    headers = {"Authorization": f"Bearer {access_token}"}

    async with httpx.AsyncClient() as client:
        res = await client.get(f"{url}", headers=headers)
    task = res.json()

    await state.update_data(
        id=task.get("id"),
        title=task.get("title"),
        description=task.get("description"),
        # remind_date=task.get("remind_date", "").split("T")[0] if task.get("remind_date") else None,
        remind_time=task.get("remind_time"),
        status=task.get("status_read_only"),
        tags=task.get("tags_read_only"),
        mode="edit"
    )

    await state.set_state(NewTaskForm.title)
    await send_state_message(callback, state, NewTaskForm.title.state)


async def is_edit(state: FSMContext):
    data = await state.get_data()
    return data.get('mode') == 'edit'


# async def handle_step(message: Message, state: FSMContext, field: str, next_state, prompt: str, skip=False, back=False):
#     data = await state.get_data()
#
#     # если редактируем и пользователь нажал "Пропустить"
#     if await is_edit(state) and message.text.lower() == "пропустить":
#         # оставляем старое значение
#         value = data.get(field)
#     else:
#         # иначе сохраняем новое
#         value = message.text.strip()
#     await state.update_data({field: value})
#
#     # переключаемся на следующий шаг
#     await state.set_state(next_state)
#     await message.answer(prompt, reply_markup=nav_inline_keyboard(skip=skip, back=back))

@task_router.message(Command("new_task"))
async def new_task(message: Message, state: FSMContext):
    await state.set_state(NewTaskForm.title)
    await message.answer("Введите название задачи", reply_markup=nav_inline_keyboard())


@task_router.message(NewTaskForm.title)
async def process_title(message: Message, state: FSMContext):
    await state.update_data(title=message.text)
    await state.set_state(NewTaskForm.description)

    data = await state.get_data()
    mode = data.get("mode")

    if mode == "edit":
        description = data.get("description", "не указано")
        await message.answer(
            f"Текущее описание: {description}",
        )
        await message.answer(
            "Введите новое описание",
            reply_markup=nav_inline_keyboard(skip=True, back=True)
        )
    else:
        await message.answer(
            "Введите описание задачи",
            reply_markup=nav_inline_keyboard(skip=True, back=True)
        )


@task_router.message(NewTaskForm.description)
async def process_description(message: Message, state: FSMContext):
    await state.update_data(description=message.text)
    await state.set_state(NewTaskForm.remind_date)

    data = await state.get_data()
    mode = data.get("mode")

    if mode == "edit":
        remind_time = data.get("remind_time")
        if remind_time:
            try:
                dt = datetime.fromisoformat(remind_time)
                remind_text = dt.strftime("%d.%m.%Y %H:%M")
            except Exception:
                remind_text = remind_time
        else:
            remind_text = "не указано"

        await message.answer(f"Текущее напоминание: {remind_text}")

    await message.answer(
        "Теперь выберите дату или пропустите:",
        reply_markup=nav_inline_keyboard(skip=True, back=True)
    )
    await message.answer("Выберите дату:", reply_markup=await SimpleCalendar().start_calendar())


@task_router.callback_query(SimpleCalendarCallback.filter(), NewTaskForm.remind_date)
async def process_date(callback_query: CallbackQuery, callback_data: SimpleCalendarCallback, state: FSMContext):
    selected, date = await SimpleCalendar().process_selection(callback_query, callback_data)
    if selected:
        format_date = date.strftime('%Y-%m-%d')
        await state.update_data(remind_date=format_date)
        await callback_query.message.answer(
            f"Дата выбрана: {format_date}\nТеперь введите время (чч:мм):",
            reply_markup=nav_inline_keyboard(back=True)
        )
        await state.set_state(NewTaskForm.remind_time)


@task_router.message(NewTaskForm.remind_time)
async def process_time(message: Message, state: FSMContext):
    user_input = message.text.strip()
    try:
        valid_time = datetime.strptime(user_input, "%H:%M").time()
    except ValueError:
        await message.answer("⏰ Неверный формат времени. Введите время в формате ЧЧ:ММ (например, 14:30)")
        return

    data = await state.get_data()
    remind_date = data.get('remind_date')
    remind_datetime = f"{remind_date}T{valid_time.strftime('%H:%M')}:00-09:00"
    await state.update_data(remind_time=remind_datetime)

    await state.set_state(NewTaskForm.status)

    mode = data.get("mode")
    if mode == "edit":
        status = data.get("status", "не указан")
        await message.answer(f"Текущий статус: {status}")

    await message.answer("Введите статус (например, 'To Do')", reply_markup=nav_inline_keyboard(skip=True, back=True))


@task_router.message(NewTaskForm.status)
async def process_status(message: Message, state: FSMContext):
    await state.update_data(status=message.text)
    await state.set_state(NewTaskForm.tags)

    data = await state.get_data()
    mode = data.get("mode")

    if mode == "edit":
        tags = ", ".join(data.get("tags", [])) or "нет"
        await message.answer(f"Текущие теги: {tags}")

    await message.answer(
        "Введите теги через запятую (например, 'work, urgent, project')",
        reply_markup=nav_inline_keyboard(skip=True, back=True)
    )


@task_router.message(NewTaskForm.tags)
async def process_tags(message: Message, state: FSMContext):
    tags_list = [tag.strip() for tag in message.text.split(",")]
    await state.update_data(tags=tags_list)
    await state.set_state(NewTaskForm.finish)
    await approve_task(message, state)


def confirm_task_keyboard(mode: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ Сохранить", callback_data=f"save_task:{mode}"),
                InlineKeyboardButton(text="❌ Отменить", callback_data="cancel_task"),
            ]
        ]
    )


@task_router.message(NewTaskForm.finish)
async def approve_task(message: Message, state: FSMContext):
    task_data = await state.get_data()

    remind_time_str = task_data.get("remind_time")
    if remind_time_str:
        try:
            remind_time = datetime.fromisoformat(remind_time_str)
            remind_text = remind_time.strftime("%d.%m.%Y %H:%M")
        except Exception:
            remind_text = "не указано"
    else:
        remind_text = "не указано"

    text = (
        f"📌 *Ваша задача выглядит так:*\n\n"
        f"**Название:** {task_data.get('title', '')}\n"
        f"**Описание:** {task_data.get('description', '')}\n"
        f"**Статус:** {task_data.get('status', 'не указан')}\n"
        f"**Теги:** {', '.join(task_data.get('tags', [])) or 'нет'}\n"
        f"**Напоминание:** {remind_text}\n\n"
        "Сохранить задачу?"
    )

    mode = "edit" if task_data.get("mode") == "edit" else "create"
    await message.answer(text, reply_markup=confirm_task_keyboard(mode), parse_mode="Markdown")


@task_router.callback_query(F.data.startswith("save_task:"))
async def save_task(callback: CallbackQuery, state: FSMContext):
    mode = callback.data.split(":")[1]
    task_data = await state.get_data()

    url = "http://backend:8000"
    user_id = callback.from_user.id
    access_token = redis_client.hget(f"tokens:{user_id}", "access")
    refresh_token = redis_client.hget(f"tokens:{user_id}", "refresh")

    if not access_token and refresh_token:
        async with httpx.AsyncClient() as client:
            new_res = await client.post(f"{url}/auth/refresh/", json={"refresh": refresh_token})
        if new_res.status_code == 200:
            access_token = new_res.json().get("access")
            redis_client.hset(f"tokens:{user_id}", "access", access_token)

    if not access_token:
        await callback.message.answer("Вы не авторизованы. Используйте /login")
        await state.clear()
        return

    headers = {"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"}

    payload = {
        "title": task_data.get("title"),
        "description": task_data.get("description"),
        "status": task_data.get("status") or "Без статуса",
        "tags": task_data.get("tags") or [],
    }

    remind_time = task_data.get("remind_time")
    if remind_time:
        payload["remind_time"] = remind_time

    try:
        async with httpx.AsyncClient() as client:
            if mode == "create":
                res = await client.post(f"{url}/tasks/", headers=headers, json=payload)
            else:
                task_id = task_data.get("id")
                res = await client.patch(f"{url}/tasks/{task_id}/", headers=headers, json=payload)

        if res.status_code in (200, 201):
            await callback.message.answer("✅ Задача сохранена!")
        else:
            await callback.message.answer(f"❌ Ошибка: {res.status_code} - {res.text}")

    except Exception as e:
        await callback.message.answer(f"Ошибка при сохранении: {e}")

    await state.clear()
    await callback.answer()


@task_router.callback_query(F.data == "cancel_task")
async def cancel_task(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.answer("❌ Создание задачи отменено")
    await callback.answer()


tag_router = Router()


class TagForm(StatesGroup):
    name = State()


async def fetch_tags(user_id: int):
    """Получить список тегов пользователя с автообновлением access токена."""
    url = "http://backend:8000"
    access_token = redis_client.hget(f"tokens:{user_id}", "access")
    refresh_token = redis_client.hget(f"tokens:{user_id}", "refresh")

    if not refresh_token:
        return None, "Вы не авторизованы. Используйте /login"

    headers = {"Authorization": f"Bearer {access_token}"}
    async with httpx.AsyncClient() as client:
        res = await client.get(f"{url}/tags/", headers=headers)

    if res.status_code == 401:  # access устарел
        async with httpx.AsyncClient() as client:
            new_res = await client.post(f"{url}/auth/refresh/", json={"refresh": refresh_token})
        if new_res.status_code == 200:
            access_token = new_res.json().get("access")
            redis_client.hset(f"tokens:{user_id}", "access", access_token)
            headers = {"Authorization": f"Bearer {access_token}"}
            async with httpx.AsyncClient() as client:
                res = await client.get(f"{url}/tags/", headers=headers)
        else:
            return None, "Авторизуйтесь заново через /login"

    if res.status_code == 200:
        return res.json(), None
    return None, f"Ошибка {res.status_code}: {res.text}"


def tags_inline_keyboard(tags: list[dict]) -> InlineKeyboardMarkup:
    """Inline-клавиатура с тегами для редактирования и удаления."""
    keyboard = []
    for tag in tags:
        keyboard.append([
            InlineKeyboardButton(text=tag["name"], callback_data=f"edit_tag:{tag['id']}"),
            InlineKeyboardButton(text="🗑", callback_data=f"delete_tag:{tag['id']}")
        ])
    return InlineKeyboardMarkup(inline_keyboard=keyboard)


@tag_router.message(Command("new_category"))
async def new_category_start(message: Message, state: FSMContext):
    await state.set_state(TagForm.name)
    await message.answer("Введите название новой категории (тега):")


@tag_router.message(TagForm.name)
async def create_category(message: Message, state: FSMContext):
    name = message.text.strip()
    await state.clear()
    user_id = message.from_user.id
    url = "http://backend:8000/tags/"
    access_token = redis_client.hget(f"tokens:{user_id}", "access")
    headers = {"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"}

    async with httpx.AsyncClient() as client:
        res = await client.post(url, headers=headers, json={"name": name})

    if res.status_code in (200, 201):
        await message.answer(f"✅ Категория '{name}' создана")
    else:
        await message.answer(f"❌ Ошибка при создании категории: {res.status_code} - {res.text}")


@tag_router.message(Command("tags"))
async def list_tags(message: Message):
    user_id = message.from_user.id
    tags, error = await fetch_tags(user_id)

    if error:
        await message.answer(error)
        return

    if not tags:
        await message.answer("У вас пока нет категорий")
        return

    for tag in tags:
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [
                InlineKeyboardButton(text="✏️ Редактировать", callback_data=f"edit_tag:{tag['id']}"),
                InlineKeyboardButton(text="🗑 Удалить", callback_data=f"delete_tag:{tag['id']}")
            ]
        ])
        await message.answer(f"🏷 {tag['name']}", reply_markup=kb)


@task_router.message(Command("search_tags"))
async def show_categories(message: Message):
    tags, error = await fetch_tags(message.from_user.id)
    if error:
        await message.answer(error)
        return
    if not tags:
        await message.answer("У вас пока нет категорий (тегов)")
    else:
        tag_names = [tag["name"] for tag in tags]
        await message.answer("Ваши категории:", reply_markup=categories_keyboard(tag_names))


def categories_keyboard(tags: list[str]) -> InlineKeyboardMarkup:
    keyboard = []
    for tag in tags:
        keyboard.append([
            InlineKeyboardButton(text=tag, callback_data=f"category:{tag}")
        ])
    return InlineKeyboardMarkup(inline_keyboard=keyboard)


@task_router.callback_query(F.data.startswith("category:"))
async def filter_by_category(callback: CallbackQuery):
    tag = callback.data.split(":")[1]

    url = "http://backend:8000"
    user_id = callback.from_user.id
    access_token = redis_client.hget(f"tokens:{user_id}", "access")
    headers = {"Authorization": f"Bearer {access_token}"}

    async with httpx.AsyncClient() as client:
        res = await client.get(f"{url}/tasks/?tag={tag}", headers=headers)

    if res.status_code == 200:
        tasks = res.json()
        if not tasks:
            await callback.message.answer(f"❌ Нет задач с категорией '{tag}'")
        else:
            await send_tasks(tasks, callback)
    else:
        await callback.message.answer(f"Ошибка {res.status_code}: {res.text}")

    await callback.answer()


@tag_router.callback_query(F.data.startswith("edit_tag:"))
async def edit_tag(callback: CallbackQuery, state: FSMContext):
    tag_id = callback.data.split(":")[1]
    await state.update_data(edit_tag_id=tag_id)
    await state.set_state(TagForm.name)
    await callback.message.answer("✏️ Введите новое название для категории")
    await callback.answer()


@tag_router.message(TagForm.name)
async def update_category_name(message: Message, state: FSMContext):
    data = await state.get_data()
    tag_id = data.get("edit_tag_id")
    new_name = message.text.strip()

    if not tag_id:
        await message.answer("❌ Ошибка: не удалось найти редактируемую категорию")
        await state.clear()
        return

    user_id = message.from_user.id
    url = f"http://backend:8000/tags/{tag_id}/"
    access_token = redis_client.hget(f"tokens:{user_id}", "access")
    headers = {"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"}

    async with httpx.AsyncClient() as client:
        res = await client.patch(url, headers=headers, json={"name": new_name})

    if res.status_code == 200:
        await message.answer(f"✅ Категория обновлена на '{new_name}'")
    else:
        await message.answer(f"❌ Ошибка при обновлении категории: {res.status_code} - {res.text}")

    await state.clear()


@tag_router.callback_query(F.data.startswith("delete_tag:"))
async def delete_tag(callback: CallbackQuery):
    tag_id = callback.data.split(":")[1]
    user_id = callback.from_user.id

    url = f"http://backend:8000/tags/{tag_id}/"
    access_token = redis_client.hget(f"tokens:{user_id}", "access")
    headers = {"Authorization": f"Bearer {access_token}"}

    async with httpx.AsyncClient() as client:
        res = await client.delete(url, headers=headers)

    if res.status_code == 204:
        await callback.message.edit_text("✅ Категория удалена")
    else:
        await callback.message.answer(f"❌ Ошибка при удалении: {res.status_code} - {res.text}")

    await callback.answer()
