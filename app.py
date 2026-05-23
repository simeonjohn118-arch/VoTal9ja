from flask import Flask, render_template, request, redirect, url_for, jsonify, flash, session
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from flask_mail import Mail, Message
from werkzeug.utils import secure_filename
from datetime import datetime
import secrets
import requests
import os

app = Flask(__name__)
app.secret_key = 'votal9ja_master_secure_key_2026'

# --- DATABASE CONFIGURATION ---
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///votal9ja_v2.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

# --- OPTIMIZED GMAIL CONFIGURATION ---
app.config['MAIL_SERVER'] = 'smtp.gmail.com'
app.config['MAIL_PORT'] = 465
app.config['MAIL_USE_SSL'] = True
app.config['MAIL_USE_TLS'] = False
app.config['MAIL_USERNAME'] = 'votal9ja@gmail.com' 
app.config['MAIL_PASSWORD'] = 'yakuzaucibqjeeaa' 
app.config['MAIL_DEFAULT_SENDER'] = ('VoTal9ja Official', 'votal9ja@gmail.com')
mail = Mail(app)

# --- PAYSTACK CONFIGURATION ---
PAYSTACK_SECRET_KEY = 'sk_test_9048cdcc0e2a9f84241dae63206c48e11b851f08'

db = SQLAlchemy(app)

# ==========================================
# DATABASE MODELS
# ==========================================

class SystemSetting(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    registration_open = db.Column(db.Boolean, default=True)
    contestant_login_active = db.Column(db.Boolean, default=True)
    maintenance_mode = db.Column(db.Boolean, default=False)
    site_announcement = db.Column(db.String(500), default="")

class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(10)) 
    fullname = db.Column(db.String(100)) 
    email = db.Column(db.String(120), unique=True, nullable=False)
    password = db.Column(db.String(200), nullable=False)
    state = db.Column(db.String(50))
    votes = db.Column(db.Integer, default=0) 
    is_paid = db.Column(db.Boolean, default=False) 
    otp = db.Column(db.String(6)) 
    is_admin = db.Column(db.Boolean, default=False)
    username = db.Column(db.String(50), unique=True, nullable=True)
    full_name = db.Column(db.String(100), nullable=True)
    blocked = db.Column(db.Boolean, default=False) # Handles administrative sacks & contestant bans
    profile_pic = db.Column(db.String(200), nullable=True)
    publicity_photo = db.Column(db.String(200), nullable=True)

    @property
    def name(self):
        return self.fullname if self.fullname else (self.full_name if self.full_name else "Unknown Node")

    @property
    def role(self):
        return "Master Admin" if self.username == "SuperAdmin" else "Sub-Admin"

class PaymentReceipt(db.Model):
    __table_args__ = {'extend_existing': True} 
    id = db.Column(db.Integer, primary_key=True)
    transaction_id = db.Column(db.String(100), unique=True, nullable=False)
    contestant_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    image_path = db.Column(db.String(200))
    status = db.Column(db.String(20), default="Pending")

class VoteTransaction(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    contestant_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    voter_name = db.Column(db.String(100))
    amount_paid = db.Column(db.Float, nullable=False)
    vote_count = db.Column(db.Integer, nullable=False) 
    status = db.Column(db.String(20), default='Pending') 
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)


# --- APP CONFIG FOR COOKIES & UPLOADS ---
app.config.update(
    SESSION_COOKIE_SAMESITE='Lax',
    SESSION_COOKIE_SECURE=False,
    UPLOAD_FOLDER = os.path.join('static', 'uploads'),
    RECEIPT_FOLDER = os.path.join('static', 'receipts')
)

# Ensure required upload directories exist natively
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
os.makedirs(app.config['RECEIPT_FOLDER'], exist_ok=True)


@app.context_processor
def inject_global_settings():
    # Fetch row ID 1 from your specific SystemSetting table
    config = SystemSetting.query.get(1) 
    
    if config:
        return {
            'maintenance_mode': config.maintenance_mode,
            'registration_open': config.registration_open,
            'contestant_login_active': config.contestant_login_active,
            'site_announcement': config.site_announcement
        }
    
    # Fallback defaults if the database table row isn't created yet
    return {
        'maintenance_mode': False,
        'registration_open': True,
        'contestant_login_active': True,
        'site_announcement': ""
    }

