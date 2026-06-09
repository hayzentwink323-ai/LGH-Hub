from datetime import datetime
from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash

db = SQLAlchemy()


class User(UserMixin, db.Model):
    __tablename__ = 'users'
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), nullable=False, unique=True)
    password_hash = db.Column(db.String(256), nullable=False)
    game_rank = db.Column(db.String(20))
    role = db.Column(db.String(30))
    bio = db.Column(db.Text)

    # Связи
    lobbies = db.relationship('Lobby', backref='owner', lazy='dynamic')
    participants = db.relationship('Participant', backref='user', lazy='dynamic')

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class Lobby(db.Model):
    __tablename__ = 'lobbies'
    id = db.Column(db.Integer, primary_key=True)
    game_name = db.Column(db.String(50), nullable=False)
    description = db.Column(db.String(200))
    created_by = db.Column(db.Integer, db.ForeignKey('users.id'))
    is_active = db.Column(db.Boolean, default=True)
    role_needed = db.Column(db.String(30), nullable=False, default='Any')
    voice_preference = db.Column(db.String(30), nullable=False, default='Any')
    region = db.Column(db.String(30), nullable=False, default='Any')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    game_mode = db.Column(db.String(30))
    rank = db.Column(db.String(30))
    contact_link = db.Column(db.String(200))

    # Связь с участниками
    participants = db.relationship('Participant', backref='lobby', lazy='dynamic', cascade='all, delete-orphan')


class Participant(db.Model):
    __tablename__ = 'participants'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    lobby_id = db.Column(db.Integer, db.ForeignKey('lobbies.id'), nullable=False)
    joined_at = db.Column(db.DateTime, default=datetime.utcnow)

    __table_args__ = (db.UniqueConstraint('user_id', 'lobby_id'),)