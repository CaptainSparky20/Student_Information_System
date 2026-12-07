from django import forms
from django.contrib.auth.password_validation import validate_password
from accounts.models import CustomUser
from core.models import (
    Department, Student, Course, ClassGroup, Lecturer, Subject,
    StudentFeePlan, StudentFeeInstallment, TimetableSlot,
)

# A single place to control select styling (white bg + black text)
SELECT_WHITE_ATTRS = {
    "class": "w-full border border-gray-300 rounded px-4 py-2 bg-white text-black focus:outline-none focus:ring-2 focus:ring-blue-600",
    "style": "background-color:#fff; color:#000;",
}
SELECT_WHITE_SMALL_ATTRS = {
    "class": "w-full p-2 rounded border border-gray-300 bg-white text-black focus:outline-none focus:ring-2 focus:ring-blue-600",
    "style": "background-color:#fff; color:#000;",
}


# ---------- LECTURER CREATION FORM ----------
class LecturerCreationForm(forms.ModelForm):
    password = forms.CharField(
        label="Password",
        widget=forms.PasswordInput(attrs={
            'class': 'w-full border border-gray-300 rounded px-4 py-2 focus:outline-none focus:ring-2 focus:ring-blue-600',
            'placeholder': 'Enter password'
        }),
        required=True
    )
    confirm_password = forms.CharField(
        label="Confirm Password",
        widget=forms.PasswordInput(attrs={
            'class': 'w-full border border-gray-300 rounded px-4 py-2 focus:outline-none focus:ring-2 focus:ring-blue-600',
            'placeholder': 'Re-enter password'
        }),
        required=True
    )
    department = forms.ModelChoiceField(
        queryset=Department.objects.all(),
        required=True,
        empty_label="Select Department",
        widget=forms.Select(attrs=SELECT_WHITE_ATTRS)
    )
    date_joined = forms.DateField(
        widget=forms.DateInput(attrs={
            'type': 'date',
            'class': 'w-full border border-gray-300 rounded px-4 py-2 focus:outline-none focus:ring-2 focus:ring-blue-600'
        }),
        required=True
    )

    class Meta:
        model = CustomUser
        fields = [
            'full_name', 'short_name', 'identity_card_number', 'email', 'phone_number',
            'department', 'profile_picture', 'address', 'date_joined'
        ]
        widgets = {
            'full_name': forms.TextInput(attrs={
                'class': 'w-full border border-gray-300 rounded px-4 py-2 focus:outline-none focus:ring-2 focus:ring-blue-600',
                'placeholder': 'Full Name (as per IC)',
            }),
            'short_name': forms.TextInput(attrs={
                'class': 'w-full border border-gray-300 rounded px-4 py-2 focus:outline-none focus:ring-2 focus:ring-blue-600',
                'placeholder': 'Short Name (e.g. Ali)',
            }),
            'identity_card_number': forms.TextInput(attrs={
                'class': 'w-full border border-gray-300 rounded px-4 py-2 focus:outline-none focus:ring-2 focus:ring-blue-600',
                'placeholder': 'IC Number',
            }),
            'email': forms.EmailInput(attrs={
                'class': 'w-full border border-gray-300 rounded px-4 py-2 focus:outline-none focus:ring-2 focus:ring-blue-600',
                'placeholder': 'Lecturer email address',
            }),
            'phone_number': forms.TextInput(attrs={
                'class': 'w-full border border-gray-300 rounded px-4 py-2 focus:outline-none focus:ring-2 focus:ring-blue-600',
                'placeholder': 'Phone number',
            }),
            'profile_picture': forms.FileInput(attrs={
                'class': 'w-full px-4 py-2 bg-white/10 rounded border border-white/20 text-white',
                'accept': 'image/*',
            }),
            'address': forms.Textarea(attrs={
                'class': 'w-full border border-gray-300 rounded px-4 py-2 focus:outline-none focus:ring-2 focus:ring-blue-600',
                'placeholder': 'Address',
                'rows': 2,
            }),
        }

    def clean_date_joined(self):
        from datetime import datetime, time
        from django.utils import timezone

        value = self.cleaned_data.get('date_joined')
        if value is not None:
            return timezone.make_aware(datetime.combine(value, time.min))
        return value

    def clean(self):
        cleaned_data = super().clean()
        password = cleaned_data.get('password')
        confirm_password = cleaned_data.get('confirm_password')
        if password and confirm_password and password != confirm_password:
            self.add_error('confirm_password', "Passwords do not match.")
        if password:
            try:
                validate_password(password)
            except forms.ValidationError as exc:
                self.add_error('password', exc)
        return cleaned_data

    def save(self, commit=True):
        user = super().save(commit=False)
        user.set_password(self.cleaned_data["password"])
        user.role = CustomUser.Role.LECTURER
        if commit:
            user.save()
        return user


