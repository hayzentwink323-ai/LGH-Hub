import json
import os
import uuid
from functools import wraps

from flask import Flask, render_template, request, redirect, url_for, flash, jsonify, session, current_app
from flask_migrate import Migrate
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
from sqlalchemy.exc import IntegrityError
from models import (
    db, User, Game, Role, Lobby, LobbyMember, UserRating,
    LobbyApplication, Notification, FavoriteLobby, SavedSearch, LobbyMessage,
    Friendship, PlayerBlock, LobbyInvite, ReputationEvent, UserPresence,
    LobbyReadyState, Season, Achievement, UserAchievement, UserStatSnapshot,
    UserSubscription, LobbyBoost, PaymentIntent,
    GAMES, CS2_MODES, get_ranks_for_game_mode, get_tiers_for_game,
    get_modes_for_game, format_rank_display, PROFILE_GAME_RANKS, PLAY_STYLES,
    REGIONS
)

app = Flask(__name__)
app.config['SQLALCHEMY_DATABASE_URI'] = os.environ.get('DATABASE_URL', 'sqlite:///lfg.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'dev-secret-key-change-in-production')
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
app.config['SESSION_COOKIE_SECURE'] = os.environ.get('SESSION_COOKIE_SECURE', '0').lower() in ('1', 'true', 'yes')
app.config['AVATAR_UPLOAD_FOLDER'] = os.path.join(app.root_path, 'static', 'uploads', 'avatars')
app.config['MAX_AVATAR_SIZE'] = 5 * 1024 * 1024  # 5 MB
app.config['AVATAR_ALLOWED_EXTENSIONS'] = {'jpg', 'jpeg', 'png', 'webp'}

# Flask-Login
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'
login_manager.login_message = 'Пожалуйста, войдите, чтобы продолжить.'
login_manager.login_message_category = 'info'


@login_manager.user_loader
def load_user(user_id):
    try:
        uid = int(user_id)
    except (TypeError, ValueError):
        return None
    return db.session.get(User, uid)


VALID_USER_ROLES = ('user', 'admin')


def user_account_role(user):
    if user is None:
        return 'user'
    role = getattr(user, 'role', None) or 'user'
    return role if role in VALID_USER_ROLES else 'user'


def is_admin_user(user):
    return user_account_role(user) == 'admin'


def mock_payments_enabled():
    return os.environ.get('ALLOW_MOCK_PAYMENTS', '1').lower() in ('1', 'true', 'yes')


def admin_required(view):
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if not is_admin_user(current_user):
            if request.path.startswith('/api/admin'):
                return jsonify({'ok': False, 'error': 'forbidden', 'message': 'Доступ только для администраторов.'}), 403
            flash('Доступ только для администраторов.', 'error')
            return redirect(url_for('overview'))
        return view(*args, **kwargs)
    return wrapped


THEME_DEFAULTS = {'frame': 'none', 'accent': 'indigo'}
VALID_THEME_FRAMES = ('none', 'pro', 'elite', 'gold', 'neon')
VALID_THEME_ACCENTS = ('indigo', 'purple', 'emerald', 'amber', 'rose')
ELITE_MONTHLY_BOOST_CREDITS = 3
LOBBY_BOOST_FEATURED_CENTS = 4900  # 49 ₽
LOBBY_BOOST_URGENT_CENTS = 29900
LOBBY_BOOST_FEATURED_LABEL = '49 руб.'

SUBSCRIPTION_CURRENCY = 'RUB'
PLAN_PRICING = {
    'pro': {'original_cents': 49900, 'sale_cents': 19900, 'label': 'Pro'},
    'elite': {'original_cents': 99900, 'sale_cents': 49900, 'label': 'Elite'},
}
ANNUAL_BILLING_DISCOUNT = 0.20


def format_price_rub(kopecks):
    rubles = int(kopecks) // 100
    if rubles >= 1000:
        return f'{rubles:,}'.replace(',', '\u00a0') + ' ₽'
    return f'{rubles}\u00a0₽'


def subscription_price_cents(plan, billing='monthly', trial=False):
    if trial:
        return 0
    pricing = PLAN_PRICING[plan]
    monthly_kopecks = pricing['sale_cents']
    if billing == 'annual':
        return int(monthly_kopecks * 12 * (1 - ANNUAL_BILLING_DISCOUNT))
    return monthly_kopecks


SETTING_DEFAULTS = {
    'notif_invites': True,
    'notif_responses': True,
    'notif_friends': True,
    'notif_email': False,
    'privacy_public': True,
    'privacy_online': True,
    'privacy_history': False,
    'notif_page_invites': True,
    'notif_page_friends': True,
    'notif_page_system': False,
}


def get_user_settings():
    stored = session.get('user_settings', {})
    return {**SETTING_DEFAULTS, **stored}


def ensure_avatar_upload_folder():
    upload_dir = app.config['AVATAR_UPLOAD_FOLDER']
    os.makedirs(upload_dir, exist_ok=True)


def detect_avatar_extension(file_stream):
    header = file_stream.read(16)
    file_stream.seek(0)
    if header[:3] == b'\xff\xd8\xff':
        return 'jpg'
    if header[:8] == b'\x89PNG\r\n\x1a\n':
        return 'png'
    if header[:4] == b'RIFF' and header[8:12] == b'WEBP':
        return 'webp'
    return None


def is_managed_avatar_url(avatar_url):
    if not avatar_url:
        return False
    marker = '/static/uploads/avatars/'
    return marker in avatar_url.replace('\\', '/')


def delete_managed_avatar_file(avatar_url):
    if not is_managed_avatar_url(avatar_url):
        return
    marker = '/static/uploads/avatars/'
    normalized = avatar_url.replace('\\', '/')
    filename = normalized.split(marker, 1)[-1]
    if not filename or '/' in filename or '..' in filename:
        return
    file_path = os.path.join(app.config['AVATAR_UPLOAD_FOLDER'], filename)
    if os.path.isfile(file_path):
        os.remove(file_path)


def community_pending_count(user_id):
    incoming_friends = Friendship.query.filter_by(addressee_id=user_id, status='pending').count()
    pending_invites = LobbyInvite.query.filter_by(receiver_id=user_id, status='pending').count()
    received_apps = (
        LobbyApplication.query
        .join(Lobby, Lobby.id == LobbyApplication.lobby_id)
        .filter(Lobby.creator_id == user_id, LobbyApplication.status == 'pending')
        .count()
    )
    return incoming_friends + pending_invites + received_apps


@app.context_processor
def inject_globals():
    favorite_ids = []
    unread_notifications = 0
    community_pending = 0
    current_plan = 'free'
    subscription_tier = 'free'
    boosts_count = 0
    user_theme = dict(THEME_DEFAULTS)
    if current_user.is_authenticated:
        favorite_ids = [
            fav.lobby_id
            for fav in FavoriteLobby.query.filter_by(user_id=current_user.id).all()
        ]
        unread_notifications = Notification.query.filter_by(user_id=current_user.id, is_read=False).count()
        community_pending = community_pending_count(current_user.id)
        subscription_tier = effective_subscription_tier(current_user)
        current_plan = subscription_tier
        boosts_count = getattr(current_user, 'boosts_count', 0) or 0
        user_theme = get_user_theme_settings(current_user)
    return {
        'favorite_ids': favorite_ids,
        'unread_notifications': unread_notifications,
        'community_pending': community_pending,
        'current_plan': current_plan,
        'subscription_tier': subscription_tier,
        'boosts_count': boosts_count,
        'user_theme': user_theme,
        'is_premium': current_plan in ('pro', 'elite'),
        'user_settings': get_user_settings() if current_user.is_authenticated else {},
        'rating_stats': rating_stats_for_user,
        'get_rank_color': get_rank_color,
        'trust_score_for_user': trust_score_for_user,
        'format_price_rub': format_price_rub,
        'lobby_boost_price': LOBBY_BOOST_FEATURED_LABEL,
        'is_admin': is_admin_user(current_user) if current_user.is_authenticated else False,
        'effective_subscription_tier': effective_subscription_tier,
        'get_user_theme_settings': get_user_theme_settings,
        'is_lobby_boosted': is_lobby_boosted,
    }


def time_ago(dt):
    if dt is None:
        return ''
    from datetime import datetime as dt_now
    now = dt_now.utcnow()
    diff = now - dt
    seconds = int(diff.total_seconds())
    if seconds < 60:
        return 'только что'
    minutes = seconds // 60
    if minutes < 60:
        return f'{minutes} мин. назад'
    hours = minutes // 60
    if hours < 24:
        return f'{hours} ч. назад'
    days = hours // 24
    if days < 30:
        return f'{days} дн. назад'
    return dt.strftime('%d.%m.%Y')


app.jinja_env.filters['time_ago'] = time_ago


def get_members_counts(lobbies):
    return {lobby.id: lobby.members.count() for lobby in lobbies}


def lobby_max_players(lobby):
    return getattr(lobby, 'max_players', None) or 5


def lobby_is_full(lobby):
    return lobby.members.count() >= lobby_max_players(lobby)


def normalize_lobby_status(lobby):
    if getattr(lobby, 'status', None) in ('closed', 'archived'):
        return lobby.status
    if lobby_is_full(lobby):
        return 'full'
    return 'open'


def create_notification(user_id, type_, title, body='', url=None):
    if not user_id:
        return None
    notification = Notification(
        user_id=user_id,
        type=type_,
        title=title,
        body=body,
        url=url,
    )
    db.session.add(notification)
    return notification


def active_subscription_for_user(user_id):
    from datetime import datetime as dt_now
    now = dt_now.utcnow()
    return (
        UserSubscription.query
        .filter_by(user_id=user_id, status='active')
        .filter(db.or_(UserSubscription.ends_at.is_(None), UserSubscription.ends_at > now))
        .order_by(UserSubscription.id.desc())
        .first()
    )


def get_user_theme_settings(user):
    if user is None or not getattr(user, 'theme_settings', None):
        return dict(THEME_DEFAULTS)
    try:
        stored = json.loads(user.theme_settings)
        if not isinstance(stored, dict):
            return dict(THEME_DEFAULTS)
        return {**THEME_DEFAULTS, **stored}
    except (json.JSONDecodeError, TypeError):
        return dict(THEME_DEFAULTS)


def save_user_theme_settings(user, frame=None, accent=None):
    theme = get_user_theme_settings(user)
    if frame is not None and frame in VALID_THEME_FRAMES:
        theme['frame'] = frame
    if accent is not None and accent in VALID_THEME_ACCENTS:
        theme['accent'] = accent
    user.theme_settings = json.dumps(theme, ensure_ascii=False)
    return theme


def effective_subscription_tier(user):
    if user is None:
        return 'free'
    subscription = active_subscription_for_user(user.id)
    if subscription:
        return subscription.plan
    return 'free'


def sync_user_subscription_state(user):
    if user is None:
        return 'free'
    tier = effective_subscription_tier(user)
    user.subscription_tier = tier
    return tier


def lobby_priority_score(lobby):
    creator = lobby.creator
    tier = effective_subscription_tier(creator) if creator else 'free'
    score = 0
    if tier == 'elite':
        score += 100
    elif tier == 'pro':
        score += 50
    if is_lobby_boosted(lobby):
        score += 80
    return score + (lobby.id or 0) * 0.001


def sort_lobbies_premium_first(lobbies):
    return sorted(lobbies, key=lobby_priority_score, reverse=True)


def activate_subscription(user, plan, billing='monthly', trial=False):
    from datetime import datetime as dt_now, timedelta

    if not mock_payments_enabled():
        raise ValueError('payments_disabled')
    if plan not in ('pro', 'elite'):
        raise ValueError('invalid_plan')
    if billing not in ('monthly', 'annual'):
        billing = 'monthly'
    if trial and plan != 'pro':
        raise ValueError('trial_pro_only')

    existing = active_subscription_for_user(user.id)
    if existing:
        existing.status = 'cancelled'

    if trial:
        duration_days = 3
        amount_cents = 0
        period_label = '3 дня (пробный период)'
        product_type = 'subscription_trial'
    elif billing == 'annual':
        duration_days = 365
        amount_cents = subscription_price_cents(plan, billing='annual')
        period_label = '12 месяцев'
        product_type = 'subscription'
    else:
        duration_days = 30
        amount_cents = subscription_price_cents(plan, billing='monthly')
        period_label = '30 дней'
        product_type = 'subscription'

    subscription = UserSubscription(
        user_id=user.id,
        plan=plan,
        starts_at=dt_now.utcnow(),
        ends_at=dt_now.utcnow() + timedelta(days=duration_days),
    )
    db.session.add(subscription)
    db.session.add(PaymentIntent(
        user_id=user.id,
        product_type=product_type,
        amount_cents=amount_cents,
        currency=SUBSCRIPTION_CURRENCY,
        provider='mock',
        status='succeeded',
    ))

    user.subscription_tier = plan
    if plan == 'elite' and not trial:
        user.boosts_count = (user.boosts_count or 0) + ELITE_MONTHLY_BOOST_CREDITS

    create_notification(
        user.id,
        'system',
        'Premium активирован',
        f'Тариф {plan.upper()} активен на {period_label}.',
        url_for('premium'),
    )
    db.session.commit()
    return {
        'plan': plan,
        'billing': billing,
        'trial': trial,
        'period_label': period_label,
        'amount_cents': amount_cents,
        'subscription_tier': user.subscription_tier,
        'boosts_count': user.boosts_count or 0,
    }


def admin_grant_elite(user, days=30):
    from datetime import datetime as dt_now, timedelta

    existing = active_subscription_for_user(user.id)
    if existing:
        existing.status = 'cancelled'

    subscription = UserSubscription(
        user_id=user.id,
        plan='elite',
        starts_at=dt_now.utcnow(),
        ends_at=dt_now.utcnow() + timedelta(days=days),
    )
    db.session.add(subscription)
    db.session.add(PaymentIntent(
        user_id=user.id,
        product_type='admin_grant',
        amount_cents=0,
        currency=SUBSCRIPTION_CURRENCY,
        provider='admin',
        status='succeeded',
    ))
    user.subscription_tier = 'elite'
    user.boosts_count = (user.boosts_count or 0) + ELITE_MONTHLY_BOOST_CREDITS
    create_notification(
        user.id,
        'system',
        'Elite выдан администратором',
        f'Тариф Elite активен на {days} дней.',
        url_for('premium'),
    )
    db.session.commit()
    return {'plan': 'elite', 'days': days, 'subscription_tier': user.subscription_tier}


def count_active_subscriptions():
    from datetime import datetime as dt_now
    now = dt_now.utcnow()
    return (
        UserSubscription.query
        .filter_by(status='active')
        .filter(db.or_(UserSubscription.ends_at.is_(None), UserSubscription.ends_at > now))
        .filter(UserSubscription.plan.in_(('pro', 'elite')))
        .count()
    )


def count_lobbies_last_24h():
    from datetime import datetime as dt_now, timedelta
    since = dt_now.utcnow() - timedelta(hours=24)
    return Lobby.query.filter(Lobby.created_at >= since).count()


def admin_user_row(user):
    return {
        'id': user.id,
        'username': user.username,
        'email': user.email,
        'role': user_account_role(user),
        'is_banned': bool(getattr(user, 'is_banned', False)),
        'subscription_tier': effective_subscription_tier(user),
        'created_at': user.created_at.strftime('%d.%m.%Y') if getattr(user, 'created_at', None) else '—',
    }


def apply_lobby_boost(user, lobby, boost_type='featured', use_credit=False):
    from datetime import datetime as dt_now, timedelta

    if not use_credit and not mock_payments_enabled():
        raise ValueError('payments_disabled')
    if boost_type not in ('featured', 'urgent'):
        boost_type = 'featured'

    used_credit = False
    amount_cents = LOBBY_BOOST_FEATURED_CENTS if boost_type == 'featured' else LOBBY_BOOST_URGENT_CENTS

    if use_credit:
        if (user.boosts_count or 0) <= 0:
            raise ValueError('no_boost_credits')
        user.boosts_count -= 1
        used_credit = True
        amount_cents = 0
        product_type = 'boost_credit'
    else:
        product_type = 'boost'

    boost = LobbyBoost(
        lobby_id=lobby.id,
        user_id=user.id,
        boost_type=boost_type,
        starts_at=dt_now.utcnow(),
        ends_at=dt_now.utcnow() + timedelta(hours=24),
    )
    db.session.add(boost)
    if amount_cents > 0:
        db.session.add(PaymentIntent(
            user_id=user.id,
            product_type=product_type,
            amount_cents=amount_cents,
            currency=SUBSCRIPTION_CURRENCY,
            provider='mock',
            status='succeeded',
        ))
    create_notification(
        user.id,
        'system',
        'Лобби продвигается',
        f'{lobby.game_name} поднято в рекомендациях на 24 часа.',
        url_for('lobby_detail', lobby_id=lobby.id),
    )
    db.session.commit()
    return {'used_credit': used_credit, 'boosts_remaining': user.boosts_count or 0}


def is_lobby_boosted(lobby):
    from datetime import datetime as dt_now
    now = dt_now.utcnow()
    return LobbyBoost.query.filter(
        LobbyBoost.lobby_id == lobby.id,
        db.or_(LobbyBoost.ends_at.is_(None), LobbyBoost.ends_at > now),
    ).first() is not None


LOBBY_CARD_ROLES_BY_GAME = {
    'CS2': ['AWP', 'Рифлер', 'Энтри', 'IGL', 'Поддержка'],
    'Dota 2': ['Керри', 'Мидер', 'Оффлейн', 'Саппорт', 'Роум'],
    'Valorant': ['Дуэлист', 'Контроллер', 'Сентинел', 'Инициатор'],
    'Fortnite': ['Билдер', 'Фраггер', 'IGL', 'Поддержка'],
    'Minecraft': ['Строитель', 'Шахтёр', 'Фермер', 'Исследователь'],
}

_ANY_ROLE_VALUES = frozenset({
    '', 'any', 'любая', 'любой', '—', '-', 'не выбрана', 'не выбрано',
})

_ROLE_EQUIVALENCE_GROUPS = (
    {'awp', 'awper'},
    {'рифлер', 'rifler', 'rifler'},
    {'энтри', 'entry', 'entry fragger', 'entryfragger'},
    {'igl'},
    {'поддержка', 'support'},
    {'саппорт', 'support'},
    {'керри', 'carry'},
    {'мидер', 'mid'},
    {'оффлейн', 'offlane'},
    {'роум', 'roam'},
    {'дуэлист', 'duelist'},
    {'контроллер', 'controller'},
    {'сентинел', 'sentinel'},
    {'инициатор', 'initiator'},
    {'билдер', 'builder'},
    {'фраггер', 'fragger'},
    {'строитель', 'builder'},
    {'шахтёр', 'шахтер', 'miner'},
    {'фермер', 'farmer'},
    {'исследователь', 'explorer'},
)


def _normalize_role_token(role):
    if role is None:
        return ''
    return str(role).strip().lower().replace('ё', 'е')


def lobby_roles_for_game(game_name):
    return LOBBY_CARD_ROLES_BY_GAME.get(game_name, [])


def lobby_role_is_specific(needed_role):
    return _normalize_role_token(needed_role) not in _ANY_ROLE_VALUES


def lobby_role_is_highlighted(display_role, needed_role, game_name=None):
    if not lobby_role_is_specific(needed_role):
        return False
    display_token = _normalize_role_token(display_role)
    needed_token = _normalize_role_token(needed_role)
    if display_token == needed_token:
        return True

    if needed_token == 'support':
        if game_name == 'Dota 2':
            return display_token in {'саппорт', 'support'}
        if game_name in ('CS2', 'Fortnite'):
            return display_token in {'поддержка', 'support'}
    if needed_token == 'builder':
        if game_name == 'Fortnite':
            return display_token in {'билдер', 'builder'}
        if game_name == 'Minecraft':
            return display_token in {'строитель', 'builder'}

    for group in _ROLE_EQUIVALENCE_GROUPS:
        if display_token in group and needed_token in group:
            return True
    return False


# Импортированные Jinja-макросы не видят @context_processor — только globals.
app.jinja_env.globals['effective_subscription_tier'] = effective_subscription_tier
app.jinja_env.globals['get_user_theme_settings'] = get_user_theme_settings
app.jinja_env.globals['is_lobby_boosted'] = is_lobby_boosted
app.jinja_env.globals['lobby_roles_for_game'] = lobby_roles_for_game
app.jinja_env.globals['lobby_role_is_highlighted'] = lobby_role_is_highlighted
app.jinja_env.globals['lobby_role_is_specific'] = lobby_role_is_specific


def active_boost_for_lobby(lobby):
    from datetime import datetime as dt_now
    now = dt_now.utcnow()
    return (
        LobbyBoost.query
        .filter(LobbyBoost.lobby_id == lobby.id)
        .filter(db.or_(LobbyBoost.ends_at.is_(None), LobbyBoost.ends_at > now))
        .order_by(LobbyBoost.id.desc())
        .first()
    )


def active_season():
    season = Season.query.filter_by(is_active=True).order_by(Season.id.desc()).first()
    if season:
        return season
    season = Season(name='Season 1', is_active=True)
    db.session.add(season)
    db.session.flush()
    return season


def ensure_default_achievements():
    defaults = [
        ('first_lobby', 'Первое лобби', 'Создайте своё первое лобби', '🏁', 25),
        ('team_player', 'Командный игрок', 'Присоединитесь к 5 лобби', '🤝', 50),
        ('trusted_player', 'Надёжный тиммейт', 'Получите 3 положительных отметки', '🛡️', 75),
        ('social_hub', 'Социальный хаб', 'Добавьте первого тиммейта', '👥', 30),
    ]
    for key, title, description, icon, points in defaults:
        if not Achievement.query.filter_by(key=key).first():
            db.session.add(Achievement(key=key, title=title, description=description, icon=icon, points=points))


def unlock_achievement(user_id, key):
    achievement = Achievement.query.filter_by(key=key).first()
    if not achievement:
        return None
    season = active_season()
    existing = UserAchievement.query.filter_by(
        user_id=user_id,
        achievement_id=achievement.id,
        season_id=season.id,
    ).first()
    if existing:
        return existing
    unlock = UserAchievement(user_id=user_id, achievement_id=achievement.id, season_id=season.id)
    db.session.add(unlock)
    create_notification(
        user_id,
        'achievement',
        'Новое достижение',
        f'Вы открыли достижение «{achievement.title}».',
        url_for('profile_view', user_id=user_id),
    )
    return unlock


def friendship_between(user_a_id, user_b_id):
    if not user_a_id or not user_b_id or user_a_id == user_b_id:
        return None
    return Friendship.query.filter(
        db.or_(
            db.and_(Friendship.requester_id == user_a_id, Friendship.addressee_id == user_b_id),
            db.and_(Friendship.requester_id == user_b_id, Friendship.addressee_id == user_a_id),
        )
    ).first()


def are_friends(user_a_id, user_b_id):
    friendship = friendship_between(user_a_id, user_b_id)
    return bool(friendship and friendship.status == 'accepted')


def friends_for_user(user_id):
    rows = Friendship.query.filter(
        Friendship.status == 'accepted',
        db.or_(Friendship.requester_id == user_id, Friendship.addressee_id == user_id),
    ).all()
    friend_ids = [
        row.addressee_id if row.requester_id == user_id else row.requester_id
        for row in rows
    ]
    return User.query.filter(User.id.in_(friend_ids)).all() if friend_ids else []


def trust_score_for_user(user):
    events = user.reputation_events.all()
    score = 70
    weights = {
        'endorse': 5,
        'teamplay': 4,
        'communication': 3,
        'punctuality': 4,
        'no_show': -12,
    }
    for event in events:
        score += weights.get(event.event_type, 0) * max(1, event.value)
    rating = rating_stats_for_user(user)
    if rating['average'] is not None:
        score += int((rating['average'] - 3) * 8)
    return max(0, min(100, score))


def match_score_for_lobby(user, lobby):
    score = 0
    if is_lobby_boosted(lobby):
        score += 28
    creator = lobby.creator
    if creator:
        tier = effective_subscription_tier(creator)
        if tier == 'elite':
            score += 40
        elif tier == 'pro':
            score += 20
    if user.main_game and user.main_game == lobby.game_name:
        score += 35
    if user.rank and lobby.rank_name and user.rank.lower() in lobby.rank_display().lower():
        score += 20
    if user.region and lobby.region and user.region == lobby.region:
        score += 20
    if lobby.role_needed and lobby.role_needed not in ('Any', 'Любая', 'Любой'):
        score += 8
    if lobby.join_policy == 'open':
        score += 5
    if not lobby_is_full(lobby):
        score += 12
    return score


def recommended_lobbies_for_user(user, limit=6):
    if not user or not user.is_authenticated:
        return []
    lobbies = (
        Lobby.query
        .filter(Lobby.creator_id != user.id)
        .order_by(Lobby.id.desc())
        .limit(60)
        .all()
    )
    scored = [
        (match_score_for_lobby(user, lobby), lobby)
        for lobby in lobbies
        if normalize_lobby_status(lobby) == 'open'
        and not LobbyMember.query.filter_by(lobby_id=lobby.id, user_id=user.id).first()
    ]
    scored.sort(key=lambda item: item[0], reverse=True)
    if active_subscription_for_user(user.id):
        limit = max(limit, 10)
    return [lobby for score, lobby in scored[:limit] if score > 0]


def saved_search_matches_lobby(search, lobby):
    checks = [
        not search.game or search.game == lobby.game_name,
        not search.region or search.region == lobby.region,
        not search.role or (lobby.role_needed and search.role.lower() in lobby.role_needed.lower()),
        not search.rank or search.rank in (lobby.rank_display(), lobby.rank_name, lobby.mode),
    ]
    return all(checks)


def notify_matching_saved_searches(lobby):
    searches = SavedSearch.query.filter(SavedSearch.user_id != lobby.creator_id).all()
    for search in searches:
        if saved_search_matches_lobby(search, lobby):
            create_notification(
                search.user_id,
                'match',
                'Новое лобби по сохранённому поиску',
                f'{lobby.game_name} подходит под «{search.name}».',
                url_for('lobby_detail', lobby_id=lobby.id),
            )


def update_presence(user_id, lobby_id=None, status='online'):
    from datetime import datetime as dt_now
    presence = UserPresence.query.filter_by(user_id=user_id).first()
    if not presence:
        presence = UserPresence(user_id=user_id)
        db.session.add(presence)
    presence.lobby_id = lobby_id
    presence.status = status
    presence.last_seen_at = dt_now.utcnow()
    return presence


def update_user_stat_snapshot(user):
    if not user:
        return None
    season = active_season()
    snapshot = UserStatSnapshot.query.filter_by(user_id=user.id, season_id=season.id).first()
    if not snapshot:
        snapshot = UserStatSnapshot(user_id=user.id, season_id=season.id)
        db.session.add(snapshot)
    created = user.lobbies_created.count()
    joined = user.joined_lobbies.count()
    accepted = LobbyApplication.query.filter_by(user_id=user.id, status='accepted').count()
    reputation_score = trust_score_for_user(user)
    achievement_points = sum(unlock.achievement.points for unlock in user.achievements_unlocked.all() if unlock.achievement)
    snapshot.lobbies_created = created
    snapshot.lobbies_joined = joined
    snapshot.applications_accepted = accepted
    snapshot.reputation_score = reputation_score
    snapshot.points = created * 10 + joined * 6 + accepted * 4 + reputation_score + achievement_points
    snapshot.updated_at = db.func.now()
    return snapshot


def rating_stats_for_user(user):
    ratings = user.ratings_received.all()
    votes = len(ratings)
    average = round(sum(r.score for r in ratings) / votes, 1) if votes else None

    created = user.lobbies_created.count()
    joined = user.joined_lobbies.count()
    responses = sum(lobby.members.count() for lobby in user.lobbies_created.all())
    reputation = created * 15 + joined * 10 + responses * 4
    if average is not None:
        reputation += int(average * 20) + votes * 5

    return {
        'average': average,
        'votes': votes,
        'display': f'{average:.1f}' if average is not None else 'Нет оценок',
        'reputation': reputation,
    }


def get_rank_color(game, rank):
    if not rank or rank in ('—', 'Любой'):
        return '#94a3b8'

    normalized = str(rank).lower()
    if game == 'Valorant':
        if 'radiant' in normalized:
            return '#facc15'
        if 'бессмерт' in normalized:
            return '#ef4444'
        if 'восх' in normalized or 'алмаз' in normalized or 'diamond' in normalized:
            return '#f472b6'
        if 'плат' in normalized:
            return '#60a5fa'
        if 'зол' in normalized:
            return '#f59e0b'
        return '#a78bfa'
    if game == 'CS2':
        if 'faceit' in normalized:
            return '#fb923c'
        if 'global' in normalized or 'supreme' in normalized:
            return '#facc15'
        if 'legendary' in normalized or 'eagle' in normalized:
            return '#a78bfa'
        if 'premier' in normalized:
            return '#60a5fa'
        return '#fb923c'
    if game == 'Dota 2':
        if 'титан' in normalized:
            return '#facc15'
        if 'бож' in normalized:
            return '#f472b6'
        if 'власт' in normalized:
            return '#a78bfa'
        return '#ef4444'
    if game == 'Fortnite':
        if 'unreal' in normalized:
            return '#f472b6'
        if 'чемпион' in normalized:
            return '#facc15'
        if 'элита' in normalized:
            return '#a78bfa'
        return '#60a5fa'
    return '#34d399'


def activity_hours_for_user(user):
    from datetime import datetime as dt_now
    now = dt_now.utcnow()
    intervals = []

    for membership in user.joined_lobbies.all():
        if membership.joined_at:
            intervals.append(max(0, (now - membership.joined_at).total_seconds()))

    for lobby in user.lobbies_created.all():
        if getattr(lobby, 'created_at', None):
            intervals.append(max(0, (now - lobby.created_at).total_seconds()))

    return int(sum(intervals) // 3600)


def users_shared_lobby(user_a, user_b):
    if not user_a.is_authenticated or user_a.id == user_b.id:
        return False

    a_lobby_ids = {l.id for l in user_a.lobbies_created.all()}
    a_lobby_ids.update(m.lobby_id for m in user_a.joined_lobbies.all())
    b_lobby_ids = {l.id for l in user_b.lobbies_created.all()}
    b_lobby_ids.update(m.lobby_id for m in user_b.joined_lobbies.all())
    return bool(a_lobby_ids & b_lobby_ids)


def safe_redirect_target(next_page):
    if next_page and next_page.startswith('/') and not next_page.startswith('//'):
        return next_page
    return url_for('index')


def classify_my_lobby(lobby, members_count=None):
    members_count = lobby.members.count() if members_count is None else members_count
    status = normalize_lobby_status(lobby)
    if status in ('closed', 'archived') or status == 'full':
        return 'completed'
    if members_count == 0 and lobby.applications.filter_by(status='pending').count() == 0:
        return 'drafts'
    return 'active'


def ensure_user_profile_columns():
    from sqlalchemy import inspect, text
    inspector = inspect(db.engine)
    table_names = inspector.get_table_names()
    if 'user' not in table_names:
        return
    existing = {col['name'] for col in inspector.get_columns('user')}
    additions = {
        'created_at': 'DATETIME',
        'bio': 'VARCHAR(500)',
        'main_game': 'VARCHAR(80)',
        'rank': 'VARCHAR(80)',
        'play_style': 'VARCHAR(40)',
        'region': 'VARCHAR(40)',
        'role': "VARCHAR(20) NOT NULL DEFAULT 'user'",
        'is_banned': 'BOOLEAN NOT NULL DEFAULT 0',
        'subscription_tier': "VARCHAR(20) NOT NULL DEFAULT 'free'",
        'boosts_count': 'INTEGER NOT NULL DEFAULT 0',
        'theme_settings': 'TEXT',
    }
    for column, col_type in additions.items():
        if column not in existing:
            db.session.execute(text(f'ALTER TABLE user ADD COLUMN {column} {col_type}'))
    db.session.execute(text("UPDATE user SET role = 'user' WHERE role IS NULL OR role = ''"))
    db.session.execute(text('UPDATE user SET is_banned = 0 WHERE is_banned IS NULL'))
    db.session.execute(text("UPDATE user SET subscription_tier = 'free' WHERE subscription_tier IS NULL OR subscription_tier = ''"))
    db.session.execute(text('UPDATE user SET boosts_count = 0 WHERE boosts_count IS NULL'))
    if 'created_at' in {col['name'] for col in inspector.get_columns('user')} | set(additions.keys()):
        db.session.execute(text("UPDATE user SET created_at = CURRENT_TIMESTAMP WHERE created_at IS NULL"))

    if 'lobby' in table_names:
        lobby_existing = {col['name'] for col in inspector.get_columns('lobby')}
        if 'created_at' not in lobby_existing:
            db.session.execute(text('ALTER TABLE lobby ADD COLUMN created_at DATETIME'))
        lobby_additions = {
            'status': "VARCHAR(20) NOT NULL DEFAULT 'open'",
            'max_players': 'INTEGER NOT NULL DEFAULT 5',
            'join_policy': "VARCHAR(20) NOT NULL DEFAULT 'open'",
            'closed_at': 'DATETIME',
        }
        for column, col_type in lobby_additions.items():
            if column not in lobby_existing:
                db.session.execute(text(f'ALTER TABLE lobby ADD COLUMN {column} {col_type}'))
        db.session.execute(text("UPDATE lobby SET created_at = CURRENT_TIMESTAMP WHERE created_at IS NULL"))
        db.session.execute(text("UPDATE lobby SET status = 'open' WHERE status IS NULL OR status = ''"))
        db.session.execute(text("UPDATE lobby SET max_players = 5 WHERE max_players IS NULL OR max_players < 2"))
        db.session.execute(text("UPDATE lobby SET join_policy = 'open' WHERE join_policy IS NULL OR join_policy = ''"))
    db.session.commit()


def sync_all_user_subscription_tiers():
    for user in User.query.all():
        tier = effective_subscription_tier(user)
        if user.subscription_tier != tier:
            user.subscription_tier = tier
    db.session.commit()


db.init_app(app)
migrate = Migrate(app, db)

with app.app_context():
    ensure_avatar_upload_folder()
    db.create_all()
    ensure_user_profile_columns()
    sync_all_user_subscription_tiers()
    ensure_default_achievements()
    active_season()
    # Создаём игры, если их нет
    from models import Game as GameModel
    for game_name in GAMES:
        existing = GameModel.query.filter_by(name=game_name).first()
        if not existing:
            g = GameModel(name=game_name)
            db.session.add(g)
    db.session.commit()


# ========== AJAX API для формы создания лобби ==========

@app.route('/api/game-modes/<game_name>')
def api_game_modes(game_name):
    """Возвращает список режимов для игры."""
    modes = get_modes_for_game(game_name)
    return jsonify(modes)


@app.route('/api/game-ranks/<game_name>')
def api_game_ranks(game_name):
    """Возвращает список рангов для игры (без учёта режима)."""
    mode = request.args.get('mode')
    ranks = get_ranks_for_game_mode(game_name, mode)
    return jsonify(ranks)


@app.route('/api/game-tiers/<game_name>')
def api_game_tiers(game_name):
    """Возвращает список тиров/уровней для игры."""
    tiers = get_tiers_for_game(game_name)
    return jsonify(tiers)


@app.route('/api/upload-avatar', methods=['POST'], endpoint='upload_avatar')
@login_required
def upload_avatar():
    """
    Локальное хранение для dev/MVP.
    Для production лучше Cloudinary, AWS S3 или аналог с CDN.
    """
    uploaded = request.files.get('avatar')
    if uploaded is None or not uploaded.filename:
        return jsonify({'ok': False, 'error': 'file_required'}), 400

    file_stream = uploaded.stream
    file_stream.seek(0, os.SEEK_END)
    size = file_stream.tell()
    file_stream.seek(0)
    if size > current_app.config['MAX_AVATAR_SIZE']:
        return jsonify({'ok': False, 'error': 'file_too_large', 'max_mb': 5}), 413

    ext = detect_avatar_extension(file_stream)
    if ext is None or ext not in current_app.config['AVATAR_ALLOWED_EXTENSIONS']:
        return jsonify({'ok': False, 'error': 'invalid_file_type'}), 400

    ensure_avatar_upload_folder()
    filename = f'user_{current_user.id}_{uuid.uuid4().hex}.{ext}'
    file_path = os.path.join(current_app.config['AVATAR_UPLOAD_FOLDER'], filename)
    try:
        uploaded.save(file_path)
    except OSError:
        return jsonify({'ok': False, 'error': 'upload_failed'}), 500

    avatar_url = url_for('static', filename=f'uploads/avatars/{filename}')
    delete_managed_avatar_file(current_user.avatar_url)
    current_user.avatar_url = avatar_url
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        if os.path.isfile(file_path):
            try:
                os.remove(file_path)
            except OSError:
                pass
        return jsonify({'ok': False, 'error': 'save_failed'}), 500

    return jsonify({'ok': True, 'avatar_url': avatar_url})


# ========== АВТОРИЗАЦИЯ ==========

@app.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('index'))

    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        email = request.form.get('email', '').strip()
        password = request.form.get('password', '')
        password_confirm = request.form.get('password_confirm', '')

        if not username or not email or not password:
            flash('Заполните все поля!', 'error')
            return render_template('register.html')

        if password != password_confirm:
            flash('Пароли не совпадают!', 'error')
            return render_template('register.html')

        if len(password) < 4:
            flash('Пароль должен быть минимум 4 символа!', 'error')
            return render_template('register.html')

        existing = User.query.filter_by(username=username).first()
        if existing:
            flash('Пользователь с таким именем уже существует!', 'error')
            return render_template('register.html')

        existing_email = User.query.filter_by(email=email).first()
        if existing_email:
            flash('Пользователь с таким email уже зарегистрирован!', 'error')
            return render_template('register.html')

        user = User(username=username, email=email)
        user.set_password(password)
        db.session.add(user)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            flash('Имя пользователя или email уже заняты.', 'error')
            return render_template('register.html')

        login_user(user)
        flash(f'Добро пожаловать, {username}!', 'success')
        return redirect(url_for('index'))

    return render_template('register.html')


@app.before_request
def enforce_banned_users():
    if not current_user.is_authenticated:
        return
    if request.endpoint in ('login', 'logout', 'static', None):
        return
    if getattr(current_user, 'is_banned', False):
        logout_user()
        flash('Аккаунт заблокирован. Обратитесь к администратору.', 'error')
        return redirect(url_for('login'))


@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('index'))

    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')

        user = User.query.filter_by(username=username).first()
        if user is None or not user.check_password(password):
            flash('Неверное имя пользователя или пароль!', 'error')
            return render_template('login.html')

        if getattr(user, 'is_banned', False):
            flash('Аккаунт заблокирован. Обратитесь к администратору.', 'error')
            return render_template('login.html')

        login_user(user)
        flash(f'С возвращением, {username}!', 'success')
        next_page = request.form.get('next') or request.args.get('next')
        return redirect(safe_redirect_target(next_page))

    return render_template('login.html', next=request.args.get('next', ''))


