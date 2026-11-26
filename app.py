import re

import os

import json



from datetime import datetime, timedelta

from io import BytesIO

from functools import wraps



from flask import (

    Flask,

    render_template,

    redirect,

    url_for,

    request,

    flash as _flask_flash,

    send_file,

    session

)



from flask_sqlalchemy import SQLAlchemy

from sqlalchemy import text, inspect



from flask_login import (

    LoginManager,

    UserMixin,

    login_user,

    logout_user,

    login_required,

    current_user

)



from flask_socketio import (

    SocketIO,

    join_room,

    emit

)



from werkzeug.security import (

    generate_password_hash,

    check_password_hash

)



from reportlab.pdfgen import canvas





app = Flask(__name__)



app.config['SECRET_KEY'] = os.getenv(

    'SECRET_KEY',

    'nabha-v2-dev-key'

)



app.config['SQLALCHEMY_DATABASE_URI'] = os.getenv(

    'DATABASE_URL',

    'sqlite:///nabha_v2.db'

)



app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False





db = SQLAlchemy(app)



login = LoginManager(app)



login.login_view = 'login'



socketio = SocketIO(

    app,

    cors_allowed_origins='*',
    async_mode='threading'

)





# =========================================================

# DATABASE MODELS

# =========================================================



class User(UserMixin, db.Model):



    id = db.Column(

        db.Integer,

        primary_key=True

    )



    name = db.Column(

        db.String(100)

    )



    email = db.Column(

        db.String(120),

        unique=True

    )



    password = db.Column(

        db.String(255)

    )



    role = db.Column(

        db.String(20)

    )



    village = db.Column(

        db.String(100),

        default=''

    )



    language = db.Column(

        db.String(30),

        default='English'

    )



    phone = db.Column(

        db.String(30),

        default=''

    )



    specialty = db.Column(

        db.String(80),

        default='General Physician'

    )



    available = db.Column(

        db.Boolean,

        default=True

    )



    # Assigned ASHA; NULL means independently registered patient.

    managed_by_worker_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)

    is_asha_managed = db.Column(db.Boolean, nullable=False, default=False)






# Password recovery: separate table, existing User and records unchanged.
class SecurityAnswer(db.Model):
    __tablename__ = 'security_answer'
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), primary_key=True)
    question_id = db.Column(db.Integer, nullable=False)
    answer_hash = db.Column(db.String(255), nullable=False)

SECURITY_QUESTIONS = {
    1: 'What is your childhood nickname?',
    2: 'What was the name of your first school?',
    3: 'What is your favorite food?',
    4: 'What is the name of your first pet?',
}

def normalize_security_answer(answer):
    return ' '.join(answer.strip().casefold().split())

class PlatformLanguage(db.Model):
    __tablename__ = 'platform_language'
    code = db.Column(db.String(12), primary_key=True)
    name = db.Column(db.String(40), nullable=False)
    enabled = db.Column(db.Boolean, nullable=False, default=False)


LANGUAGE_NAMES = {'English': 'English', 'Hindi': 'हिन्दी', 'Marathi': 'मराठी'}


def language_labels():
    labels = dict(LANGUAGE_NAMES)
    for row in PlatformLanguage.query.all():
        labels[row.code] = row.name
    return labels


def enabled_language_names():
    rows = PlatformLanguage.query.filter_by(enabled=True).all()
    enabled = {row.code for row in rows}
    return [name for name in language_labels() if name == 'English' or name in enabled]


class Appointment(db.Model):



    id = db.Column(

        db.Integer,

        primary_key=True

    )



    patient_id = db.Column(

        db.Integer,

        db.ForeignKey('user.id')

    )



    doctor_id = db.Column(

        db.Integer,

        db.ForeignKey('user.id')

    )



    reason = db.Column(

        db.String(300)

    )



    when = db.Column(

        db.String(80)

    )



    mode = db.Column(

        db.String(20),

        default='Video'

    )



    status = db.Column(

        db.String(30),

        default='Booked'

    )



    booked_by_worker_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)



    notes = db.Column(

        db.Text,

        default=''

    )



    diagnosis = db.Column(

        db.Text,

        default=''

    )



    advice = db.Column(

        db.Text,

        default=''

    )



    followup = db.Column(

        db.String(80),

        default=''

    )



    prescription = db.Column(

        db.Text,

        default='[]'

    )



# =========================================================

# DOCTOR AVAILABILITY SLOTS

# =========================================================



class DoctorAvailability(db.Model):



    id = db.Column(

        db.Integer,

        primary_key=True

    )



    doctor_id = db.Column(

        db.Integer,

        db.ForeignKey('user.id'),

        nullable=False

    )



    date = db.Column(

        db.String(20),

        nullable=False

    )



    time = db.Column(

        db.String(20),

        nullable=False

    )



    is_booked = db.Column(

        db.Boolean,

        default=False,

        nullable=False

    )



    appointment_id = db.Column(

        db.Integer,

        db.ForeignKey('appointment.id'),

        nullable=True

    )



    created = db.Column(

        db.DateTime,

        default=datetime.utcnow

    )



    __table_args__ = (

        db.UniqueConstraint(

            'doctor_id',

            'date',

            'time',

            name='uq_doctor_date_time'

        ),

    )



class Message(db.Model):



    id = db.Column(

        db.Integer,

        primary_key=True

    )



    appointment_id = db.Column(

        db.Integer

    )



    sender_id = db.Column(

        db.Integer

    )



    text = db.Column(

        db.Text

    )



    created = db.Column(

        db.DateTime,

        default=datetime.utcnow

    )





class Medicine(db.Model):



    id = db.Column(

        db.Integer,

        primary_key=True

    )



    name = db.Column(

        db.String(100)

    )



    pharmacy = db.Column(

        db.String(120)

    )



    address = db.Column(

        db.String(220),

        default=''

    )



    village = db.Column(

        db.String(100)

    )



    phone = db.Column(

        db.String(30),

        default=''

    )



    stock = db.Column(

        db.Integer,

        default=0

    )



    lat = db.Column(

        db.Float,

        default=20.889

    )



    lng = db.Column(

        db.Float,

        default=74.314

    )





class Vitals(db.Model):



    id = db.Column(

        db.Integer,

        primary_key=True

    )



    patient_id = db.Column(

        db.Integer

    )



    worker_id = db.Column(

        db.Integer

    )



    temperature = db.Column(

        db.String(20)

    )



    bp = db.Column(

        db.String(20)

    )



    spo2 = db.Column(

        db.String(20)

    )



    pulse = db.Column(

        db.String(20)

    )



    note = db.Column(

        db.String(300)

    )



    created = db.Column(

        db.DateTime,

        default=datetime.utcnow

    )





# =========================================================

# LOGIN

# =========================================================



@login.user_loader

def load_user(i):



    return db.session.get(

        User,

        int(i)

    )





def role_required(role):



    def dec(fn):



        @wraps(fn)

        def inner(*a, **k):



            if (

                not current_user.is_authenticated

                or current_user.role != role

            ):



                flash(

                    'This area is restricted.'

                )



                return redirect(

                    url_for('login')

                )



            return fn(

                *a,

                **k

            )



        return inner



    return dec





# =========================================================

# PHARMACY MANAGEMENT (registered before database initialization)
from pharmacy_management import install as install_pharmacy_management
Pharmacy, bootstrap_pharmacies = install_pharmacy_management(app, db, Medicine, role_required)


# COMMON CONTEXT

# =========================================================




# Offline gettext catalogs compiled with Babel. No internet or API key required.
from babel.support import Translations
from functools import lru_cache

@lru_cache(maxsize=3)
def _catalog(language):
    locale = {'Hindi': 'hi', 'Marathi': 'mr'}.get(language)
    if not locale:
        return None
    return Translations.load(os.path.join(app.root_path, 'translations'), locales=[locale], domain='messages')

def ui_text(text):
    language = session.get('lang', 'English')
    if current_user.is_authenticated and current_user.role == 'admin':
        language = 'English'
    if language not in enabled_language_names():
        language = 'English'
    catalog = _catalog(language)
    return catalog.gettext(str(text)) if catalog else text