# ---------- STUDENT UPDATE FORM ----------
class StudentUpdateForm(forms.ModelForm):
    class Meta:
        model = CustomUser
        fields = ['full_name', 'short_name', 'email', 'department', 'phone_number', 'address', 'profile_picture']
        widgets = {
            'full_name': forms.TextInput(attrs={'class': 'form-input'}),
            'short_name': forms.TextInput(attrs={'class': 'form-input'}),
            'email': forms.EmailInput(attrs={'class': 'form-input'}),
            'department': forms.Select(attrs=SELECT_WHITE_ATTRS),
            'phone_number': forms.TextInput(attrs={'class': 'form-input'}),
            'address': forms.Textarea(attrs={'class': 'form-textarea', 'rows': 2}),
            'profile_picture': forms.FileInput(),
        }


# ---------- STUDENT PROFILE FORM ----------
class StudentProfileUpdateForm(forms.ModelForm):
    class Meta:
        model = Student
        fields = ['date_of_birth', 'emergency_name', 'emergency_relation', 'emergency_phone']
        widgets = {
            'date_of_birth': forms.DateInput(attrs={'type': 'date', 'class': 'form-input'}),
            'emergency_name': forms.TextInput(attrs={'class': 'form-input'}),
            'emergency_relation': forms.TextInput(attrs={'class': 'form-input'}),
            'emergency_phone': forms.TextInput(attrs={'class': 'form-input'}),
        }


# ---------- LECTURER UPDATE & SUBJECTS FORMS ----------
class LecturerUpdateForm(forms.ModelForm):
    class Meta:
        model = CustomUser
        fields = ['full_name', 'short_name', 'email', 'department', 'phone_number', 'address', 'profile_picture', 'is_active']
        widgets = {
            'full_name': forms.TextInput(attrs={'class': 'form-input'}),
            'short_name': forms.TextInput(attrs={'class': 'form-input'}),
            'email': forms.EmailInput(attrs={'class': 'form-input'}),
            'department': forms.Select(attrs=SELECT_WHITE_ATTRS),
            'phone_number': forms.TextInput(attrs={'class': 'form-input'}),
            'address': forms.Textarea(attrs={'class': 'form-textarea', 'rows': 2}),
            'profile_picture': forms.FileInput(attrs={'accept': 'image/*'}),
        }


class LecturerSubjectsForm(forms.ModelForm):
    subjects = forms.ModelMultipleChoiceField(
        queryset=Subject.objects.select_related('course').order_by('course__code', 'code'),
        widget=forms.CheckboxSelectMultiple,
        required=False,
        label="Assigned Subjects",
    )

    class Meta:
        model = Lecturer
        fields = ['subjects']


# ---------- STAFF UPDATE FORM ----------
class StaffUpdateForm(forms.ModelForm):
    class Meta:
        model = CustomUser
        fields = ['full_name', 'short_name', 'email', 'department', 'phone_number', 'address', 'profile_picture']
        widgets = {
            'full_name': forms.TextInput(attrs={'class': 'form-input'}),
            'short_name': forms.TextInput(attrs={'class': 'form-input'}),
            'email': forms.EmailInput(attrs={'class': 'form-input'}),
            'department': forms.Select(attrs=SELECT_WHITE_ATTRS),
            'phone_number': forms.TextInput(attrs={'class': 'form-input'}),
            'address': forms.Textarea(attrs={'class': 'form-textarea', 'rows': 2}),
            'profile_picture': forms.FileInput(attrs={'accept': 'image/*'}),
        }


# ---------- ASSIGN LECTURERS TO CLASSGROUP FORM (ManyToMany) ----------
class AssignLecturersToClassGroupForm(forms.ModelForm):
    lecturers = forms.ModelMultipleChoiceField(
        queryset=Lecturer.objects.all(),
        widget=forms.CheckboxSelectMultiple,  # checkbox list is already visible
        required=False,
        label="Lecturers"
    )

    class Meta:
        model = ClassGroup
        fields = ['lecturers']