@app.route('/logout')
@login_required
def logout():
    logout_user()
    flash('Вы вышли из системы.', 'info')
    return redirect(url_for('index'))


# ========== OVERVIEW ==========

@app.route('/overview')
def overview():
    lobbies = sort_lobbies_premium_first(Lobby.query.order_by(Lobby.id.desc()).all())
    members_counts = {lobby.id: lobby.members.count() for lobby in lobbies}
    recommended_lobbies = recommended_lobbies_for_user(current_user, limit=4) if current_user.is_authenticated else []

    active_lobbies_count = len(lobbies)
    players_in_lobbies = db.session.query(LobbyMember.user_id).distinct().count()
    total_users = User.query.count()
    games_in_catalog = len(GAMES)

    game_lobby_counts = {
        game_name: sum(1 for lobby in lobbies if lobby.game_name == game_name)
        for game_name in GAMES
    }

    game_player_counts = {
        game_name: sum(
            members_counts.get(lobby.id, 0) + 1
            for lobby in lobbies
            if lobby.game_name == game_name
        )
        for game_name in GAMES
    }

    recent_activity = (
        LobbyMember.query
        .order_by(LobbyMember.joined_at.desc())
        .limit(6)
        .all()
    )

    invitations_count = min(players_in_lobbies, 9)
    favorites_count = FavoriteLobby.query.filter_by(user_id=current_user.id).count() if current_user.is_authenticated else 0
    friends_count = 0
    if current_user.is_authenticated:
        friends_count = Friendship.query.filter(
            Friendship.status == 'accepted',
            db.or_(Friendship.requester_id == current_user.id, Friendship.addressee_id == current_user.id),
        ).count()

    season_obj = active_season()
    season_snapshot = None
    if current_user.is_authenticated:
        season_snapshot = UserStatSnapshot.query.filter_by(
            user_id=current_user.id,
            season_id=season_obj.id,
        ).first()

    return render_template(
        'overview.html',
        lobbies=lobbies,
        active_lobbies=lobbies[:6],
        members_counts=members_counts,
        season=season_obj,
        season_snapshot=season_snapshot,
        stats={
            'active_lobbies': active_lobbies_count,
            'friends_online': friends_count,
            'invitations': invitations_count,
            'favorites': favorites_count,
        },
        stat_trends={
            'active': f'+ {min(20, max(5, active_lobbies_count * 4))}% за сегодня' if active_lobbies_count else 'Без изменений',
            'friends': f'+ {min(12, max(3, players_in_lobbies * 2))}% за сегодня' if players_in_lobbies else 'Без изменений',
            'invitations': f'• {min(2, invitations_count)} новых' if invitations_count else '• Нет новых',
            'favorites': '• Без изменений',
        },
        game_lobby_counts=game_lobby_counts,
        game_player_counts=game_player_counts,
        recent_activity=recent_activity,
        recommended_lobbies=recommended_lobbies,
    )


