import asyncio
import json
import httpx
import redis
from aiogram import Bot, Dispatcher
from aiogram.filters import CommandStart, Command
from aiogram.types import Message, InlineKeyboardMarkup, InlineKeyboardButton

from auth import login_router
# from task_dialog import new_task_router
from handlers import task_router, tag_router

TOKEN = "8415004258:AAElu1qlAJyJ1aimQxLOzlL1bSbqcGqH7GI"

bot = Bot(token=TOKEN)
dp = Dispatcher()

redis_client = redis.Redis(host='redis', port=6379, decode_responses=True)

# dp.include_router(login_router)
dp.include_router(task_router)
dp.include_router(tag_router)
# dp.include_router(new_task_router)

from aiogram.filters import CommandStart
from aiogram.types import Message
import httpx, redis

@dp.message(CommandStart())
async def start(message: Message):
    chat_id = message.chat.id
    username = f"tg_{chat_id}"
    password = "super_secret_fixed"

    auth_data = {"username": username, "password": password, 'chat_id': chat_id}

    async with httpx.AsyncClient() as client:
        reg_res = await client.post("http://backend:8000/auth/register/", json=auth_data)

    if reg_res.status_code == 201:
        await message.answer("👋 Аккаунт создан, выполняем вход...")
    elif reg_res.status_code == 400:
        await message.answer("✅ Пользователь найден, выполняем вход...")
    else:
        await message.answer("⚠️ Ошибка при регистрации")
        return

    async with httpx.AsyncClient() as client:
        login_res = await client.post("http://backend:8000/auth/login/", json=auth_data)
        await message.answer(str(login_res))

    if login_res.status_code == 200:
        tokens = login_res.json()
        redis_client.hset(
            f"tokens:{message.from_user.id}",
            mapping={"access": tokens["access"], "refresh": tokens["refresh"]}
        )
        await message.answer("🎉 Авторизация успешна!")
    else:
        await message.answer("⚠️ Ошибка при входе")



# @dp.message(CommandStart())
# async def command_start_handler(message: Message) -> None:
#     redis_client.set(f"{message.chat.id}:chat_id", message.chat.id)
#
#     text = '''
#     /new_task — Создать новую задачу. Я попрошу вас ввести название, описание, теги и другую информацию.
#
#     /tasks — Показать список всех ваших текущих задач.
#
#     /tasks_by_tag <имя_тега> — Отфильтровать задачи по конкретному тегу.
#
#     /delete <номер_задачи>
#
#     /login — Авторизация
#
#     /logout — Выйти из аккаунта
#     '''
#     await message.answer(text)


async def main():
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
