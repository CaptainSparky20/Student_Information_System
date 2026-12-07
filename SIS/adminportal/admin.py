from django.contrib import admin
from accounts.models import LecturerUser, StudentUser


@admin.register(LecturerUser)
class LecturerUserAdmin(admin.ModelAdmin):
    list_display = ['email', 'full_name', 'short_name', 'department']
    search_fields = ['email', 'full_name', 'short_name', 'department__name']
    ordering = ['full_name', 'short_name']


@admin.register(StudentUser)
class StudentUserAdmin(admin.ModelAdmin):
    list_display = ['email', 'full_name', 'short_name']
    search_fields = ['email', 'full_name', 'short_name']
    ordering = ['full_name', 'short_name']
