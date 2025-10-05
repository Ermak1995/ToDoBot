from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated

from .models import Task, Tag, Status
from .serializers import TaskSerializer, TagSerializer, StatusSerializer


class TaskViewSet(viewsets.ModelViewSet):
    queryset = Task.objects.all()
    serializer_class = TaskSerializer
    permission_classes = [IsAuthenticated]
    lookup_field = "id"

    def get_queryset(self):
        qs = self.request.user.tasks.all().order_by("updated_at")

        tag = self.request.query_params.get("tag")
        status = self.request.query_params.get("status")

        if tag:
            qs = qs.filter(tags__name=tag)
        if status:
            qs = qs.filter(status__name=status)

        return qs.distinct()

    def perform_create(self, serializer):
        serializer.save(creator=self.request.user)

class TagViewSet(viewsets.ModelViewSet):
    queryset = Tag.objects.all()
    serializer_class = TagSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return Tag.objects.filter(creator=self.request.user)

    def perform_create(self, serializer):
        serializer.save(creator=self.request.user)

class StatusViewSet(viewsets.ModelViewSet):
    queryset = Status.objects.all()
    serializer_class = StatusSerializer
    permission_classes = [IsAuthenticated]

    def perform_create(self, serializer):
        serializer.save(creator=self.request.user)