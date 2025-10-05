from rest_framework import generics
from rest_framework.permissions import AllowAny

from api.models import TelegramUser


import uuid
from django.contrib.auth import get_user_model
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework_simplejwt.tokens import RefreshToken

from .serializers import RegisterSerializer


class RegisterView(generics.CreateAPIView):
    queryset = TelegramUser.objects.all()
    serializer_class = RegisterSerializer
    permission_classes = [AllowAny]
