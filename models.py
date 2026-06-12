from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash

db = SQLAlchemy()

# =========================================================
# GAME RANKS / MODES / REGIONS — единая система
# =========================================================

# Игры, которые поддерживаются
GAMES = {
    "CS2": "CS2",
    "Dota 2": "Dota 2",
    "Valorant": "Valorant",
    "Fortnite": "Fortnite",
    "Minecraft": "Minecraft",
}

# Режимы для CS2
CS2_MODES = {
    "Faceit": "Faceit",
    "Premier": "Premier",
    "Matchmaking": "Matchmaking",
}

# Faceit уровни 1-10
CS2_FACEIT_RANKS = [str(i) for i in range(1, 11)]

# Premier диапазоны
CS2_PREMIER_RANKS = [
    "до 5000",
    "5000-9999",
    "10000-14999",
    "15000-19999",
    "20000+",
]

# Matchmaking ранги CS2
CS2_MM_RANKS = [
    "Silver I",
    "Silver II",
    "Silver III",
    "Silver IV",
    "Silver Elite",
    "Silver Elite Master",
    "Gold Nova I",
    "Gold Nova II",
    "Gold Nova III",
    "Gold Nova Master",
    "Master Guardian I",
    "Master Guardian II",
    "Master Guardian Elite",
    "Distinguished Master Guardian",
    "Legendary Eagle",
    "Legendary Eagle Master",
    "Supreme Master First Class",
    "Global Elite",
]

# Dota 2 ранги
DOTA2_RANKS = [
    "Рекрут",
    "Страж",
    "Рыцарь",
    "Герой",
    "Легенда",
    "Властелин",
    "Божество",
    "Титан",
]

# Dota 2 уровни (тиры)
DOTA2_TIERS = ["I", "II", "III", "IV", "V"]

# Valorant ранги
VALORANT_RANKS = [
    "Железо",
    "Бронза",
    "Серебро",
    "Золото",
    "Платина",
    "Алмаз",
    "Восхождение",
    "Бессмертный",
    "Radiant",
]

VALORANT_TIERS = ["1", "2", "3"]

# Fortnite ранги
FORTNITE_RANKS = [
    "Бронза",
    "Серебро",
    "Золото",
    "Платина",
    "Алмаз",
    "Элита",
    "Чемпион",
    "Unreal",
]

# Minecraft — только "Любой"
MINECRAFT_RANK = "Любой"

# Упрощённые ранги для профиля игрока (не путать с детальными рангами лобби)
PROFILE_GAME_RANKS = {
    "CS2": [
        "Silver",
        "Gold Nova",
        "Faceit LVL 1-3",
        "Faceit LVL 4-7",
        "Faceit LVL 8-10",
        "Global Elite",
    ],
    "Dota 2": [
        "Рекрут",
        "Страж",
        "Рыцарь",
        "Герой",
        "Легенда",
        "Властелин",
        "Божество",
        "Титан",
    ],
    "Valorant": [
        "Железо",
        "Бронза",
        "Серебро",
        "Золото",
        "Платина",
        "Алмаз",
        "Восхождение",
        "Бессмертный",
        "Radiant",
    ],
    "Fortnite": [
        "Бронза",
        "Серебро",
        "Золото",
        "Платина",
        "Алмаз",
        "Элита",
        "Чемпион",
        "Unreal",
    ],
    "Minecraft": ["Любой"],
}

PLAY_STYLES = [
    ("tactical", "Тактический"),
    ("aggressive", "Агрессивный"),
    ("calm", "Спокойный"),
    ("communicative", "Коммуникативный"),
]

# Регионы
REGIONS = [
    "EU West",
    "EU East",
    "RU",
    "EU",
    "NA East",
    "NA West",
    "Asia",
    "Океания",
    "Южная Америка",
]

