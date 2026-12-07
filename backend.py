import json
import os
from datetime import datetime

# ------------------ Load Timetable ------------------
def load_timetable(file_path=None):
    if file_path is None:
        # Get the directory where this backend.py file is located
        backend_dir = os.path.dirname(os.path.abspath(__file__))
        file_path = os.path.join(backend_dir, "timetable.json")
    
    try:
        with open(file_path, "r") as f:
            timetable = json.load(f)
        return timetable
    except FileNotFoundError:
        print("⚠️ Timetable file not found! Create timetable.json first.")
        return []

# ------------------ Get Current Period ------------------
def get_current_period(timetable):
    now = datetime.now().strftime("%H:%M")
    today = datetime.now().strftime("%A")  # Get current day name
    
    # Handle old format (list) for backward compatibility
    if isinstance(timetable, list):
        for period in timetable:
            start, end = period["start"], period["end"]
            if start <= now <= end:
                return period
        return None
    
    # Handle new format (day-wise dictionary)
    if today in timetable:
        for period in timetable[today]:
            start, end = period["start"], period["end"]
            if start <= now <= end:
                return period
    
    return None  # No active period (break or outside hours)

# ------------------ Load Attendance Records ------------------
def load_attendance(file_path=None):
    if file_path is None:
        # Get the directory where this backend.py file is located
        backend_dir = os.path.dirname(os.path.abspath(__file__))
        file_path = os.path.join(backend_dir, "attendance.json")
    
    try:
        with open(file_path, "r") as f:
            attendance = json.load(f)
        return attendance
    except FileNotFoundError:
        return {}

# ------------------ Save Attendance Records ------------------
def save_attendance(attendance, file_path=None):
    if file_path is None:
        # Get the directory where this backend.py file is located
        backend_dir = os.path.dirname(os.path.abspath(__file__))
        file_path = os.path.join(backend_dir, "attendance.json")
    
    with open(file_path, "w") as f:
        json.dump(attendance, f, indent=4)

# ------------------ Mark Period-Wise Attendance ------------------
def mark_period_attendance(roll, name):
    timetable = load_timetable()
    current_period = get_current_period(timetable)

    if not current_period:
        print("⏸️ No active period now. Attendance not marked.")
        return False

    today_date = datetime.now().strftime('%d/%m/%Y')
    today_day = datetime.now().strftime("%A")
    period_str = f"{current_period['start']}-{current_period['end']} ({current_period['subject']}) - {today_day}"

    attendance = load_attendance()
    if today_date not in attendance:
        attendance[today_date] = {}
    if period_str not in attendance[today_date]:
        attendance[today_date][period_str] = {}

    if roll in attendance[today_date][period_str]:
        # Already marked for this period
        return False

    now_time = datetime.now().strftime("%H:%M:%S")
    attendance[today_date][period_str][roll] = {"name": name, "time": now_time}
    save_attendance(attendance)

    print(f"✅ Attendance marked for {name} ({roll}) in period: {period_str}")
    return True
