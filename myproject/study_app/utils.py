import pdfplumber
import textstat
import re
from datetime import datetime, timedelta
import math

def process_pdf(pdf_path):
    total_pages = 0
    total_words = 0
    all_text = ""
    
    with pdfplumber.open(pdf_path) as pdf:
        total_pages = len(pdf.pages)
        for page in pdf.pages:
            text = page.extract_text()
            if text:
                all_text += text + "\n"
                words = len(re.findall(r'\w+', text))  # Simple word count
                total_words += words
    
    # Estimate difficulty: Flesch reading ease (0-100, lower=harder)
    difficulty_score = textstat.flesch_reading_ease(all_text)
    difficulty_level = 'Easy' if difficulty_score > 70 else 'Medium' if difficulty_score > 50 else 'Hard'
    
    return {
        'pages': total_pages,
        'words': total_words,
        'difficulty_score': difficulty_score,
        'difficulty_level': difficulty_level,
        'density': total_words / total_pages if total_pages else 0  # Words per page
    }

def estimate_hours(subject: dict, avg_density: float) -> float:
    factor = {"Hard": 3, "Medium": 2, "Easy": 1}[subject["difficulty_level"]]
    base = subject["pages"] * 0.1
    return base * factor * (subject["density"] / avg_density)

def calculate_study_plan(subjects: list, start_date_str: str, end_date_str: str):
    start = datetime.strptime(start_date_str, "%Y-%m-%d")
    end   = datetime.strptime(end_date_str,   "%Y-%m-%d")
    total_days = (end - start).days + 1
    total_available = 5 * total_days

    # ---- estimate hours ------------------------------------------------
    avg_density = sum(s["density"] for s in subjects) / len(subjects) if subjects else 1
    total_est = 0
    for s in subjects:
        s["estimated_hours"] = estimate_hours(s, avg_density)
        total_est += s["estimated_hours"]

    # ---- scale if we exceed available hours ---------------------------
    if total_est > total_available:
        scale = total_available / total_est
        for s in subjects:
            s["estimated_hours"] *= scale

    # ---- break into sessions (1-3 h) ----------------------------------
    for s in subjects:
        hrs = s["estimated_hours"]
        sess_len = 2.0
        num = math.ceil(hrs / sess_len)
        s["num_sessions"]   = num
        s["session_hours"]  = hrs / num if num else 0

    return subjects, total_available