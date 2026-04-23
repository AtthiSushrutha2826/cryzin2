from flask import Blueprint, render_template, request, redirect, url_for, flash
from flask_login import login_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from models import db, Admin, Voter, FacePhoto, Candidate, Election
import pickle
import os
import cv2
import numpy as np
from werkzeug.utils import secure_filename
from config import Config

admin_bp = Blueprint('admin', __name__, url_prefix='/admin')

# Initialize Haar Cascade
face_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_frontalface_default.xml')

@admin_bp.before_request
def require_admin():
    if request.endpoint != 'admin.login':
        if not current_user.is_authenticated or not hasattr(current_user, 'role'):
            flash('Access denied. Admins only.', 'error')
            return redirect(url_for('auth.login'))

@admin_bp.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated and hasattr(current_user, 'role'):
        return redirect(url_for('admin.dashboard'))
        
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        
        admin = Admin.query.filter_by(username=username).first()
        if admin and check_password_hash(admin.password_hash, password):
            login_user(admin)
            return redirect(url_for('admin.dashboard'))
        flash('Invalid admin credentials', 'error')
        
    return render_template('admin/login.html.jinja')

@admin_bp.route('/dashboard')
@login_required
def dashboard():
    total_voters = Voter.query.count()
    total_votes = Voter.query.filter_by(has_voted=True).count()
    election = Election.query.first()
    
    return render_template('admin/dashboard.html.jinja', 
                           voters_count=total_voters, 
                           votes_count=total_votes,
                           election=election)

@admin_bp.route('/voters', methods=['GET'])
@login_required
def voters():
    voters = Voter.query.all()
    return render_template('admin/voters.html.jinja', voters=voters)

@admin_bp.route('/candidates', methods=['GET', 'POST'])
@login_required
def candidates():
    if request.method == 'POST':
        name = request.form.get('name')
        party = request.form.get('party')
        constituency = request.form.get('constituency')
        
        if name and party and constituency:
            candidate = Candidate(name=name, party=party, constituency=constituency)
            db.session.add(candidate)
            db.session.commit()
            flash(f'Candidate {name} added for constituency {constituency}', 'success')
            return redirect(url_for('admin.candidates'))
            
    all_candidates = Candidate.query.all()
    return render_template('admin/candidates.html.jinja', candidates=all_candidates)

@admin_bp.route('/register-voter', methods=['GET', 'POST'])
@login_required
def register_voter():
    if request.method == 'POST':
        voter_id = request.form.get('voter_id')
        name = request.form.get('name')
        constituency = request.form.get('constituency')
        password = request.form.get('password')
        photos = request.files.getlist('photos')
        
        if Voter.query.filter_by(voter_id=voter_id).first():
            flash('Voter ID already exists', 'error')
            return redirect(url_for('admin.register_voter'))
            
        if not photos or len(photos) != 5:
            flash('Exactly 5 photos of the voter face are required', 'error')
            return redirect(url_for('admin.register_voter'))
            
        voter = Voter(
            voter_id=voter_id,
            name=name,
            constituency=constituency,
            password_hash=generate_password_hash(password)
        )
        db.session.add(voter)
        db.session.commit()
        
        voter_folder = os.path.join(Config.UPLOAD_FOLDER, str(voter.id))
        os.makedirs(voter_folder, exist_ok=True)
        
        photo_count = 0
        for idx, photo in enumerate(photos, 1):
            if photo.filename:
                filename = secure_filename(f"face_{idx}.jpg")
                path = os.path.join(voter_folder, filename)
                photo.save(path)
                
                # OpenCV Face Extraction
                img = cv2.imread(path)
                gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
                faces = face_cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(30, 30))
                
                if len(faces) == 0:
                    flash(f'No face found in photo #{idx}. Processing skipped for this photo.', 'error')
                    continue
                    
                # Take largest face
                x, y, w, h = max(faces, key=lambda rect: rect[2] * rect[3])
                face_crop = gray[y:y+h, x:x+w]
                face_resized = cv2.resize(face_crop, (150, 150))
                
                face_photo = FacePhoto(
                    voter_id=voter.id,
                    photo_path=path,
                    face_encoding=pickle.dumps(face_resized),
                    photo_number=idx
                )
                db.session.add(face_photo)
                photo_count += 1
                
        db.session.commit()
        
        if photo_count == 5:
            flash(f'Voter {name} registered with 5 face crops successfully', 'success')
        else:
            flash(f'Voter registered, but only {photo_count}/5 faces detected properly.', 'warning')
            
        return redirect(url_for('admin.voters'))
        
    return render_template('admin/register_voter.html.jinja')

@admin_bp.route('/election/toggle', methods=['POST'])
@login_required
def toggle_election():
    election = Election.query.first()
    if election:
        if election.status == 'active':
            election.status = 'completed'
        elif election.status == 'upcoming':
            election.status = 'active'
        db.session.commit()
        flash(f'Election status changed to {election.status}', 'success')
    return redirect(url_for('admin.dashboard'))
