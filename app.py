
import csv
import io
import os
import secrets
from datetime import datetime
from functools import wraps

import qrcode
from flask import Flask, Response, abort, flash, jsonify, redirect, render_template, request, send_file, url_for
from flask_login import LoginManager, current_user, login_required, login_user, logout_user
from flask_wtf.csrf import CSRFProtect
from sqlalchemy.exc import IntegrityError

from config import Config
from models import db, User, Event, WorkshopSession, Registration, Checkin, AuditEntry


login_manager = LoginManager()
csrf = CSRFProtect()
login_manager.login_view = "login"

ROLES = {"organizer", "checker", "participant"}


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.from_object(Config)

    if test_config:
        app.config.update(test_config)

    os.makedirs(os.path.join(app.root_path, "instance"), exist_ok=True)

    db.init_app(app)
    login_manager.init_app(app)
    csrf.init_app(app)

    @login_manager.user_loader
    def load_user(user_id):
        return db.session.get(User, int(user_id))

    def audit(action, entity_type, entity_id=None,
              old_state="", new_state="", result="success"):

        db.session.add(AuditEntry(
            actor_id=current_user.id if current_user.is_authenticated else None,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            old_state=str(old_state),
            new_state=str(new_state),
            result=result
        ))

    def roles_required(*roles):
        def decorator(fn):
            @wraps(fn)
            @login_required
            def wrapped(*args, **kwargs):
                if current_user.role not in roles:
                    abort(403)
                return fn(*args, **kwargs)
            return wrapped
        return decorator

    @app.context_processor
    def inject_globals():
        return {"now": datetime.utcnow}

    @app.get("/")
    def index():
        events = Event.query.filter_by(
            is_active=True
        ).order_by(Event.event_date).all()

        return render_template("index.html", events=events)

    @app.route("/register", methods=["GET", "POST"])
    def register():
        if request.method == "POST":

            name = request.form.get("name", "").strip()
            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "")

            if not name or not email or len(password) < 8:
                flash(
                    "Enter your name, a valid email and a password of at least 8 characters.",
                    "error"
                )

            elif User.query.filter_by(email=email).first():
                flash("That email is already registered.", "error")

            else:
                user = User(
                    name=name,
                    email=email,
                    role="participant"
                )

                user.set_password(password)

                db.session.add(user)
                db.session.commit()

                audit("user_registered", "user", user.id,
                      new_state="participant")

                db.session.commit()

                login_user(user)

                flash("Account created successfully.", "success")

                return redirect(url_for("dashboard"))

        return render_template("auth.html", mode="register")

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":

            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "")

            user = User.query.filter_by(email=email).first()

            if user and user.check_password(password):

                login_user(user)

                audit("login", "user", user.id)
                db.session.commit()

                return redirect(url_for("dashboard"))

            flash("Invalid email or password.", "error")

        return render_template("auth.html", mode="login")

    @app.get("/logout")
    @login_required
    def logout():
        logout_user()
        return redirect(url_for("index"))

    @app.get("/dashboard")
    @login_required
    def dashboard():

        if current_user.role == "organizer":

            events = Event.query.order_by(
                Event.created_at.desc()
            ).all()

            total_reg = Registration.query.count()
            total_checkins = Checkin.query.count()

            recent = AuditEntry.query.order_by(
                AuditEntry.created_at.desc()
            ).limit(8).all()

            return render_template(
                "organizer.html",
                events=events,
                total_reg=total_reg,
                total_checkins=total_checkins,
                recent=recent
            )

        if current_user.role == "checker":

            sessions = WorkshopSession.query.join(Event).filter(
                Event.is_active.is_(True),
                WorkshopSession.is_active.is_(True)
            ).all()

            return render_template(
                "checker.html",
                sessions=sessions
            )

        registrations = Registration.query.filter_by(
            participant_id=current_user.id
        ).order_by(
            Registration.created_at.desc()
        ).all()

        events = Event.query.filter_by(
            is_active=True
        ).order_by(
            Event.event_date
        ).all()

        return render_template(
            "participant.html",
            registrations=registrations,
            events=events
        )

    @app.route("/events/create", methods=["GET", "POST"])
    @roles_required("organizer")
    def create_event():

        if request.method == "POST":

            title = request.form.get("title", "").strip()
            date = request.form.get("event_date", "").strip()

            if not title or not date:

                flash(
                    "Event title and date are required.",
                    "error"
                )

            else:

                event = Event(
                    title=title,
                    description=request.form.get(
                        "description", ""
                    ).strip(),
                    venue=request.form.get(
                        "venue", "Online"
                    ).strip(),
                    event_date=date,
                    created_by=current_user.id,
                    is_active=True
                )

                db.session.add(event)
                db.session.flush()

                audit(
                    "event_created",
                    "event",
                    event.id,
                    new_state=title
                )

                db.session.commit()

                flash(
                    "Event created. Add at least one session.",
                    "success"
                )

                return redirect(
                    url_for("event_detail", event_id=event.id)
                )

        return render_template("event_form.html")

    @app.get("/events/<int:event_id>")
    def event_detail(event_id):

        event = db.get_or_404(Event, event_id)

        sessions = WorkshopSession.query.filter_by(
            event_id=event.id,
            is_active=True
        ).all()

        return render_template(
            "event_detail.html",
            event=event,
            sessions=sessions
        )

    @app.route("/events/<int:event_id>/sessions/create",
               methods=["POST"])
    @roles_required("organizer")
    def create_session(event_id):

        event = db.get_or_404(Event, event_id)

        title = request.form.get("title", "").strip()
        start = request.form.get("start_time", "").strip()
        end = request.form.get("end_time", "").strip()

        try:
            capacity = int(request.form.get("capacity", "0"))
        except ValueError:
            capacity = 0

        if (
            not title
            or not start
            or not end
            or capacity < 1
            or capacity > 10000
        ):

            flash(
                "Enter a session title, times and capacity between 1 and 10000.",
                "error"
            )

        elif not event.is_active:

            flash(
                "Cannot add a session to an inactive event.",
                "error"
            )

        else:

            session = WorkshopSession(
                event_id=event.id,
                title=title,
                start_time=start,
                end_time=end,
                capacity=capacity,
                is_active=True
            )

            db.session.add(session)
            db.session.flush()

            audit(
                "session_created",
                "session",
                session.id,
                new_state=title
            )

            db.session.commit()

            flash("Session added.", "success")

        return redirect(
            url_for("event_detail", event_id=event.id)
        )

    @app.post("/sessions/<int:session_id>/register")
    @roles_required("participant")
    def register_session(session_id):

        session = db.get_or_404(
            WorkshopSession, session_id
        )

        if not session.is_active or not session.event.is_active:

            flash(
                "This session is not available.",
                "error"
            )

            return redirect(
                url_for("event_detail", event_id=session.event_id)
            )

        existing = Registration.query.filter_by(
            session_id=session.id,
            participant_id=current_user.id
        ).first()

        if existing:

            flash(
                "You are already registered for this session.",
                "error"
            )

        else:

            count = Registration.query.filter_by(
                session_id=session.id,
                status="confirmed"
            ).count()

            status = (
                "confirmed"
                if count < session.capacity
                else "waitlisted"
            )

            registration = Registration(
                session_id=session.id,
                participant_id=current_user.id,
                participant_code=secrets.token_hex(6).upper(),
                status=status
            )

            db.session.add(registration)

            try:

                db.session.flush()

                audit(
                    "session_registered",
                    "registration",
                    registration.id,
                    new_state=status
                )

                db.session.commit()

                flash(
                    "Registration confirmed."
                    if status == "confirmed"
                    else "Session is full. You are on the waitlist.",
                    "success"
                )

            except IntegrityError:

                db.session.rollback()

                flash(
                    "Registration could not be completed. Please retry.",
                    "error"
                )

        return redirect(url_for("dashboard"))

    @app.post("/checkin")
    @roles_required("checker", "organizer")
    def checkin():

        code = request.form.get("code", "").strip().upper()

        registration = Registration.query.filter_by(
            participant_code=code
        ).first()

        if not registration:

            audit(
                "checkin_rejected",
                "registration",
                result="invalid_code"
            )

            db.session.commit()

            flash("Invalid participant code.", "error")

        elif registration.status != "confirmed":

            flash(
                "This registration is not confirmed.",
                "error"
            )

        elif (
            not registration.session.event.is_active
            or not registration.session.is_active
        ):

            flash(
                "This event or session is inactive.",
                "error"
            )

        elif Checkin.query.filter_by(
            registration_id=registration.id
        ).first():

            audit(
                "checkin_rejected",
                "registration",
                registration.id,
                result="duplicate"
            )

            db.session.commit()

            flash(
                "Already checked in. Duplicate scan rejected.",
                "error"
            )

        else:

            try:
                session_end = datetime.strptime(
                    registration.session.event.event_date
                    + " "
                    + registration.session.end_time,
                    "%Y-%m-%d %H:%M"
                )

            except ValueError:

                flash(
                    "Invalid event date or session end time.",
                    "error"
                )

                return redirect(
                    request.referrer or url_for("dashboard")
                )

            if datetime.utcnow() > session_end:

                audit(
                    "checkin_rejected",
                    "registration",
                    registration.id,
                    result="expired"
                )

                db.session.commit()

                flash(
                    "This participant code has expired because the session has ended.",
                    "error"
                )

            else:

                check = Checkin(
                    registration_id=registration.id,
                    checked_in_by=current_user.id
                )

                db.session.add(check)

                try:

                    db.session.flush()

                    audit(
                        "checkin_accepted",
                        "registration",
                        registration.id,
                        new_state="checked_in"
                    )

                    db.session.commit()

                    flash(
                        f"Check-in successful for {registration.participant.name}.",
                        "success"
                    )

                except IntegrityError:

                    db.session.rollback()

                    audit(
                        "checkin_rejected",
                        "registration",
                        registration.id,
                        result="concurrent_duplicate"
                    )

                    db.session.commit()

                    flash(
                        "Another kiosk already checked in this participant. Duplicate rejected.",
                        "error"
                    )

        return redirect(
            request.referrer or url_for("dashboard")
        )

    @app.get("/api/live/<int:session_id>")
    @roles_required("checker", "organizer")
    def live_data(session_id):

        session = db.get_or_404(
            WorkshopSession, session_id
        )

        registered = Registration.query.filter_by(
            session_id=session.id,
            status="confirmed"
        ).count()

        checked = Checkin.query.join(
            Registration
        ).filter(
            Registration.session_id == session.id
        ).count()

        return jsonify({
            "session": session.title,
            "registered": registered,
            "checked_in": checked,
            "remaining": max(
                session.capacity - registered, 0
            ),
            "last_updated": datetime.utcnow().isoformat() + "Z"
        })

    @app.get("/reports/attendance.csv")
    @roles_required("organizer")
    def attendance_csv():

        output = io.StringIO()
        writer = csv.writer(output)

        writer.writerow([
            "Event",
            "Session",
            "Participant",
            "Email",
            "Code",
            "Status",
            "Checked in at"
        ])

        rows = Registration.query.join(
            WorkshopSession
        ).join(
            Event
        ).join(
            User,
            Registration.participant_id == User.id
        ).all()

        for r in rows:

            writer.writerow([
                r.session.event.title,
                r.session.title,
                r.participant.name,
                r.participant.email,
                r.participant_code,
                "checked_in" if r.checkin else r.status,
                r.checkin.checked_in_at.isoformat()
                if r.checkin else ""
            ])

        return Response(
            "\ufeff" + output.getvalue(),
            mimetype="text/csv",
            headers={
                "Content-Disposition":
                "attachment; filename=eventsync-attendance.csv"
            }
        )

    @app.get("/registrations/<int:registration_id>/qr.png")
    @login_required
    def registration_qr(registration_id):

        registration = db.get_or_404(
            Registration, registration_id
        )

        if (
            current_user.role != "organizer"
            and registration.participant_id != current_user.id
        ):
            abort(403)

        img = qrcode.make(
            registration.participant_code
        )

        stream = io.BytesIO()

        img.save(stream, format="PNG")
        stream.seek(0)

        return send_file(
            stream,
            mimetype="image/png",
            download_name="eventsync-checkin.png"
        )

    @app.get("/audit")
    @roles_required("organizer")
    def audit_log():

        entries = AuditEntry.query.order_by(
            AuditEntry.created_at.desc()
        ).limit(200).all()

        return render_template(
            "audit.html",
            entries=entries
        )

    @app.errorhandler(403)
    def forbidden(_):

        return render_template(
            "error.html",
            code=403,
            message="You do not have permission to access this page."
        ), 403

    @app.errorhandler(404)
    def not_found(_):

        return render_template(
            "error.html",
            code=404,
            message="The requested page was not found."
        ), 404

    with app.app_context():

        db.create_all()

        if (
            app.config.get("SEED_DEMO", True)
            and not User.query.filter_by(
                email="organizer@eventsync.test"
            ).first()
        ):

            organizer = User(
                name="Demo Organizer",
                email="organizer@eventsync.test",
                role="organizer"
            )

            organizer.set_password("Organizer123!")

            checker = User(
                name="Demo Checker",
                email="checker@eventsync.test",
                role="checker"
            )

            checker.set_password("Checker123!")

            participant = User(
                name="Demo Participant",
                email="participant@eventsync.test",
                role="participant"
            )

            participant.set_password("Participant123!")

            db.session.add_all([
                organizer,
                checker,
                participant
            ])

            db.session.flush()

            event = Event(
                title="Campus Tech Workshop",
                description="A sample live workshop for demonstrating EventSync.",
                venue="KIOT Seminar Hall",
                event_date="2027-01-15",
                created_by=organizer.id,
                is_active=True
            )

            db.session.add(event)
            db.session.flush()

            session = WorkshopSession(
                event_id=event.id,
                title="Introduction to Web Development",
                start_time="10:00",
                end_time="12:00",
                capacity=40,
                is_active=True
            )

            db.session.add(session)
            db.session.flush()

            registration = Registration(
                session_id=session.id,
                participant_id=participant.id,
                participant_code="EVT-DEMO-2027",
                status="confirmed"
            )

            db.session.add(registration)
            db.session.commit()

    return app


app = create_app()


if __name__ == "__main__":
    app.run(debug=True)
