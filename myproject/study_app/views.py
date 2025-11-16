# study_app/views.py
import os, uuid, json
from django.conf import settings
from django.shortcuts import render, get_object_or_404, redirect
from django.http import Http404

from .forms import StudyForm
from .utils import process_pdf, calculate_study_plan
from .models import StudyProject, QuizAttempt
from .llm_utils import (
    rank_subjects_with_llm,
    add_explanations_with_llm,
    generate_quiz_for_project,
    generate_quiz_for_subject,
)

def home(request):
    if request.method == "POST":
        form = StudyForm(request.POST, request.FILES)
        if form.is_valid():
            pdfs = request.FILES.getlist("pdfs")
            if len(pdfs) < 2:
                return render(request, "study_app/home.html",
                              {"form": form, "error": "Upload ≥2 PDFs"})

            os.makedirs(settings.MEDIA_ROOT, exist_ok=True)
            subjects = []
            for pdf in pdfs:
                safe_name = f"{uuid.uuid4().hex}_{pdf.name}"
                path = os.path.join(settings.MEDIA_ROOT, safe_name)
                with open(path, "wb") as f:
                    for chunk in pdf.chunks():
                        f.write(chunk)

                data = process_pdf(path)
                data["name"] = os.path.splitext(pdf.name)[0]
                subjects.append(data)
                os.remove(path)

            # --------------------------------------------------------------
            # 1. Estimate hours (no sorting yet)
            # --------------------------------------------------------------
            plan, _ = calculate_study_plan(
                subjects,
                form.cleaned_data["start_date"].strftime("%Y-%m-%d"),
                form.cleaned_data["end_date"].strftime("%Y-%m-%d"),
            )

            # --------------------------------------------------------------
            # 2. Student profile (may be empty)
            # --------------------------------------------------------------
            student_profile = form.cleaned_data.get("student_profile", "") or ""

            # --------------------------------------------------------------
            # 3. LLM decides the **final order**
            # --------------------------------------------------------------
            llm_order = rank_subjects_with_llm(plan, student_profile)

            # Guard against malformed LLM output
            if not isinstance(llm_order, list):
                llm_order = [s["name"] for s in plan]

            # Attach a stable rank for later sorting
            rank_map = {name: i for i, name in enumerate(llm_order)}
            for s in plan:
                s["_llm_rank"] = rank_map.get(s["name"], 999)

            # --------------------------------------------------------------
            # 4. Sort **once** by LLM rank
            # --------------------------------------------------------------
            plan = sorted(plan, key=lambda s: s["_llm_rank"])

            # --------------------------------------------------------------
            # 5. LLM writes *justifications* for the **already-sorted** list
            # --------------------------------------------------------------
            plan = add_explanations_with_llm(plan, student_profile)

            # Clean temporary key
            for s in plan:
                s.pop("_llm_rank", None)

            # --------------------------------------------------------------
            # 6. Save
            # --------------------------------------------------------------
            project = StudyProject(
                name=form.cleaned_data.get(
                    "project_name",
                    f"Plan {StudyProject.objects.count()+1}"
                ),
                start_date=form.cleaned_data["start_date"],
                end_date=form.cleaned_data["end_date"],
                student_profile=student_profile,
                plan_data=plan,
            )
            project.save()
            return redirect("project_detail", pk=project.pk)
    else:
        form = StudyForm()

    return render(request, "study_app/home.html", {"form": form})


def project_list(request):
    projects = StudyProject.objects.all()
    return render(request, 'study_app/project_list.html', {'projects': projects})

def project_detail(request, pk):
    proj = get_object_or_404(StudyProject, pk=pk)

    # Get all quizzes for this project (newest first)
    quizzes = QuizAttempt.objects.filter(project=proj).order_by('-created_at')

    latest_by_subject = {}
    for q in quizzes:
        key = (q.subject_index, q.subject_name)
        if key not in latest_by_subject:
            latest_by_subject[key] = q

    # Attach latest_quiz to each subject in the plan
    plan_with_quiz = []
    for idx, subj in enumerate(proj.plan_data):
        s = dict(subj)  # copy so we don't modify in-place accidentally
        name = s.get("name", "")
        latest = latest_by_subject.get((idx, name))
        s["index"] = idx
        s["latest_quiz"] = latest  # may be None
        plan_with_quiz.append(s)

    context = {
        'plan': plan_with_quiz,
        'project': proj,
    }
    return render(request, 'study_app/results.html', context)

