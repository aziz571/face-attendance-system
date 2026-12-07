from flask import Flask, render_template, Response, jsonify, request, redirect, url_for, flash, send_from_directory
import cv2
import numpy as np
import face_recognition
import os
from datetime import datetime
import json
import openpyxl
from openpyxl.styles import PatternFill, Font
from werkzeug.utils import secure_filename
from PIL import Image
from backend.backend import mark_period_attendance, load_attendance, load_timetable, get_current_period

app = Flask(__name__)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
app.secret_key = os.environ.get('SECRET_KEY', 'dev-only-change-me')
app.config['UPLOAD_FOLDER'] = os.path.join(BASE_DIR, 'images')
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16MB max file size
app.config['ADMIN_PASSWORD'] = os.environ.get('ADMIN_PASSWORD', 'change-me')
app.config['STUDENT_DATA_PASSWORD'] = os.environ.get('STUDENT_DATA_PASSWORD', 'change-me')

# Global variables
camera = None
camera_active = True  # Camera on/off state
images = []
roll_nos = []
names = []
encodeListKnown = []
attendance_marked = set()  # Track who's been marked today
last_period = None  # Track last active period for auto-generation
generated_reports = set()  # Track which periods have reports generated

# Removed CSV functions - using only Excel generation

def get_week_number(date_obj):
    """Get week number of the month (1-5)"""
    first_day = date_obj.replace(day=1)
    return ((date_obj.day - 1) // 7) + 1

def generate_period_excel(period_data, period_str):
    """Generate separate Excel file for each subject"""
    START_ROLL = 160922737001
    END_ROLL = 160922737070
    
    roll_to_name = dict(zip(roll_nos, names))
    today = datetime.now()
    today_str = today.strftime('%d/%m/%Y')
    today_day = today.strftime("%A")
    
    # Extract subject name
    subject = period_data['subject']
    safe_subject = subject.replace(' ', '_').replace('/', '_').replace('&', 'and')
    
    # Subject-specific file name
    final_file = f'{safe_subject}_Attendance.xlsx'
    
    # Load or create workbook
    if os.path.exists(final_file):
        wb = openpyxl.load_workbook(final_file)
        ws = wb.active
    else:
        wb = openpyxl.Workbook()
        ws = wb.active
        
        # Add subject header merged across A to H
        ws.merge_cells('A1:H1')
        ws['A1'] = f"Subject: {subject}"
        ws['A1'].font = Font(size=16, bold=True)
        ws['A1'].fill = PatternFill(start_color="ADD8E6", end_color="ADD8E6", fill_type="solid")
        
        # Add column headers in row 2
        ws['A2'] = "Roll No"
        ws['A2'].fill = PatternFill(start_color="FFFF99", end_color="FFFF99", fill_type="solid")
        ws['B2'] = "Name"
        ws['B2'].fill = PatternFill(start_color="FFFF99", end_color="FFFF99", fill_type="solid")
        
        # Add all students starting from row 3
        row_num = 3
        for roll in range(START_ROLL, END_ROLL+1):
            roll_str = str(roll)
            name = roll_to_name.get(roll_str, "")
            ws[f'A{row_num}'] = roll_str
            ws[f'B{row_num}'] = name
            row_num += 1
    
    # Load attendance data
    attendance_data = load_attendance()
    today_attendance = attendance_data.get(today_str, {})
    students = today_attendance.get(period_str, {})
    
    # Find or add date column
    date_col_header = f"{today_str} ({period_data['start']}-{period_data['end']})"
    date_col = None
    
    # Check if date column exists in row 2
    for col in range(3, ws.max_column + 2):
        if ws.cell(2, col).value == date_col_header:
            date_col = col
            break
    
    # Add new date columns if not exists (always start from column C)
    if date_col is None:
        date_col = 3  # Always start from column C
        
        # Add P/A column header
        ws.cell(2, date_col, date_col_header)
        ws.cell(2, date_col).fill = PatternFill(start_color="FFFF99", end_color="FFFF99", fill_type="solid")
        
        # Add Entry Time column header
        time_col = date_col + 1
        ws.cell(2, time_col, f"Entry Time {today_str}")
        ws.cell(2, time_col).fill = PatternFill(start_color="FFFF99", end_color="FFFF99", fill_type="solid")
    
    # Fill attendance data
    green_fill = PatternFill(start_color="00FF00", end_color="00FF00", fill_type="solid")
    red_fill = PatternFill(start_color="FF0000", end_color="FF0000", fill_type="solid")
    time_col = date_col + 1
    
    for row in range(3, ws.max_row + 1):
        roll_str = str(ws.cell(row, 1).value)
        
        if roll_str in students:
            ws.cell(row, date_col, "P")
            ws.cell(row, date_col).fill = green_fill
            # Add entry time
            entry_time = students[roll_str].get('time', 'N/A')
            ws.cell(row, time_col, entry_time)
        else:
            ws.cell(row, date_col, "A")
            ws.cell(row, date_col).fill = red_fill
            ws.cell(row, time_col, "")  # Empty entry time for absent students
    
    wb.save(final_file)
    print(f"✅ Updated {subject} attendance: {final_file}")
    return final_file

def generate_current_period_excel():
    """Generate Excel report for current period only"""
    timetable = load_timetable()
    current_period = get_current_period(timetable)
    
    if not current_period:
        return None
    
    today_day = datetime.now().strftime("%A")
    period_str = f"{current_period['start']}-{current_period['end']} ({current_period['subject']}) - {today_day}"
    
    return generate_period_excel(current_period, period_str)

def check_period_end():
    """Check if period has ended and auto-generate report"""
    global last_period, generated_reports
    
    timetable = load_timetable()
    current_period = get_current_period(timetable)
    today = datetime.now().strftime('%d/%m/%Y')
    today_day = datetime.now().strftime("%A")
    
    # If we had a period before but now we don't (period ended)
    if last_period and not current_period:
        period_str = f"{last_period['start']}-{last_period['end']} ({last_period['subject']}) - {today_day}"
        report_key = f"{today}_{period_str}"
        
        # Generate report only if not already generated
        if report_key not in generated_reports:
            try:
                filename = generate_period_excel(last_period, period_str)
                if filename:
                    generated_reports.add(report_key)
                    print(f"✅ Auto-generated report for ended period: {last_period['subject']}")
            except Exception as e:
                print(f"⚠️ Error auto-generating report: {e}")
    
    # Update last period
    last_period = current_period

def allowed_file(filename):
    """Check if uploaded file has allowed extension"""
    ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'heic'}
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def validate_roll_number(roll_no):
    """Validate roll number format and check if already exists"""
    if not roll_no.isdigit() or len(roll_no) != 12:
        return False, "Roll number must be 12 digits"
    
    # Check if roll number is in valid range
    roll_int = int(roll_no)
    if roll_int < 160922737001 or roll_int > 160922737180:
        return False, "Roll number must be between 160922737001 and 160922737180"
    
    # Check if roll number already exists
    if roll_no in roll_nos:
        return False, "Roll number already registered"
    
    return True, "Valid"

