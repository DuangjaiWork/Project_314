# study_app/models.py
from django.db import models
from django.urls import reverse

class StudyProject(models.Model):
    name = models.CharField(max_length=200)
    created_at = models.DateTimeField(auto_now_add=True)
    start_date = models.DateField()
    end_date = models.DateField()
    student_profile = models.TextField(blank=True)  # NEW
    plan_data = models.JSONField()

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.name} ({self.start_date} → {self.end_date})"

    def get_absolute_url(self):
        return reverse('project_detail', kwargs={'pk': self.pk})


# UPDATED: add subject fields
class QuizAttempt(models.Model):
    project = models.ForeignKey(
        StudyProject,
        on_delete=models.CASCADE,
        related_name='quizzes'
    )

    # NEW: identify which subject this quiz is for
    subject_index = models.IntegerField(default=0)  # index into project.plan_data
    subject_name = models.CharField(max_length=200, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    questions = models.JSONField()  # list[{"question", "subject", "options", "correct_index"}]
    answers = models.JSONField(blank=True, null=True)  # list[int] – user choices
    score = models.IntegerField(blank=True, null=True)  # number of correct answers

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        label = self.subject_name or "Subject"
        if self.score is not None:
            return f"Quiz for {self.project.name} – {label} ({self.score}/{len(self.questions)})"
        return f"Quiz for {self.project.name} – {label} (not completed)"