# Вспомогательная функция: получить список рангов для игры и режима (для CS2)
def get_ranks_for_game_mode(game, mode=None):
    if game == "CS2":
        if mode == "Faceit":
            return CS2_FACEIT_RANKS
        elif mode == "Premier":
            return CS2_PREMIER_RANKS
        elif mode == "Matchmaking":
            return CS2_MM_RANKS
        return []  # режим не выбран — пусто
    elif game == "Dota 2":
        return DOTA2_RANKS
    elif game == "Valorant":
        return VALORANT_RANKS
    elif game == "Fortnite":
        return FORTNITE_RANKS
    elif game == "Minecraft":
        return [MINECRAFT_RANK]
    return []

# Получить список тиров/уровней для игры
def get_tiers_for_game(game):
    if game == "Dota 2":
        return DOTA2_TIERS
    elif game == "Valorant":
        return VALORANT_TIERS
    return []

# Получить список режимов для игры
def get_modes_for_game(game):
    if game == "CS2":
        return list(CS2_MODES.keys())
    return []

# Форматирование отображения ранга
def format_rank_display(game, mode, rank_name, rank_tier):
    """Возвращает отформатированную строку для отображения ранга."""
    if game == "CS2":
        if mode == "Faceit":
            return f"Faceit Level {rank_name}"
        elif mode == "Premier":
            return f"Premier {rank_name}"
        elif mode == "Matchmaking":
            return rank_name  # уже красивое название
        return rank_name or "—"
    elif game == "Dota 2":
        if rank_name == "Титан":
            if rank_tier:
                return f"Титан {rank_tier}"
            return "Титан"
        if rank_name and rank_tier:
            return f"{rank_name} {rank_tier}"
        return rank_name or "—"
    elif game == "Valorant":
        if rank_name == "Radiant":
            return "Radiant"
        if rank_name and rank_tier:
            return f"{rank_name} {rank_tier}"
        return rank_name or "—"
    elif game == "Fortnite":
        return rank_name or "—"
    elif game == "Minecraft":
        return "Любой"
    return rank_name or "—"


# =========================================================
# МОДЕЛИ
# =========================================================

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(64), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    created_at = db.Column(db.DateTime, default=db.func.now())
    avatar_url = db.Column(db.String(512), nullable=True)
    bio = db.Column(db.String(500), nullable=True)
    main_game = db.Column(db.String(80), nullable=True)
    rank = db.Column(db.String(80), nullable=True)
    play_style = db.Column(db.String(40), nullable=True)
    region = db.Column(db.String(40), nullable=True)
    role = db.Column(db.String(20), nullable=False, default='user')  # user/admin
    is_banned = db.Column(db.Boolean, nullable=False, default=False)
    subscription_tier = db.Column(db.String(20), nullable=False, default='free')  # free/pro/elite
    boosts_count = db.Column(db.Integer, nullable=False, default=0)
    theme_settings = db.Column(db.Text, nullable=True)  # JSON: frame, accent

    lobbies_created = db.relationship('Lobby', backref='creator', lazy='dynamic',
                                       foreign_keys='Lobby.creator_id')

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    def __repr__(self):
        return f'<User {self.username}>'


class Game(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), unique=True, nullable=False)
    icon_url = db.Column(db.String(512), nullable=True)

    lobbies = db.relationship('Lobby', backref='game', lazy='dynamic')

    def __repr__(self):
        return f'<Game {self.name}>'


class Role(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False)
    game_id = db.Column(db.Integer, db.ForeignKey('game.id'), nullable=False)

    game = db.relationship('Game', backref='roles')

    def __repr__(self):
        return f'<Role {self.name}>'