# ---------- ADD/EDIT COURSE FORM ----------
class CourseForm(forms.ModelForm):
    class Meta:
        model = Course
        fields = ['name', 'code', 'department', 'description']
        widgets = {
            'name': forms.TextInput(attrs={
                'class': 'w-full p-2 rounded bg-white/10 text-white border border-white/20',
                'placeholder': 'Course name',
            }),
            'code': forms.TextInput(attrs={
                'class': 'w-full p-2 rounded bg-white/10 text-white border border-white/20',
                'placeholder': 'Course code',
            }),
            'department': forms.Select(attrs=SELECT_WHITE_SMALL_ATTRS),
            'description': forms.Textarea(attrs={
                'class': 'w-full p-2 rounded bg-white/10 text-white border border-white/20',
                'placeholder': 'Course description (optional)',
            }),
        }


# ---------- ADD/EDIT DEPARTMENT FORM ----------
class DepartmentForm(forms.ModelForm):
    class Meta:
        model = Department
        fields = ['name']
        widgets = {
            'name': forms.TextInput(attrs={
                'class': 'w-full p-2 rounded bg-white/10 text-white border border-white/20',
                'placeholder': 'Department name',
            }),
        }


# ---------- ADD STUDENT FORM ----------
class AddStudentForm(forms.Form):
    base_input_class = (
        'w-full px-4 py-3 rounded-lg '
        'bg-white/10 backdrop-blur '
        'text-white border border-white/20 '
        'placeholder-white/70 '
        'focus:ring-2 focus:ring-blue-400 focus:outline-none transition'
    )
    # Updated: white background + black text for all dropdowns
    base_select_class = (
        'w-full px-4 py-3 rounded-lg '
        'bg-white text-black '
        'font-medium border border-gray-300 '
        'focus:ring-2 focus:ring-blue-400 focus:outline-none transition'
    )

    full_name = forms.CharField(
        max_length=100,
        label="Full Name",
        widget=forms.TextInput(attrs={
            'class': base_input_class,
            'placeholder': 'Enter full name'
        })
    )
    short_name = forms.CharField(
        max_length=64,
        label="Short Name",
        required=False,
        widget=forms.TextInput(attrs={
            'class': base_input_class,
            'placeholder': 'Enter short name (optional)'
        })
    )
    email = forms.EmailField(
        label="Email",
        widget=forms.EmailInput(attrs={
            'class': base_input_class,
            'placeholder': 'student@example.com'
        })
    )
    identity_card_number = forms.CharField(
        max_length=20,
        label="IC/Identity Card Number",
        widget=forms.TextInput(attrs={
            'class': base_input_class,
            'placeholder': 'e.g. 001231-14-1234'
        })
    )
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={
            'class': base_input_class,
            'placeholder': 'Set a password'
        }),
        label="Password",
        required=True
    )
    confirm_password = forms.CharField(
        widget=forms.PasswordInput(attrs={
            'class': base_input_class,
            'placeholder': 'Re-enter password'
        }),
        label="Confirm Password",
        required=True
    )
    department = forms.ModelChoiceField(
        queryset=Department.objects.all(),
        label="Department",
        widget=forms.Select(attrs={**SELECT_WHITE_ATTRS, "class": base_select_class, "style": "background-color:#fff; color:#000;"})
    )
    class_group = forms.ModelChoiceField(
        queryset=ClassGroup.objects.all(),
        label="Assign to Class Group",
        widget=forms.Select(attrs={**SELECT_WHITE_ATTRS, "class": base_select_class, "style": "background-color:#fff; color:#000;"})
    )
    profile_picture = forms.ImageField(
        required=False,
        label="Profile Picture",
        widget=forms.ClearableFileInput(attrs={
            'class': base_input_class
        })
    )
    phone_number = forms.CharField(
        required=False,
        max_length=20,
        label="Phone Number",
        widget=forms.TextInput(attrs={
            'class': base_input_class,
            'placeholder': 'Optional'
        })
    )
    address = forms.CharField(
        widget=forms.Textarea(attrs={
            'class': base_input_class,
            'placeholder': 'Optional',
            'rows': 3
        }),
        required=False,
        label="Address"
    )
    date_of_birth = forms.DateField(
        widget=forms.DateInput(attrs={
            'type': 'date',
            'class': base_input_class
        }),
        required=False,
        label="Date of Birth"
    )
    emergency_name = forms.CharField(
        max_length=255,
        required=False,
        label="Emergency Contact Name",
        widget=forms.TextInput(attrs={'class': base_input_class})
    )
    emergency_relation = forms.CharField(
        max_length=64,
        required=False,
        label="Emergency Contact Relation",
        widget=forms.TextInput(attrs={'class': base_input_class})
    )
    emergency_phone = forms.CharField(
        max_length=20,
        required=False,
        label="Emergency Contact Phone",
        widget=forms.TextInput(attrs={'class': base_input_class})
    )

    def clean(self):
        cleaned_data = super().clean()
        password = cleaned_data.get('password')
        confirm_password = cleaned_data.get('confirm_password')

        if password and confirm_password and password != confirm_password:
            self.add_error('confirm_password', "Passwords do not match.")
        if password:
            try:
                validate_password(password)
            except forms.ValidationError as exc:
                self.add_error('password', exc)

        return cleaned_data