@app.route('/leaderboard')
def leaderboard():
    season = active_season()
    users = User.query.all()
    for user in users:
        update_user_stat_snapshot(user)
    db.session.commit()
    leaders = (
        UserStatSnapshot.query
        .filter_by(season_id=season.id)
        .order_by(UserStatSnapshot.points.desc(), UserStatSnapshot.reputation_score.desc())
        .limit(25)
        .all()
    )
    return render_template('leaderboard.html', season=season, leaders=leaders)


@app.route('/season')
def season():
    season_obj = active_season()
    achievements = Achievement.query.order_by(Achievement.points.desc()).all()
    unlocked_ids = set()
    if current_user.is_authenticated:
        unlocked_ids = {
            unlock.achievement_id
            for unlock in UserAchievement.query.filter_by(user_id=current_user.id, season_id=season_obj.id).all()
        }
    return render_template(
        'season.html',
        season=season_obj,
        achievements=achievements,
        unlocked_ids=unlocked_ids,
    )


def _community_context():
    friends = friends_for_user(current_user.id)
    incoming = Friendship.query.filter_by(addressee_id=current_user.id, status='pending').order_by(Friendship.id.desc()).all()
    outgoing = Friendship.query.filter_by(requester_id=current_user.id, status='pending').order_by(Friendship.id.desc()).all()
    suggested = (
        User.query
        .filter(User.id != current_user.id)
        .order_by(User.id.desc())
        .limit(12)
        .all()
    )
    suggested = [user for user in suggested if not friendship_between(current_user.id, user.id)]
    sent_applications = (
        LobbyApplication.query
        .filter_by(user_id=current_user.id)
        .order_by(LobbyApplication.created_at.desc())
        .all()
    )
    received_applications = (
        LobbyApplication.query
        .join(Lobby, Lobby.id == LobbyApplication.lobby_id)
        .filter(Lobby.creator_id == current_user.id)
        .order_by(LobbyApplication.created_at.desc())
        .all()
    )
    invites = LobbyInvite.query.filter_by(receiver_id=current_user.id).order_by(LobbyInvite.created_at.desc()).all()
    return {
        'friends': friends,
        'incoming': incoming,
        'outgoing': outgoing,
        'suggested': suggested[:8],
        'sent_applications': sent_applications,
        'received_applications': received_applications,
        'invites': invites,
    }


