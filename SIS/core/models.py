import calendar
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models, transaction
from django.utils import timezone


def _current_year():
    return timezone.localdate().year


def _add_months(start_date: date, months: int) -> date:
    """Add calendar months while clamping day-of-month to the target month's length."""
    month_index = (start_date.month - 1) + months
    year = start_date.year + month_index // 12
    month = (month_index % 12) + 1
    day = min(start_date.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


# ---------- Department ----------
class Department(models.Model):
    name = models.CharField(max_length=100, unique=True)

    def __str__(self):
        return self.name


# ---------- Course ----------
class Course(models.Model):
    name = models.CharField(max_length=255)
    code = models.CharField(max_length=50, unique=True)
    department = models.ForeignKey(Department, on_delete=models.CASCADE, related_name='courses')
    description = models.TextField(blank=True)

    def __str__(self):
        return f"{self.name} ({self.code})"


# ---------- Subject ----------
class Subject(models.Model):
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name='subjects')
    name = models.CharField(max_length=128)
    code = models.CharField(max_length=32)
    description = models.TextField(blank=True)

    class Meta:
        unique_together = ('course', 'code')

    def __str__(self):
        return f"{self.name} ({self.code})"


# ---------- ClassGroup ----------
class ClassGroup(models.Model):
    name = models.CharField(max_length=32)
    department = models.ForeignKey(Department, on_delete=models.CASCADE, related_name='classgroups')
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name='classgroups')
    year = models.PositiveIntegerField(default=_current_year)
    classroom = models.CharField(max_length=64, blank=True, null=True)
    lecturers = models.ManyToManyField('Lecturer', related_name='classgroups', blank=True)

    def clean(self):
        super().clean()
        if self.course_id and self.department_id and self.course.department_id != self.department_id:
            raise ValidationError({"department": "Class group department must match the selected course's department."})

    def save(self, *args, **kwargs):
        if self.course_id and not self.department_id:
            self.department = self.course.department
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} ({self.course.code}, {self.year})"


# ---------- Lecturer ----------
class Lecturer(models.Model):
    """
    Role-specific profile for LECTURER users.
    Shared identity/contact fields (department, phone_number, address, profile_picture)
    live canonically on CustomUser.
    """
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    subjects = models.ManyToManyField(Subject, related_name='lecturers', blank=True)

    def __str__(self):
        return self.user.get_full_name() or self.user.email


# ---------- Parent/Guardian ----------
class Parent(models.Model):
    full_name = models.CharField(max_length=255)
    email = models.EmailField(blank=True, null=True)
    profile_picture = models.ImageField(upload_to='profile_pics/', blank=True, null=True)
    phone_number = models.CharField(max_length=20, blank=True, null=True)
    address = models.TextField(blank=True, null=True)
    occupation = models.CharField(max_length=100, blank=True, null=True)

    ROLE_CHOICES = [
        ("father", "Father"),
        ("mother", "Mother"),
        ("guardian", "Guardian"),
        ("grandfather", "Grandfather"),
        ("grandmother", "Grandmother"),
        ("other", "Other"),
    ]
    # Free-text list (e.g. "mother, guardian")
    roles = models.CharField(max_length=128, blank=True, help_text="Comma-separated roles (e.g. 'father,guardian')")

    def get_roles_list(self):
        return [r.strip().capitalize() for r in self.roles.split(',') if r.strip()]

    def __str__(self):
        base = self.full_name or "Parent"
        if self.phone_number:
            return f"{base} ({self.phone_number})"
        if self.email:
            return f"{base} ({self.email})"
        return base


# ---------- Student ----------
class Student(models.Model):
    """
    Role-specific profile for STUDENT users.
    Shared contact fields live canonically on CustomUser; class membership lives
    canonically on Enrollment (exposed via `class_groups` M2M and `class_group` property).
    """
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    class_groups = models.ManyToManyField(
        ClassGroup,
        through='Enrollment',
        related_name='students',
        blank=True,
    )
    parents = models.ManyToManyField(Parent, related_name='children', blank=True)
    date_of_birth = models.DateField(blank=True, null=True)
    latest_activity = models.DateTimeField(blank=True, null=True)

    # Emergency Contact
    emergency_name = models.CharField("Emergency Contact Name", max_length=255, blank=True)
    emergency_relation = models.CharField("Emergency Contact Relation", max_length=64, blank=True)
    emergency_phone = models.CharField("Emergency Contact Phone", max_length=20, blank=True)

    @property
    def class_group(self):
        """Return the student's primary (most recent) enrolled ClassGroup, or None."""
        prefetched = getattr(self, "prefetched_enrollments", None)
        if prefetched is not None:
            return prefetched[0].class_group if prefetched else None
        enrollment = (
            self.enrollment_set
            .select_related('class_group__course', 'class_group__department')
            .order_by('-date_enrolled', '-id')
            .first()
        )
        return enrollment.class_group if enrollment else None

    def __str__(self):
        return f"{self.user.full_name} ({self.user.identity_card_number})"

    def full_details(self):
        return {
            'name': self.user.full_name,
            'short_name': self.user.short_name,
            'ic_number': self.user.identity_card_number,
            'email': self.user.email,
            'dob': self.date_of_birth,
            'address': self.user.address,
            'phone': self.user.phone_number,
            'profile_picture_url': self.user.profile_picture.url if self.user.profile_picture else None,
            'emergency_name': self.emergency_name,
            'emergency_relation': self.emergency_relation,
            'emergency_phone': self.emergency_phone,
        }

    def update_latest_activity(self):
        self.latest_activity = timezone.now()
        self.save(update_fields=['latest_activity'])