def flash(message, category='message'):
    # Translate application-generated messages using the current offline catalog.
    return _flask_flash(ui_text(message), category)

@app.context_processor
def common():
    available = enabled_language_names()
    selected = session.get('lang', 'English')
    if current_user.is_authenticated and current_user.role == 'admin':
        selected = 'English'
    elif selected not in available:
        selected = 'English'
    return dict(lang=selected, enabled_languages=available,
                language_labels=language_labels(), t=ui_text)


@app.route('/language/<lang>')
def language(lang):
    available = enabled_language_names()
    if lang not in available:
        flash('This language is not currently available.')
    elif current_user.is_authenticated and current_user.role == 'admin':
        session['lang'] = 'English'
    else:
        session['lang'] = lang
        if current_user.is_authenticated:
            current_user.language = lang
            db.session.commit()
    target = request.referrer or url_for('home')
    # Do not allow external referrer redirects.
    from urllib.parse import urlsplit
    if urlsplit(target).netloc and urlsplit(target).netloc != urlsplit(request.host_url).netloc:
        target = url_for('home')
    return redirect(target)


@app.route('/admin/languages', methods=['POST'])
@role_required('admin')
def update_languages():
    from secrets import compare_digest
    expected = session.get('language_csrf', '')
    provided = request.form.get('csrf_token', '')
    if not expected or not compare_digest(expected, provided):
        return 'Invalid form token', 400
    for row in PlatformLanguage.query.all():
        if row.code != 'English':
            row.enabled = row.code in request.form.getlist('enabled_languages')
    db.session.commit()
    flash('Available languages updated.')
    return redirect(url_for('admin_dashboard') + '#languages')


@app.route('/admin/languages/add', methods=['POST'])
@role_required('admin')
def add_language():
    from secrets import compare_digest
    if not compare_digest(session.get('language_csrf', ''), request.form.get('csrf_token', '')):
        return 'Invalid form token', 400
    code = request.form.get('code', '').strip()
    name = request.form.get('name', '').strip()
    if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]{1,11}', code) or not 2 <= len(name) <= 40:
        flash('Enter a valid language code (2–12 characters) and display name.')
    elif db.session.get(PlatformLanguage, code):
        flash('This language already exists.')
    else:
        db.session.add(PlatformLanguage(code=code, name=name, enabled=False))
        db.session.commit()
        flash('Language added. Enable it and save to show it in the dropdown. Translation content must be added separately.')
    return redirect(url_for('admin_dashboard') + '#languages')


# =========================================================

# HOME

# =========================================================



@app.route('/')

def home():



    return render_template(

        'index.html'

    )





# =========================================================

# REGISTER

# =========================================================



@app.route(

    '/register',

    methods=['GET', 'POST']

)

def register():



    if request.method == 'POST':

        question_id = request.form.get('security_question', type=int)
        answer = normalize_security_answer(request.form.get('security_answer', ''))
        if question_id not in SECURITY_QUESTIONS or not answer:
            flash('Select a security question and enter your answer.')
            return redirect(url_for('register'))
        if not request.form.get('password'):
            flash('Password is required.')
            return redirect(url_for('register'))

        if User.query.filter_by(

            email=request.form['email']

        ).first():



            flash(

                'Email already registered'

            )



            return redirect(

                url_for('register')

            )



        u = User(

            name=request.form['name'],

            email=request.form['email'],

            password=generate_password_hash(

                request.form['password']

            ),

            role='patient',

            village=request.form.get(

                'village',

                ''

            ),

            language=request.form.get(

                'language',

                'English'

            ),

            phone=request.form.get(

                'phone',

                ''

            )

        )



        db.session.add(u)
        db.session.flush()
        db.session.add(SecurityAnswer(
            user_id=u.id, question_id=question_id,
            answer_hash=generate_password_hash(answer)
        ))
        db.session.commit()
        session['lang'] = u.language if u.language in enabled_language_names() else 'English'

        flash(

            'Account created. Please login.'

        )



        return redirect(

            url_for('login')

        )



    return render_template(

        'auth/register.html', security_questions=SECURITY_QUESTIONS

    )





# =========================================================

# LOGIN

# =========================================================



@app.route(

    '/login',

    methods=['GET', 'POST']

)

def login():



    if request.method == 'POST':



        u = User.query.filter_by(

            email=request.form['email']

        ).first()



        if u and u.role == 'patient' and u.is_asha_managed:

            flash('This patient is assisted by a health worker. Please contact your ASHA worker.')

            return redirect(url_for('login'))



        if (

            u

            and check_password_hash(

                u.password,

                request.form['password']

            )

        ):



            login_user(u)

            session['lang'] = u.language if u.language in enabled_language_names() and u.role != 'admin' else 'English'



            # Normal login always opens the user's role-specific dashboard.
            # Password recovery remains available via /forgot-password.
            return redirect(url_for('dashboard'))



        flash(

            'Invalid email or password.'

        )



    return render_template(

        'auth/login.html'

    )





# =========================================================


# =========================================================
# FORGOT PASSWORD / SECURITY QUESTION SETUP
# =========================================================

@app.route('/security-setup', methods=['GET', 'POST'])
@login_required
def security_setup():
    import secrets
    token = session.setdefault('security_setup_csrf', secrets.token_urlsafe(24))
    if request.method == 'POST':
        if not secrets.compare_digest(token, request.form.get('csrf_token', '')):
            return 'Invalid form token', 400
        question_id = request.form.get('security_question', type=int)
        answer = normalize_security_answer(request.form.get('security_answer', ''))
        if question_id not in SECURITY_QUESTIONS or not answer:
            flash('Choose one question and provide an answer.')
        else:
            record = db.session.get(SecurityAnswer, current_user.id)
            if record is None:
                record = SecurityAnswer(user_id=current_user.id)
                db.session.add(record)
            record.question_id = question_id
            record.answer_hash = generate_password_hash(answer)
            db.session.commit()
            flash('Security question saved.')
            return redirect(url_for('dashboard'))
    return render_template('auth/security_setup.html',
                           security_questions=SECURITY_QUESTIONS, csrf_token=token)

@app.route('/forgot-password', methods=['GET', 'POST'])
def forgot_password():
    import secrets
    token = session.setdefault('forgot_csrf', secrets.token_urlsafe(24))
    now = datetime.utcnow()
    blocked_until = session.get('forgot_blocked_until', 0)
    if request.method == 'POST':
        if not secrets.compare_digest(token, request.form.get('csrf_token', '')):
            return 'Invalid form token', 400
        if blocked_until > now.timestamp():
            flash('Too many attempts. Please try again after 15 minutes.')
            return redirect(url_for('forgot_password'))
        email = request.form.get('email', '').strip().lower()
        question_id = request.form.get('security_question', type=int)
        answer = normalize_security_answer(request.form.get('security_answer', ''))
        user = User.query.filter(db.func.lower(User.email) == email).first() if email else None
        record = db.session.get(SecurityAnswer, user.id) if user else None
        correct = bool(user and record and question_id == record.question_id and answer
                       and check_password_hash(record.answer_hash, answer))
        if correct:
            session['forgot_user_id'] = user.id
            session['forgot_verified_at'] = now.timestamp()
            session.pop('forgot_failures', None)
            return redirect(url_for('reset_password'))
        failures = session.get('forgot_failures', 0) + 1
        session['forgot_failures'] = failures
        if failures >= 3:
            session['forgot_blocked_until'] = (now + timedelta(minutes=15)).timestamp()
            session['forgot_failures'] = 0
        flash('Account details or security answer did not match.')
    return render_template('auth/forgot_password.html',
                           security_questions=SECURITY_QUESTIONS, csrf_token=token)