def detect_spoofing(frame):
    """Detect if the face is real or fake using multiple techniques"""
    try:
        # Convert to grayscale for analysis
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        
        # 1. Texture Analysis - Real faces have more texture variation
        laplacian_var = cv2.Laplacian(gray, cv2.CV_64F).var()
        if laplacian_var < 100:  # Low texture indicates printed photo
            return False, "Low texture detected - possible photo"
        
        # 2. Color Analysis - Check for natural skin tones
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        face_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_frontalface_default.xml')
        faces = face_cascade.detectMultiScale(gray, 1.3, 5)
        
        if len(faces) > 0:
            x, y, w, h = faces[0]
            face_region = hsv[y:y+h, x:x+w]
            
            # Check hue values for natural skin tones (0-25 and 160-180 in HSV)
            hue = face_region[:,:,0]
            skin_pixels = np.sum((hue >= 0) & (hue <= 25)) + np.sum((hue >= 160) & (hue <= 180))
            total_pixels = hue.size
            skin_ratio = skin_pixels / total_pixels if total_pixels > 0 else 0
            
            if skin_ratio < 0.3:  # Less than 30% skin-like pixels
                return False, "Unnatural color distribution detected"
        
        # 3. Edge Density Analysis - Photos have sharper, more uniform edges
        edges = cv2.Canny(gray, 50, 150)
        edge_density = np.sum(edges > 0) / edges.size
        if edge_density > 0.15:  # Too many sharp edges indicate photo
            return False, "High edge density - possible printed photo"
        
        return True, "Live face detected"
        
    except Exception as e:
        return False, f"Spoofing detection error: {str(e)}"