@app.route('/community')
@login_required
def community():
    tab = request.args.get('tab', 'teammates').strip()
    if tab not in ('teammates', 'applications', 'invites'):
        tab = 'teammates'
    return render_template('community.html', active_tab=tab, **_community_context())


@app.route('/matchmaking')
@login_required
def matchmaking():
    return redirect(url_for('index', view='recommended'))


@app.route('/teammates')
@login_required
def teammates():
    return redirect(url_for('community', tab='teammates'))


@app.route('/applications')
@login_required
def my_applications():
    return redirect(url_for('community', tab='applications'))


@app.route('/premium')
def premium():
    boosted_lobbies = (
        Lobby.query
        .join(LobbyBoost, LobbyBoost.lobby_id == Lobby.id)
        .order_by(LobbyBoost.id.desc())
        .limit(6)
        .all()
    )
    return render_template(
        'premium.html',
        boosted_lobbies=boosted_lobbies,
        plan_pricing=PLAN_PRICING,
        annual_discount_pct=int(ANNUAL_BILLING_DISCOUNT * 100),
    )


@app.route('/api/subscribe', methods=['POST'])
@login_required
def api_subscribe():
    data = request.get_json(silent=True) or {}
    plan = (data.get('plan') or request.form.get('plan', '')).strip()
    billing = (data.get('billing') or request.form.get('billing', 'monthly')).strip()
    trial = data.get('trial') in (True, '1', 1) or request.form.get('trial') == '1'
    try:
        result = activate_subscription(current_user, plan, billing, trial=trial)
        return jsonify({'ok': True, **result})
    except ValueError as exc:
        error = str(exc)
        messages = {
            'invalid_plan': 'Неизвестный тариф.',
            'trial_pro_only': 'Пробный период доступен только для Pro.',
            'payments_disabled': 'Оплата временно недоступна.',
        }
        return jsonify({'ok': False, 'error': error, 'message': messages.get(error, 'Ошибка активации.')}), 400


@app.route('/premium/subscribe/<plan>', methods=['POST'])
@login_required
def subscribe(plan):
    billing = request.form.get('billing', 'monthly').strip()
    trial = request.form.get('trial') == '1'
    try:
        activate_subscription(current_user, plan, billing, trial=trial)
    except ValueError as exc:
        messages = {
            'invalid_plan': 'Неизвестный тариф.',
            'trial_pro_only': 'Пробный период доступен только для Pro.',
            'payments_disabled': 'Оплата временно недоступна.',
        }
        flash(messages.get(str(exc), 'Ошибка активации.'), 'error')
        return redirect(url_for('premium'))
    if trial:
        flash('Пробный Pro активирован на 3 дня в demo-режиме.', 'success')
    else:
        flash(f'Тариф {plan.upper()} активирован в demo-режиме.', 'success')
    return redirect(url_for('premium'))


@app.route('/api/lobby/<int:lobby_id>/boost', methods=['POST'])
@login_required
def api_boost_lobby(lobby_id):
    lobby = db.session.get(Lobby, lobby_id)
    if lobby is None:
        return jsonify({'ok': False, 'error': 'not_found'}), 404
    if lobby.creator_id != current_user.id:
        return jsonify({'ok': False, 'error': 'forbidden'}), 403
    data = request.get_json(silent=True) or {}
    boost_type = (data.get('boost_type') or request.form.get('boost_type', 'featured')).strip()
    use_credit = data.get('use_credit') in (True, '1', 1) or request.form.get('use_credit') == '1'
    try:
        result = apply_lobby_boost(current_user, lobby, boost_type=boost_type, use_credit=use_credit)
        return jsonify({'ok': True, **result})
    except ValueError as exc:
        messages = {
            'no_boost_credits': 'Нет доступных boost-кредитов.',
            'payments_disabled': 'Оплата временно недоступна.',
        }
        return jsonify({'ok': False, 'error': str(exc), 'message': messages.get(str(exc), 'Не удалось активировать буст.')}), 400


@app.route('/lobby/<int:lobby_id>/boost', methods=['POST'])
@login_required
def boost_lobby(lobby_id):
    lobby = db.session.get(Lobby, lobby_id)
    if lobby is None:
        flash('Лобби не найдено.', 'error')
        return redirect(url_for('my_lobbies'))
    if lobby.creator_id != current_user.id:
        flash('Бустить можно только своё лобби.', 'error')
        return redirect(url_for('lobby_detail', lobby_id=lobby_id))
    boost_type = request.form.get('boost_type', 'featured')
    use_credit = request.form.get('use_credit') == '1'
    try:
        result = apply_lobby_boost(current_user, lobby, boost_type=boost_type, use_credit=use_credit)
    except ValueError as exc:
        boost_errors = {
            'no_boost_credits': 'Нет доступных boost-кредитов.',
            'payments_disabled': 'Оплата временно недоступна.',
        }
        flash(boost_errors.get(str(exc), 'Не удалось активировать буст.'), 'error')
        return redirect(url_for('lobby_detail', lobby_id=lobby_id))
    if result['used_credit']:
        flash(f'Буст активирован (кредит). Осталось: {result["boosts_remaining"]}.', 'success')
    else:
        flash('Буст лобби активирован в demo-режиме.', 'success')
    return redirect(url_for('lobby_detail', lobby_id=lobby.id))


# ========== ЛОББИ ==========

def _create_lobby_from_form():
    if not current_user.is_authenticated:
        return None, 'login'

    game_name = request.form.get('game_name', '').strip()
    role_needed = request.form.get('role_needed', 'Any')
    mode = request.form.get('mode', '').strip() or None
    rank_name = request.form.get('rank_name', '').strip() or None
    rank_tier = request.form.get('rank_tier', '').strip() or None
    region = request.form.get('region', '').strip() or None
    age_restriction_str = request.form.get('age_restriction', '0').strip()
    join_policy = request.form.get('join_policy', 'open').strip()
    max_players_str = request.form.get('max_players', '5').strip()

    if join_policy not in ('open', 'applications'):
        join_policy = 'open'

    try:
        age_restriction = int(age_restriction_str)
    except (ValueError, TypeError):
        age_restriction = 0

    try:
        max_players = int(max_players_str)
    except (ValueError, TypeError):
        max_players = 5
    max_players = min(10, max(2, max_players))

    if not game_name:
        return None, 'Выберите игру!'

    if game_name == 'Minecraft':
        rank_name = 'Любой'
        mode = None

    if game_name not in ('CS2',):
        mode = None

    game_obj = Game.query.filter_by(name=game_name).first()
    if not game_obj:
        return None, 'Игра не найдена!'

    lobby = Lobby(
        game_name=game_name,
        role_needed=role_needed,
        creator_id=current_user.id,
        game_id=game_obj.id,
        mode=mode,
        rank_name=rank_name,
        rank_tier=rank_tier,
        region=region,
        age_restriction=age_restriction,
        join_policy=join_policy,
        max_players=max_players,
        status='open',
    )
    db.session.add(lobby)
    db.session.commit()
    unlock_achievement(current_user.id, 'first_lobby')
    update_user_stat_snapshot(current_user)
    notify_matching_saved_searches(lobby)
    db.session.commit()
    return lobby, None


@app.route('/lobby/create', methods=['POST'])
@login_required
def create_lobby():
    lobby, error = _create_lobby_from_form()
    if error == 'login':
        flash('Пожалуйста, войдите, чтобы создать лобби!', 'error')
        return redirect(url_for('login'))
    if error:
        flash(error, 'error')
        return redirect(request.referrer or url_for('index'))
    flash(f'Лобби для "{lobby.game_name}" создано!', 'success')
    return redirect(url_for('index'))