class Lobby(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    game_name = db.Column(db.String(80), nullable=False)
    role_needed = db.Column(db.String(80), nullable=True)
    creator_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    game_id = db.Column(db.Integer, db.ForeignKey('game.id'), nullable=False)
    selected_role_id = db.Column(db.Integer, db.ForeignKey('role.id'), nullable=True)

    # Новые поля для системы рангов/режимов
    mode = db.Column(db.String(40), nullable=True)              # CS2: Faceit/Premier/Matchmaking
    rank_name = db.Column(db.String(80), nullable=True)          # название ранга/уровня
    rank_tier = db.Column(db.String(10), nullable=True)          # тир/уровень (I-V для Dota, 1-3 для Valorant)
    region = db.Column(db.String(40), nullable=True)             # регион (EU West, RU, etc.)
    age_restriction = db.Column(db.Integer, nullable=True)      # 0 = без ограничений, или 13, 16, 18
    created_at = db.Column(db.DateTime, default=db.func.now())
    status = db.Column(db.String(20), nullable=False, default='open')  # draft/open/full/closed/archived
    max_players = db.Column(db.Integer, nullable=False, default=5)
    join_policy = db.Column(db.String(20), nullable=False, default='open')  # open/applications
    closed_at = db.Column(db.DateTime, nullable=True)

    selected_role = db.relationship('Role', backref='lobbies', foreign_keys=[selected_role_id])

    def __repr__(self):
        return f'<Lobby {self.id} game={self.game_name}>'

    def rank_display(self):
        """Отформатированное отображение ранга для карточки."""
        return format_rank_display(self.game_name, self.mode, self.rank_name, self.rank_tier)

    def region_display(self):
        """Отображение региона."""
        return self.region or "—"

    def age_display(self):
        """Отображение возрастного ограничения."""
        if self.age_restriction is None or self.age_restriction == 0:
            return "Без ограничений"
        return f"{self.age_restriction}+"


class LobbyMember(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    lobby_id = db.Column(db.Integer, db.ForeignKey('lobby.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    joined_at = db.Column(db.DateTime, default=db.func.now())

    lobby = db.relationship(
        'Lobby',
        backref=db.backref('members', lazy='dynamic', cascade='all, delete-orphan'),
    )
    user = db.relationship('User', backref=db.backref('joined_lobbies', lazy='dynamic'))

    def __repr__(self):
        return f'<LobbyMember lobby={self.lobby_id} user={self.user_id}>'


class LobbyApplication(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    lobby_id = db.Column(db.Integer, db.ForeignKey('lobby.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    role = db.Column(db.String(80), nullable=True)
    message = db.Column(db.String(500), nullable=True)
    status = db.Column(db.String(20), nullable=False, default='pending')  # pending/accepted/rejected/cancelled
    created_at = db.Column(db.DateTime, default=db.func.now())
    decided_at = db.Column(db.DateTime, nullable=True)

    lobby = db.relationship('Lobby', backref=db.backref('applications', lazy='dynamic', cascade='all, delete-orphan'))
    user = db.relationship('User', backref=db.backref('lobby_applications', lazy='dynamic'))

    __table_args__ = (
        db.UniqueConstraint('lobby_id', 'user_id', name='uq_lobby_application_user'),
    )

    def __repr__(self):
        return f'<LobbyApplication lobby={self.lobby_id} user={self.user_id} status={self.status}>'


class LobbyRole(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    lobby_id = db.Column(db.Integer, db.ForeignKey('lobby.id'), nullable=False)
    role_name = db.Column(db.String(80), nullable=False)

    lobby = db.relationship(
        'Lobby',
        backref=db.backref('roles', lazy='dynamic', cascade='all, delete-orphan'),
    )

    def __repr__(self):
        return f'<LobbyRole {self.role_name}>'


class UserRating(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    rater_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    rated_user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    lobby_id = db.Column(db.Integer, db.ForeignKey('lobby.id'), nullable=True)
    score = db.Column(db.Integer, nullable=False)
    comment = db.Column(db.String(300), nullable=True)
    created_at = db.Column(db.DateTime, default=db.func.now())

    rater = db.relationship('User', foreign_keys=[rater_id], backref=db.backref('ratings_given', lazy='dynamic'))
    rated_user = db.relationship('User', foreign_keys=[rated_user_id], backref=db.backref('ratings_received', lazy='dynamic'))
    lobby = db.relationship('Lobby', backref=db.backref('ratings', lazy='dynamic'))

    __table_args__ = (
        db.CheckConstraint('score >= 1 AND score <= 5', name='ck_user_rating_score_range'),
        db.UniqueConstraint('rater_id', 'rated_user_id', 'lobby_id', name='uq_rating_per_lobby_pair'),
    )

    def __repr__(self):
        return f'<UserRating rater={self.rater_id} rated={self.rated_user_id} score={self.score}>'


class Notification(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    type = db.Column(db.String(40), nullable=False)
    title = db.Column(db.String(160), nullable=False)
    body = db.Column(db.String(500), nullable=True)
    url = db.Column(db.String(300), nullable=True)
    is_read = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, default=db.func.now())

    user = db.relationship('User', backref=db.backref('notifications', lazy='dynamic', cascade='all, delete-orphan'))

    def __repr__(self):
        return f'<Notification user={self.user_id} type={self.type}>'


class FavoriteLobby(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    lobby_id = db.Column(db.Integer, db.ForeignKey('lobby.id'), nullable=False)
    created_at = db.Column(db.DateTime, default=db.func.now())

    user = db.relationship('User', backref=db.backref('favorite_lobbies', lazy='dynamic', cascade='all, delete-orphan'))
    lobby = db.relationship('Lobby', backref=db.backref('favorited_by', lazy='dynamic', cascade='all, delete-orphan'))

    __table_args__ = (
        db.UniqueConstraint('user_id', 'lobby_id', name='uq_favorite_lobby_user'),
    )

    def __repr__(self):
        return f'<FavoriteLobby user={self.user_id} lobby={self.lobby_id}>'


class SavedSearch(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    name = db.Column(db.String(120), nullable=False)
    game = db.Column(db.String(80), nullable=True)
    rank = db.Column(db.String(80), nullable=True)
    role = db.Column(db.String(80), nullable=True)
    region = db.Column(db.String(40), nullable=True)
    age = db.Column(db.String(20), nullable=True)
    created_at = db.Column(db.DateTime, default=db.func.now())

    user = db.relationship('User', backref=db.backref('saved_searches', lazy='dynamic', cascade='all, delete-orphan'))

    def __repr__(self):
        return f'<SavedSearch user={self.user_id} name={self.name}>'


class LobbyMessage(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    lobby_id = db.Column(db.Integer, db.ForeignKey('lobby.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    body = db.Column(db.String(1000), nullable=False)
    created_at = db.Column(db.DateTime, default=db.func.now())

    lobby = db.relationship('Lobby', backref=db.backref('messages', lazy='dynamic', cascade='all, delete-orphan'))
    user = db.relationship('User', backref=db.backref('lobby_messages', lazy='dynamic'))

    def __repr__(self):
        return f'<LobbyMessage lobby={self.lobby_id} user={self.user_id}>'


class Friendship(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    requester_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    addressee_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    status = db.Column(db.String(20), nullable=False, default='pending')  # pending/accepted/rejected
    created_at = db.Column(db.DateTime, default=db.func.now())
    responded_at = db.Column(db.DateTime, nullable=True)

    requester = db.relationship('User', foreign_keys=[requester_id], backref=db.backref('friend_requests_sent', lazy='dynamic'))
    addressee = db.relationship('User', foreign_keys=[addressee_id], backref=db.backref('friend_requests_received', lazy='dynamic'))

    __table_args__ = (
        db.UniqueConstraint('requester_id', 'addressee_id', name='uq_friendship_pair_direction'),
    )

    def __repr__(self):
        return f'<Friendship requester={self.requester_id} addressee={self.addressee_id} status={self.status}>'


class PlayerBlock(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    blocker_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    blocked_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    created_at = db.Column(db.DateTime, default=db.func.now())

    blocker = db.relationship('User', foreign_keys=[blocker_id], backref=db.backref('blocked_players', lazy='dynamic'))
    blocked = db.relationship('User', foreign_keys=[blocked_id], backref=db.backref('blocked_by_players', lazy='dynamic'))

    __table_args__ = (
        db.UniqueConstraint('blocker_id', 'blocked_id', name='uq_player_block_pair'),
    )

    def __repr__(self):
        return f'<PlayerBlock blocker={self.blocker_id} blocked={self.blocked_id}>'


class LobbyInvite(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    lobby_id = db.Column(db.Integer, db.ForeignKey('lobby.id'), nullable=False)
    sender_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    receiver_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    status = db.Column(db.String(20), nullable=False, default='pending')  # pending/accepted/rejected
    created_at = db.Column(db.DateTime, default=db.func.now())
    responded_at = db.Column(db.DateTime, nullable=True)

    lobby = db.relationship('Lobby', backref=db.backref('invites', lazy='dynamic', cascade='all, delete-orphan'))
    sender = db.relationship('User', foreign_keys=[sender_id], backref=db.backref('lobby_invites_sent', lazy='dynamic'))
    receiver = db.relationship('User', foreign_keys=[receiver_id], backref=db.backref('lobby_invites_received', lazy='dynamic'))

    __table_args__ = (
        db.UniqueConstraint('lobby_id', 'receiver_id', name='uq_lobby_invite_receiver'),
    )

    def __repr__(self):
        return f'<LobbyInvite lobby={self.lobby_id} receiver={self.receiver_id} status={self.status}>'


class ReputationEvent(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    reporter_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    target_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    lobby_id = db.Column(db.Integer, db.ForeignKey('lobby.id'), nullable=True)
    event_type = db.Column(db.String(40), nullable=False)  # endorse/teamplay/communication/punctuality/no_show
    value = db.Column(db.Integer, nullable=False, default=1)
    comment = db.Column(db.String(300), nullable=True)
    created_at = db.Column(db.DateTime, default=db.func.now())

    reporter = db.relationship('User', foreign_keys=[reporter_id], backref=db.backref('reputation_reports_given', lazy='dynamic'))
    target = db.relationship('User', foreign_keys=[target_id], backref=db.backref('reputation_events', lazy='dynamic'))
    lobby = db.relationship('Lobby', backref=db.backref('reputation_events', lazy='dynamic'))

    __table_args__ = (
        db.UniqueConstraint('reporter_id', 'target_id', 'lobby_id', 'event_type', name='uq_reputation_event_once'),
    )

    def __repr__(self):
        return f'<ReputationEvent target={self.target_id} type={self.event_type} value={self.value}>'


class UserPresence(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, unique=True)
    lobby_id = db.Column(db.Integer, db.ForeignKey('lobby.id'), nullable=True)
    status = db.Column(db.String(20), nullable=False, default='online')  # online/in_lobby/offline
    last_seen_at = db.Column(db.DateTime, default=db.func.now())

    user = db.relationship('User', backref=db.backref('presence', uselist=False))
    lobby = db.relationship('Lobby', backref=db.backref('presence_rows', lazy='dynamic'))

    def __repr__(self):
        return f'<UserPresence user={self.user_id} status={self.status}>'


class LobbyReadyState(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    lobby_id = db.Column(db.Integer, db.ForeignKey('lobby.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    is_ready = db.Column(db.Boolean, nullable=False, default=False)
    updated_at = db.Column(db.DateTime, default=db.func.now())

    lobby = db.relationship('Lobby', backref=db.backref('ready_states', lazy='dynamic', cascade='all, delete-orphan'))
    user = db.relationship('User', backref=db.backref('ready_states', lazy='dynamic'))

    __table_args__ = (
        db.UniqueConstraint('lobby_id', 'user_id', name='uq_lobby_ready_user'),
    )

    def __repr__(self):
        return f'<LobbyReadyState lobby={self.lobby_id} user={self.user_id} ready={self.is_ready}>'


class Season(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    starts_at = db.Column(db.DateTime, nullable=True)
    ends_at = db.Column(db.DateTime, nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, default=db.func.now())

    def __repr__(self):
        return f'<Season {self.name}>'


class Achievement(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(80), unique=True, nullable=False)
    title = db.Column(db.String(120), nullable=False)
    description = db.Column(db.String(300), nullable=True)
    icon = db.Column(db.String(20), nullable=True)
    points = db.Column(db.Integer, nullable=False, default=10)

    def __repr__(self):
        return f'<Achievement {self.key}>'


class UserAchievement(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    achievement_id = db.Column(db.Integer, db.ForeignKey('achievement.id'), nullable=False)
    season_id = db.Column(db.Integer, db.ForeignKey('season.id'), nullable=True)
    unlocked_at = db.Column(db.DateTime, default=db.func.now())

    user = db.relationship('User', backref=db.backref('achievements_unlocked', lazy='dynamic', cascade='all, delete-orphan'))
    achievement = db.relationship('Achievement', backref=db.backref('user_unlocks', lazy='dynamic'))
    season = db.relationship('Season', backref=db.backref('achievement_unlocks', lazy='dynamic'))

    __table_args__ = (
        db.UniqueConstraint('user_id', 'achievement_id', 'season_id', name='uq_user_achievement_season'),
    )

    def __repr__(self):
        return f'<UserAchievement user={self.user_id} achievement={self.achievement_id}>'


class UserStatSnapshot(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    season_id = db.Column(db.Integer, db.ForeignKey('season.id'), nullable=True)
    lobbies_created = db.Column(db.Integer, nullable=False, default=0)
    lobbies_joined = db.Column(db.Integer, nullable=False, default=0)
    applications_accepted = db.Column(db.Integer, nullable=False, default=0)
    reputation_score = db.Column(db.Integer, nullable=False, default=0)
    points = db.Column(db.Integer, nullable=False, default=0)
    updated_at = db.Column(db.DateTime, default=db.func.now())

    user = db.relationship('User', backref=db.backref('stat_snapshots', lazy='dynamic', cascade='all, delete-orphan'))
    season = db.relationship('Season', backref=db.backref('stat_snapshots', lazy='dynamic'))

    __table_args__ = (
        db.UniqueConstraint('user_id', 'season_id', name='uq_user_stat_snapshot_season'),
    )

    def __repr__(self):
        return f'<UserStatSnapshot user={self.user_id} points={self.points}>'


class UserSubscription(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    plan = db.Column(db.String(40), nullable=False, default='free')  # free/pro/elite
    status = db.Column(db.String(20), nullable=False, default='active')  # active/cancelled/expired
    starts_at = db.Column(db.DateTime, default=db.func.now())
    ends_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=db.func.now())

    user = db.relationship('User', backref=db.backref('subscriptions', lazy='dynamic', cascade='all, delete-orphan'))

    def __repr__(self):
        return f'<UserSubscription user={self.user_id} plan={self.plan} status={self.status}>'


class LobbyBoost(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    lobby_id = db.Column(db.Integer, db.ForeignKey('lobby.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    boost_type = db.Column(db.String(40), nullable=False, default='featured')  # featured/urgent
    starts_at = db.Column(db.DateTime, default=db.func.now())
    ends_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=db.func.now())

    lobby = db.relationship('Lobby', backref=db.backref('boosts', lazy='dynamic', cascade='all, delete-orphan'))
    user = db.relationship('User', backref=db.backref('lobby_boosts', lazy='dynamic', cascade='all, delete-orphan'))

    def __repr__(self):
        return f'<LobbyBoost lobby={self.lobby_id} type={self.boost_type}>'


class PaymentIntent(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    product_type = db.Column(db.String(40), nullable=False)  # subscription/boost
    product_id = db.Column(db.Integer, nullable=True)
    amount_cents = db.Column(db.Integer, nullable=False, default=0)
    currency = db.Column(db.String(10), nullable=False, default='EUR')
    provider = db.Column(db.String(40), nullable=False, default='mock')
    status = db.Column(db.String(20), nullable=False, default='succeeded')
    created_at = db.Column(db.DateTime, default=db.func.now())

    user = db.relationship('User', backref=db.backref('payment_intents', lazy='dynamic', cascade='all, delete-orphan'))

    def __repr__(self):
        return f'<PaymentIntent user={self.user_id} product={self.product_type} status={self.status}>'