def enhanced_face_detection(frame):
    """Enhanced face detection with anti-spoofing"""
    # First detect faces normally
    rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    face_locations = face_recognition.face_locations(rgb_frame)
    
    if len(face_locations) == 0:
        return [], False, "No face detected"
    
    # Check for spoofing
    is_live, spoof_msg = detect_spoofing(frame)
    if not is_live:
        return [], False, spoof_msg
    
    # Get face encodings if live face detected
    face_encodings = face_recognition.face_encodings(rgb_frame, face_locations)
    return face_encodings, True, "Live face verified"

def check_face_duplicate(new_encoding):
    """Check if face already exists in registered images"""
    images_dir = app.config['UPLOAD_FOLDER']
    if not os.path.exists(images_dir):
        return False, None
    
    for filename in os.listdir(images_dir):
        # Skip temp files and only check properly named student files
        if (filename.lower().endswith(('.jpg', '.jpeg', '.png')) and 
            not filename.startswith('temp_') and 
            '(' in filename and ')' in filename):
            
            existing_path = os.path.join(images_dir, filename)
            try:
                existing_img = cv2.imread(existing_path)
                existing_rgb = cv2.cvtColor(existing_img, cv2.COLOR_BGR2RGB)
                existing_encodings = face_recognition.face_encodings(existing_rgb)
                
                if existing_encodings:
                    # Compare with very strict threshold to avoid false positives
                    matches = face_recognition.compare_faces([existing_encodings[0]], new_encoding, tolerance=0.2)
                    if matches[0]:
                        return True, filename
            except:
                continue
    
    return False, None

def convert_heic_to_jpg(heic_path):
    """Convert HEIC image to JPG format"""
    try:
        from PIL import Image
        from pillow_heif import register_heif_opener
        register_heif_opener()
        
        # Open HEIC file and convert to RGB
        img = Image.open(heic_path)
        if img.mode != 'RGB':
            img = img.convert('RGB')
        
        # Save as JPG
        jpg_path = heic_path.rsplit('.', 1)[0] + '.jpg'
        img.save(jpg_path, 'JPEG', quality=95)
        
        # Remove original HEIC file
        os.remove(heic_path)
        
        return jpg_path
    except ImportError:
        return None  # pillow-heif not installed
    except Exception as e:
        print(f"Error converting HEIC: {e}")
        return None

def process_registration_image(image_path, roll_no, name):
    """Process uploaded image for face recognition"""
    try:
        # Handle HEIC files
        if image_path.lower().endswith('.heic'):
            converted_path = convert_heic_to_jpg(image_path)
            if converted_path:
                image_path = converted_path
            else:
                return False, "HEIC format not supported. Please install pillow-heif or use JPG/PNG format"
        
        # Load and validate image
        img = cv2.imread(image_path)
        if img is None:
            return False, "Invalid image file"
        
        # Convert to RGB for face_recognition
        rgb_img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
        
        # Detect faces
        face_locations = face_recognition.face_locations(rgb_img)
        if len(face_locations) == 0:
            return False, "No face detected in image"
        
        if len(face_locations) > 1:
            return False, "Multiple faces detected. Please upload image with single face"
        
        # Get face encoding
        face_encodings = face_recognition.face_encodings(rgb_img, face_locations)
        if len(face_encodings) == 0:
            return False, "Could not encode face from image"
        
        # Check for duplicate face
        is_duplicate, existing_file = check_face_duplicate(face_encodings[0])
        if is_duplicate:
            return False, f"This face is already registered in file: {existing_file}. Each person can only register once."
        
        # Rename file to proper format: rollno (name).jpg
        proper_filename = f"{roll_no} ({name}).jpg"
        proper_path = os.path.join(app.config['UPLOAD_FOLDER'], proper_filename)
        
        # Convert and save as JPG
        cv2.imwrite(proper_path, img)
        
        # Remove original if different name
        if image_path != proper_path:
            os.remove(image_path)
        
        return True, "Registration successful"
        
    except Exception as e:
        return False, f"Error processing image: {str(e)}"