@app.route('/', methods=['GET', 'POST'])
def index():
    if request.method == 'POST':
        return create_lobby()

    # GET — отображаем страницу с фильтрацией
    # Фильтрация из URL-параметров
    search_query = request.args.get('search', '').strip()
    game_filter = request.args.get('game', '').strip()
    region_filter = request.args.get('region', '').strip()
    status_filter = request.args.get('status', '').strip()
    rank_filter = request.args.get('rank', '').strip()
    role_filter = request.args.get('role', '').strip()
    age_filter = request.args.get('age', '').strip()
    view = request.args.get('view', 'all').strip()
    if view not in ('all', 'recommended', 'favorites'):
        view = 'all'

    filter_args = {
        key: value
        for key, value in {
            'search': search_query,
            'game': game_filter,
            'region': region_filter,
            'status': status_filter,
            'rank': rank_filter,
            'role': role_filter,
            'age': age_filter,
        }.items()
        if value
    }

    if view in ('recommended', 'favorites') and not current_user.is_authenticated:
        return redirect(url_for('login', next=request.url))

    saved_searches = []
    if view == 'recommended':
        lobbies = recommended_lobbies_for_user(current_user, limit=50)
        members_counts = get_members_counts(lobbies)
        saved_searches = SavedSearch.query.filter_by(user_id=current_user.id).order_by(SavedSearch.id.desc()).all()
        return render_template(
            'index.html',
            lobbies=lobbies,
            members_counts=members_counts,
            search_query=search_query,
            game_filter=game_filter,
            region_filter=region_filter,
            status_filter=status_filter,
            rank_filter=rank_filter,
            role_filter=role_filter,
            age_filter=age_filter,
            view=view,
            filter_args=filter_args,
            saved_searches=saved_searches,
        )

    if view == 'favorites':
        query = (
            Lobby.query
            .join(FavoriteLobby, FavoriteLobby.lobby_id == Lobby.id)
            .filter(FavoriteLobby.user_id == current_user.id)
        )
        if game_filter and game_filter != 'Все игры':
            query = query.filter(Lobby.game_name == game_filter)
        lobbies = query.order_by(Lobby.id.desc()).all()
        members_counts = get_members_counts(lobbies)
        if status_filter == 'Заполненные':
            lobbies = [l for l in lobbies if members_counts.get(l.id, 0) >= lobby_max_players(l)]
        elif status_filter in ('', 'Активные'):
            lobbies = [
                l for l in lobbies
                if members_counts.get(l.id, 0) < lobby_max_players(l)
                and normalize_lobby_status(l) not in ('closed', 'archived')
            ]
        lobbies = sort_lobbies_premium_first(lobbies)
        return render_template(
            'index.html',
            lobbies=lobbies,
            members_counts=members_counts,
            search_query=search_query,
            game_filter=game_filter,
            region_filter=region_filter,
            status_filter=status_filter,
            rank_filter=rank_filter,
            role_filter=role_filter,
            age_filter=age_filter,
            view=view,
            filter_args=filter_args,
            saved_searches=[],
        )

    query = Lobby.query

    if search_query:
        query = query.filter(
            db.or_(
                Lobby.game_name.ilike(f'%{search_query}%'),
                Lobby.role_needed.ilike(f'%{search_query}%'),
                Lobby.rank_name.ilike(f'%{search_query}%'),
            )
        )

    if game_filter and game_filter != 'Все игры':
        query = query.filter(Lobby.game_name == game_filter)

    if region_filter and region_filter != 'Все регионы':
        query = query.filter(Lobby.region == region_filter)

    if rank_filter and rank_filter != 'Любой ранг':
        # Фильтруем по rank_name (или по rank_display для CS2 режимов)
        query = query.filter(
            (Lobby.rank_name == rank_filter) |
            (Lobby.mode == rank_filter) |
            (Lobby.rank_name.ilike(f'%{rank_filter}%'))
        )

    if role_filter and role_filter != 'Все роли':
        query = query.filter(Lobby.role_needed.ilike(f'%{role_filter}%'))

    lobbies = query.order_by(Lobby.id.desc()).all()

    # Собираем количество участников для каждого лобби
    members_counts = {}
    for l in lobbies:
        members_counts[l.id] = l.members.count()

    # Применяем фильтр возраста в Python
    if age_filter and age_filter != 'Любой':
        age_values = {'0': 0, '13+': 13, '16+': 16, '18+': 18}
        filter_num = age_values.get(age_filter, 0)
        if filter_num > 0:
            lobbies = [
                l for l in lobbies
                if (l.age_restriction or 0) >= filter_num
            ]

    if status_filter == 'Заполненные':
        lobbies = [l for l in lobbies if members_counts.get(l.id, 0) >= lobby_max_players(l)]
    elif status_filter in ('', 'Активные'):
        lobbies = [
            l for l in lobbies
            if members_counts.get(l.id, 0) < lobby_max_players(l)
            and normalize_lobby_status(l) not in ('closed', 'archived')
        ]

    lobbies = sort_lobbies_premium_first(lobbies)

    return render_template(
        'index.html',
        lobbies=lobbies,
        members_counts=members_counts,
        search_query=search_query,
        game_filter=game_filter,
        region_filter=region_filter,
        status_filter=status_filter,
        rank_filter=rank_filter,
        role_filter=role_filter,
        age_filter=age_filter,
        view=view,
        filter_args=filter_args,
        saved_searches=[],
    )


@app.route('/master-detail')
def master_detail():
    lobbies = Lobby.query.order_by(Lobby.id.desc()).all()

    # Собираем количество участников для каждого лобби
    members_counts = {}
    for l in lobbies:
        members_counts[l.id] = l.members.count()

    lobbies_data = []
    for l in lobbies:
        # Собираем роли
        roles_list = []
        for role in l.roles.all():
            roles_list.append({'id': role.id, 'name': role.role_name})
        if not roles_list:
            # Если ролей нет, берём из role_needed
            if l.role_needed:
                roles_list.append({'id': 0, 'name': l.role_needed})

        participants = []
        if l.creator:
            participants.append({
                'username': l.creator.username,
                'name': l.creator.username,
                'role': 'Создатель',
            })
        for member in l.members.all():
            if member.user and member.user_id != l.creator_id:
                participants.append({
                    'username': member.user.username,
                    'name': member.user.username,
                    'role': l.role_needed if l.role_needed and l.role_needed != 'Any' else 'Участник',
                })

        game_icons = {
            'CS2': 'cs2.png', 'Dota 2': 'dota2.png', 'Fortnite': 'fortnite.png',
            'Minecraft': 'minecraft.png', 'Valorant': 'valorant.png',
        }
        icon_file = game_icons.get(l.game_name, '')
        icon_url = url_for('static', filename='images/' + icon_file) if icon_file else ''

        lobbies_data.append({
            'id': l.id,
            'game_name': l.game_name,
            'rank_display': l.rank_display(),
            'mode': l.mode or '',
            'rank_name': l.rank_name or '',
            'rank_tier': l.rank_tier or '',
            'region': l.region_display(),
            'age_display': l.age_display(),
            'age_restriction': l.age_restriction or 0,
            'roles': roles_list,
            'selected_role_id': l.selected_role_id,
            'creator_id': l.creator_id,
            'creator_username': l.creator.username if l.creator else 'Неизвестно',
            'creator_avatar': l.creator.avatar_url if l.creator and l.creator.avatar_url else '',
            'current_players': members_counts.get(l.id, 0),
            'rank': l.rank_display(),
            'title': l.game_name,
            'name': l.game_name,
            'description': (
                'Ищем ' + l.role_needed
                if l.role_needed and l.role_needed != 'Any'
                else 'Собираем команду для совместной игры'
            ),
            'icon_url': icon_url,
            'subtitle': f'{members_counts.get(l.id, 0)} участников',
            'voice_chat': True,
            'participants': participants,
        })

    import json
    lobbies_json = json.dumps(lobbies_data, ensure_ascii=False, default=str)

    return render_template(
        'lobby_master_detail.html',
        lobbies=lobbies,
        lobbies_json=lobbies_json,
        members_counts=members_counts,
    )


@app.route('/lobby/<int:lobby_id>', methods=['GET', 'POST'])
@login_required
def lobby_detail(lobby_id):
    lobby = db.session.get(Lobby, lobby_id)
    if lobby is None:
        flash('Лобби не найдено!', 'error')
        return redirect(url_for('index'))
    update_presence(current_user.id, lobby_id=lobby_id, status='in_lobby')
    db.session.commit()

    # Количество участников
    members_count = lobby.members.count()

    # Проверяем, является ли текущий пользователь участником
    is_member = LobbyMember.query.filter_by(
        lobby_id=lobby_id, user_id=current_user.id
    ).first() is not None
    my_application = None
    if current_user.id != lobby.creator_id:
        my_application = LobbyApplication.query.filter_by(
            lobby_id=lobby_id,
            user_id=current_user.id,
        ).first()

    if request.method == 'POST':
        # Присоединение к лобби
        if lobby.creator_id == current_user.id:
            flash('Вы не можете присоединиться к своему лобби!', 'error')
            return redirect(url_for('lobby_detail', lobby_id=lobby_id))

        if is_member:
            flash('Вы уже в этом лобби!', 'info')
            return redirect(url_for('lobby_detail', lobby_id=lobby_id))

        if normalize_lobby_status(lobby) in ('full', 'closed', 'archived'):
            flash('Это лобби сейчас недоступно для присоединения.', 'error')
            return redirect(url_for('lobby_detail', lobby_id=lobby_id))

        if lobby.join_policy == 'applications':
            message = request.form.get('message', '').strip()
            role = request.form.get('role', '').strip() or lobby.role_needed
            if my_application and my_application.status == 'pending':
                flash('Ваша заявка уже отправлена и ожидает решения.', 'info')
                return redirect(url_for('lobby_detail', lobby_id=lobby_id))
            if my_application:
                my_application.status = 'pending'
                my_application.message = message
                my_application.role = role
                my_application.created_at = db.func.now()
                my_application.decided_at = None
            else:
                my_application = LobbyApplication(
                    lobby_id=lobby_id,
                    user_id=current_user.id,
                    role=role,
                    message=message,
                )
                db.session.add(my_application)
            create_notification(
                lobby.creator_id,
                'application',
                'Новая заявка в лобби',
                f'{current_user.username} хочет присоединиться к {lobby.game_name}.',
                url_for('lobby_detail', lobby_id=lobby_id),
            )
            db.session.commit()
            flash('Заявка отправлена владельцу лобби.', 'success')
            return redirect(url_for('lobby_detail', lobby_id=lobby_id))

        member = LobbyMember(lobby_id=lobby_id, user_id=current_user.id)
        db.session.add(member)
        if members_count + 1 >= lobby_max_players(lobby):
            lobby.status = 'full'
        if current_user.joined_lobbies.count() + 1 >= 5:
            unlock_achievement(current_user.id, 'team_player')
        update_user_stat_snapshot(current_user)
        if lobby.creator:
            update_user_stat_snapshot(lobby.creator)
        create_notification(
            lobby.creator_id,
            'join',
            'Новый участник в лобби',
            f'{current_user.username} присоединился к {lobby.game_name}.',
            url_for('lobby_detail', lobby_id=lobby_id),
        )
        db.session.commit()
        flash(f'Вы присоединились к лобби "{lobby.game_name}"!', 'success')
        return redirect(url_for('lobby_detail', lobby_id=lobby_id))

    pending_applications = []
    lobby_friends = []
    if current_user.id == lobby.creator_id:
        pending_applications = (
            LobbyApplication.query
            .filter_by(lobby_id=lobby_id, status='pending')
            .order_by(LobbyApplication.created_at.desc())
            .all()
        )
        lobby_friends = friends_for_user(current_user.id)
    can_chat = current_user.id == lobby.creator_id or is_member
    reputation_targets = []
    if can_chat:
        if lobby.creator and lobby.creator_id != current_user.id:
            reputation_targets.append(lobby.creator)
        for member in lobby.members.all():
            if member.user and member.user_id != current_user.id:
                reputation_targets.append(member.user)
    lobby_messages = (
        LobbyMessage.query
        .filter_by(lobby_id=lobby_id)
        .order_by(LobbyMessage.created_at.asc())
        .limit(50)
        .all()
    ) if can_chat else []
    ready_states = {
        row.user_id: row.is_ready
        for row in LobbyReadyState.query.filter_by(lobby_id=lobby_id).all()
    }

    return render_template(
        'lobby.html',
        lobby=lobby,
        members_count=members_count,
        is_member=is_member,
        my_application=my_application,
        pending_applications=pending_applications,
        lobby_friends=lobby_friends,
        can_chat=can_chat,
        lobby_messages=lobby_messages,
        reputation_targets=reputation_targets,
        ready_states=ready_states,
        is_boosted=is_lobby_boosted(lobby),
        boosts_count=getattr(current_user, 'boosts_count', 0) or 0,
        boost_featured_price=LOBBY_BOOST_FEATURED_LABEL,
    )


