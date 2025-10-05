import asyncio
import os
from aiogram import Bot
from celery import Celery, shared_task


os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings")

app = Celery("backend")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()


@shared_task
def send_reminder(title, chat_id):
    bot = Bot(token='8415004258:AAElu1qlAJyJ1aimQxLOzlL1bSbqcGqH7GI')
    text = f'Напоминание: {title}'
    asyncio.run(bot.send_message(chat_id, text))