def load_face_data():
    global images, roll_nos, names, encodeListKnown
    # Clear existing data
    images.clear()
    roll_nos.clear()
    names.clear()
    encodeListKnown.clear()
    
    path = app.config['UPLOAD_FOLDER']
    
    if os.path.exists(path):
        myList = os.listdir(path)
        for file in myList:
            if '(' in file and ')' in file:
                img = cv2.imread(f'{path}/{file}')
                if img is not None:
                    images.append(img)
                    roll = file.split('(')[0].strip()
                    name = file.split('(')[1].split(')')[0].strip()
                    roll_nos.append(roll)
                    names.append(name)
    else:
        print(f"⚠️ Images directory not found: {path}")
        print("📁 Please create the directory and add student photos in format: rollno (name).jpg")
    
    # Encode faces
    for img in images:
        img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
        encodings = face_recognition.face_encodings(img)
        if len(encodings) > 0:
            encodeListKnown.append(encodings[0])

# Global variables for optimization
frame_count = 0
process_every_n_frames = 3  # Process every 3rd frame for speed
detected_faces = {}  # Store detected faces with timestamps
attendance_blink = {}  # Store attendance marking timestamps for blinking

def generate_frames():
    global camera, frame_count, detected_faces, attendance_blink, camera_active
    
    while True:
        if not camera_active:
            # Generate black frame with "Camera Off" message
            black_frame = np.zeros((480, 640, 3), dtype=np.uint8)
            cv2.putText(black_frame, "CAMERA OFF", (200, 220), cv2.FONT_HERSHEY_SIMPLEX, 2, (255, 255, 255), 3)
            cv2.putText(black_frame, "Click 'Turn On Camera' to start", (120, 280), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (200, 200, 200), 2)
            
            ret, buffer = cv2.imencode('.jpg', black_frame)
            frame = buffer.tobytes()
            yield (b'--frame\r\n'
                   b'Content-Type: image/jpeg\r\n\r\n' + frame + b'\r\n')
            continue
        
        # Initialize camera if not already done
        if camera is None:
            camera = cv2.VideoCapture(0)
            camera.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
            camera.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
            camera.set(cv2.CAP_PROP_FPS, 20)
        
        success, frame = camera.read()
        if not success:
            continue
        
        frame_count += 1
        current_time = datetime.now()
        
        # Process face recognition only every nth frame for speed
        if frame_count % process_every_n_frames == 0:
            # Resize frame for faster processing
            small_frame = cv2.resize(frame, (0, 0), fx=0.2, fy=0.2)
            
            # Use enhanced face detection with anti-spoofing
            face_encodings, is_live, spoof_msg = enhanced_face_detection(small_frame)
            
            # Get face locations for drawing rectangles
            rgb_small_frame = cv2.cvtColor(small_frame, cv2.COLOR_BGR2RGB)
            face_locations = face_recognition.face_locations(rgb_small_frame, model="hog")
            
            # If spoofing detected, show warning on face
            if not is_live and len(face_locations) > 0:
                # Scale up face location and show warning on face
                top, right, bottom, left = [coord * 5 for coord in face_locations[0]]
                face_center_x = (left + right) // 2
                face_center_y = (top + bottom) // 2
                
                # Draw red rectangle around fake face
                cv2.rectangle(frame, (left, top), (right, bottom), (0, 0, 255), 3)
                
                # Show warning text on face center
                cv2.putText(frame, "FAKE FACE!", (face_center_x - 80, face_center_y), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 255), 2)
                cv2.putText(frame, "SPOOFING DETECTED", (face_center_x - 120, face_center_y + 30), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 255), 2)
            
            # Clear old detected faces
            detected_faces.clear()
            
            # Only process if live faces detected
            if is_live and len(face_encodings) > 0:
                for face_encoding, face_location in zip(face_encodings, face_locations):
                    matches = face_recognition.compare_faces(encodeListKnown, face_encoding, tolerance=0.5)
                    face_distances = face_recognition.face_distance(encodeListKnown, face_encoding)
                    
                    if len(face_distances) > 0:
                        best_match_index = np.argmin(face_distances)
                        
                        if matches[best_match_index] and face_distances[best_match_index] < 0.5:
                            roll = roll_nos[best_match_index]
                            name = names[best_match_index]
                            
                            # Scale back up face locations
                            top, right, bottom, left = [coord * 5 for coord in face_location]
                            
                            # Store detected face
                            detected_faces[roll] = {
                                'name': name,
                                'location': (left, top, right, bottom)
                            }
                            
                            # Mark attendance and check if newly marked
                            attendance_marked = mark_period_attendance(roll, name)
                            if attendance_marked:
                                attendance_blink[roll] = current_time
        
        # Draw rectangles for all detected faces
        for roll, face_data in detected_faces.items():
            name = face_data['name']
            left, top, right, bottom = face_data['location']
            
            # Check if should blink (within 10 seconds of attendance marking)
            should_blink = False
            if roll in attendance_blink:
                time_diff = (current_time - attendance_blink[roll]).total_seconds()
                if time_diff <= 10:
                    # Blink every 0.5 seconds for 10 seconds
                    should_blink = (int(time_diff * 2) % 2) == 0
                else:
                    # Remove from blink list after 10 seconds
                    del attendance_blink[roll]
            
            # Draw rectangle (blink if recently marked, otherwise solid)
            if should_blink:
                cv2.rectangle(frame, (left, top), (right, bottom), (0, 255, 0), 4)  # Thicker when blinking
            else:
                cv2.rectangle(frame, (left, top), (right, bottom), (0, 255, 0), 2)  # Normal thickness
            
            # Draw label
            cv2.putText(frame, f"{roll} - {name}", (left, top - 10),
                      cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
        
        # Encode frame with lower quality for speed
        ret, buffer = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, 70])
        frame = buffer.tobytes()
        yield (b'--frame\r\n'
               b'Content-Type: image/jpeg\r\n\r\n' + frame + b'\r\n')