# ---------- CLASS GROUP FORM ----------
class ClassGroupForm(forms.ModelForm):
    class Meta:
        model = ClassGroup
        fields = ['name', 'course', 'department', 'year', 'classroom', 'lecturers']
        widgets = {
            'course': forms.Select(attrs=SELECT_WHITE_ATTRS),
            'department': forms.Select(attrs=SELECT_WHITE_ATTRS),
            'lecturers': forms.SelectMultiple(attrs={
                **SELECT_WHITE_ATTRS,
                "class": SELECT_WHITE_ATTRS["class"] + " min-h-[6rem]"
            }),
        }


# ---------- SUBJECT FORM ----------
class SubjectForm(forms.ModelForm):
    class Meta:
        model = Subject
        fields = ['name', 'code', 'course', 'description']
        widgets = {
            'course': forms.Select(attrs=SELECT_WHITE_ATTRS),
        }


class CustomUserCreationForm(forms.ModelForm):
    password = forms.CharField(
        label="Password",
        widget=forms.PasswordInput(attrs={
            'class': 'w-full px-4 py-3 rounded-lg bg-white/5 border border-white/20 text-white placeholder-gray-400 focus:ring-2 focus:ring-blue-500'
        }),
        strip=False
    )
    confirm_password = forms.CharField(
        label="Confirm Password",
        widget=forms.PasswordInput(attrs={
            'class': 'w-full px-4 py-3 rounded-lg bg-white/5 border border-white/20 text-white placeholder-gray-400 focus:ring-2 focus:ring-blue-500'
        }),
        strip=False
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['identity_card_number'].required = True

    class Meta:
        model = CustomUser
        fields = [
            'full_name', 'short_name', 'identity_card_number', 'email', 'profile_picture', 'phone_number',
            'department', 'date_joined', 'address'
        ]
        widgets = {
            'full_name': forms.TextInput(attrs={
                'class': 'w-full px-4 py-3 rounded-lg bg-white/5 border border-white/20 text-white placeholder-gray-400 focus:ring-2 focus:ring-blue-500'
            }),
            'short_name': forms.TextInput(attrs={
                'class': 'w-full px-4 py-3 rounded-lg bg-white/5 border border-white/20 text-white placeholder-gray-400 focus:ring-2 focus:ring-blue-500'
            }),
            'identity_card_number': forms.TextInput(attrs={
                'class': 'w-full px-4 py-3 rounded-lg bg-white/5 border border-white/20 text-white placeholder-gray-400 focus:ring-2 focus:ring-blue-500',
                'placeholder': 'IC Number (e.g. 001231-14-1234)'
            }),
            'email': forms.EmailInput(attrs={
                'class': 'w-full px-4 py-3 rounded-lg bg-white/5 border border-white/20 text-white placeholder-gray-400 focus:ring-2 focus:ring-blue-500'
            }),
            'profile_picture': forms.ClearableFileInput(attrs={
                'class': 'w-full px-4 py-3 rounded-lg bg-white/5 border border-white/20 text-white focus:ring-2 focus:ring-blue-500'
            }),
            'phone_number': forms.TextInput(attrs={
                'class': 'w-full px-4 py-3 rounded-lg bg-white/5 border border-white/20 text-white placeholder-gray-400 focus:ring-2 focus:ring-blue-500'
            }),
            'department': forms.Select(attrs=SELECT_WHITE_ATTRS),  # changed to white bg + black text
            'date_joined': forms.DateInput(attrs={
                'type': 'date',
                'class': 'w-full px-4 py-3 rounded-lg bg-white/5 border border-white/20 text-white focus:ring-2 focus:ring-blue-500'
            }),
            'address': forms.Textarea(attrs={
                'rows': 2,
                'class': 'w-full px-4 py-3 rounded-lg bg-white/5 border border-white/20 text-white placeholder-gray-400 focus:ring-2 focus:ring-blue-500'
            }),
        }

    def clean_identity_card_number(self):
        value = self.cleaned_data.get('identity_card_number')
        if CustomUser.objects.filter(identity_card_number=value).exists():
            raise forms.ValidationError("A user with this identity card number already exists.")
        return value

    def clean_email(self):
        email = self.cleaned_data.get('email')
        if CustomUser.objects.filter(email=email).exists():
            raise forms.ValidationError("A user with this email already exists.")
        return email

    def clean(self):
        cleaned_data = super().clean()
        password = cleaned_data.get("password")
        confirm_password = cleaned_data.get("confirm_password")
        if password and confirm_password and password != confirm_password:
            self.add_error('confirm_password', "Passwords do not match.")
        if password:
            try:
                validate_password(password)
            except forms.ValidationError as exc:
                self.add_error('password', exc)
        return cleaned_data

    def save(self, commit=True):
        user = super().save(commit=False)
        password = self.cleaned_data.get("password")
        if password:
            user.set_password(password)
        if commit:
            user.save()
            self.save_m2m()
        return user


# ---------- STUDENT FEE PLAN FORMS ----------
class FeePlanCreateForm(forms.ModelForm):
    class Meta:
        model = StudentFeePlan
        fields = ["student", "description", "total_amount", "months", "start_date", "status"]
        widgets = {
            "student": forms.Select(attrs=SELECT_WHITE_ATTRS),
            "status": forms.Select(attrs=SELECT_WHITE_ATTRS),
            "start_date": forms.DateInput(attrs={"type": "date", "class": "w-full border border-gray-300 rounded px-4 py-2"}),
        }


class FeePlanCreateForStudentForm(forms.ModelForm):
    """Same as above, but 'student' is fixed and hidden."""
    class Meta:
        model = StudentFeePlan
        fields = ["description", "total_amount", "months", "start_date", "status"]
        widgets = {
            "status": forms.Select(attrs=SELECT_WHITE_ATTRS),
            "start_date": forms.DateInput(attrs={"type": "date", "class": "w-full border border-gray-300 rounded px-4 py-2"}),
        }


class InstallmentUpdateForm(forms.ModelForm):
    class Meta:
        model = StudentFeeInstallment
        fields = ["is_paid", "paid_date", "note"]
        widgets = {
            "paid_date": forms.DateInput(attrs={"type": "date", "class": "w-full border border-gray-300 rounded px-4 py-2"}),
        }


# ---------- TIMETABLE SLOT FORM ----------
class TimetableSlotForm(forms.ModelForm):
    class Meta:
        model = TimetableSlot
        fields = ["class_group", "subject", "lecturer", "day_of_week", "start_time", "end_time", "room"]
        widgets = {
            "class_group": forms.Select(attrs=SELECT_WHITE_ATTRS),
            "subject": forms.Select(attrs=SELECT_WHITE_ATTRS),
            "lecturer": forms.Select(attrs=SELECT_WHITE_ATTRS),
            "day_of_week": forms.Select(attrs=SELECT_WHITE_ATTRS),
            "start_time": forms.TimeInput(attrs={"type": "time", "class": "w-full border border-gray-300 rounded px-4 py-2 bg-white text-black"}),
            "end_time": forms.TimeInput(attrs={"type": "time", "class": "w-full border border-gray-300 rounded px-4 py-2 bg-white text-black"}),
            "room": forms.TextInput(attrs={"placeholder": "e.g. Lab 2, Room B-204"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["class_group"].queryset = ClassGroup.objects.select_related("course").order_by("course__code", "name")
        self.fields["subject"].queryset = Subject.objects.select_related("course").order_by("course__code", "code")
        self.fields["lecturer"].queryset = Lecturer.objects.select_related("user").order_by("user__full_name")
        self.fields["lecturer"].required = False