# ---------- Enrollment ----------
class Enrollment(models.Model):
    student = models.ForeignKey(Student, on_delete=models.CASCADE)
    class_group = models.ForeignKey(ClassGroup, on_delete=models.CASCADE)
    date_enrolled = models.DateField(auto_now_add=True)

    class Meta:
        unique_together = ('student', 'class_group')

    def __str__(self):
        return f"{self.student} in {self.class_group}"


# ---------- Attendance ----------
class Attendance(models.Model):
    SESSION_CHOICES = [
        ('morning', 'Morning'),
        ('evening', 'Evening'),
    ]
    STATUS_CHOICES = [
        ('present', 'Present'),
        ('absent', 'Absent'),
        ('late', 'Late'),
        ('excused', 'Excused'),
    ]
    # Canonical attendance rule used across student, lecturer, and dashboard views
    ATTENDED_STATUSES = ('present', 'late', 'excused')

    enrollment = models.ForeignKey(Enrollment, on_delete=models.CASCADE)
    date = models.DateField()
    session = models.CharField(max_length=10, choices=SESSION_CHOICES)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES)
    description = models.TextField(blank=True, null=True)

    class Meta:
        unique_together = ('enrollment', 'date', 'session')

    @classmethod
    def calculate_percentage(cls, attended: int, total: int, digits: int = 1):
        if total <= 0:
            return None
        return round((attended / total) * 100, digits)

    @classmethod
    def summarize(cls, records, digits: int = 1) -> dict:
        records = list(records)
        total = len(records)
        present = sum(1 for r in records if r.status == 'present')
        late = sum(1 for r in records if r.status == 'late')
        excused = sum(1 for r in records if r.status == 'excused')
        absent = sum(1 for r in records if r.status == 'absent')
        attended = present + late + excused
        return {
            'total': total,
            'attended': attended,
            'present': present,
            'late': late,
            'excused': excused,
            'absent': absent,
            'percentage': cls.calculate_percentage(attended, total, digits=digits),
        }

    def __str__(self):
        return f"{self.enrollment.student} - {self.enrollment.class_group} - {self.date} [{self.session}] - {self.status.capitalize()}"


# ---------- Student Achievement ----------
class StudentAchievement(models.Model):
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='achievements')
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    date_awarded = models.DateField(default=timezone.localdate)

    def __str__(self):
        return f"{self.student}: {self.title}"


# ---------- Disciplinary Action ----------
class DisciplinaryAction(models.Model):
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='disciplinary_actions')
    action = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    date = models.DateField(default=timezone.localdate)

    def __str__(self):
        return f"{self.student}: {self.action} on {self.date}"


# ---------- Student Fee Plan and Installments ----------
class StudentFeePlan(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        ACTIVE = "active", "Active"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"

    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="fee_plans")
    description = models.CharField(max_length=255, blank=True)
    total_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    months = models.PositiveIntegerField(
        help_text="Number of months to split into",
        validators=[MinValueValidator(1), MaxValueValidator(120)],
    )
    start_date = models.DateField(default=timezone.localdate)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.student.user.get_full_name()} – {self.total_amount} over {self.months} mo"

    @property
    def monthly_amount(self) -> Decimal:
        if not self.months:
            return Decimal("0.00")
        return (self.total_amount / Decimal(self.months)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    def ensure_installments(self) -> int:
        """
        Create or update equal monthly installments from start_date using calendar months,
        prune stale installments when `months` shrinks, and adjust the final installment
        so the sum matches `total_amount` exactly.
        Returns how many installment rows were created or updated.
        """
        if self.months <= 0:
            return 0

        base = self.monthly_amount
        subtotal = base * (self.months - 1)
        last_amt = (self.total_amount - subtotal).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

        affected = 0
        with transaction.atomic():
            # Prune stale rows if plan.months was reduced
            self.installments.filter(sequence_no__gt=self.months).delete()

            for i in range(self.months):
                seq = i + 1
                due = _add_months(self.start_date, i)
                amt = last_amt if seq == self.months else base
                _, _ = StudentFeeInstallment.objects.update_or_create(
                    plan=self,
                    sequence_no=seq,
                    defaults={"due_date": due, "amount": amt},
                )
                affected += 1
        return affected


class StudentFeeInstallment(models.Model):
    plan = models.ForeignKey(StudentFeePlan, on_delete=models.CASCADE, related_name="installments")
    sequence_no = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    due_date = models.DateField()
    amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    is_paid = models.BooleanField(default=False)
    paid_date = models.DateField(blank=True, null=True)
    note = models.CharField(max_length=255, blank=True)

    class Meta:
        unique_together = (("plan", "sequence_no"),)
        ordering = ("plan_id", "sequence_no")

    def __str__(self):
        status = "Paid" if self.is_paid else "Unpaid"
        return f"{self.plan} – #{self.sequence_no} ({self.amount}) [{status}]"