@app.route('/reset-password', methods=['GET', 'POST'])
def reset_password():
    import secrets
    user_id = session.get('forgot_user_id')
    verified_at = session.get('forgot_verified_at', 0)
    if not user_id or datetime.utcnow().timestamp() - verified_at > 300:
        session.pop('forgot_user_id', None)
        session.pop('forgot_verified_at', None)
        flash('Verification expired. Please answer your security question again.')
        return redirect(url_for('forgot_password'))
    token = session.setdefault('reset_csrf', secrets.token_urlsafe(24))
    if request.method == 'POST':
        if not secrets.compare_digest(token, request.form.get('csrf_token', '')):
            return 'Invalid form token', 400
        password = request.form.get('password', '')
        confirm = request.form.get('confirm_password', '')
        if not password or password != confirm:
            flash('Enter matching non-empty passwords.')
        else:
            user = db.session.get(User, user_id)
            if user is None:
                return redirect(url_for('forgot_password'))
            user.password = generate_password_hash(password)
            db.session.commit()
            for key in ('forgot_user_id', 'forgot_verified_at', 'reset_csrf', 'forgot_csrf'):
                session.pop(key, None)
            flash('Password updated. Please log in.')
            return redirect(url_for('login'))
    return render_template('auth/reset_password.html', csrf_token=token)

# LOGOUT

# =========================================================



@app.route('/logout')

@login_required

def logout():



    logout_user()



    return redirect(

        url_for('home')

    )





# =========================================================

# DASHBOARD ROUTER

# =========================================================



@app.route('/dashboard')

@login_required

def dashboard():



    return redirect(

        url_for(

            {

                'patient': 'patient_dashboard',

                'doctor': 'doctor_dashboard',

                'worker': 'worker_dashboard',

                'admin': 'admin_dashboard'

            }[current_user.role]

        )

    )





# =========================================================

# PATIENT DASHBOARD

# =========================================================



@app.route('/patient')

@role_required('patient')

def patient_dashboard():



    aps = (

        Appointment.query

        .filter_by(

            patient_id=current_user.id

        )

        .order_by(

            Appointment.id.desc()

        )

        .all()

    )



    return render_template(

        'patient/dashboard.html',

        appointments=aps,

        doctors=User.query.filter_by(

            role='doctor'

        ).all()

    )



# =========================================================

# PATIENT APPOINTMENTS

# =========================================================



@app.route('/appointments')

@role_required('patient')

def patient_appointments():



    appointments = (

        Appointment.query

        .filter_by(

            patient_id=current_user.id

        )

        .order_by(

            Appointment.id.desc()

        )

        .all()

    )



    doctor_ids = {

        appointment.doctor_id

        for appointment in appointments

    }



    if doctor_ids:

        doctor_users = (

            User.query

            .filter(

                User.id.in_(doctor_ids)

            )

            .all()

        )

    else:

        doctor_users = []



    doctors = {

        doctor.id: doctor

        for doctor in doctor_users

    }



    return render_template(

        'patient/appointments.html',

        appointments=appointments,

        doctors=doctors

    )

# =========================================================

# DOCTORS

# =========================================================



@app.route('/doctors')

@role_required('patient')

def doctors():



    return render_template(

        'patient/doctors.html',

        doctors=User.query.filter_by(

            role='doctor'

        ).all()

    )





# =========================================================

# BOOK APPOINTMENT

# =========================================================



@app.route(

    '/book/<int:doctor_id>',

    methods=['GET', 'POST']

)

@role_required('patient')

def book(doctor_id):



    doctor = db.session.get(

        User,

        doctor_id

    )



    if (

        not doctor

        or doctor.role != 'doctor'

    ):



        return (

            'Doctor not found',

            404

        )



    available_slots = (

        DoctorAvailability.query

        .filter_by(

            doctor_id=doctor_id,

            is_booked=False

        )

        .order_by(

            DoctorAvailability.date.asc(),

            DoctorAvailability.time.asc()

        )

        .all()

    )



    if request.method == 'POST':



        slot_id = request.form.get(

            'slot_id',

            type=int

        )



        if not slot_id:



            flash(

                'Please select an available appointment slot.'

            )



            return redirect(

                url_for(

                    'book',

                    doctor_id=doctor_id

                )

            )



        slot = (

            DoctorAvailability.query

            .filter_by(

                id=slot_id,

                doctor_id=doctor_id

            )

            .first()

        )



        if not slot:



            flash(

                'The selected appointment slot does not exist.'

            )



            return redirect(

                url_for(

                    'book',

                    doctor_id=doctor_id

                )

            )



        if slot.is_booked:



            flash(

                'Sorry, this appointment slot has already been booked. '

                'Please select another time.'

            )



            return redirect(

                url_for(

                    'book',

                    doctor_id=doctor_id

                )

            )



        if not doctor.available:



            flash(

                'This doctor is currently unavailable for consultations.'

            )



            return redirect(

                url_for('doctors')

            )



        appointment_when = (

            f'{slot.date}T{slot.time}'

        )



        appointment = Appointment(

            patient_id=current_user.id,

            doctor_id=doctor_id,

            reason=request.form.get(

                'reason',

                ''

            ),

            when=appointment_when,

            mode=request.form.get(

                'mode',

                'Video'

            ),

            status='Booked'

        )



        db.session.add(

            appointment

        )



        db.session.flush()



        slot.is_booked = True

        slot.appointment_id = appointment.id



        db.session.commit()



        return redirect(

            url_for(

                'appointment_confirmation',

                aid=appointment.id

            )

        )



    return render_template(

        'patient/book.html',

        doctor=doctor,

        available_slots=available_slots

    )



# =========================================================

# APPOINTMENT CONFIRMATION

# =========================================================



@app.route(

    '/appointment/<int:aid>/confirmation'

)

@role_required('patient')

def appointment_confirmation(aid):



    appointment = db.session.get(

        Appointment,

        aid

    )



    if not appointment:



        return (

            'Appointment not found',

            404

        )



    if (

        appointment.patient_id

        != current_user.id

    ):



        return (

            'Unauthorized',

            403

        )



    doctor = db.session.get(

        User,

        appointment.doctor_id

    )



    return render_template(

        'patient/confirmation.html',

        appointment=appointment,

        doctor=doctor

    )



# =========================================================

# CANCEL APPOINTMENT

# =========================================================



@app.route(

    '/appointment/<int:aid>/cancel'

)

@login_required

def cancel_appointment(aid):



    a = db.session.get(

        Appointment,

        aid

    )



    if (

        not a

        or (

            a.patient_id != current_user.id

            and a.doctor_id != current_user.id

        )

    ):



        return (

            'Unauthorized',

            403

        )



    if a.status == 'Cancelled':



        flash(

            'Appointment is already cancelled.'

        )



        return redirect(

            url_for('dashboard')

        )



    a.status = 'Cancelled'



    slot = (

        DoctorAvailability.query

        .filter_by(

            appointment_id=a.id

        )

        .first()

    )



    if slot:



        slot.is_booked = False

        slot.appointment_id = None



    db.session.commit()



    flash(

        'Appointment cancelled. The time slot is available again.'

    )



    return redirect(

        url_for('dashboard')

    )



# =========================================================

# SYMPTOM CHECKER

# =========================================================



@app.route(

    '/symptoms',

    methods=['GET', 'POST']

)

@role_required('patient')

