from django.contrib import admin
from .models import StudyProject, QuizAttempt  # UPDATED

@admin.register(StudyProject)
class StudyProjectAdmin(admin.ModelAdmin):
    list_display = ('id', 'name', 'start_date', 'end_date', 'created_at')
    search_fields = ('name',)
    ordering = ('-created_at',)


@admin.register(QuizAttempt)
class QuizAttemptAdmin(admin.ModelAdmin):
    list_display = ('id', 'project', 'subject_name', 'score', 'created_at')  # UPDATED
    ordering = ('-created_at',)
