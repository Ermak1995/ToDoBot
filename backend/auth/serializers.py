import uuid

from rest_framework import serializers
from django.contrib.auth.models import User

from api.models import TelegramUser

# class TelegramRegisterSerializer(serializers.ModelSerializer):
#     class Meta:
#         model = TelegramUser
#         fields = ["chat_id"]
#
#     def create(self, validated_data):
#         chat_id = validated_data["chat_id"]
#         username = f"tg_{chat_id}"
#         password = uuid.uuid4().hex
#
#         user, created = User.objects.get_or_create(chat_id=chat_id, defaults={
#             "username": username
#         })
#
#         if created:
#             user.set_password(password)
#             user.save()
#             user.generated_password = password
#         return user

class RegisterSerializer(serializers.ModelSerializer):
    class Meta:
        model = TelegramUser
        fields = ("username", "password", 'chat_id')
        extra_kwargs = {"password": {"write_only": True}}

    def create(self, validated_data):
        user = TelegramUser.objects.create_user(
            username=validated_data["username"],
            password=validated_data["password"],
            chat_id=validated_data["chat_id"]
        )
        return user