def project_delete(request, pk):
    proj = get_object_or_404(StudyProject, pk=pk)
    if request.method == 'POST':
        proj.delete()
        return redirect('project_list')
    return render(request, 'study_app/project_delete.html', {'project': proj})


# NEW: quiz view
def project_quiz(request, pk):
    project = get_object_or_404(StudyProject, pk=pk)
    if request.method == 'POST':
        # User submitted answers => score the quiz
        quiz_id = request.POST.get('quiz_id')
        quiz = get_object_or_404(QuizAttempt, pk=quiz_id, project=project)

        user_answers = []
        correct = 0

        for i, q in enumerate(quiz.questions):
            field_name = f"q{i}"
            raw = request.POST.get(field_name)

            if raw is None:
                user_answers.append(None)
                continue

            try:
                chosen = int(raw)
            except ValueError:
                chosen = None

            user_answers.append(chosen)

            if (
                chosen is not None
                and 0 <= chosen < len(q["options"])
                and chosen == int(q["correct_index"])
            ):
                correct += 1

        # Save score
        quiz.answers = user_answers
        quiz.score = correct
        quiz.save()

        # Build merged list for review mode
        merged = []
        for i, q in enumerate(quiz.questions):
            merged.append({
                "subject": q.get("subject", ""),
                "question": q["question"],
                "options": q["options"],
                "correct_index": int(q["correct_index"]),
                "selected": user_answers[i],
            })

        total = len(quiz.questions)

        return render(
            request,
            'study_app/quiz.html',
            {
                'project': project,
                'quiz': quiz,
                'merged': merged,
                'score': correct,
                'total': total,
                'submitted': True,
            }
        )


    # GET: generate a new quiz using LLM
    questions = generate_quiz_for_project(project.plan_data, project.student_profile, num_questions=10)
    quiz = QuizAttempt.objects.create(
        project=project,
        questions=questions
    )

    return render(
        request,
        'study_app/quiz.html',
        {
            'project': project,
            'quiz': quiz,
            'submitted': False,
        }
    )

def subject_quiz(request, pk, subject_index):
    project = get_object_or_404(StudyProject, pk=pk)

    # Get the subject from the plan_data by index
    try:
        subject = project.plan_data[subject_index]
    except (IndexError, TypeError):
        raise Http404("Subject not found for this project")

    subject_name = subject.get("name", f"Subject {subject_index + 1}")

    if request.method == 'POST':
        # User submitted answers => score the quiz
        quiz_id = request.POST.get('quiz_id')
        quiz = get_object_or_404(
            QuizAttempt,
            pk=quiz_id,
            project=project,
            subject_index=subject_index
        )

        user_answers = []
        correct = 0

        for i, q in enumerate(quiz.questions):
            field_name = f"q{i}"
            raw = request.POST.get(field_name)

            if raw is None:
                user_answers.append(None)
                continue

            try:
                chosen = int(raw)
            except ValueError:
                chosen = None

            user_answers.append(chosen)

            if (
                chosen is not None
                and 0 <= chosen < len(q["options"])
                and chosen == int(q["correct_index"])
            ):
                correct += 1

        # Save score
        quiz.answers = user_answers
        quiz.score = correct
        quiz.save()

        # Build merged list for review mode
        merged = []
        for i, q in enumerate(quiz.questions):
            merged.append({
                "subject": q.get("subject", subject_name),
                "question": q["question"],
                "options": q["options"],
                "correct_index": int(q["correct_index"]),
                "selected": user_answers[i],
            })

        total = len(quiz.questions)

        return render(
            request,
            'study_app/quiz.html',
            {
                'project': project,
                'subject': subject,
                'subject_index': subject_index,
                'quiz': quiz,
                'merged': merged,
                'score': correct,
                'total': total,
                'submitted': True,
            }
        )

    # GET: generate a new quiz for this subject only
    questions = generate_quiz_for_subject(subject, project.student_profile, num_questions=10)
    quiz = QuizAttempt.objects.create(
        project=project,
        subject_index=subject_index,
        subject_name=subject_name,
        questions=questions
    )

    return render(
        request,
        'study_app/quiz.html',
        {
            'project': project,
            'subject': subject,
            'subject_index': subject_index,
            'quiz': quiz,
            'submitted': False,
        }
    )