def symptoms():



    result = None



    categories = {



        'General': [

            'Fever',

            'Chills',

            'Fatigue',

            'Weakness',

            'Loss of appetite',

            'Weight loss',

            'Night sweats'

        ],



        'Respiratory': [

            'Cough',

            'Breathing difficulty',

            'Wheezing',

            'Sore throat',

            'Runny nose',

            'Chest congestion'

        ],



        'Heart & Circulation': [

            'Chest pain',

            'Palpitations',

            'Dizziness',

            'Leg swelling',

            'Fainting'

        ],



        'Digestive': [

            'Stomach pain',

            'Nausea',

            'Vomiting',

            'Diarrhea',

            'Constipation',

            'Heartburn',

            'Bloating'

        ],



        'Neurological': [

            'Headache',

            'Migraine',

            'Numbness',

            'Tingling',

            'Confusion',

            'Seizure'

        ],



        'Skin': [

            'Rash',

            'Itching',

            'Redness',

            'Swelling',

            'Wound',

            'Skin infection'

        ],



        'Musculoskeletal': [

            'Joint pain',

            'Back pain',

            'Muscle pain',

            'Neck pain',

            'Joint swelling'

        ],



        'ENT & Eyes': [

            'Ear pain',

            'Hearing problem',

            'Eye redness',

            'Blurred vision',

            'Nasal congestion'

        ],



        'Urinary': [

            'Painful urination',

            'Frequent urination',

            'Blood in urine',

            'Lower abdominal pain'

        ],



        'Women’s Health': [

            'Menstrual pain',

            'Irregular periods',

            'Pregnancy concern',

            'Vaginal discharge'

        ]

    }



    if request.method == 'POST':



        s = request.form.getlist(

            'symptom'

        )



        other = request.form.get(

            'other',

            ''

        ).strip()



        if other:



            s.append(

                other

            )



        try:



            temp = float(

                request.form.get(

                    'temperature'

                )

                or 98.6

            )



        except (ValueError, TypeError):



            temp = 98.6



        if (

            (

                'Chest pain' in s

                and 'Breathing difficulty' in s

            )

            or 'Seizure' in s

            or 'Fainting' in s

        ):



            result = (

                'EMERGENCY',

                'Red-flag symptoms detected. Seek urgent medical care or call emergency services.',

                'danger',

                s

            )



        elif (

            temp >= 103

            or 'Breathing difficulty' in s

        ):



            result = (

                'HIGH',

                'Prompt clinical assessment is recommended.',

                'warning',

                s

            )



        elif (

            temp >= 100

            or len(s) >= 3

        ):



            result = (

                'MODERATE',

                'Book a clinician consultation, especially if symptoms persist or worsen.',

                'info',

                s

            )



        else:



            result = (

                'LOW',

                'Monitor symptoms, rest and seek care if symptoms persist or worsen.',

                'success',

                s

            )



    return render_template(

        'patient/symptoms.html',

        categories=categories,

        result=result

    )





# =========================================================

# MEDICINES

# =========================================================



@app.route('/medicines')

@role_required('patient')

def medicines():



    return render_template(

        'patient/medicines.html',

        medicines=Medicine.query.all()

    )





# =========================================================

# HEALTH RECORDS

# =========================================================



@app.route('/records')

@role_required('patient')

def records():



    return render_template(

        'patient/records.html',



        appointments=(

            Appointment.query

            .filter_by(

                patient_id=current_user.id

            )

            .order_by(

                Appointment.id.desc()

            )

            .all()

        ),



        vitals=(

            Vitals.query

            .filter_by(

                patient_id=current_user.id

            )

            .order_by(

                Vitals.id.desc()

            )

            .all()

        )

    )





# =========================================================

# PATIENT FOLLOW-UP

# =========================================================



@app.route('/follow-up')

@role_required('patient')

def followup():



    completed_appointments = (

        Appointment.query

        .filter_by(

            patient_id=current_user.id,

            status='Completed'

        )

        .order_by(

            Appointment.id.desc()

        )

        .all()

    )



    upcoming_followup = None



    for appointment in completed_appointments:



        if (

            appointment.followup

            and appointment.followup.strip()

        ):



            upcoming_followup = appointment

            break



    doctor_ids = {

        appointment.doctor_id

        for appointment

        in completed_appointments

    }



    if upcoming_followup:



        doctor_ids.add(

            upcoming_followup.doctor_id

        )



    doctor_users = (

        User.query

        .filter(

            User.id.in_(doctor_ids)

        )

        .all()

        if doctor_ids

        else []

    )



    doctors_map = {

        doctor.id: doctor

        for doctor

        in doctor_users

    }



    return render_template(

        'patient/followup.html',

        upcoming_followup=upcoming_followup,

        past_appointments=completed_appointments,

        doctors=doctors_map

    )





# =========================================================

# DOCTOR DASHBOARD

# =========================================================



@app.route('/doctor')

@role_required('doctor')

def doctor_dashboard():



    return render_template(

        'doctor/dashboard.html',



        appointments=(

            Appointment.query

            .filter_by(

                doctor_id=current_user.id

            )

            .order_by(

                Appointment.id.desc()

            )

            .all()

        ),



        users={

            u.id: u

            for u

            in User.query.all()

        },

        availability_slots=(

            DoctorAvailability.query

            .filter_by(doctor_id=current_user.id)

            .order_by(DoctorAvailability.date.asc(), DoctorAvailability.time.asc())

            .all()

        )

    )





# =========================================================

# DOCTOR AVAILABILITY

# =========================================================



@app.route('/doctor/availability')

@role_required('doctor')

def toggle_availability():



    current_user.available = (

        not current_user.available

    )



    db.session.commit()



    return redirect(

        url_for(

            'doctor_dashboard'

        )

    )





# =========================================================

# DOCTOR: ADD AND DELETE APPOINTMENT SLOTS

# =========================================================



@app.route('/doctor/availability/slot', methods=['POST'])

@role_required('doctor')

def add_availability_slot():

    date_text = request.form.get('date', '').strip()

    time_text = request.form.get('time', '').strip()



    try:

        slot_datetime = datetime.strptime(f'{date_text} {time_text}', '%Y-%m-%d %H:%M')

    except ValueError:

        flash('Please enter a valid date and time.')

        return redirect(url_for('doctor_dashboard') + '#availability-section')



    if slot_datetime <= datetime.now():

        flash('Please select a future date and time.')

        return redirect(url_for('doctor_dashboard') + '#availability-section')



    existing = DoctorAvailability.query.filter_by(

        doctor_id=current_user.id,

        date=date_text,

        time=time_text

    ).first()

    if existing:

        flash('You already have a slot at this date and time.')

        return redirect(url_for('doctor_dashboard') + '#availability-section')



    db.session.add(DoctorAvailability(

        doctor_id=current_user.id,

        date=date_text,

        time=time_text,

        is_booked=False

    ))

    db.session.commit()

    flash('Availability slot added successfully.')

    return redirect(url_for('doctor_dashboard') + '#availability-section')





@app.route('/doctor/availability/slot/<int:slot_id>/delete', methods=['POST'])

@role_required('doctor')

def delete_availability_slot(slot_id):

    slot = DoctorAvailability.query.filter_by(

        id=slot_id,

        doctor_id=current_user.id

    ).first()



    if slot is None:

        flash('Slot not found.')

    elif slot.is_booked or slot.appointment_id is not None:

        flash('Booked slots cannot be removed.')

    else:

        db.session.delete(slot)

        db.session.commit()

        flash('Availability slot removed.')



    return redirect(url_for('doctor_dashboard') + '#availability-section')





# =========================================================

# CONSULTATION ACCESS CONTROL

# =========================================================


def consultation_join_state(appointment):
    """Return (allowed, message) using the server's local appointment timezone."""
    if appointment is None:
        return False, 'Appointment not found.'
    if (appointment.status or '').lower() != 'booked':
        return False, 'This appointment is not active.'
    try:
        start = datetime.fromisoformat(appointment.when)
        if start.tzinfo is not None:
            return False, 'Appointment timezone format is not supported.'
    except (ValueError, TypeError):
        return False, 'Appointment date or time is invalid.'
    if datetime.now() < start - timedelta(minutes=5):
        return False, 'You can join this consultation starting 5 minutes before its scheduled time.'
    return True, ''


@app.context_processor
def consultation_join_context():
    return {'consultation_join_state': consultation_join_state}


def can_access_consultation(appointment, user):
    """Doctor, independent patient, or the patient's assigned ASHA worker."""
    if appointment is None or not user.is_authenticated:
        return False
    if not consultation_join_state(appointment)[0]:
        return False
    if user.role == 'doctor':
        return appointment.doctor_id == user.id
    if user.role == 'patient':
        return appointment.patient_id == user.id and not user.is_asha_managed
    if user.role == 'worker':
        patient = db.session.get(User, appointment.patient_id)
        return bool(
            patient is not None
            and patient.role == 'patient'
            and patient.is_asha_managed
            and patient.managed_by_worker_id == user.id
        )
    return False


# =========================================================

# CONSULTATION

# =========================================================



@app.route(

    '/consult/<int:aid>',

    methods=['GET', 'POST']

)

@login_required

