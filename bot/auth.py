import json
import httpx
import redis
from aiogram import Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import StatesGroup, State
from aiogram.types import Message, ReplyKeyboardRemove
from aiogram.filters import Command

login_router = Router()
redis_client = redis.Redis(host="redis", port=6379, decode_responses=True)


class LoginForm(StatesGroup):
    username = State()
    password = State()


@login_router.message(Command("login"))
async def login(message: Message, state: FSMContext):
    await state.set_state(LoginForm.username)
    await state.update_data(chat_id=message.chat.id)
    await message.answer("Введите имя пользователя", reply_markup=ReplyKeyboardRemove())


@login_router.message(LoginForm.username)
async def save_username(message: Message, state: FSMContext):
    await state.update_data(username=message.text)
    await state.set_state(LoginForm.password)
    await message.answer("Введите пароль", reply_markup=ReplyKeyboardRemove())


@login_router.message(LoginForm.password)
async def save_password(message: Message, state: FSMContext):
    await state.update_data(password=message.text)
    auth_data = await state.get_data()

    async with httpx.AsyncClient() as client:
        register_res = await client.post(
            "http://backend:8000/auth/register/", json=auth_data
        )

    if register_res.status_code == 201:
        await message.answer("Пользователь зарегистрирован. Выполняем вход...")
    elif register_res.status_code == 400:
        await message.answer("Пользователь уже существует. Выполняем вход...")
    else:
        await message.answer("Ошибка при регистрации")
        return

    async with httpx.AsyncClient() as client:
        login_res = await client.post(
            "http://backend:8000/auth/login/", json=auth_data
        )

    if login_res.status_code == 200:
        tokens = login_res.json()
        access = tokens.get("access")
        refresh = tokens.get("refresh")

        if access and refresh:
            user_id = str(message.from_user.id)
            redis_client.hset(f"tokens:{user_id}", mapping={
                "access": access,
                "refresh": refresh
            })
            await message.answer("Успешный вход!")
        else:
            await message.answer("Не удалось получить токены")
    else:
        await message.answer("Неверные данные для входа")

    await state.clear()


@login_router.message(Command("logout"))
async def logout(message: Message):
    user_id = str(message.from_user.id)
    try:
        redis_client.delete(f'tokens:{user_id}', 'access', 'refresh')
        await message.answer('Вы успешно разлогинились')
    except Exception as e:
        await message.answer(str(e))
