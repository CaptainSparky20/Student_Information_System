from django import forms
from core.models import (
    Assessment,
    Attendance,
    ClassGroup,
    DisciplinaryAction,
    Enrollment,
    StudentAchievement,
    Subject,
)


# ---------- Attendance Form ----------
class AttendanceForm(forms.Form):
    enrollment = forms.ModelChoiceField(
        queryset=Enrollment.objects.all(),
        widget=forms.HiddenInput()
    )
    date = forms.DateField(
        widget=forms.DateInput(attrs={
            'type': 'date',
            'class': 'w-full border border-gray-300 rounded px-4 py-2'
        }),
        label="Date"
    )
    session = forms.ChoiceField(
        choices=Attendance.SESSION_CHOICES,
        initial='morning',
        widget=forms.Select(attrs={
            'class': 'w-full border border-gray-300 rounded px-4 py-2 bg-white text-black'
        }),
        label="Session"
    )
    status = forms.ChoiceField(
        choices=Attendance.STATUS_CHOICES,
        widget=forms.RadioSelect,
        label="Status"
    )
    remarks = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={
            'placeholder': 'E.g., Left early, MC',
            'class': 'w-full border border-gray-300 rounded px-4 py-2'
        }),
        label="Remarks"
    )


# ---------- Message Form ----------
class MessageForm(forms.Form):
    student_email = forms.EmailField(
        widget=forms.EmailInput(attrs={
            'class': 'w-full border border-gray-300 rounded px-4 py-2 focus:outline-none focus:ring-2 focus:ring-blue-600',
            'placeholder': 'Student email',
        }),
        label="Student Email"
    )
    message = forms.CharField(
        widget=forms.Textarea(attrs={
            'class': 'w-full border border-gray-300 rounded px-4 py-2 focus:outline-none focus:ring-2 focus:ring-blue-600',
            'placeholder': 'Type your message here...',
            'rows': 4,
        }),
        label="Message"
    )


# ---------- Attendance History Filter Form ----------
class AttendanceHistoryFilterForm(forms.Form):
    class_group = forms.ModelChoiceField(
        queryset=ClassGroup.objects.none(),
        required=False,
        label="Class Group",
        widget=forms.Select(attrs={'class': 'text-white bg-gray-800 rounded p-2'})
    )
    date = forms.DateField(
        widget=forms.DateInput(attrs={'type': 'date', 'class': 'text-white bg-gray-800 rounded p-2'}),
        required=False, label="Date"
    )

    def __init__(self, *args, **kwargs):
        classgroups = kwargs.pop('classgroups', None)
        super().__init__(*args, **kwargs)
        if classgroups is not None:
            self.fields['class_group'].queryset = classgroups


# ---------- Disciplinary Action Form ----------
class DisciplinaryActionForm(forms.ModelForm):
    class Meta:
        model = DisciplinaryAction
        fields = ['action', 'date', 'description']
        widgets = {
            'action': forms.TextInput(attrs={
                'placeholder': 'Type of action (e.g. Late, Skipped Class, Cheating)',
            }),
            'date': forms.DateInput(attrs={
                'type': 'date',
            }),
            'description': forms.Textarea(attrs={
                'rows': 4,
                'placeholder': 'Describe the incident or disciplinary reason in detail.',
            }),
        }
        labels = {
            'action': 'Action Taken',
            'date': 'Date of Incident',
            'description': 'Description / Notes',
        }


# ---------- Student Achievement Form ----------
class StudentAchievementForm(forms.ModelForm):
    class Meta:
        model = StudentAchievement
        fields = ['title', 'date_awarded', 'description']
        widgets = {
            'date_awarded': forms.DateInput(attrs={'type': 'date'}),
            'description': forms.Textarea(attrs={'rows': 3, 'placeholder': 'Describe the achievement...'}),
        }


# ---------- Assessment Form ----------
class AssessmentForm(forms.ModelForm):
    class Meta:
        model = Assessment
        fields = ['subject', 'title', 'assessment_type', 'max_score', 'weight', 'date']
        widgets = {
            'subject': forms.Select(attrs={'class': 'w-full px-3 py-2 rounded-lg bg-white text-black border border-gray-300'}),
            'title': forms.TextInput(attrs={'placeholder': 'e.g. Midterm Exam, Assignment 1'}),
            'assessment_type': forms.Select(attrs={'class': 'w-full px-3 py-2 rounded-lg bg-white text-black border border-gray-300'}),
            'max_score': forms.NumberInput(attrs={'step': '0.01', 'min': '0.01'}),
            'weight': forms.NumberInput(attrs={'step': '0.01', 'min': '0.01', 'max': '100'}),
            'date': forms.DateInput(attrs={'type': 'date'}),
        }

    def __init__(self, *args, classgroup=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.classgroup = classgroup
        if classgroup is not None and classgroup.course_id:
            self.fields['subject'].queryset = Subject.objects.filter(course_id=classgroup.course_id).order_by('code', 'name')
        else:
            self.fields['subject'].queryset = Subject.objects.none()

    def clean(self):
        cleaned = super().clean()
        if self.classgroup is not None:
            self.instance.class_group = self.classgroup
        return cleaned