def consult(aid):



    a = db.session.get(

        Appointment,

        aid

    )



    if a is not None and not consultation_join_state(a)[0] and current_user.is_authenticated:
        # Keep unauthorized users from learning appointment details.
        if current_user.id in (a.patient_id, a.doctor_id) or (
            current_user.role == 'worker' and
            (lambda p: p is not None and p.is_asha_managed and p.managed_by_worker_id == current_user.id)(
                db.session.get(User, a.patient_id))
        ):
            if request.method == 'GET' and (a.status or '').lower() == 'booked' and a.when and re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}', a.when):
                doctor = db.session.get(User, a.doctor_id)
                patient = db.session.get(User, a.patient_id)
                return render_template(
                    'consult_waiting.html',
                    appointment=a,
                    doctor=doctor,
                    patient=patient,
                    server_now=datetime.now().isoformat(timespec='seconds'),
                    join_open_at=(datetime.fromisoformat(a.when) - timedelta(minutes=5)).isoformat(timespec='seconds')
                )
            return consultation_join_state(a)[1], 403

    if not can_access_consultation(a, current_user):



        return (

            'Unauthorized',

            403

        )



    if (

        request.method == 'POST'

        and current_user.role == 'doctor'

    ):



        meds = []



        names = request.form.getlist(

            'med_name[]'

        )



        strengths = request.form.getlist(

            'strength[]'

        )



        dosages = request.form.getlist(

            'dosage[]'

        )



        timings = request.form.getlist(

            'timing[]'

        )



        food = request.form.getlist(

            'food[]'

        )



        durations = request.form.getlist(

            'duration[]'

        )



        instructions = request.form.getlist(

            'instructions[]'

        )



        for i, n in enumerate(names):



            if n.strip():



                meds.append(

                    {

                        'name': n,



                        'strength': (

                            strengths[i]

                            if i < len(strengths)

                            else ''

                        ),



                        'dosage': (

                            dosages[i]

                            if i < len(dosages)

                            else ''

                        ),



                        'timing': (

                            timings[i]

                            if i < len(timings)

                            else ''

                        ),



                        'food': (

                            food[i]

                            if i < len(food)

                            else ''

                        ),



                        'duration': (

                            durations[i]

                            if i < len(durations)

                            else ''

                        ),



                        'instructions': (

                            instructions[i]

                            if i < len(instructions)

                            else ''

                        )

                    }

                )



        a.notes = request.form.get(

            'notes',

            ''

        )



        a.diagnosis = request.form.get(

            'diagnosis',

            ''

        )



        a.advice = request.form.get(

            'advice',

            ''

        )



        a.followup = request.form.get(

            'followup',

            ''

        )



        a.prescription = json.dumps(

            meds

        )



        a.status = 'Completed'



        db.session.commit()



        flash(

            'Consultation completed and prescription saved.'

        )



        return redirect(

            url_for(

                'doctor_dashboard'

            )

        )



    msgs = (

        Message.query

        .filter_by(

            appointment_id=aid

        )

        .order_by(

            Message.created

        )

        .all()

    )



    users = {

        u.id: u

        for u

        in User.query.all()

    }



    patient = db.session.get(

        User,

        a.patient_id

    )



    vitals = (

        Vitals.query

        .filter_by(

            patient_id=a.patient_id

        )

        .order_by(

            Vitals.id.desc()

        )

        .first()

    )



    return render_template(

        'consult.html',

        a=a,

        msgs=msgs,

        users=users,

        patient=patient,

        vitals=vitals

    )





# =========================================================

# PRESCRIPTION VIEW

# =========================================================



@app.route(

    '/prescription/<int:aid>'

)

@login_required

def prescription_view(aid):



    appointment = db.session.get(

        Appointment,

        aid

    )



    if not appointment:



        return (

            'Prescription not found',

            404

        )



    record_patient = db.session.get(User, appointment.patient_id)

    worker_allowed = (current_user.role == 'worker' and record_patient is not None

                      and record_patient.is_asha_managed

                      and record_patient.managed_by_worker_id == current_user.id)

    if not worker_allowed and current_user.id not in [

        appointment.patient_id,

        appointment.doctor_id

    ]:



        return (

            'Unauthorized',

            403

        )



    patient = db.session.get(

        User,

        appointment.patient_id

    )



    doctor = db.session.get(

        User,

        appointment.doctor_id

    )



    try:



        medicines = json.loads(

            appointment.prescription

            or '[]'

        )



    except (

        json.JSONDecodeError,

        TypeError

    ):



        medicines = []



    prescription_date = (

        appointment.when

    )



    if appointment.when:



        try:



            raw_date = (

                appointment.when

                .split('T')[0]

            )



            parsed_date = (

                datetime.strptime(

                    raw_date,

                    '%Y-%m-%d'

                )

            )



            prescription_date = (

                parsed_date.strftime(

                    '%d %B %Y'

                )

            )



        except (

            ValueError,

            AttributeError

        ):



            prescription_date = (

                appointment.when

            )



    return render_template(

        'patient/prescription.html',

        appointment=appointment,

        patient=patient,

        doctor=doctor,

        medicines=medicines,

        prescription_date=prescription_date

    )





# =========================================================

# PRESCRIPTION PDF

# =========================================================



@app.route(

    '/prescription/<int:aid>.pdf'

)

@login_required

def prescription_pdf(aid):



    a = db.session.get(

        Appointment,

        aid

    )



    if not a:



        return (

            'Prescription not found',

            404

        )



    record_patient = db.session.get(User, a.patient_id)

    worker_allowed = (current_user.role == 'worker' and record_patient is not None

                      and record_patient.is_asha_managed

                      and record_patient.managed_by_worker_id == current_user.id)

    if not worker_allowed and current_user.id not in [

        a.patient_id,

        a.doctor_id

    ]:



        return (

            'Unauthorized',

            403

        )



    patient = db.session.get(

        User,

        a.patient_id

    )



    doctor = db.session.get(

        User,

        a.doctor_id

    )



    try:



        meds = json.loads(

            a.prescription

            or '[]'

        )



    except (

        json.JSONDecodeError,

        TypeError

    ):



        meds = []



    b = BytesIO()



    c = canvas.Canvas(b)



    c.setFont(

        'Helvetica-Bold',

        20

    )



    c.drawString(

        55,

        800,

        'NABHA RURAL TELEMEDICINE'

    )



    c.setFont(

        'Helvetica',

        10

    )



    c.drawString(

        55,

        783,

        'Digital Prescription'

    )



    c.line(

        55,

        773,

        540,

        773

    )



    c.setFont(

        'Helvetica-Bold',

        11

    )



    c.drawString(

        55,

        750,

        f'Patient: {patient.name}'

    )



    c.drawString(

        310,

        750,

        f'Doctor: {doctor.name}'

    )



    c.setFont(

        'Helvetica',

        10

    )



    c.drawString(

        55,

        732,

        f'Village: {patient.village}'

    )



    c.drawString(

        310,

        732,

        f'Specialty: {doctor.specialty}'

    )



    c.drawString(

        55,

        714,

        f'Appointment: #{a.id} | {a.when}'

    )



    y = 685



    c.setFont(

        'Helvetica-Bold',

        11

    )



    c.drawString(

        55,

        y,

        'Diagnosis'

    )



    y -= 18



    c.setFont(

        'Helvetica',

        10

    )



    c.drawString(

        55,

        y,

        (

            a.diagnosis

            or 'Not specified'

        )[:90]

    )



    y -= 30



    c.setFont(

        'Helvetica-Bold',

        11

    )



    c.drawString(

        55,

        y,

        'Rx - Medicines'

    )



    y -= 22



    for idx, m in enumerate(

        meds,

        1

    ):



        c.setFont(

            'Helvetica-Bold',

            10

        )



        c.drawString(

            60,

            y,

            (

                f"{idx}. "

                f"{m.get('name', '')} "

                f"{m.get('strength', '')}"

            )

        )



        y -= 15



        c.setFont(

            'Helvetica',

            9

        )



        c.drawString(

            75,

            y,

            (

                f"Dose: {m.get('dosage', '')} | "

                f"Timing: {m.get('timing', '')} | "

                f"{m.get('food', '')} | "

                f"Duration: {m.get('duration', '')}"

            )[:100]

        )



        y -= 14



        if m.get(

            'instructions'

        ):



            c.drawString(

                75,

                y,

                (

                    'Instructions: '

                    + m.get(

                        'instructions',

                        ''

                    )[:75]

                )

            )



            y -= 14



        y -= 8



    c.setFont(

        'Helvetica-Bold',

        11

    )



    c.drawString(

        55,

        y,

        'Advice'

    )



    y -= 17



    c.setFont(

        'Helvetica',

        10

    )



    c.drawString(

        55,

        y,

        (

            a.advice

            or 'Follow clinician advice.'

        )[:90]

    )



    y -= 25



    c.setFont(

        'Helvetica-Bold',

        11

    )



    c.drawString(

        55,

        y,

        'Follow-up'

    )



    c.setFont(

        'Helvetica',

        10

    )



    c.drawString(

        125,

        y,

        a.followup

        or 'As needed'

    )



    c.setFont(

        'Helvetica-Oblique',

        8

    )



    c.drawString(

        55,

        60,

        'Computer-generated educational project prescription. Not valid for unsupervised real-world medical use.'

    )



    c.save()



    b.seek(0)



    return send_file(

        b,

        download_name=(

            f'Nabha-Prescription-{aid}.pdf'

        ),

        as_attachment=True,

        mimetype='application/pdf'

    )





