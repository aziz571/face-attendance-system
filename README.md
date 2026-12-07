# Face Recognition Attendance System

An automated attendance system that marks students present by scanning their faces through a webcam. It follows the class timetable, so attendance is recorded **period by period**, and it includes anti-spoofing checks to stop photo or video fakes. Reports are exported to Excel.

Built as a final-year major project at Lords Institute of Engineering and Technology (LIET), Hyderabad.

## Features

- **Live face recognition** from a webcam, streamed to a web dashboard
- **Period-wise attendance**: reads `backend/timetable.json` and marks attendance for the class running now
- **Anti-spoofing**: texture analysis, skin-colour validation and edge-density checks to reject printed photos and screen replays
- **Duplicate prevention**: a student is marked only once per period, and the same face cannot be registered twice
- **Student registration** page (roll number, name, photo upload, HEIC supported)
- **Admin login** with a timetable editor, and a password-protected student data page
- **Excel reports** per subject, colour-coded (green = present, red = absent) with entry times
- **Real-time dashboard**: current period, attendance count, live clock and a present/absent chart

## Results

| Metric | Value |
|---|---|
| Recognition accuracy | 96% |
| Recognition time | under 2 seconds |

Anti-spoofing works best with a good quality camera.

## Tech Stack

Python, Flask, OpenCV, dlib / `face_recognition`, NumPy, openpyxl, Pillow, HTML, CSS, JavaScript, Chart.js

## Project Structure

```
face-attendance-system/
├── app.py                 # Flask app: routes, camera stream, recognition, reports
├── requirements.txt
├── backend/
│   ├── backend.py         # Timetable and attendance logic
│   ├── timetable.json     # Weekly class schedule
│   └── attendance.json    # Attendance records (starts empty)
├── templates/             # Dashboard, registration, admin and student data pages
├── images/                # Registered face photos (kept out of Git)
└── docs/                  # Detailed code and workflow documentation
```

## How It Works

```
Camera -> OpenCV -> Face detection -> Anti-spoofing -> Face recognition
   -> Attendance marking (JSON) -> Excel report -> Web dashboard
```

1. Each registered photo is converted to a 128-dimensional face encoding.
2. Webcam frames are checked for spoofing, then compared against the known encodings.
3. A matched face is recorded against the current period from the timetable, with a timestamp.

## Setup

1. Install the dependencies (dlib needs CMake and a C++ compiler on Windows):
   ```bash
   pip install -r requirements.txt
   ```
2. Set your own passwords (optional for a quick local test, the default is `change-me`).

   Windows (PowerShell):
   ```powershell
   $env:ADMIN_PASSWORD="your-admin-password"
   $env:STUDENT_DATA_PASSWORD="your-password"
   $env:SECRET_KEY="any-long-random-text"
   ```
   Mac/Linux:
   ```bash
   export ADMIN_PASSWORD="your-admin-password"
   export STUDENT_DATA_PASSWORD="your-password"
   export SECRET_KEY="any-long-random-text"
   ```
3. Edit `backend/timetable.json` to match your class schedule, or use the admin page.
4. Run the app:
   ```bash
   python app.py
   ```
5. Open `http://localhost:5000`, register students at `/register`, and the dashboard starts marking attendance.

Student photos are saved in `images/` as `rollno (name).jpg`. This folder and all attendance data stay on your machine and are not part of the repository.

## Team

- Shaik Abdul Aziz
- Mohammed Abdul Razzak
- Mohammed Safwan

Guide: Mrs. Bhargavi, Lords Institute of Engineering and Technology

## Contact

Shaik Abdul Aziz, abdulaziz0402041110@gmail.com
