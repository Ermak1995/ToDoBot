from django.contrib import admin

from .models import Task, Tag, Status


class TaskAdmin(admin.ModelAdmin):
    exclude = ["id"]


admin.site.register(Task, TaskAdmin)
admin.site.register(Tag)
admin.site.register(Status)