def stop_camera():
    """Stop and release camera"""
    global camera
    if camera is not None:
        camera.release()
        camera = None

@app.route('/api/camera/toggle', methods=['POST'])
def toggle_camera():
    """Toggle camera on/off"""
    global camera_active
    camera_active = not camera_active
    
    if not camera_active:
        stop_camera()
    
    return jsonify({
        'success': True, 
        'camera_active': camera_active,
        'message': 'Camera turned ' + ('on' if camera_active else 'off')
    })

@app.route('/api/camera/status')
def camera_status():
    """Get camera status"""
    return jsonify({'camera_active': camera_active})

@app.route('/register')
def register_page():
    """Show registration form"""
    return render_template('register.html')

@app.route('/student_data')
def student_data():
    """Show student data login form"""
    return render_template('student_data_login.html')

@app.route('/student_data', methods=['POST'])
def student_data_authenticate():
    """Handle student data login"""
    password = request.form.get('password', '')
    if password == app.config['STUDENT_DATA_PASSWORD']:
        return redirect(url_for('student_data_view'))
    else:
        flash('Invalid password', 'error')
        return redirect(url_for('student_data'))

@app.route('/student_data/view')
def student_data_view():
    """Show student data management page"""
    students = []
    images_dir = app.config['UPLOAD_FOLDER']
    
    if os.path.exists(images_dir):
        for filename in os.listdir(images_dir):
            if filename.lower().endswith(('.jpg', '.jpeg', '.png')) and '(' in filename and ')' in filename:
                try:
                    roll_no = filename.split('(')[0].strip()
                    name = filename.split('(')[1].split(')')[0].strip()
                    students.append({
                        'roll_no': roll_no,
                        'name': name,
                        'filename': filename
                    })
                except:
                    continue
    
    # Sort by roll number
    students.sort(key=lambda x: x['roll_no'])
    return render_template('student_data.html', students=students)

@app.route('/delete_student/<roll_no>', methods=['POST'])
def delete_student(roll_no):
    """Delete a student record"""
    try:
        images_dir = app.config['UPLOAD_FOLDER']
        deleted = False
        
        # Find and delete the image file
        for filename in os.listdir(images_dir):
            if filename.startswith(roll_no + ' (') and filename.lower().endswith(('.jpg', '.jpeg', '.png')):
                file_path = os.path.join(images_dir, filename)
                os.remove(file_path)
                deleted = True
                break
        
        if deleted:
            # Reload face data to update system
            load_face_data()
            flash(f'Student {roll_no} deleted successfully', 'success')
        else:
            flash(f'Student {roll_no} not found', 'error')
            
    except Exception as e:
        flash(f'Error deleting student: {str(e)}', 'error')
    
    return redirect(url_for('student_data_view'))