# --- MAINTENANCE GUARD ---
@app.before_request
def enforce_portal_rules():
    # Ignore administrative or static file routes so you don't lock yourself out of the admin panel
    if request.path.startswith('/static') or 'admin' in request.path:
        return

    config = SystemSetting.query.get(1)
    if not config:
        return 

    # 1. MAINTENANCE MODE RULE: Block register and login completely
    if config.maintenance_mode:
        restricted_maintenance_routes = ['register', 'login']
        if request.endpoint in restricted_maintenance_routes:
            # Send them to the homepage where the "System Maintenance" card is displayed
            return redirect(url_for('home'))

    # 2. REGISTRATION CLOSED RULE: Completely wall off registration access
    if not config.registration_open:
        if request.endpoint == 'register':
            # If they try to GET the page or POST data, bounce them out
            return redirect(url_for('home'))
        
@app.route('/')
def home():
    try:
        all_contestants = db.session.execute(
            db.select(User).filter_by(is_admin=False, is_paid=True, blocked=False)
        ).scalars().all()
    except Exception:
        all_contestants = []
        
    return render_template('home.html', contestants=all_contestants)

@app.route('/register', methods=['POST'])
def register():
    system = db.session.execute(db.select(SystemSetting)).scalar_one_or_none()
    if system and not system.registration_open:
        flash("Registration is currently closed by the Master Administrator.")
        return redirect(url_for('home'))

    title = request.form.get('title')
    fullname = request.form.get('fullname')
    email = request.form.get('email')
    password = request.form.get('password')
    confirm_password = request.form.get('confirm_password')
    state = request.form.get('state')

    if password != confirm_password:
        flash("Passwords do not match!")
        return redirect(url_for('home'))

    user_exists = db.session.execute(db.select(User).filter_by(email=email)).scalar_one_or_none()
    if user_exists:
        flash("Email already registered!")
        return redirect(url_for('home'))

    verification_code = str(secrets.randbelow(1000000)).zfill(6)
    hashed_pw = generate_password_hash(password, method='pbkdf2:sha256')
    new_user = User(title=title, fullname=fullname, full_name=fullname, email=email, password=hashed_pw, state=state, otp=verification_code, is_admin=False)
    
    db.session.add(new_user)
    db.session.commit()
    
    session['user_id_to_verify'] = new_user.id
    
    try:
        msg = Message("Verify Your VoTal9ja Account",
                      sender=("VoTal9ja Official", app.config['MAIL_USERNAME']),
                      recipients=[email])
        msg.body = f"Hello {fullname},\n\nYour security verification code is: {verification_code}\n\nPlease enter this code to proceed."
        mail.send(msg)
    except Exception as e:
        print(f"Mail Error: {e}")

    return render_template('verify.html', email=email)

@app.route('/verify-otp', methods=['POST'])
def verify_otp():
    entered_otp = request.form.get('otp')
    user_id = session.get('user_id_to_verify') 
    user = db.session.get(User, user_id) if user_id else None

    if user and user.otp == entered_otp:
        user.otp = None
        db.session.commit()
        
        paystack_url = "https://api.paystack.co/transaction/initialize"
        headers = {"Authorization": f"Bearer {PAYSTACK_SECRET_KEY}", "Content-Type": "application/json"}
        data = {
            "email": user.email,
            "amount": 1000000, # ₦10,000 in kobo unit scale
            "callback_url": url_for('payment_callback', _external=True)
        }
        try:
            response = requests.post(paystack_url, json=data, headers=headers)
            res_data = response.json()
            if res_data.get('status'):
                return redirect(res_data['data']['authorization_url'])
        except Exception as e:
            print(f"Paystack Init Error: {e}")
            
        flash("Payment gateway error. Please try again.")
        return redirect(url_for('home'))
    
    flash("Invalid Verification Code.")
    return redirect(url_for('home'))