@app.route('/api/lobby/<int:lobby_id>/room')
@login_required
def api_lobby_room(lobby_id):
    lobby = db.session.get(Lobby, lobby_id)
    if lobby is None:
        return jsonify({'error': 'not_found'}), 404
    is_member = LobbyMember.query.filter_by(lobby_id=lobby_id, user_id=current_user.id).first() is not None
    if current_user.id != lobby.creator_id and not is_member:
        return jsonify({'error': 'forbidden'}), 403
    update_presence(current_user.id, lobby_id=lobby_id, status='in_lobby')
    db.session.commit()
    participants = []
    if lobby.creator:
        participants.append(lobby.creator)
    participants.extend(member.user for member in lobby.members.all() if member.user)
    ready = {row.user_id: row.is_ready for row in LobbyReadyState.query.filter_by(lobby_id=lobby_id).all()}
    presence = {
        row.user_id: time_ago(row.last_seen_at)
        for row in UserPresence.query.filter_by(lobby_id=lobby_id).all()
        if row.last_seen_at
    }
    messages = [
        {
            'id': message.id,
            'user': message.user.username if message.user else 'Игрок',
            'body': message.body,
            'time': time_ago(message.created_at),
        }
        for message in LobbyMessage.query.filter_by(lobby_id=lobby_id).order_by(LobbyMessage.created_at.desc()).limit(30).all()
    ]
    return jsonify({
        'participants': [
            {
                'id': user.id,
                'username': user.username,
                'ready': ready.get(user.id, False),
                'last_seen': presence.get(user.id, 'offline'),
            }
            for user in participants
        ],
        'messages': list(reversed(messages)),
    })


@app.route('/lobby/<int:lobby_id>/ready', methods=['POST'])
@login_required
def toggle_ready(lobby_id):
    lobby = db.session.get(Lobby, lobby_id)
    if lobby is None:
        flash('Лобби не найдено.', 'error')
        return redirect(url_for('index'))
    is_member = LobbyMember.query.filter_by(lobby_id=lobby_id, user_id=current_user.id).first() is not None
    if current_user.id != lobby.creator_id and not is_member:
        flash('Ready-check доступен только участникам.', 'error')
        return redirect(url_for('lobby_detail', lobby_id=lobby_id))
    state = LobbyReadyState.query.filter_by(lobby_id=lobby_id, user_id=current_user.id).first()
    if not state:
        state = LobbyReadyState(lobby_id=lobby_id, user_id=current_user.id)
        db.session.add(state)
    state.is_ready = not state.is_ready
    state.updated_at = db.func.now()
    update_presence(current_user.id, lobby_id=lobby_id, status='in_lobby')
    db.session.commit()
    flash('Статус готовности обновлён.', 'success')
    return redirect(url_for('lobby_detail', lobby_id=lobby_id))


@app.route('/lobby/<int:lobby_id>/messages', methods=['POST'])
@login_required
def create_lobby_message(lobby_id):
    lobby = db.session.get(Lobby, lobby_id)
    if lobby is None:
        flash('Лобби не найдено!', 'error')
        return redirect(url_for('index'))

    is_member = LobbyMember.query.filter_by(lobby_id=lobby_id, user_id=current_user.id).first() is not None
    if current_user.id != lobby.creator_id and not is_member:
        flash('Писать в чат могут только участники лобби.', 'error')
        return redirect(url_for('lobby_detail', lobby_id=lobby_id))

    body = request.form.get('body', '').strip()
    if not body:
        flash('Сообщение не может быть пустым.', 'error')
        return redirect(url_for('lobby_detail', lobby_id=lobby_id))
    if len(body) > 1000:
        body = body[:1000]

    db.session.add(LobbyMessage(lobby_id=lobby_id, user_id=current_user.id, body=body))
    recipients = {lobby.creator_id}
    recipients.update(member.user_id for member in lobby.members.all())
    recipients.discard(current_user.id)
    for user_id in recipients:
        create_notification(
            user_id,
            'message',
            'Новое сообщение в лобби',
            f'{current_user.username}: {body[:120]}',
            url_for('lobby_detail', lobby_id=lobby_id),
        )
    db.session.commit()
    return redirect(url_for('lobby_detail', lobby_id=lobby_id))


@app.route('/lobby/<int:lobby_id>/reputation/<int:user_id>', methods=['POST'])
@login_required
def create_reputation_event(lobby_id, user_id):
    lobby = db.session.get(Lobby, lobby_id)
    target = db.session.get(User, user_id)
    if lobby is None or target is None:
        flash('Лобби или игрок не найден.', 'error')
        return redirect(url_for('index'))
    if target.id == current_user.id:
        flash('Нельзя оценивать самого себя.', 'error')
        return redirect(url_for('lobby_detail', lobby_id=lobby_id))

    current_is_member = LobbyMember.query.filter_by(lobby_id=lobby_id, user_id=current_user.id).first() is not None
    target_is_member = LobbyMember.query.filter_by(lobby_id=lobby_id, user_id=target.id).first() is not None
    current_in_lobby = current_user.id == lobby.creator_id or current_is_member
    target_in_lobby = target.id == lobby.creator_id or target_is_member
    if not current_in_lobby or not target_in_lobby:
        flash('Репутацию можно оставить только участникам общего лобби.', 'error')
        return redirect(url_for('lobby_detail', lobby_id=lobby_id))

    event_type = request.form.get('event_type', 'endorse').strip()
    if event_type not in ('endorse', 'teamplay', 'communication', 'punctuality', 'no_show'):
        event_type = 'endorse'
    value = -1 if event_type == 'no_show' else 1
    comment = request.form.get('comment', '').strip()[:300] or None

    existing = ReputationEvent.query.filter_by(
        reporter_id=current_user.id,
        target_id=target.id,
        lobby_id=lobby_id,
        event_type=event_type,
    ).first()
    if existing:
        flash('Вы уже оставляли такую отметку этому игроку.', 'info')
        return redirect(url_for('lobby_detail', lobby_id=lobby_id))

    db.session.add(ReputationEvent(
        reporter_id=current_user.id,
        target_id=target.id,
        lobby_id=lobby_id,
        event_type=event_type,
        value=value,
        comment=comment,
    ))
    positive_count = ReputationEvent.query.filter(
        ReputationEvent.target_id == target.id,
        ReputationEvent.event_type != 'no_show',
    ).count()
    if positive_count >= 2 and event_type != 'no_show':
        unlock_achievement(target.id, 'trusted_player')
    update_user_stat_snapshot(target)
    create_notification(
        target.id,
        'reputation',
        'Новая отметка репутации',
        f'{current_user.username} оставил отметку: {event_type}.',
        url_for('profile_view', user_id=target.id),
    )
    db.session.commit()
    flash('Отметка репутации сохранена.', 'success')
    return redirect(url_for('lobby_detail', lobby_id=lobby_id))


@app.route('/lobby/<int:lobby_id>/applications/<int:application_id>/<action>', methods=['POST'])
@login_required
def decide_lobby_application(lobby_id, application_id, action):
    lobby = db.session.get(Lobby, lobby_id)
    application = db.session.get(LobbyApplication, application_id)
    if lobby is None or application is None or application.lobby_id != lobby_id:
        flash('Заявка не найдена.', 'error')
        return redirect(url_for('my_lobbies'))

    if lobby.creator_id != current_user.id:
        flash('Только владелец лобби может управлять заявками.', 'error')
        return redirect(url_for('lobby_detail', lobby_id=lobby_id))

    if application.status != 'pending':
        flash('Эта заявка уже обработана.', 'info')
        return redirect(url_for('lobby_detail', lobby_id=lobby_id))

    if action == 'accept':
        if normalize_lobby_status(lobby) in ('full', 'closed', 'archived'):
            flash('Лобби уже заполнено или закрыто.', 'error')
            return redirect(url_for('lobby_detail', lobby_id=lobby_id))

        existing_member = LobbyMember.query.filter_by(
            lobby_id=lobby_id,
            user_id=application.user_id,
        ).first()
        if not existing_member:
            db.session.add(LobbyMember(lobby_id=lobby_id, user_id=application.user_id))
        accepted_user = db.session.get(User, application.user_id)
        application.status = 'accepted'
        application.decided_at = db.func.now()
        if lobby.members.count() + (0 if existing_member else 1) >= lobby_max_players(lobby):
            lobby.status = 'full'
        if accepted_user:
            if accepted_user.joined_lobbies.count() + (0 if existing_member else 1) >= 5:
                unlock_achievement(accepted_user.id, 'team_player')
            update_user_stat_snapshot(accepted_user)
        update_user_stat_snapshot(current_user)
        create_notification(
            application.user_id,
            'application_accepted',
            'Заявка принята',
            f'Вас приняли в лобби {lobby.game_name}.',
            url_for('lobby_detail', lobby_id=lobby_id),
        )
        flash('Заявка принята, игрок добавлен в лобби.', 'success')
    elif action == 'reject':
        application.status = 'rejected'
        application.decided_at = db.func.now()
        create_notification(
            application.user_id,
            'application_rejected',
            'Заявка отклонена',
            f'Заявку в лобби {lobby.game_name} отклонили.',
            url_for('lobby_detail', lobby_id=lobby_id),
        )
        flash('Заявка отклонена.', 'info')
    else:
        flash('Неизвестное действие.', 'error')
        return redirect(url_for('lobby_detail', lobby_id=lobby_id))

    db.session.commit()
    return redirect(url_for('lobby_detail', lobby_id=lobby_id))


# ========== MY LOBBIES ==========

@app.route('/my-lobbies')
@login_required
def my_lobbies():
    tab = request.args.get('tab', 'active')
    sort = request.args.get('sort', 'new')
    if tab not in ('active', 'drafts', 'completed'):
        tab = 'active'

    all_my_lobbies = (
        Lobby.query
        .filter_by(creator_id=current_user.id)
        .order_by(Lobby.id.desc())
        .all()
    )
    members_counts = get_members_counts(all_my_lobbies)

    counts = {'active': 0, 'drafts': 0, 'completed': 0, 'responses': 0}
    for lobby in all_my_lobbies:
        mc = members_counts.get(lobby.id, 0)
        counts[classify_my_lobby(lobby, mc)] += 1
        counts['responses'] += lobby.applications.filter_by(status='pending').count()

    counts['active_trend'] = f'+ {min(12, max(1, counts["active"] * 2))}% за неделю' if counts['active'] else 'Без изменений'
    counts['drafts_trend'] = 'ожидают публикации' if counts['drafts'] else 'Нет черновиков'

    lobbies = [
        lobby for lobby in all_my_lobbies
        if classify_my_lobby(lobby, members_counts.get(lobby.id, 0)) == tab
    ]
    lobbies.sort(key=lambda l: l.id, reverse=(sort != 'old'))

    return render_template(
        'my_lobbies.html',
        tab=tab,
        sort=sort,
        lobbies=lobbies,
        all_my_lobbies=all_my_lobbies,
        members_counts=members_counts,
        counts=counts,
    )


# ========== FAVORITES ==========

@app.route('/favorites/toggle/<int:lobby_id>', methods=['POST'])
@login_required
def toggle_favorite(lobby_id):
    lobby = db.session.get(Lobby, lobby_id)
    if lobby is None:
        flash('Лобби не найдено!', 'error')
        return redirect(request.referrer or url_for('index'))

    favorite = FavoriteLobby.query.filter_by(user_id=current_user.id, lobby_id=lobby_id).first()
    if favorite:
        db.session.delete(favorite)
        db.session.commit()
        flash(f'«{lobby.game_name}» убрано из избранного', 'info')
    else:
        db.session.add(FavoriteLobby(user_id=current_user.id, lobby_id=lobby_id))
        db.session.commit()
        flash(f'«{lobby.game_name}» добавлено в избранное', 'success')
    return redirect(request.referrer or url_for('index', view='favorites'))


@app.route('/favorites')
@login_required
def favorites():
    return redirect(url_for('index', view='favorites', **{
        key: value
        for key, value in request.args.items()
        if value
    }))


@app.route('/saved-searches/create', methods=['POST'])
@login_required
def create_saved_search():
    game = request.form.get('game', '').strip() or None
    rank = request.form.get('rank', '').strip() or None
    role = request.form.get('role', '').strip() or None
    region = request.form.get('region', '').strip() or None
    age = request.form.get('age', '').strip() or None

    if not any([game, rank, role, region, age]):
        flash('Выберите хотя бы один фильтр, чтобы сохранить поиск.', 'error')
        return redirect(url_for('index'))

    name_parts = [part for part in [game, rank, role, region, age] if part]
    name = ' · '.join(name_parts[:3])
    existing = SavedSearch.query.filter_by(
        user_id=current_user.id,
        game=game,
        rank=rank,
        role=role,
        region=region,
        age=age,
    ).first()
    if existing:
        flash('Такой поиск уже сохранён.', 'info')
        return redirect(url_for('index', view='recommended'))

    db.session.add(SavedSearch(
        user_id=current_user.id,
        name=name,
        game=game,
        rank=rank,
        role=role,
        region=region,
        age=age,
    ))
    db.session.commit()
    flash('Поиск сохранён.', 'success')
    return redirect(url_for('index', view='recommended'))


