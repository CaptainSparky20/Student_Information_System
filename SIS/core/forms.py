from django import forms
from .models import Enrollment, Parent


class EnrollmentForm(forms.ModelForm):
    class Meta:
        model = Enrollment
        fields = ['student', 'class_group']


class ParentForm(forms.ModelForm):
    roles = forms.CharField(
        required=False,
        label="Relationship(s) to Student",
        help_text="Comma-separated if more than one (e.g. 'mother, guardian')."
    )

    class Meta:
        model = Parent
        fields = [
            'full_name',
            'email',
            'profile_picture',
            'phone_number',
            'address',
            'occupation',
            'roles',
        ]
        widgets = {
            'profile_picture': forms.FileInput(),
            'address': forms.Textarea(attrs={'rows': 2}),
        }
