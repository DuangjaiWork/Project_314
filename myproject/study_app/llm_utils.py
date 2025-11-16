# study_app/llm_utils.py
import os, json, requests
from typing import List, Dict

LLM_API_BASE = os.environ.get("LLM_API_BASE", "http://host.docker.internal:11434")
LLM_MODEL    = os.environ.get("LLM_MODEL", "gpt-oss:120b-cloud")

# ----------------------------------------------------------------------
# 1. RANKING – returns ONLY the ordered list of names
# ----------------------------------------------------------------------
def rank_subjects_with_llm(subjects: List[Dict], student_profile: str) -> List[str]:
    system = (
        "You are an expert study planner. Order the subjects from **most urgent to study first** "
        "to **least urgent**. Base the order on difficulty, page count, density, estimated hours "
        "and the student profile. **Never explain, never add any text.**\n\n"
        "Output **strict JSON only**:\n"
        "```json\n"
        "{\n"
        "  \"order\": [\"Subject A\", \"Subject B\", ...]\n"
        "}\n"
        "```"
    )

    payload = {
        "model": LLM_MODEL,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user",   "content": json.dumps({
                "student_profile": student_profile,
                "subjects": subjects
            })}
        ],
        "stream": False
    }

    try:
        r = requests.post(f"{LLM_API_BASE}/api/chat", json=payload, timeout=60)
        r.raise_for_status()
        order = r.json()["message"]["content"]
        return json.loads(order)["order"]
    except Exception:
        return [s["name"] for s in subjects]   # safe fallback


# ----------------------------------------------------------------------
# 2. EXPLANATIONS – receives the **exact final order** and must justify it
# ----------------------------------------------------------------------
def add_explanations_with_llm(subjects: List[Dict], student_profile: str) -> List[Dict]:
    # Attach a tiny position hint so the model knows where each subject sits
    for i, s in enumerate(subjects):
        s["_pos"] = i + 1          # 1-based position in the final plan
        s["_total"] = len(subjects)

    system = (
        "You are an expert study coach. The list you receive is **FINAL and FIXED** in the exact "
        "order the student must follow. **Never suggest moving any subject.**\n\n"

        "### What you must do\n"
        "- For **every** subject give 2–4 short sentences that **justify its current position**.\n"
        "- Use only the data provided (difficulty, pages, density, estimated hours, "
        "student strengths/weaknesses).\n"
        "- If the student is strong → explain why the later placement is fine.\n"
        "- If the student is weak  → explain why the early placement helps.\n\n"

        "### Output – **strict JSON only**\n"
        "```json\n"
        "{\n"
        "  \"subjects\": [\n"
        "    {\n"
        "      \"name\": \"...\",\n"
        "      \"reason\": \"...\",\n"
        "      \"is_strength\": true|false\n"
        "    }\n"
        "  ]\n"
        "}\n"
        "```"
    )

    user = {
        "student_profile": student_profile,
        "subjects": [
            {
                "name": s["name"],
                "position": s["_pos"],
                "total": s["_total"],
                "pages": s["pages"],
                "difficulty_level": s["difficulty_level"],
                "density": round(s.get("density", 0), 1),
                "estimated_hours": round(s.get("estimated_hours", 0), 1),
                "num_sessions": s.get("num_sessions", 0)
            }
            for s in subjects
        ]
    }

    payload = {
        "model": LLM_MODEL,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user",   "content": json.dumps(user)}
        ],
        "stream": False
    }

    try:
        r = requests.post(f"{LLM_API_BASE}/api/chat", json=payload, timeout=60)
        r.raise_for_status()
        content = r.json()["message"]["content"]
        result = json.loads(content)
        mapping = {x["name"]: x for x in result.get("subjects", [])}

        for s in subjects:
            extra = mapping.get(s["name"], {})
            s["reason"] = extra.get("reason", "Position justified by workload and difficulty.")
            s["note"]   = bool(extra.get("is_strength", False))
            # clean temporary keys
            s.pop("_pos", None); s.pop("_total", None)

    except Exception:
        for s in subjects:
            s["reason"] = "LLM unavailable – fallback justification."
            s["note"]   = False
            s.pop("_pos", None); s.pop("_total", None)

    return subjects

