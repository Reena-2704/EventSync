import pytest
from app import create_app
from models import db, User, Event, WorkshopSession, Registration, Checkin

@pytest.fixture()
def app():
    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite://",
        "SECRET_KEY": "test-secret",
        "WTF_CSRF_ENABLED": False,
        "SEED_DEMO": False,
    })
    yield app
    with app.app_context():
        db.session.remove()
        db.drop_all()

@pytest.fixture()
def client(app):
    return app.test_client()

def make_user(email, role, password="Password123!"):
    user = User(name=role.title(), email=email, role=role)
    user.set_password(password)
    db.session.add(user)
    db.session.commit()
    return user

def test_registration_and_login(client, app):
    response = client.post("/register", data={"name":"Test User","email":"test@example.com","password":"Password123!"}, follow_redirects=True)
    assert response.status_code == 200
    assert b"My workshops" in response.data

def test_role_protection(client, app):
    with app.app_context():
        make_user("person@example.com", "participant")
    client.post("/login", data={"email":"person@example.com","password":"Password123!"})
    assert client.get("/audit").status_code == 403

def test_duplicate_checkin_rejected(client, app):
    with app.app_context():
        organizer = make_user("org@example.com", "organizer")
        checker = make_user("check@example.com", "checker")
        participant = make_user("p@example.com", "participant")
        event = Event(title="Test Event", event_date="2027-01-01", created_by=organizer.id)
        db.session.add(event); db.session.flush()
        session = WorkshopSession(event_id=event.id, title="Test Session", start_time="10:00", end_time="11:00", capacity=5)
        db.session.add(session); db.session.flush()
        reg = Registration(session_id=session.id, participant_id=participant.id, participant_code="UNIQUE123", status="confirmed")
        db.session.add(reg); db.session.commit()
    client.post("/login", data={"email":"check@example.com","password":"Password123!"})
    first = client.post("/checkin", data={"code":"UNIQUE123"}, follow_redirects=True)
    second = client.post("/checkin", data={"code":"UNIQUE123"}, follow_redirects=True)
    assert b"Check-in successful" in first.data
    assert b"Duplicate scan rejected" in second.data