@app.route('/register', methods=['POST'])
def register_student():
    """Handle student registration"""
    try:
        # Get form data
        roll_no = request.form.get('roll_no', '').strip()
        name = request.form.get('name', '').strip()
        
        # Validate inputs
        if not roll_no or not name:
            flash('Roll number and name are required', 'error')
            return redirect(url_for('register_page'))
        
        # Validate roll number
        is_valid, message = validate_roll_number(roll_no)
        if not is_valid:
            flash(message, 'error')
            return redirect(url_for('register_page'))
        
        # Check if file was uploaded
        if 'photo' not in request.files:
            flash('Photo is required', 'error')
            return redirect(url_for('register_page'))
        
        file = request.files['photo']
        if file.filename == '':
            flash('No photo selected', 'error')
            return redirect(url_for('register_page'))
        
        # Validate file type
        if not allowed_file(file.filename):
            flash('Invalid file type. Please upload JPG, PNG, GIF, or HEIC', 'error')
            return redirect(url_for('register_page'))
        
        # Create images directory if it doesn't exist
        os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
        
        # Save uploaded file temporarily
        filename = secure_filename(file.filename)
        temp_path = os.path.join(app.config['UPLOAD_FOLDER'], f"temp_{filename}")
        file.save(temp_path)
        
        # Process the image
        success, message = process_registration_image(temp_path, roll_no, name)
        
        if success:
            # Reload face data to include new student
            load_face_data()
            return render_template('registration_success.html', name=name, roll_no=roll_no)
        else:
            # Remove temp file if processing failed
            if os.path.exists(temp_path):
                os.remove(temp_path)
            flash(message, 'error')
            return redirect(url_for('register_page'))
            
    except Exception as e:
        flash(f'Registration failed: {str(e)}', 'error')
        return redirect(url_for('register_page'))

def save_timetable(timetable_data):
    """Save timetable to JSON file"""
    try:
        with open('backend/timetable.json', 'w') as f:
            json.dump(timetable_data, f, indent=4)
        return True
    except Exception as e:
        print(f"Error saving timetable: {e}")
        return False

@app.route('/admin')
def admin_login():
    """Show admin login form"""
    return render_template('admin_login.html')

@app.route('/admin', methods=['POST'])
def admin_authenticate():
    """Handle admin login"""
    password = request.form.get('password', '')
    if password == app.config['ADMIN_PASSWORD']:
        return redirect(url_for('admin_timetable'))
    else:
        flash('Invalid password', 'error')
        return redirect(url_for('admin_login'))

@app.route('/admin/timetable')
def admin_timetable():
    """Show timetable management page"""
    timetable = load_timetable()
    return render_template('admin_timetable.html', timetable=timetable)

@app.route('/admin/timetable', methods=['POST'])
def update_timetable():
    """Handle timetable updates"""
    try:
        # Get form data
        action = request.form.get('action')
        
        if action == 'add_period':
            day = request.form.get('day')
            subject = request.form.get('subject')
            start_time = request.form.get('start_time')
            end_time = request.form.get('end_time')
            
            if not all([day, subject, start_time, end_time]):
                flash('All fields are required', 'error')
                return redirect(url_for('admin_timetable'))
            
            # Load current timetable
            timetable = load_timetable()
            if not isinstance(timetable, dict):
                timetable = {}
            
            if day not in timetable:
                timetable[day] = []
            
            # Add new period
            new_period = {
                'subject': subject,
                'start': start_time,
                'end': end_time
            }
            
            timetable[day].append(new_period)
            
            # Sort periods by start time
            timetable[day].sort(key=lambda x: x['start'])
            
            if save_timetable(timetable):
                flash(f'Added {subject} to {day}', 'success')
            else:
                flash('Error saving timetable', 'error')
        
        elif action == 'delete_period':
            day = request.form.get('day')
            period_index = int(request.form.get('period_index'))
            
            timetable = load_timetable()
            if day in timetable and 0 <= period_index < len(timetable[day]):
                deleted_subject = timetable[day][period_index]['subject']
                del timetable[day][period_index]
                
                if save_timetable(timetable):
                    flash(f'Deleted {deleted_subject} from {day}', 'success')
                else:
                    flash('Error saving timetable', 'error')
            else:
                flash('Invalid period selection', 'error')
        
        return redirect(url_for('admin_timetable'))
        
    except Exception as e:
        flash(f'Error updating timetable: {str(e)}', 'error')
        return redirect(url_for('admin_timetable'))