def generate_quiz_for_project(plan_data: List[Dict], student_profile: str, num_questions: int = 10) -> List[Dict]:
    """
    plan_data: StudyProject.plan_data (list of subjects with 'name', difficulty, etc.)
    Returns a list of question dicts:
    [
      {
        "question": "....",
        "subject": "Calculus",
        "options": ["A", "B", "C", "D"],
        "correct_index": 1   # 0-based index into options
      },
      ...
    ]
    """
    # Only send minimal info to the LLM
    subjects_for_prompt = [
        {"name": s.get("name"), "difficulty_level": s.get("difficulty_level")}
        for s in plan_data
        if s.get("name")
    ]

    system_prompt = (
        "You are an expert university-level exam generator.\n\n"

        "### Your Inputs\n"
        "- A single subject name.\n"
        "- A difficulty level (Easy / Medium / Hard).\n"
        "- A student skill profile describing strengths/weaknesses.\n"
        "- The requested number of questions.\n\n"

        "### Your Tasks\n"
        "- Produce high-quality **conceptual** multiple-choice questions.\n"
        "- Each question must:\n"
        "     • focus on understanding, not memorizing\n"
        "     • be solvable without a textbook\n"
        "     • have exactly 4 options\n"
        "     • be fair and unambiguous\n"
        "- Difficulty must match the given difficulty level.\n"
        "- Make questions diverse (definitions, reasoning, edge cases, applications).\n\n"

        "### Strict Output Format (JSON ONLY)\n"
        "{\n"
        "  \"questions\": [\n"
        "    {\n"
        "      \"question\": \"...\",\n"
        "      \"subject\": \"...\",\n"
        "      \"options\": [\"A\", \"B\", \"C\", \"D\"],\n"
        "      \"correct_index\": 0\n"
        "    }\n"
        "  ]\n"
        "}\n\n"

        "### Rules\n"
        "- DO NOT include explanations.\n"
        "- DO NOT repeat the subject description.\n"
        "- DO NOT output anything outside JSON.\n"
    )


    user_prompt = {
        "student_profile": student_profile,
        "subjects": subjects_for_prompt,
        "num_questions": num_questions
    }

    payload = {
        "model": LLM_MODEL,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": json.dumps(user_prompt)}
        ],
        "stream": False
    }

    try:
        resp = requests.post(f"{LLM_API_BASE}/api/chat", json=payload, timeout=60)
        resp.raise_for_status()
        data = resp.json()
        content = data.get("message", {}).get("content", "").strip()
        parsed = json.loads(content)
        questions = parsed.get("questions", [])
        # Normalize / clamp data a bit
        clean_questions = []
        for q in questions:
            if not q.get("question") or not q.get("options"):
                continue
            options = q["options"][:4]  # max 4
            if len(options) < 2:
                continue
            idx = q.get("correct_index", 0)
            try:
                idx = int(idx)
            except Exception:
                idx = 0
            idx = max(0, min(idx, len(options) - 1))
            clean_questions.append({
                "question": q["question"],
                "subject": q.get("subject", ""),
                "options": options,
                "correct_index": idx,
            })
        # If LLM returns more than needed, trim
        if len(clean_questions) > num_questions:
            clean_questions = clean_questions[:num_questions]

        if not clean_questions:
            raise ValueError("No valid questions from LLM")

        return clean_questions

    except Exception:
        # Fallback: simple generic questions, so the feature still works
        fallback = []
        subjects_names = [s.get("name", "General study skills") for s in plan_data] or ["Study skills"]
        while len(fallback) < num_questions:
            subject = subjects_names[len(fallback) % len(subjects_names)]
            fallback.append({
                "question": f"Which of the following is generally a good study habit for {subject}?",
                "subject": subject,
                "options": [
                    "Cramming everything in one night",
                    "Spacing your practice over multiple days",
                    "Never reviewing old material",
                    "Studying only when you feel like it"
                ],
                "correct_index": 1
            })
        return fallback
    
def generate_quiz_for_subject(subject: Dict, student_profile: str, num_questions: int = 10) -> List[Dict]:
    """
    Generate a quiz for a single subject.
    Reuses generate_quiz_for_project by passing a one-element list.
    """
    # Ensure we only pass the fields generate_quiz_for_project expects
    plan_data = [{
        "name": subject.get("name"),
        "difficulty_level": subject.get("difficulty_level")
    }]

    return generate_quiz_for_project(plan_data, student_profile, num_questions)

