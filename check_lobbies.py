from app import app
from models import db, Lobby

with app.app_context():
    lobbies = Lobby.query.all()
    for l in lobbies:
        print(f"ID={l.id}, game={l.game_name}, role_needed={l.role_needed}")