@app.route('/saved-searches/delete/<int:search_id>', methods=['POST'])
@login_required
def delete_saved_search(search_id):
    saved_search = db.session.get(SavedSearch, search_id)
    if saved_search is None or saved_search.user_id != current_user.id:
        flash('Сохранённый поиск не найден.', 'error')
        return redirect(url_for('index', view='recommended'))
    db.session.delete(saved_search)
    db.session.commit()
    flash('Сохранённый поиск удалён.', 'info')
    return redirect(url_for('index', view='recommended'))


# ========== NOTIFICATIONS ==========

@app.route('/notifications')
@login_required
def notifications():
    active_filter = request.args.get('filter', 'all')
    if active_filter not in ('all', 'applications', 'activity', 'system'):
        active_filter = 'all'

    notification_query = Notification.query.filter_by(user_id=current_user.id)
    db_notifications = notification_query.order_by(Notification.created_at.desc()).all()

    type_to_filter = {
        'application': 'applications',
        'application_accepted': 'applications',
        'application_rejected': 'applications',
        'friend_request': 'applications',
        'friend_accepted': 'activity',
        'lobby_invite': 'applications',
        'lobby_invite_accepted': 'activity',
        'join': 'activity',
        'message': 'activity',
        'match': 'activity',
        'achievement': 'activity',
        'reputation': 'activity',
        'system': 'system',
    }
    filter_meta = {
        'applications': {'icon': 'fa-user-plus', 'color': '#6366f1'},
        'activity': {'icon': 'fa-gamepad', 'color': '#34d399'},
        'system': {'icon': 'fa-bell', 'color': '#f472b6'},
    }

    all_notifications = []
    for notification in db_notifications:
        filter_key = type_to_filter.get(notification.type, 'system')
        meta = filter_meta.get(filter_key, filter_meta['system'])
        actions = []
        if notification.type == 'friend_request':
            friendship = (
                Friendship.query
                .filter_by(addressee_id=current_user.id, status='pending')
                .order_by(Friendship.id.desc())
                .first()
            )
            if friendship:
                actions = [
                    {'label': 'Принять', 'style': 'primary', 'url': url_for('respond_friend_request', friendship_id=friendship.id, action='accept'), 'method': 'post'},
                    {'label': 'Отклонить', 'style': 'secondary', 'url': url_for('respond_friend_request', friendship_id=friendship.id, action='reject'), 'method': 'post'},
                ]
        elif notification.type == 'lobby_invite':
            invite = (
                LobbyInvite.query
                .filter_by(receiver_id=current_user.id, status='pending')
                .order_by(LobbyInvite.id.desc())
                .first()
            )
            if invite:
                actions = [
                    {'label': 'Принять', 'style': 'primary', 'url': url_for('respond_lobby_invite', invite_id=invite.id, action='accept'), 'method': 'post'},
                    {'label': 'Отклонить', 'style': 'secondary', 'url': url_for('respond_lobby_invite', invite_id=invite.id, action='reject'), 'method': 'post'},
                ]
        all_notifications.append({
            'id': notification.id,
            'filter': filter_key,
            'icon': meta['icon'],
            'color': meta['color'],
            'title': notification.title,
            'subtitle': notification.body or '',
            'time': time_ago(notification.created_at),
            'link_url': notification.url or url_for('notifications'),
            'is_read': notification.is_read,
            'actions': actions,
        })

    filters = [
        {'id': 'all', 'label': 'Все', 'count': len(all_notifications)},
        {'id': 'applications', 'label': 'Заявки', 'count': sum(1 for n in all_notifications if n['filter'] == 'applications')},
        {'id': 'activity', 'label': 'Активность', 'count': sum(1 for n in all_notifications if n['filter'] == 'activity')},
        {'id': 'system', 'label': 'Система', 'count': sum(1 for n in all_notifications if n['filter'] == 'system')},
    ]

    notifications_list = (
        all_notifications if active_filter == 'all'
        else [n for n in all_notifications if n['filter'] == active_filter]
    )

    settings = get_user_settings()
    notification_settings = [
        {'key': 'notif_page_invites', 'label': 'Приглашения в лобби', 'enabled': settings['notif_page_invites']},
        {'key': 'notif_page_friends', 'label': 'Активность друзей', 'enabled': settings['notif_page_friends']},
        {'key': 'notif_page_system', 'label': 'Системные уведомления', 'enabled': settings['notif_page_system']},
    ]

    return render_template(
        'notifications.html',
        notifications=notifications_list,
        filters=filters,
        active_filter=active_filter,
        summary={
            'unread': notification_query.filter_by(is_read=False).count(),
            'invites': sum(1 for n in all_notifications if n['filter'] == 'applications'),
            'friends': sum(1 for n in all_notifications if n['filter'] == 'activity'),
        },
        notification_settings=notification_settings,
    )


@app.route('/notifications/read/<int:notification_id>', methods=['POST'])
@login_required
def mark_notification_read(notification_id):
    notification = db.session.get(Notification, notification_id)
    if notification is None or notification.user_id != current_user.id:
        flash('Уведомление не найдено.', 'error')
        return redirect(url_for('notifications'))
    notification.is_read = True
    db.session.commit()
    return redirect(safe_redirect_target(notification.url) or url_for('notifications'))


# ========== PROFILE ==========

@app.route('/profile')
@login_required
def profile():
    return profile_view(current_user.id)


@app.route('/profile/<int:user_id>')
def profile_view(user_id):
    profile_user = db.session.get(User, user_id)
    if profile_user is None:
        flash('Профиль не найден!', 'error')
        return redirect(url_for('overview'))

    created = profile_user.lobbies_created.count()
    joined = profile_user.joined_lobbies.count()
    rating = rating_stats_for_user(profile_user)
    activity_hours = activity_hours_for_user(profile_user)
    active_lobbies = (
        Lobby.query
        .filter_by(creator_id=profile_user.id)
        .order_by(Lobby.id.desc())
        .limit(4)
        .all()
    )

    achievements = [
        {'icon': '🏆', 'title': 'Первое лобби', 'subtitle': 'Создано лобби', 'locked': created == 0},
        {'icon': '👥', 'title': 'Командный игрок', 'subtitle': '5+ участий', 'locked': joined < 5},
        {'icon': '⭐', 'title': 'Рейтинг', 'subtitle': f'{rating["votes"]} оценок', 'locked': rating['votes'] == 0},
        {'icon': '🎯', 'title': 'Снайпер', 'subtitle': 'AWP в CS2', 'locked': True},
        {'icon': '🔥', 'title': 'Активность', 'subtitle': f'{activity_hours} ч.', 'locked': activity_hours == 0},
        {'icon': '💎', 'title': 'Ветеран', 'subtitle': '30+ лобби', 'locked': created < 30},
    ]

    ratings_received = (
        UserRating.query
        .filter_by(rated_user_id=profile_user.id)
        .order_by(UserRating.created_at.desc())
        .limit(5)
        .all()
    )

    can_rate = current_user.is_authenticated and users_shared_lobby(current_user, profile_user)
    my_rating = None
    friendship = None
    friends = friends_for_user(profile_user.id)
    if current_user.is_authenticated and current_user.id != profile_user.id:
        friendship = friendship_between(current_user.id, profile_user.id)
        my_rating = (
            UserRating.query
            .filter_by(rater_id=current_user.id, rated_user_id=profile_user.id)
            .order_by(UserRating.created_at.desc())
            .first()
        )

    recent_activity = []
    for lobby in profile_user.lobbies_created.order_by(Lobby.id.desc()).limit(3).all():
        recent_activity.append({
            'icon': 'fa-plus',
            'title': f'Создано лобби {lobby.game_name}',
            'time': time_ago(lobby.created_at) if getattr(lobby, 'created_at', None) else '',
        })
    for membership in profile_user.joined_lobbies.order_by(LobbyMember.joined_at.desc()).limit(3).all():
        if membership.lobby:
            recent_activity.append({'icon': 'fa-user-plus', 'title': f'Участие в {membership.lobby.game_name}', 'time': time_ago(membership.joined_at)})

    return render_template(
        'profile.html',
        user=profile_user,
        stats={
            'created': created,
            'joined': joined,
            'rating': rating['display'],
            'rating_votes': rating['votes'],
            'reputation': rating['reputation'],
            'trust_score': trust_score_for_user(profile_user),
            'hours': f'{activity_hours} ч',
        },
        achievements=achievements,
        active_lobbies=active_lobbies,
        ratings_received=ratings_received,
        can_rate=can_rate,
        my_rating=my_rating,
        recent_activity=recent_activity,
        friendship=friendship,
        friends=friends,
        play_styles=PLAY_STYLES,
        profile_tier=effective_subscription_tier(profile_user),
        profile_theme=get_user_theme_settings(profile_user),
    )


@app.route('/profile/<int:user_id>/rate', methods=['POST'])
@login_required
def rate_user(user_id):
    rated_user = db.session.get(User, user_id)
    if rated_user is None:
        flash('Профиль не найден!', 'error')
        return redirect(url_for('overview'))
    if rated_user.id == current_user.id:
        flash('Нельзя оценивать свой профиль.', 'error')
        return redirect(url_for('profile_view', user_id=user_id))
    if not users_shared_lobby(current_user, rated_user):
        flash('Оценивать можно только игроков, с которыми вы были в одном лобби.', 'error')
        return redirect(url_for('profile_view', user_id=user_id))

    try:
        score = int(request.form.get('score', 0))
    except (TypeError, ValueError):
        score = 0
    if score < 1 or score > 5:
        flash('Выберите оценку от 1 до 5.', 'error')
        return redirect(url_for('profile_view', user_id=user_id))

    comment = request.form.get('comment', '').strip()[:300] or None
    shared_lobby_id = request.form.get('lobby_id', type=int)
    if not shared_lobby_id:
        shared_lobby_id = None

    rating = UserRating.query.filter_by(
        rater_id=current_user.id,
        rated_user_id=rated_user.id,
        lobby_id=shared_lobby_id,
    ).first()
    if rating is None:
        rating = UserRating(
            rater_id=current_user.id,
            rated_user_id=rated_user.id,
            lobby_id=shared_lobby_id,
        )
        db.session.add(rating)

    rating.score = score
    rating.comment = comment
    db.session.commit()
    flash('Оценка сохранена!', 'success')
    return redirect(url_for('profile_view', user_id=user_id))


@app.route('/profile/<int:user_id>/friend-request', methods=['POST'])
@login_required
def send_friend_request(user_id):
    target = db.session.get(User, user_id)
    if target is None or target.id == current_user.id:
        flash('Пользователь не найден.', 'error')
        return redirect(url_for('overview'))
    if PlayerBlock.query.filter_by(blocker_id=target.id, blocked_id=current_user.id).first():
        flash('Нельзя отправить заявку этому игроку.', 'error')
        return redirect(url_for('profile_view', user_id=user_id))
    existing = friendship_between(current_user.id, target.id)
    if existing:
        flash('Связь с этим игроком уже существует.', 'info')
        return redirect(url_for('profile_view', user_id=user_id))
    friendship = Friendship(requester_id=current_user.id, addressee_id=target.id)
    db.session.add(friendship)
    create_notification(
        target.id,
        'friend_request',
        'Новая заявка в тиммейты',
        f'{current_user.username} хочет добавить вас в тиммейты.',
        url_for('profile_view', user_id=current_user.id),
    )
    db.session.commit()
    flash('Заявка в тиммейты отправлена.', 'success')
    return redirect(url_for('profile_view', user_id=user_id))


@app.route('/friendships/<int:friendship_id>/<action>', methods=['POST'])
@login_required
def respond_friend_request(friendship_id, action):
    friendship = db.session.get(Friendship, friendship_id)
    if friendship is None or friendship.addressee_id != current_user.id:
        flash('Заявка не найдена.', 'error')
        return redirect(url_for('notifications'))
    if action not in ('accept', 'reject'):
        flash('Неизвестное действие.', 'error')
        return redirect(url_for('notifications'))
    from datetime import datetime as dt_now
    friendship.status = 'accepted' if action == 'accept' else 'rejected'
    friendship.responded_at = dt_now.utcnow()
    if action == 'accept':
        unlock_achievement(current_user.id, 'social_hub')
        unlock_achievement(friendship.requester_id, 'social_hub')
        create_notification(
            friendship.requester_id,
            'friend_accepted',
            'Заявка в тиммейты принята',
            f'{current_user.username} теперь ваш тиммейт.',
            url_for('profile_view', user_id=current_user.id),
        )
        flash('Тиммейт добавлен.', 'success')
    else:
        flash('Заявка отклонена.', 'info')
    db.session.commit()
    return redirect(url_for('notifications'))