# =========================================================

# HEALTH WORKER

# =========================================================



@app.route(

    '/worker',

    methods=['GET', 'POST']

)

@role_required('worker')

def worker_dashboard():

    if request.method == 'POST':

        patient_id = request.form.get('patient_id', type=int)

        patient = db.session.get(User, patient_id) if patient_id else None

        if not patient or patient.role != 'patient' or patient.managed_by_worker_id != current_user.id or not patient.is_asha_managed:

            flash('Please select a valid patient.')

            return redirect(url_for('worker_dashboard') + '#vitals')



        temperature = request.form.get('temperature', '').strip().replace('°F', '').replace('°', '')

        bp = request.form.get('bp', '').strip().replace(' ', '')

        spo2 = request.form.get('spo2', '').strip().replace('%', '')

        pulse = request.form.get('pulse', '').strip().lower().replace('bpm', '').strip()



        # Allow 12060 -> 120/60 and 12080 -> 120/80, or explicit 120/60.

        if bp.isdigit() and len(bp) in (5, 6):

            bp = bp[:3] + '/' + bp[3:]

        bp_match = re.fullmatch(r'(\d{2,3})/(\d{2,3})', bp)

        try:

            temp_value = float(temperature)

            oxygen_value = int(spo2)

            pulse_value = int(pulse)

            valid = (90 <= temp_value <= 110 and 50 <= oxygen_value <= 100

                     and 30 <= pulse_value <= 250 and bp_match is not None)

            if bp_match:

                systolic, diastolic = map(int, bp_match.groups())

                valid = valid and 60 <= systolic <= 250 and 30 <= diastolic <= 150 and systolic > diastolic

        except ValueError:

            valid = False

        if not valid:

            flash('Enter valid vitals: temperature in °F, BP as 12060 or 120/60, SpO₂ as a number, and pulse as a number.')

            return redirect(url_for('worker_dashboard') + '#vitals')



        db.session.add(Vitals(

            patient_id=patient.id,

            worker_id=current_user.id,

            temperature=f'{temp_value:g}°F',

            bp=bp,

            spo2=f'{oxygen_value}%',

            pulse=f'{pulse_value} bpm',

            note=request.form.get('note', '').strip()

        ))

        db.session.commit()

        flash('Vitals recorded for ' + patient.name)

        return redirect(url_for('worker_dashboard') + '#vitals')



    patients = User.query.filter_by(role='patient', managed_by_worker_id=current_user.id, is_asha_managed=True).order_by(User.name).all()

    patient_ids = [p.id for p in patients]

    appointments = (Appointment.query.filter(Appointment.patient_id.in_(patient_ids))

                    .order_by(Appointment.id.desc()).all()) if patient_ids else []

    latest_appointments = {}

    for ap in appointments:

        latest_appointments.setdefault(ap.patient_id, ap)

    vitals_rows = (Vitals.query.filter(Vitals.patient_id.in_(patient_ids))

                   .order_by(Vitals.id.desc()).all()) if patient_ids else []

    latest_vitals = {}

    for v in vitals_rows:

        latest_vitals.setdefault(v.patient_id, v)

    return render_template(

        'worker/dashboard.html', patients=patients,

        doctors=User.query.filter_by(role='doctor').all(),

        vitals=vitals_rows[:10], assigned_appointments=appointments,

        latest_appointments=latest_appointments, latest_vitals=latest_vitals,

        users={u.id: u for u in User.query.all()}

    )





# =========================================================

# WORKER REGISTER PATIENT

# =========================================================



@app.route(

    '/worker/register-patient',

    methods=['POST']

)

@role_required('worker')

def worker_register_patient():



    name = request.form.get('name', '').strip()

    email = request.form.get('email', '').strip().lower()

    phone = re.sub(r'\D', '', request.form.get('phone', ''))

    village = request.form.get('village', '').strip()

    language = request.form.get('language', 'English')

    if not re.fullmatch(r"[A-Za-z][A-Za-z .'-]{1,99}", name):

        flash('Enter a valid patient name (at least 2 letters).')

        return redirect(url_for('worker_dashboard') + '#register')

    if not re.fullmatch(r'[6-9][0-9]{9}', phone):

        flash('Enter a valid 10-digit Indian mobile number.')

        return redirect(url_for('worker_dashboard') + '#register')

    if email and not re.fullmatch(r'[^\s@]+@[^\s@]+**\\.**[^\s@]+', email):

        flash('Enter a valid email address or leave it blank.')

        return redirect(url_for('worker_dashboard') + '#register')

    if not 2 <= len(village) <= 100 or language not in ('English', 'Hindi', 'Marathi'):

        flash('Enter a valid village and preferred language.')

        return redirect(url_for('worker_dashboard') + '#register')

    if email and User.query.filter(db.func.lower(User.email) == email).first():

        flash('Email already exists.')

        return redirect(url_for('worker_dashboard') + '#register')

    if User.query.filter_by(role='patient', phone=phone).first():

        flash('A patient with this mobile number already exists.')

        return redirect(url_for('worker_dashboard') + '#register')

    import secrets

    if not email:

        email = 'asha-' + secrets.token_hex(12) + '@nabha.invalid'

    u = User(name=name, email=email,

             password=generate_password_hash(secrets.token_urlsafe(48)),

             role='patient', village=village, phone=phone, language=language,

             managed_by_worker_id=current_user.id, is_asha_managed=True)



    db.session.add(u)



    db.session.commit()



    flash(

        'Patient registered.'

    )



    return redirect(

        url_for(

            'worker_dashboard'

        )

    )





# =========================================================

# ADMIN

# =========================================================



@app.route('/admin')

@role_required('admin')

def admin_dashboard():
    import secrets
    session.setdefault('language_csrf', secrets.token_urlsafe(32))
    session.setdefault('staff_csrf', secrets.token_urlsafe(32))



    return render_template(

        'admin/dashboard.html',

        users=User.query.all(),

        appointments=Appointment.query.all(),

        medicines=Medicine.query.all(),
        pharmacies=Pharmacy.query.order_by(Pharmacy.name).all(),
        pharmacy_csrf=session.setdefault('pharmacy_csrf', __import__('secrets').token_urlsafe(32)),

        language_settings={row.code: row.enabled for row in PlatformLanguage.query.all()},
        configurable_languages=PlatformLanguage.query.filter(PlatformLanguage.code != 'English').order_by(PlatformLanguage.code).all(),

        language_csrf=session['language_csrf'],
        staff_csrf=session['staff_csrf'],
        staff_notice=session.pop('staff_notice', None)

    )






