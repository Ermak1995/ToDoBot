import redis
from rest_framework import serializers

from .models import Task, Tag, Status
from backend.celery import send_reminder


class TagSerializer(serializers.ModelSerializer):
    class Meta:
        model = Tag
        fields = '__all__'
        read_only_fields = ["creator"]

    def update(self, instance, validated_data):
        instance.name = validated_data.get("name", instance.name)
        instance.save()
        return instance


class StatusSerializer(serializers.ModelSerializer):
    class Meta:
        model = Status
        fields = '__all__'
        read_only_fields = ["creator"]


class TaskSerializer(serializers.ModelSerializer):
    tags = serializers.ListField(
        child=serializers.CharField(), write_only=True
    )
    status = serializers.CharField(write_only=True)

    tags_read_only = serializers.StringRelatedField(source="tags", many=True, read_only=True)
    status_read_only = serializers.StringRelatedField(source="status", read_only=True)

    class Meta:
        model = Task
        fields = [
            "id",
            "title",
            "description",
            "remind_time",
            "tags",
            "tags_read_only",
            "status",
            "status_read_only",
            "creator",
            "created_at",
        ]
        read_only_fields = ["id", "creator"]

    def create(self, validated_data):
        tags_data = validated_data.pop("tags", [])
        status_name = validated_data.pop("status")

        user = self.context["request"].user

        # создаём статус с привязкой к юзеру
        status, _ = Status.objects.get_or_create(name=status_name, creator=user)
        validated_data["status"] = status

        task = Task.objects.create(**validated_data)

        tag_objects = []
        for tag_name in tags_data:
            tag, _ = Tag.objects.get_or_create(name=tag_name, creator=user)
            tag_objects.append(tag)

        task.tags.set(tag_objects)

        if task.remind_time:
            send_reminder.apply_async(
                args=[task.title, task.creator.chat_id],
                eta=task.remind_time
            )

        return task

    def update(self, instance, validated_data):
        tags_data = validated_data.pop("tags", None)
        status_name = validated_data.pop("status", None)
        user = self.context["request"].user

        if status_name is not None:
            status, _ = Status.objects.get_or_create(name=status_name, creator=user)
            instance.status = status

        if tags_data is not None:
            tag_objects = []
            for tag_name in tags_data:
                tag, _ = Tag.objects.get_or_create(name=tag_name, creator=user)
                tag_objects.append(tag)
            instance.tags.set(tag_objects)

        for attr, value in validated_data.items():
            setattr(instance, attr, value)

        instance.save()

        if instance.remind_time:
            send_reminder.apply_async(
                args=[instance.title, instance.creator.chat_id],
                eta=instance.remind_time
            )

        return instance