@app.route('/lobby/<int:lobby_id>/invite/<int:user_id>', methods=['POST'])
@login_required
def invite_to_lobby(lobby_id, user_id):
    lobby = db.session.get(Lobby, lobby_id)
    target = db.session.get(User, user_id)
    if lobby is None or target is None:
        flash('Лобби или пользователь не найден.', 'error')
        return redirect(url_for('my_lobbies'))
    if lobby.creator_id != current_user.id:
        flash('Приглашать может только владелец лобби.', 'error')
        return redirect(url_for('lobby_detail', lobby_id=lobby_id))
    if not are_friends(current_user.id, target.id):
        flash('Приглашать можно только тиммейтов.', 'error')
        return redirect(url_for('lobby_detail', lobby_id=lobby_id))
    existing = LobbyInvite.query.filter_by(lobby_id=lobby_id, receiver_id=target.id).first()
    if existing and existing.status == 'pending':
        flash('Приглашение уже отправлено.', 'info')
        return redirect(url_for('lobby_detail', lobby_id=lobby_id))
    if existing:
        existing.status = 'pending'
        existing.sender_id = current_user.id
        existing.created_at = db.func.now()
        existing.responded_at = None
    else:
        db.session.add(LobbyInvite(lobby_id=lobby_id, sender_id=current_user.id, receiver_id=target.id))
    create_notification(
        target.id,
        'lobby_invite',
        'Приглашение в лобби',
        f'{current_user.username} приглашает вас в {lobby.game_name}.',
        url_for('lobby_detail', lobby_id=lobby_id),
    )
    db.session.commit()
    flash('Приглашение отправлено.', 'success')
    return redirect(url_for('lobby_detail', lobby_id=lobby_id))


@app.route('/lobby-invites/<int:invite_id>/<action>', methods=['POST'])
@login_required
def respond_lobby_invite(invite_id, action):
    invite = db.session.get(LobbyInvite, invite_id)
    if invite is None or invite.receiver_id != current_user.id:
        flash('Приглашение не найдено.', 'error')
        return redirect(url_for('notifications'))
    if action not in ('accept', 'reject'):
        flash('Неизвестное действие.', 'error')
        return redirect(url_for('notifications'))
    from datetime import datetime as dt_now
    invite.status = 'accepted' if action == 'accept' else 'rejected'
    invite.responded_at = dt_now.utcnow()
    if action == 'accept' and invite.lobby:
        lobby = invite.lobby
        if normalize_lobby_status(lobby) in ('full', 'closed', 'archived'):
            flash('Это лобби сейчас недоступно для присоединения.', 'error')
            db.session.commit()
            return redirect(url_for('notifications'))
        if lobby.creator_id == current_user.id:
            flash('Вы не можете присоединиться к своему лобби.', 'error')
            db.session.commit()
            return redirect(url_for('notifications'))
        if not LobbyMember.query.filter_by(lobby_id=invite.lobby_id, user_id=current_user.id).first():
            if lobby.members.count() >= lobby_max_players(lobby):
                flash('Лобби уже заполнено.', 'error')
                db.session.commit()
                return redirect(url_for('notifications'))
            db.session.add(LobbyMember(lobby_id=invite.lobby_id, user_id=current_user.id))
        if current_user.joined_lobbies.count() + 1 >= 5:
            unlock_achievement(current_user.id, 'team_player')
        update_user_stat_snapshot(current_user)
        create_notification(
            invite.sender_id,
            'lobby_invite_accepted',
            'Игрок принял приглашение',
            f'{current_user.username} присоединился к {invite.lobby.game_name}.',
            url_for('lobby_detail', lobby_id=invite.lobby_id),
        )
        flash('Вы присоединились к лобби по приглашению.', 'success')
        db.session.commit()
        return redirect(url_for('lobby_detail', lobby_id=invite.lobby_id))
    flash('Приглашение отклонено.', 'info')
    db.session.commit()
    return redirect(url_for('notifications'))


def profile_edit_context():
    tier = effective_subscription_tier(current_user)
    return {
        'user': current_user,
        'games': list(GAMES.keys()),
        'regions': REGIONS,
        'profile_game_ranks': PROFILE_GAME_RANKS,
        'play_styles': PLAY_STYLES,
        'avatar_upload_url': '/api/upload-avatar',
        'user_theme': get_user_theme_settings(current_user),
        'subscription_tier': tier,
        'is_premium': tier in ('pro', 'elite'),
        'theme_frames': VALID_THEME_FRAMES,
        'theme_accents': VALID_THEME_ACCENTS,
    }


@app.route('/profile/edit', methods=['GET', 'POST'])
@login_required
def profile_edit():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        if not username:
            flash('Имя пользователя не может быть пустым!', 'error')
            return render_template('profile_edit.html', **profile_edit_context())

        existing = User.query.filter(User.username == username, User.id != current_user.id).first()
        if existing:
            flash('Это имя уже занято!', 'error')
            return render_template('profile_edit.html', **profile_edit_context())

        current_user.username = username
        current_user.bio = request.form.get('bio', '').strip() or None
        current_user.main_game = request.form.get('main_game', '').strip() or None
        current_user.rank = request.form.get('rank', '').strip() or None
        play_style = request.form.get('play_style', '').strip()
        allowed_styles = {key for key, _ in PLAY_STYLES}
        current_user.play_style = play_style if play_style in allowed_styles else None
        current_user.region = request.form.get('region', '').strip() or None
        if effective_subscription_tier(current_user) in ('pro', 'elite'):
            save_user_theme_settings(
                current_user,
                frame=request.form.get('theme_frame'),
                accent=request.form.get('theme_accent'),
            )
        db.session.commit()
        flash('Профиль обновлён!', 'success')
        return redirect(url_for('profile'))

    return render_template('profile_edit.html', **profile_edit_context())


@app.route('/api/profile/theme', methods=['POST'])
@login_required
def api_profile_theme():
    if effective_subscription_tier(current_user) not in ('pro', 'elite'):
        return jsonify({'ok': False, 'error': 'premium_required'}), 403
    data = request.get_json(silent=True) or {}
    theme = save_user_theme_settings(
        current_user,
        frame=data.get('frame'),
        accent=data.get('accent'),
    )
    db.session.commit()
    return jsonify({'ok': True, 'theme': theme})


# ========== SETTINGS ==========

@app.route('/api/toggle-setting', methods=['POST'])
@login_required
def toggle_setting():
    data = request.get_json(silent=True) or {}
    key = data.get('key') or request.form.get('key')
    if not key or key not in SETTING_DEFAULTS:
        return jsonify({'ok': False, 'error': 'invalid_key'}), 400

    settings = get_user_settings()
    settings[key] = not settings[key]
    session['user_settings'] = {k: settings[k] for k in SETTING_DEFAULTS if k in settings}
    session.modified = True
    return jsonify({'ok': True, 'enabled': settings[key]})


@app.route('/invite')
def invite():
    invite_url = request.url_root.rstrip('/')
    flash(f'Ссылка для приглашения: {invite_url}', 'info')
    return redirect(request.referrer or url_for('overview'))


@app.route('/settings', methods=['GET', 'POST'])
@login_required
def settings():
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'update_email':
            email = request.form.get('email', '').strip()
            if not email:
                flash('Введите email!', 'error')
            else:
                existing = User.query.filter(User.email == email, User.id != current_user.id).first()
                if existing:
                    flash('Этот email уже используется!', 'error')
                else:
                    current_user.email = email
                    db.session.commit()
                    flash('Email обновлён!', 'success')
        elif action == 'update_password':
            password = request.form.get('password', '')
            confirm = request.form.get('password_confirm', '')
            if len(password) < 4:
                flash('Пароль должен быть минимум 4 символа!', 'error')
            elif password != confirm:
                flash('Пароли не совпадают!', 'error')
            else:
                current_user.set_password(password)
                db.session.commit()
                flash('Пароль изменён!', 'success')
        else:
            flash('Неизвестное действие.', 'error')
        return redirect(url_for('settings'))

    settings_data = get_user_settings()
    notification_items = [
        {'key': 'notif_invites', 'label': 'Приглашения в лобби', 'description': 'Когда кто-то приглашает вас в игру', 'enabled': settings_data['notif_invites']},
        {'key': 'notif_responses', 'label': 'Отклики на лобби', 'description': 'Новые участники в ваших лобби', 'enabled': settings_data['notif_responses']},
        {'key': 'notif_friends', 'label': 'Активность друзей', 'description': 'Когда друзья заходят в сеть', 'enabled': settings_data['notif_friends']},
        {'key': 'notif_email', 'label': 'Email-рассылка', 'description': 'Еженедельный дайджест', 'enabled': settings_data['notif_email']},
    ]
    privacy_items = [
        {'key': 'privacy_public', 'label': 'Публичный профиль', 'description': 'Профиль виден другим игрокам', 'enabled': settings_data['privacy_public']},
        {'key': 'privacy_online', 'label': 'Показывать статус онлайн', 'description': 'Друзья видят, когда вы в сети', 'enabled': settings_data['privacy_online']},
        {'key': 'privacy_history', 'label': 'Показывать историю лобби', 'description': 'Список созданных лобби в профиле', 'enabled': settings_data['privacy_history']},
    ]

    return render_template(
        'settings.html',
        user=current_user,
        notification_items=notification_items,
        privacy_items=privacy_items,
    )


@app.route('/lobby/<int:lobby_id>/close', methods=['POST'])
@login_required
def close_lobby(lobby_id):
    lobby = db.session.get(Lobby, lobby_id)
    if lobby is None:
        flash('Лобби не найдено!', 'error')
        return redirect(url_for('my_lobbies'))
    if lobby.creator_id != current_user.id:
        flash('Вы не можете закрыть чужое лобби!', 'error')
        return redirect(url_for('index'))

    lobby.status = 'closed'
    from datetime import datetime as dt_now
    lobby.closed_at = dt_now.utcnow()
    for member in lobby.members.all():
        create_notification(
            member.user_id,
            'system',
            'Лобби закрыто',
            f'Лобби {lobby.game_name} было закрыто владельцем.',
            url_for('my_lobbies'),
        )
    db.session.commit()
    flash('Лобби закрыто.', 'success')
    return redirect(url_for('my_lobbies', tab='completed'))


@app.route('/delete_lobby/<int:lobby_id>', methods=['POST'])
@login_required
def delete_lobby(lobby_id):
    lobby = db.session.get(Lobby, lobby_id)
    if lobby is None:
        flash('Лобби не найдено!', 'error')
        return redirect(url_for('index'))

    if lobby.creator_id != current_user.id:
        flash('Вы не можете удалить чужое лобби!', 'error')
        return redirect(url_for('index'))

    db.session.delete(lobby)
    db.session.commit()
    flash('Лобби удалено!', 'success')
    referrer = request.referrer or ''
    if 'my-lobbies' in referrer:
        return redirect(url_for('my_lobbies'))
    return redirect(url_for('index'))


# ========== ADMIN ==========

@app.route('/admin')
@admin_required
def admin_index():
    return redirect(url_for('admin_dashboard'))


@app.route('/admin/dashboard')
@admin_required
def admin_dashboard():
    metrics = {
        'users_total': User.query.count(),
        'subscriptions_active': count_active_subscriptions(),
        'lobbies_24h': count_lobbies_last_24h(),
    }
    return render_template('admin/dashboard.html', metrics=metrics, active_admin_nav='dashboard')


@app.route('/admin/users')
@admin_required
def admin_users():
    users = User.query.order_by(User.id.desc()).all()
    rows = [admin_user_row(user) for user in users]
    return render_template('admin/users.html', users=rows, active_admin_nav='users')


@app.route('/api/admin/users/<int:user_id>/ban', methods=['POST'])
@admin_required
def api_admin_ban_user(user_id):
    target = db.session.get(User, user_id)
    if target is None:
        return jsonify({'ok': False, 'error': 'not_found'}), 404
    if target.id == current_user.id:
        return jsonify({'ok': False, 'error': 'self_action', 'message': 'Нельзя забанить себя.'}), 400
    if is_admin_user(target):
        return jsonify({'ok': False, 'error': 'admin_protected', 'message': 'Нельзя забанить администратора.'}), 400
    target.is_banned = True
    db.session.commit()
    return jsonify({'ok': True, 'user': admin_user_row(target)})


@app.route('/api/admin/users/<int:user_id>/unban', methods=['POST'])
@admin_required
def api_admin_unban_user(user_id):
    target = db.session.get(User, user_id)
    if target is None:
        return jsonify({'ok': False, 'error': 'not_found'}), 404
    target.is_banned = False
    db.session.commit()
    return jsonify({'ok': True, 'user': admin_user_row(target)})


@app.route('/api/admin/users/<int:user_id>/grant-elite', methods=['POST'])
@admin_required
def api_admin_grant_elite(user_id):
    target = db.session.get(User, user_id)
    if target is None:
        return jsonify({'ok': False, 'error': 'not_found'}), 404
    if getattr(target, 'is_banned', False):
        return jsonify({'ok': False, 'error': 'user_banned', 'message': 'Пользователь заблокирован.'}), 400
    data = request.get_json(silent=True) or {}
    try:
        days = int(data.get('days', 30) or 30)
    except (TypeError, ValueError):
        return jsonify({'ok': False, 'error': 'invalid_days', 'message': 'Некорректный срок подписки.'}), 400
    days = max(1, min(days, 365))
    result = admin_grant_elite(target, days=days)
    return jsonify({'ok': True, 'user': admin_user_row(target), **result})


if __name__ == '__main__':
    debug_mode = os.environ.get('FLASK_DEBUG', '1').lower() in ('1', 'true', 'yes')
    app.run(debug=debug_mode)