# ADMIN: CREATE STAFF ACCOUNTS
@app.route('/admin/staff/create', methods=['POST'])
@role_required('admin')
def admin_create_staff():
    import secrets
    from sqlalchemy.exc import IntegrityError

    role = request.form.get('role', '').strip().lower()
    anchor = '#workers' if role == 'worker' else '#doctors'
    def fail(message):
        flash(message, 'danger')
        session['staff_notice'] = {'role': role, 'ok': False, 'message': message}
        return redirect(url_for('admin_dashboard') + anchor)

    if not secrets.compare_digest(session.get('staff_csrf', ''), request.form.get('csrf_token', '')):
        return fail('Your form expired. Refresh the dashboard and try again.')
    if role not in ('doctor', 'worker'):
        return fail('Please select a valid account type.')

    name = request.form.get('name', '').strip()
    email = request.form.get('email', '').strip().lower()
    phone = re.sub(r'\D', '', request.form.get('phone', ''))
    village = request.form.get('village', '').strip()
    specialty = request.form.get('specialty', '').strip() if role == 'doctor' else ''
    password = request.form.get('password', '')

    if not (2 <= len(name) <= 100):
        return fail('Enter a full name of at least 2 characters.')
    if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', email):
        return fail('Enter a valid email address.')
    if not re.fullmatch(r'[0-9]{10}', phone):
        return fail('Enter a 10-digit mobile number.')
    if not (2 <= len(village) <= 100):
        return fail('Enter a valid village or location.')
    if role == 'doctor' and not (2 <= len(specialty) <= 80):
        return fail('Enter the doctor specialization.')
    if len(password) < 8:
        return fail('Password must contain at least 8 characters.')
    if User.query.filter(db.func.lower(User.email) == email).first():
        return fail('This email is already registered. Use another email.')

    staff = User(name=name, email=email, phone=phone, village=village,
                 password=generate_password_hash(password), role=role,
                 specialty=specialty or 'General Physician', available=True,
                 language='English')
    try:
        db.session.add(staff)
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return fail('Account not created: the email is already in use.')
    except Exception:
        db.session.rollback()
        app.logger.exception('Admin staff account creation failed')
        return fail('Account could not be saved. Check that your database is writable.')

    message = ('Doctor' if role == 'doctor' else 'Health worker') + ' account created successfully.'
    flash(message, 'success')
    session['staff_notice'] = {'role': role, 'ok': True, 'message': message}
    return redirect(url_for('admin_dashboard') + anchor)

# =========================================================

# ADMIN MEDICINE

# =========================================================



@app.route(

    '/admin/medicine',

    methods=['POST']

)

@role_required('admin')

def add_medicine():



    db.session.add(

        Medicine(

            name=request.form['name'],

            pharmacy=request.form[

                'pharmacy'

            ],

            address=request.form.get(

                'address',

                ''

            ),

            village=request.form[

                'village'

            ],

            phone=request.form.get(

                'phone',

                ''

            ),

            stock=int(

                request.form['stock']

            ),

            lat=float(

                request.form.get(

                    'lat'

                )

                or 20.889

            ),

            lng=float(

                request.form.get(

                    'lng'

                )

                or 74.314

            )

        )

    )



    db.session.commit()



    flash(

        'Medicine/pharmacy stock added.'

    )



    return redirect(

        url_for(

            'admin_dashboard'

        )

    )





# =========================================================

# OFFLINE RECORDS

# =========================================================



@app.route('/offline-records')

@role_required('patient')

def offline_records():



    return render_template(

        'patient/offline.html',



        appointments=(

            Appointment.query

            .filter_by(

                patient_id=current_user.id

            )

            .order_by(

                Appointment.id.desc()

            )

            .all()

        )

    )





# =========================================================

# FEEDBACK

# =========================================================



@app.route(

    '/feedback/<int:aid>',

    methods=['GET', 'POST']

)

@role_required('patient')

def feedback(aid):



    a = db.session.get(

        Appointment,

        aid

    )



    if (

        not a

        or a.patient_id

        != current_user.id

    ):



        return (

            'Unauthorized',

            403

        )



    if request.method == 'POST':



        flash(

            'Thank you. Your feedback has been submitted.'

        )



        return redirect(

            url_for(

                'records'

            )

        )



    return render_template(

        'patient/feedback.html',

        a=a

    )





# =========================================================

# HEALTH WORKERS

# =========================================================



@app.route('/health-workers')

@role_required('patient')

def worker_list():



    return render_template(

        'patient/workers.html',



        workers=User.query.filter_by(

            role='worker'

        ).all()

    )





# =========================================================

# PROFILE

# =========================================================



@app.route(

    '/profile',

    methods=['GET', 'POST']

)

@login_required

def profile():



    if request.method == 'POST':



        current_user.name = (

            request.form.get(

                'name',

                current_user.name

            )

        )



        current_user.phone = (

            request.form.get(

                'phone',

                current_user.phone

            )

        )



        current_user.village = (

            request.form.get(

                'village',

                current_user.village

            )

        )



        current_user.language = (

            request.form.get(

                'language',

                current_user.language

            )

        )



        session['lang'] = (

            current_user.language

        )



        db.session.commit()



        flash(

            'Profile updated.'

        )



    return render_template(

        'patient/profile.html'

    )





# =========================================================

# DOCTOR PATIENTS

# =========================================================



@app.route('/doctor/patients')

@role_required('doctor')

def doctor_patients():



    aps = (

        Appointment.query

        .filter_by(

            doctor_id=current_user.id

        )

        .order_by(

            Appointment.id.desc()

        )

        .all()

    )



    seen = {}



    for a in aps:



        if a.patient_id not in seen:



            seen[

                a.patient_id

            ] = a



    return render_template(

        'doctor/patients.html',



        patients=[

            (

                db.session.get(

                    User,

                    pid

                ),

                a

            )

            for pid, a

            in seen.items()

        ]

    )





# =========================================================

# WORKER BOOK APPOINTMENT

# =========================================================



@app.route(

    '/worker/book/<int:patient_id>',

    methods=['GET', 'POST']

)

@role_required('worker')

def worker_book(patient_id):

    patient = db.session.get(User, patient_id)

    if not patient or patient.role != 'patient' or not patient.is_asha_managed or patient.managed_by_worker_id != current_user.id:

        return 'Patient not found or not assigned to you', 404



    doctors = User.query.filter_by(role='doctor').order_by(User.name).all()

    doctor_id = request.form.get('doctor_id', type=int) if request.method == 'POST' else request.args.get('doctor_id', type=int)

    selected_doctor = db.session.get(User, doctor_id) if doctor_id else None

    if selected_doctor and selected_doctor.role != 'doctor':

        selected_doctor = None



    available_slots = []

    if selected_doctor:

        candidates = (DoctorAvailability.query

                      .filter_by(doctor_id=selected_doctor.id, is_booked=False)

                      .order_by(DoctorAvailability.date, DoctorAvailability.time).all())

        now = datetime.now()

        for slot in candidates:

            try:

                if datetime.strptime(f'{slot.date} {slot.time}', '%Y-%m-%d %H:%M') > now:

                    available_slots.append(slot)

            except ValueError:

                continue



    if request.method == 'POST':

        if not selected_doctor or not selected_doctor.available:

            flash('Please choose an available doctor.')

            return redirect(url_for('worker_book', patient_id=patient.id))

        slot_id = request.form.get('slot_id', type=int)

        slot = (DoctorAvailability.query.filter_by(id=slot_id, doctor_id=selected_doctor.id).first()

                if slot_id else None)

        if not slot or slot.is_booked or slot not in available_slots:

            flash('This slot is no longer available. Please choose another.')

            return redirect(url_for('worker_book', patient_id=patient.id, doctor_id=selected_doctor.id))

        reason = request.form.get('reason', '').strip()

        mode = request.form.get('mode', 'Video')

        if not reason or mode not in ('Video', 'Audio', 'Chat'):

            flash('Please enter a reason and valid consultation mode.')

            return redirect(url_for('worker_book', patient_id=patient.id, doctor_id=selected_doctor.id))

        appointment = Appointment(

            patient_id=patient.id, doctor_id=selected_doctor.id,

            reason=reason, when=f'{slot.date}T{slot.time}', mode=mode, status='Booked',

            booked_by_worker_id=current_user.id

        )

        db.session.add(appointment)

        db.session.flush()

        slot.is_booked = True

        slot.appointment_id = appointment.id

        db.session.commit()

        flash('Consultation booked successfully for ' + patient.name)

        return redirect(url_for('worker_dashboard'))



    return render_template('worker/book.html', patient=patient, doctors=doctors,

                           selected_doctor=selected_doctor, available_slots=available_slots)





