import hashlib
from datetime import datetime

from django.contrib.auth.models import AbstractUser
from django.db import models


def generate_id_by_user(user_id: str) -> str:
    now = datetime.now().strftime("%Y%m%d%H%M%S%f")
    return f'{user_id}-{now}'


class TelegramUser(AbstractUser):
    chat_id = models.BigIntegerField()

    def __str__(self):
        return self.username


class Task(models.Model):
    id = models.CharField(primary_key=True)
    title = models.CharField(max_length=255)
    description = models.TextField(null=True)
    tags = models.ManyToManyField('Tag', related_name='tasks')
    status = models.ForeignKey('Status', on_delete=models.CASCADE)
    creator = models.ForeignKey(TelegramUser, related_name='tasks', on_delete=models.CASCADE)
    remind_time = models.DateTimeField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        if not self.id:
            self.id = generate_id_by_user(self.creator.chat_id)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.title


class Status(models.Model):
    name = models.CharField(max_length=255)
    creator = models.ForeignKey(TelegramUser, on_delete=models.CASCADE, related_name="status")

    def __str__(self):
        return self.name


class Tag(models.Model):
    name = models.CharField(max_length=255)
    creator = models.ForeignKey(TelegramUser, on_delete=models.CASCADE, related_name="tags")

    def __str__(self):
        return self.name
