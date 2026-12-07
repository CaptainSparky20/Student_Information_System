# Student Information System

## About Us

We, the students of CS4D Group, created this Student Information System as our final year project.

## Overview

The **Student Information System (SIS)** is a Django web application designed to manage academic records and interactions for students, lecturers, and administrators. It simplifies data management, role-based access, attendance tracking, fee management, and communication within an educational institution.

## Key Features

* **Authentication System:** Secure login for Students, Lecturers, and Admins (Email or IC number)
* **Password Reset:** Email-based password reset for all users
* **Role-Based Dashboards:**
  * **Student Dashboard:** View courses, attendance (table & calendar), weighted grades & GPA transcript, weekly timetable, fee plans & installments, announcements, notifications, achievements, disciplinary records, classmates, and profile information
  * **Lecturer Dashboard:** Manage attendance (bulk and individual across all 4 statuses), assessments & bulk grading with CSV export, weekly teaching timetable, class-group announcements, student records, achievements & disciplinary CRUD, guardian details, and student notifications
  * **Admin Dashboard:** Full CRUD management for students, lecturers (including subject assignment), staff, departments, courses, subjects, class groups, student fee plans/installments, weekly class timetables (with overlap validation), and campus-wide/targeted announcements
* **Assessments, Grading & GPA Transcript:** Create weighted assessments per class group, enter bulk student scores, export grades to CSV, and auto-calculate subject averages and 4.00-scale GPA transcripts
* **Class Timetable:** Admin scheduling with time-order, course-subject, and class-group overlap checks, plus weekly schedule views for students and lecturers
* **Announcements & Notifications:** Pinned campus-wide, role-targeted, or class-group notices with one-click bulk notification fan-out, unread badge counter, and mark-as-read controls
* **Profile Management:** Update personal details (name, phone, address, department, profile picture, emergency contacts)
* **Parent/Guardian Records:** Link and edit parents/guardians and emergency contacts
* **Course Management:** Full CRUD for departments, courses, subjects, class groups, and student enrollments
* **Attendance Management:** Mark, filter, summarize, and export attendance records
* **Fee Management:** Create/edit/delete installment fee plans, track paid/unpaid installments, export CSV, and provide student read-only fee statements
* **CSV Exports:** Export students, lecturers, courses, fee plans, attendance, and assessment grades to CSV (with formula-injection sanitization)
* **Responsive Design:** Mobile-friendly UI built with compiled Tailwind CSS and dark/light theme toggle

## Tech Stack

* **Frontend:** HTML, compiled Tailwind CSS v3, Alpine.js, HTMX
* **Backend:** Django 5.2 (Python 3.12+)
* **Database:** SQLite (default for local development) or PostgreSQL via `DATABASE_URL`
* **Authentication:** `CustomUser` model with roles (`STUDENT`, `LECTURER`, `ADMIN`)
* **Admin Interface:** Django Admin & custom Admin Portal
* **Deployment Ready:** WhiteNoise (`CompressedManifestStaticFilesStorage`), environment-driven settings, optional Django media serving for persistent disks, email integration

---

## Quick Start

### 1. Clone the Repository

```bash
git clone https://github.com/CaptainSparky20/Student_Information_System.git
```

### 2. Navigate to the Django Project Directory

```bash
cd Student_Information_System/SIS
```

### 3. Create and Activate a Virtual Environment

```bash
python3 -m venv .venv
```

Windows PowerShell:

```powershell
Set-ExecutionPolicy Unrestricted -Scope Process
.\.venv\Scripts\activate
```

Linux/macOS:

```bash
source .venv/bin/activate
```

### 4. Install Python Dependencies

```bash
pip install -r requirements.txt
```

### 5. Apply Database Migrations

```bash
python manage.py migrate
```

### 6. Create a Superuser

```bash
python manage.py createsuperuser
```

### 7. Run the Development Server

```bash
python manage.py runserver
```

---

## Running Tests & Checks

Run from `SIS/`:

```bash
python manage.py check
python manage.py test --verbosity=2
```

---

## Rebuilding Tailwind CSS (Optional for UI Changes)

Compiled CSS is checked in at `SIS/static/css/tailwind.css`, so Python-only deployments do not require Node.js. When editing Tailwind classes in templates or forms, rebuild from `SIS/`:

```bash
npm install
npm run build:css
```

For live watching during development:

```bash
npm run watch:css
```

---

## Production Deployment

Set the following environment variables in production (e.g., Render):

* `DEBUG=False`
* `SECRET_KEY=<long-random-secret>`
* `ALLOWED_HOSTS=your-domain.example.com`
* `DATABASE_URL=postgresql://...` (optional; defaults to SQLite)
* `SERVE_MEDIA=True` (defaults to `True` when `DEBUG=True` or `RENDER` is set; set `False` when serving media via Nginx or object storage like S3/R2)
* `MEDIA_ROOT=/var/media` (optional override; automatically `/var/media` when `RENDER` is set)
* `EMAIL_BACKEND`, `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `DEFAULT_FROM_EMAIL`

Build & start commands (from `SIS/`):

```bash
pip install -r requirements.txt
python manage.py collectstatic --noinput
python manage.py migrate --noinput
gunicorn SIS.wsgi:application
```

---

## Recreate the Virtual Environment

```bash
cd SIS
rm -rf .venv
python3 -m venv .venv
source .venv/bin/activate   # Linux/macOS (or .\.venv\Scripts\activate on Windows)
pip install -r requirements.txt
```