@app.route('/worker/records/<int:appointment_id>')

@role_required('worker')

def worker_appointment_records(appointment_id):

    appointment = db.session.get(Appointment, appointment_id)

    if not appointment:

        return 'Record not found', 404

    patient = db.session.get(User, appointment.patient_id)

    if not patient or not patient.is_asha_managed or patient.managed_by_worker_id != current_user.id:

        return 'Unauthorized', 403

    doctor = db.session.get(User, appointment.doctor_id)

    vitals = (Vitals.query.filter_by(patient_id=patient.id)

              .order_by(Vitals.id.desc()).first())

    try:

        medicines = json.loads(appointment.prescription or '[]')

    except (ValueError, TypeError):

        medicines = []

    return render_template('worker/records.html', appointment=appointment,

                           patient=patient, doctor=doctor, vitals=vitals, medicines=medicines)





# =========================================================



# WebRTC signaling: relay call negotiation only to authorized consultation peers.
@socketio.on('webrtc_signal')
def webrtc_signal(data):
    if not current_user.is_authenticated or not isinstance(data, dict):
        return {'ok': False, 'error': 'Please log in.'}
    try:
        aid = int(data.get('appointment_id'))
    except (ValueError, TypeError):
        return {'ok': False, 'error': 'Invalid appointment.'}
    appointment = db.session.get(Appointment, aid)
    if not can_access_consultation(appointment, current_user):
        return {'ok': False, 'error': 'Consultation access denied.'}
    kind = data.get('type')
    if kind not in ('ready', 'offer', 'answer', 'candidate', 'leave'):
        return {'ok': False, 'error': 'Invalid signaling type.'}
    payload = data.get('payload')
    if kind in ('offer', 'answer'):
        if not isinstance(payload, dict) or payload.get('type') != kind or not isinstance(payload.get('sdp'), str) or len(payload['sdp']) > 200000:
            return {'ok': False, 'error': 'Invalid SDP.'}
    elif kind == 'candidate':
        if not isinstance(payload, dict) or not isinstance(payload.get('candidate'), str) or len(payload['candidate']) > 8192:
            return {'ok': False, 'error': 'Invalid ICE candidate.'}
    emit('webrtc_signal', {
        'appointment_id': aid, 'sender_id': current_user.id,
        'type': kind, 'payload': payload
    }, room=str(aid), include_self=False)
    return {'ok': True}

# SOCKET.IO JOIN

# =========================================================



@socketio.on('join')
def join(data):
    if not current_user.is_authenticated or not isinstance(data, dict):
        return {'ok': False, 'error': 'Please log in again.'}
    try:
        aid = int(data.get('appointment_id'))
    except (ValueError, TypeError):
        return {'ok': False, 'error': 'Invalid consultation.'}
    appointment = db.session.get(Appointment, aid)
    if not can_access_consultation(appointment, current_user):
        emit('chat_error', {'message': 'Consultation access is unavailable or not yet open.'})
        return {'ok': False, 'error': 'Consultation access is unavailable or not yet open.'}
    join_room(str(aid))
    return {'ok': True}


@socketio.on('message')
def message(data):
    if not current_user.is_authenticated or not isinstance(data, dict):
        return {'ok': False, 'error': 'Please log in again.'}
    try:
        aid = int(data.get('appointment_id'))
    except (ValueError, TypeError):
        return {'ok': False, 'error': 'Invalid consultation.'}
    appointment = db.session.get(Appointment, aid)
    if not can_access_consultation(appointment, current_user):
        return {'ok': False, 'error': 'Consultation access is unavailable or not yet open.'}
    content = data.get('text')
    if not isinstance(content, str) or not (1 <= len(content.strip()) <= 2000):
        return {'ok': False, 'error': 'Message must contain 1–2000 characters.'}
    content = content.strip()
    try:
        m = Message(appointment_id=aid, sender_id=current_user.id, text=content)
        db.session.add(m)
        db.session.commit()
    except Exception:
        db.session.rollback()
        app.logger.exception('Consultation message could not be saved')
        return {'ok': False, 'error': 'Could not save the message. Please try again.'}
    payload = {'sender': current_user.name, 'sender_id': current_user.id,
               'text': content, 'time': datetime.now().strftime('%H:%M')}
    emit('message', payload, room=str(aid))
    return {'ok': True, 'message_id': m.id}


# =========================================================



def seed():



    if not User.query.first():



        rows = [

            (

                'Patient Demo',

                'patient@nabha.test',

                'patient',

                'Sakri',

                '',

                True

            ),

            (

                'Dr. Priya Sharma',

                'doctor@nabha.test',

                'doctor',

                'Dhule',

                'General Physician',

                True

            ),

            (

                'Dr. Amit Verma',

                'amit@nabha.test',

                'doctor',

                'Dhule',

                'Internal Medicine',

                True

            ),

            (

                'Asha Worker',

                'worker@nabha.test',

                'worker',

                'Sakri',

                '',

                True

            ),

            (

                'Admin',

                'admin@nabha.test',

                'admin',

                'Dhule',

                '',

                True

            )

        ]



        for n, e, r, v, s, a in rows:



            db.session.add(

                User(

                    name=n,

                    email=e,

                    password=generate_password_hash(

                        'Demo@123'

                    ),

                    role=r,

                    village=v,

                    language='English',

                    specialty=s,

                    available=a

                )

            )



        db.session.commit()



        db.session.add_all(

            [

                Medicine(

                    name='Paracetamol 500mg',

                    pharmacy='Jan Aushadhi Kendra',

                    address='Main Road, Sakri',

                    village='Sakri',

                    phone='02568-000101',

                    stock=30,

                    lat=20.990,

                    lng=74.314

                ),



                Medicine(

                    name='ORS Sachet',

                    pharmacy='Village Medical Store',

                    address='Bus Stand Road, Sakri',

                    village='Sakri',

                    phone='02568-000202',

                    stock=12,

                    lat=20.994,

                    lng=74.309

                ),



                Medicine(

                    name='Cetirizine 10mg',

                    pharmacy='Seva Pharmacy',

                    address='Market Yard, Sakri',

                    village='Sakri',

                    phone='02568-000303',

                    stock=3,

                    lat=20.986,

                    lng=74.320

                )

            ]

        )



        db.session.commit()





# =========================================================

# INITIALIZE DATABASE

# =========================================================



with app.app_context():

    # Add new columns to existing SQLite DB without dropping tables or records.

    inspector = inspect(db.engine)

    for table, columns in {

        'user': {'managed_by_worker_id': 'INTEGER', 'is_asha_managed': 'BOOLEAN NOT NULL DEFAULT 0'},

        'appointment': {'booked_by_worker_id': 'INTEGER'}

    }.items():

        if table in inspector.get_table_names():

            present = {c['name'] for c in inspector.get_columns(table)}

            for col, definition in columns.items():

                if col not in present:

                    with db.engine.begin() as connection:

                        connection.execute(text(f'ALTER TABLE "{table}" ADD COLUMN "{col}" {definition}'))

    db.create_all()
    for code, name, enabled in [('English', 'English', True), ('Hindi', 'हिन्दी', True), ('Marathi', 'मराठी', True)]:
        if db.session.get(PlatformLanguage, code) is None:
            db.session.add(PlatformLanguage(code=code, name=name, enabled=enabled))
    db.session.commit()

    # Demo account seeding disabled: production data starts fresh.
    bootstrap_pharmacies()





# =========================================================

# RUN APPLICATION

# =========================================================



# if __name__ == '__main__':



 #   socketio.run(

  #      app,

   #     debug=True,

    #    allow_unsafe_werkzeug=True

    #)

    
if __name__ == '__main__':
    socketio.run(
        app,
        host='127.0.0.1',
        port=5000,
        debug=False,
        use_reloader=False,
        allow_unsafe_werkzeug=True
    )
