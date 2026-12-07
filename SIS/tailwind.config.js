/** @type {import('tailwindcss').Config} */
module.exports = {
  darkMode: 'class',
  content: [
    './templates/**/*.html',
    './accounts/templates/**/*.html',
    './adminportal/templates/**/*.html',
    './core/templates/**/*.html',
    './dashboard/templates/**/*.html',
    './lecturer/templates/**/*.html',
    './notifications/templates/**/*.html',
    './student/templates/**/*.html',
    './accounts/forms.py',
    './adminportal/forms.py',
    './core/forms.py',
    './dashboard/forms.py',
    './lecturer/forms.py',
    './notifications/forms.py',
    './student/forms.py',
  ],
  theme: {
    extend: {},
  },
  plugins: [],
};