@app.route('/payment-callback')
def payment_callback():
    reference = request.args.get('reference')
    headers = {"Authorization": f"Bearer {PAYSTACK_SECRET_KEY}"}
    verify_url = f"https://api.paystack.co/transaction/verify/{reference}"
    
    try:
        response = requests.get(verify_url, headers=headers)
        res_data = response.json()

        if res_data.get('status') and res_data['data']['status'] == 'success':
            user_email = res_data['data']['customer']['email']
            user = db.session.execute(db.select(User).filter_by(email=user_email)).scalar_one_or_none()
            if user:
                user.is_paid = True
                db.session.commit()

                try:
                    msg = Message("Congratulations! Your VoTal9ja Registration is Complete",
                                  sender=("VoTal9ja Official", app.config['MAIL_USERNAME']),
                                  recipients=[user.email])
                    msg.body = f"Hello {user.fullname},\n\nCongratulations on reaching this milestone!"
                    mail.send(msg)
                except Exception as e:
                    print(f"Congratulatory Mail Error: {e}")

                session['user_id'] = user.id
                flash("Payment Successful! Welcome to the competition.")
                return redirect(url_for('login'))
    except Exception as e:
        print(f"Callback System Verification Error: {e}")

    flash("Payment verification failed.")
    return redirect(url_for('home'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form.get('email')
        password = request.form.get('password')
        user = db.session.execute(db.select(User).filter_by(email=email)).scalar_one_or_none()

        if user and check_password_hash(user.password, password):
            system = db.session.execute(db.select(SystemSetting)).scalar_one_or_none()
            
            if not user.is_admin and system and not system.contestant_login_active:
                flash("Contestant login portal is temporarily closed.")
                return redirect(url_for('login'))

            if user.blocked:
                flash("Access Denied. Your account has been suspended.")
                return redirect(url_for('login'))

            if user.otp and not user.is_paid:
                session['user_id_to_verify'] = user.id
                flash("Please verify your account first.")
                return render_template('verify.html', email=user.email)
                
            session['user_id'] = user.id
            flash("Login Successful!")
            return redirect(url_for('contestant_dashboard'))
        else:
            flash("Invalid email or password.")
            return redirect(url_for('login'))
    return render_template('login.html')

@app.route('/contestant')
def contestant_dashboard():
    user_id = session.get('user_id')
    current_user = db.session.get(User, user_id) if user_id else None

    if not current_user or current_user.is_admin:
        flash("Please login to access your workspace dashboard.")
        return redirect(url_for('login'))

    if current_user.blocked:
        session.clear()
        flash("Your account access has been suspended by administration.")
        return redirect(url_for('login'))

    voting_link = url_for('vote_for_contestant', contestant_id=current_user.id, _external=True)
    return render_template('contestant.html', user=current_user, voting_link=voting_link)

@app.route('/logout')
def logout():
    session.pop('user_id', None)
    flash("Successfully logged out.")
    return redirect(url_for('login'))


# ==========================================
# VOTING & LEADERBOARD SYSTEM ROUTES
# ==========================================

@app.route('/stats')
@app.route('/ranking')
def ranking():
    leaderboard = db.session.execute(
        db.select(User).filter_by(is_paid=True, blocked=False).order_by(User.votes.desc())
    ).scalars().all()
    return render_template('ranking.html', leaderboard=leaderboard, rankings=leaderboard, active_contest=True)

@app.route('/vote/<int:contestant_id>', methods=['GET', 'POST'])
def vote_for_contestant(contestant_id):
    contestant = db.session.get(User, contestant_id)
    if not contestant or contestant.blocked or contestant.is_admin:
        flash("Contestant profile is unavailable or suspended.")
        return redirect(url_for('ranking'))
        
    if request.method == 'POST':
        contestant.votes += 1
        db.session.commit()
        flash(f"Success! You just voted for {contestant.name}.")
        return redirect(url_for('ranking'))
    return render_template('vote_payment.html', contestant=contestant)

@app.route('/vote/pay/<int:contestant_id>', methods=['GET', 'POST'])
def initiate_vote(contestant_id):
    contestant = db.session.get(User, contestant_id)
    if not contestant:
        flash("Target identity error.")
        return redirect(url_for('ranking'))
        
    if request.method == 'POST':
        amount = float(request.form.get('amount', 0))
        if amount < 50:
            flash("Minimum processing bundle is ₦50 per vote unit.")
            return redirect(request.url)
            
        votes = int(amount / 50)
        voter_name = request.form.get('voter_name', 'Anonymous')

        new_tx = VoteTransaction(
            contestant_id=contestant_id,
            voter_name=voter_name,
            amount_paid=amount,
            vote_count=votes,
            status='Pending'
        )
        db.session.add(new_tx)
        db.session.commit()
        return redirect(url_for('payment_instructions', tx_id=new_tx.id))
    return render_template('vote_payment.html', contestant=contestant)

@app.route('/vote/instructions/<int:tx_id>')
def payment_instructions(tx_id):
    transaction = db.session.get(VoteTransaction, tx_id)
    if not transaction:
        flash("Transaction execution token record missing.")
        return redirect(url_for('ranking'))
    contestant = db.session.get(User, transaction.contestant_id)
    return render_template('payment_instructions.html', tx=transaction, contestant=contestant)

@app.route('/upload-receipt', methods=['POST'])
def upload_receipt():
    user_id = session.get('user_id')
    user = db.session.get(User, user_id) if user_id else None
    
    if not user or user.blocked:
        return redirect(url_for('login'))
        
    trans_id = request.form.get('transaction_id', '').strip()
    file = request.files.get('receipt_image')
    
    existing = db.session.execute(db.select(PaymentReceipt).filter_by(transaction_id=trans_id)).scalar_one_or_none()
    if existing:
        flash("FRAUD ALERT: This Transaction ID has already been used!")
        return redirect(url_for('contestant_dashboard'))
        
    if file and trans_id:
        filename = secure_filename(f"{user_id}_{trans_id}_{file.filename}")
        file.save(os.path.join(app.config['RECEIPT_FOLDER'], filename))
        new_receipt = PaymentReceipt(transaction_id=trans_id, contestant_id=user_id, image_path=filename)
        user.votes += 1 
        db.session.add(new_receipt)
        db.session.commit()
        flash("Vote recorded successfully!")
    return redirect(url_for('contestant_dashboard'))

@app.route('/upload_profile_pic', methods=['POST'])
def upload_profile_pic():
    if 'profile_pic' not in request.files:
        return jsonify(success=False, error="No file part")
    file = request.files['profile_pic']
    user_id = session.get('user_id')
    user = db.session.get(User, user_id) if user_id else None
    
    if not user:
        return jsonify(success=False, error="User context lost")

    if file and file.filename != '':
        filename = f"profile_{user_id}_{secure_filename(file.filename)}"
        file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
        user.profile_pic = filename
        db.session.commit()
        return jsonify(success=True, image_url=url_for('static', filename='uploads/' + filename))
    return jsonify(success=False, error="Upload failed")

@app.route('/upload_publicity_photo', methods=['POST'])
def upload_publicity_photo():
    if 'profile_pic' not in request.files:
        return jsonify(success=False, error="No file part")
    file = request.files['profile_pic']
    user_id = session.get('user_id')
    user = db.session.get(User, user_id) if user_id else None
    
    if not user:
        return jsonify(success=False, error="User context lost")

    if file and file.filename != '':
        filename = f"publicity_{user_id}_{secure_filename(file.filename)}"
        file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
        user.publicity_photo = filename 
        db.session.commit()
        return jsonify(success=True, image_url=url_for('static', filename='uploads/' + filename))
    return jsonify(success=False, error="Upload failed")

@app.route('/rules')
def rules():
    return render_template('rules.html')


# ==========================================
# ADMINISTRATIVE BACKEND MANAGEMENT SECURE REGION
# ==========================================

CATALOG_KEYS = {
    "verification": "verify123",
    "contestants": "admin456",
    "media": "view789",
    "finance": "money000",
    "broadcast": "send111",
    "settings": "secure999",
    "staff": "staff123"
}

@app.route('/admin/settings/save', methods=['POST'])
def save_settings():
    config = SystemSetting.query.get(1)
    if not config:
        config = SystemSetting(id=1) # Seed row 1 if empty
        
    # Read the checkbox statuses from your form names in setting.html
    config.maintenance_mode = 'maintenance_mode' in request.form
    config.registration_open = 'registration_open' in request.form
    config.contestant_login_active = 'contestant_login_active' in request.form
    config.site_announcement = request.form.get('site_announcement', '')
    
    db.session.add(config)
    db.session.commit() # Save updates live
    
    flash("System controls updated successfully!")
    return redirect(url_for('admin_settings')) # Update this to your real settings endpoint
    
    return redirect(url_for('admin_settings'))
@app.route('/admin/master')
def admin_master():
    if not session.get('is_admin'):
        return redirect(url_for('admin_login'))
    return render_template('admin_master.html')

@app.route('/admin/unlock', methods=['POST'])
def unlock_catalog():
    data = request.get_json(silent=True)
    if not data or not session.get('is_admin'):
        return jsonify({"success": False, "message": "Context Access Restrained"}), 400
    catalog = data.get('catalog')
    key = data.get('key')
    if CATALOG_KEYS.get(catalog) == key:
        session[f'unlocked_{catalog}'] = True
        return jsonify({"success": True, "redirect": url_for(f'admin_{catalog}')})
    return jsonify({"success": False, "message": "Invalid Key"})

@app.route('/admin/verification')
def admin_verification():
    if not session.get('is_admin') or not session.get('unlocked_verification'):
        return redirect(url_for('admin_master'))
    return render_template('admin_verification.html', votes=[])

@app.route('/admin/contestants')
def admin_contestants():
    if not session.get('is_admin') or not session.get('unlocked_contestants'):
        return redirect(url_for('admin_master'))
    all_contestants = db.session.execute(db.select(User).filter_by(is_admin=False)).scalars().all()
    return render_template('admin_contestants.html', all_c=all_contestants)

@app.route('/admin/staff')
def admin_staff():
    if not session.get('is_admin') or not session.get('unlocked_staff'):
        return redirect(url_for('admin_master'))
    return redirect(url_for('admin_register'))

@app.route('/admin/register', methods=['GET', 'POST'])
def admin_register():
    if not session.get('is_admin') or not session.get('unlocked_staff'):
        return redirect(url_for('admin_master'))
        
    if request.method == 'POST':
        fullname = request.form.get('fullname')
        username = request.form.get('username') or request.form.get('email')
        email = request.form.get('email') or request.form.get('username')
        password = request.form.get('password')
        
        if not email:
            flash("Error: Email address required.")
            return redirect(url_for('admin_register'))
        
        exists = db.session.execute(db.select(User).filter((User.username == username) | (User.email == email))).scalar_one_or_none()
        if exists:
            flash("Username or Email already mapped to system nodes!")
            return redirect(url_for('admin_register'))
            
        hashed_pw = generate_password_hash(password, method='pbkdf2:sha256')
        new_admin = User(
            fullname=fullname, full_name=fullname, username=username,
            email=email, password=hashed_pw, is_admin=True, is_paid=True
        )
        db.session.add(new_admin)
        db.session.commit()
        flash(f"Sub-Admin {username} successfully registered!")
        return redirect(url_for('admin_master'))
        
    return render_template('admin_register.html')

@app.route('/admin/media-vault')
def admin_media(): 
    if not session.get('is_admin') or not session.get('unlocked_media'):
        return redirect(url_for('admin_master'))
        
    media_files = []
    if os.path.exists(app.config['RECEIPT_FOLDER']):
        files = os.listdir(app.config['RECEIPT_FOLDER'])
        for filename in files:
            file_ext = filename.rsplit('.', 1)[-1].lower()
            media_type = 'image' if file_ext in ['jpg', 'jpeg', 'png', 'webp'] else 'unknown'
            if media_type == 'unknown': continue
            
            media_files.append({
                'id': filename, 'filename': filename, 'type': media_type,
                'contestant_name': "Contestant Node: " + filename.split('_')[0], 
                'user_id': "VTL-" + filename.split('.')[0][-4:], 'date': "2026-ACTIVE"
            })
    return render_template('media_vault.html', media_files=media_files)

@app.route('/admin/finance-ledger')
def admin_finance():
    if not session.get('is_admin') or not session.get('unlocked_finance'):
        return redirect(url_for('admin_master'))
        
    # Complete metrics pipeline directly bound from actual database entries
    paid_users = db.session.execute(db.select(User).filter_by(is_admin=False, is_paid=True)).scalars().all()
    total_reg = len(paid_users) * 10000  # ₦10,000 per slot entry 
    
    vote_transactions = db.session.execute(db.select(VoteTransaction).filter_by(status='Success')).scalars().all()
    total_votes_count = sum(tx.vote_count for tx in vote_transactions)
    total_votes_revenue = sum(tx.amount_paid for tx in vote_transactions)
    
    ground_total = total_reg + total_votes_revenue

    return render_template('finance_ledger.html', registrations=[], total_votes_count=total_votes_count,
                           total_reg=total_reg, total_votes_revenue=total_votes_revenue, ground_total=ground_total)

@app.route('/admin/broadcast', methods=['GET', 'POST'])
def admin_broadcast():
    if not session.get('is_admin') or not session.get('unlocked_broadcast'):
        return redirect(url_for('admin_master'))
        
    if request.method == 'POST':
        recipient_ids = request.form.getlist('ids')
        if not recipient_ids:
            return jsonify({"success": False, "message": "No recipients selected."})
        return jsonify({"success": True, "message": f"Broadcast sent to {len(recipient_ids)} nodes."})

    all_contestants = db.session.execute(db.select(User).filter_by(is_admin=False)).scalars().all()
    return render_template('broadcast.html', contestants=all_contestants)

@app.route('/admin/settings', methods=['GET', 'POST'])
def admin_settings(): 
    if not session.get('is_admin') or not session.get('unlocked_settings'):
        return redirect(url_for('admin_login'))

    system = db.session.execute(db.select(SystemSetting)).scalar_one_or_none()

    if request.method == 'POST':
        data = request.get_json()
        action = data.get('action') 
        status = data.get('status')
        
        # System parameters updates
        if action in ['registration_open', 'contestant_login_active', 'maintenance_mode']:
            setattr(system, action, bool(status))
            db.session.commit()
            return jsonify({"success": True, "message": "System flag saved safely."})
            
        if action == 'site_announcement':
            system.site_announcement = str(status)
            db.session.commit()
            return jsonify({"success": True, "message": "Broadcast ticker altered successfully."})
            
        # Admin Ban/Sack Actions
        if action == 'toggle_admin':
            admin_id = status.get('id')
            should_block = status.get('blocked')
            target_admin = db.session.get(User, admin_id)
            if target_admin and target_admin.is_admin:
                target_admin.blocked = should_block
                db.session.commit()
                return jsonify({"success": True, "message": "Admin clearance state modified."})
                
        # Contestant Ban Actions
        if action == 'toggle_contestant':
            contestant_id = status.get('id')
            should_block = status.get('blocked')
            target_contestant = db.session.get(User, contestant_id)
            if target_contestant and not target_contestant.is_admin:
                target_contestant.blocked = should_block
                db.session.commit()
                return jsonify({"success": True, "message": "Contestant alignment adjusted."})
                
        return jsonify({"success": False, "message": "Unknown workflow configuration instruction."}), 400

    live_admins = db.session.execute(db.select(User).filter_by(is_admin=True)).scalars().all()
    live_contestants = db.session.execute(db.select(User).filter_by(is_admin=False)).scalars().all()

    return render_template('settings.html', system=system, admins=live_admins, contestants=live_contestants)

@app.route('/admin/logout')
def admin_logout():
    session.clear()
    return redirect(url_for('admin_login'))


# ==========================================
# RUNTIME INITIALIZATION BLOCK
# ==========================================
if __name__ == "__main__":
    with app.app_context():
        db.create_all()
        # Seed core System Settings if running on a fresh environment layout configuration 
        if not db.session.execute(db.select(SystemSetting)).scalar_one_or_none():
            initial_settings = SystemSetting(
                registration_open=True,
                contestant_login_active=True,
                maintenance_mode=False,
                site_announcement="Welcome to the Live Audition Modules!"
            )
            db.session.add(initial_settings)
            db.session.commit()
            print("--- System Setting Row Seeded Safely ---")
            
    app.run(debug=True)