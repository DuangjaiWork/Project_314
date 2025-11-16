# study_app/forms.py
from django import forms

class StudyForm(forms.Form):
    project_name = forms.CharField(
        max_length=200,
        required=False,
        widget=forms.TextInput(attrs={'placeholder': 'My Semester Plan'})
    )
    pdfs = forms.FileField(
        widget=forms.ClearableFileInput(attrs={'multiple': True}),
        label="Upload ≥2 textbook PDFs"
    )
    start_date = forms.DateField(widget=forms.DateInput(attrs={'type': 'date'}))
    end_date = forms.DateField(widget=forms.DateInput(attrs={'type': 'date'}))
    
    # NEW: student profile
    student_profile = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={
            'placeholder': (
                "Tell me about your strengths and weaknesses.\n"
                "Example: I'm strong at calculus and linear algebra, "
                "but weak in organic chemistry and statistics."
            ),
            'rows': 4
        }),
        label="About you (optional)"
    )