@app.route('/success')
def registration_success():
    """Show registration success animation"""
    return render_template('registration_success.html')

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/video_feed')
def video_feed():
    return Response(generate_frames(), mimetype='multipart/x-mixed-replace; boundary=frame')

@app.route('/api/current_period')
def current_period():
    timetable = load_timetable()
    period = get_current_period(timetable)
    today = datetime.now().strftime("%A")
    
    if period:
        period['day'] = today
    
    return jsonify(period)

@app.route('/api/attendance')
def get_attendance():
    attendance = load_attendance()
    today = datetime.now().strftime('%d/%m/%Y')
    return jsonify(attendance.get(today, {}))

@app.route('/api/timetable')
def get_timetable():
    timetable = load_timetable()
    today = datetime.now().strftime("%A")
    
    # Handle new day-wise format
    if isinstance(timetable, dict) and today in timetable:
        return jsonify({
            'today': today,
            'schedule': timetable[today],
            'all_days': timetable
        })
    
    # Handle old format for backward compatibility
    return jsonify({
        'today': today,
        'schedule': timetable if isinstance(timetable, list) else [],
        'all_days': {}
    })

@app.route('/api/generate_report')
def generate_report():
    try:
        filename = generate_current_period_excel()
        if filename:
            return jsonify({'success': True, 'filename': filename})
        else:
            return jsonify({'success': False, 'error': 'No active period or no attendance data'})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})

@app.route('/api/attendance_stats')
def get_attendance_stats():
    """Get attendance stats for current period only"""
    TOTAL_CLASS_STRENGTH = 60  # Fixed class strength
    today = datetime.now().strftime('%d/%m/%Y')
    today_day = datetime.now().strftime("%A")
    
    # Get current period
    timetable = load_timetable()
    current_period = get_current_period(timetable)
    
    if not current_period:
        return jsonify({
            'present_count': 0,
            'total_students': TOTAL_CLASS_STRENGTH,
            'present_students': []
        })
    
    # Get attendance for current period only
    period_str = f"{current_period['start']}-{current_period['end']} ({current_period['subject']}) - {today_day}"
    attendance_data = load_attendance()
    today_attendance = attendance_data.get(today, {})
    current_period_attendance = today_attendance.get(period_str, {})
    
    return jsonify({
        'present_count': len(current_period_attendance),
        'total_students': TOTAL_CLASS_STRENGTH,
        'present_students': list(current_period_attendance.keys())
    })

@app.route('/images/<filename>')
def serve_image(filename):
    """Serve student images"""
    try:
        return send_from_directory(app.config['UPLOAD_FOLDER'], filename)
    except:
        # Return a default avatar if image not found
        return '', 404

@app.route('/api/realtime_data')
def get_realtime_data():
    """Get all real-time data in one call"""
    TOTAL_CLASS_STRENGTH = 60  # Fixed class strength
    # Check for period end and auto-generate report
    check_period_end()
    
    # Current time
    now = datetime.now()
    current_time = now.strftime('%H:%M:%S')
    current_date = now.strftime('%d/%m/%Y')
    current_day = now.strftime('%A')
    
    # Current period
    timetable = load_timetable()
    period = get_current_period(timetable)
    if period:
        period['day'] = current_day
    
    # Attendance stats for current period only
    attendance_data = load_attendance()
    today_attendance = attendance_data.get(current_date, {})
    
    current_period_count = 0
    if period:
        period_str = f"{period['start']}-{period['end']} ({period['subject']}) - {current_day}"
        current_period_attendance = today_attendance.get(period_str, {})
        current_period_count = len(current_period_attendance)
    
    return jsonify({
        'time': current_time,
        'date': current_date,
        'day': current_day,
        'current_period': period,
        'attendance': {
            'present_count': current_period_count,
            'total_students': TOTAL_CLASS_STRENGTH
        }
    })

if __name__ == '__main__':
    load_face_data()
    app.run(debug=os.environ.get('FLASK_DEBUG') == '1', host='127.0.0.1', port=5000)