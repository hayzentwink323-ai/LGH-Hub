from flask import Flask, render_template, request, redirect, url_for, flash
from flask_migrate import Migrate
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
from models import db, Lobby, User, Participant

app = Flask(__name__)
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///lfg.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['SECRET_KEY'] = 'dev-secret-key-change-in-production'

# Flask-Login
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'
login_manager.login_message = 'Пожалуйста, войдите, чтобы продолжить.'
login_manager.login_message_category = 'info'


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


@app.template_filter('clean_game_name')
def clean_game_name(name):
    if name == 'CS (Faceit and MM)':
        return 'Counter-Strike 2'
    return name


def time_ago(dt):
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

db.init_app(app)
migrate = Migrate(app, db)

with app.app_context():
    db.create_all()


# ========== АВТОРИЗАЦИЯ ==========

@app.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('index'))

    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        password_confirm = request.form.get('password_confirm', '')

        if not username or not password:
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

        user = User(username=username)
        user.set_password(password)
        db.session.add(user)
        db.session.commit()

        login_user(user)
        flash(f'Добро пожаловать, {username}!', 'success')
        return redirect(url_for('index'))

    return render_template('register.html')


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

        login_user(user)
        flash(f'С возвращением, {username}!', 'success')
        return redirect(url_for('index'))

    return render_template('login.html')


@app.route('/logout')
@login_required
def logout():
    logout_user()
    flash('Вы вышли из системы.', 'info')
    return redirect(url_for('index'))


# ========== ЛОББИ ==========

@app.route('/delete_lobby/<int:lobby_id>', methods=['POST'])
@login_required
def delete_lobby(lobby_id):
    lobby = db.session.get(Lobby, lobby_id)
    if lobby is None:
        flash('Лобби не найдено!', 'error')
        return redirect(url_for('index'))

    if lobby.created_by != current_user.id:
        flash('Вы не можете удалить чужое лобби!', 'error')
        return redirect(url_for('index'))

    db.session.delete(lobby)
    db.session.commit()
    flash(f'Лобби "{lobby.game_name}" удалено!', 'success')
    return redirect(url_for('index'))


@app.route('/', methods=['GET', 'POST'])
def index():
    if request.method == 'POST':
        if not current_user.is_authenticated:
            flash('Пожалуйста, войдите, чтобы создать лобби!', 'error')
            return redirect(url_for('login'))

        game_name = request.form.get('game_name')
        description = request.form.get('description')
        role_needed = request.form.get('role_needed', 'Any')
        voice_preference = request.form.get('voice_preference', 'Any')
        region = request.form.get('region', 'Any')
        game_mode = request.form.get('game_mode', '')
        rank = request.form.get('rank', '')

        if not game_name or not description:
            flash('All fields are required!', 'error')
            return redirect(url_for('index'))

        if game_name != 'CS (Faceit and MM)':
            game_mode = None
            rank = None

        contact_link = request.form.get('contact_link', '').strip()

        lobby = Lobby(
            game_name=game_name,
            description=description,
            role_needed=role_needed,
            voice_preference=voice_preference,
            region=region,
            game_mode=game_mode or None,
            rank=rank or None,
            contact_link=contact_link or None,
            created_by=current_user.id
        )

        db.session.add(lobby)
        db.session.commit()

        flash(f'Лобби для "{game_name}" создано!', 'success')
        return redirect(url_for('index'))

    # Фильтрация из URL-параметров
    search_query = request.args.get('search', '').strip()
    game_filter = request.args.get('game', '').strip()
    region_filter = request.args.get('region', '').strip()
    status_filter = request.args.get('status', '').strip()
    game_mode_filter = request.args.get('game_mode', '').strip()
    rank_filter = request.args.get('rank', '').strip()

    query = Lobby.query

    if search_query:
        query = query.filter(
            Lobby.game_name.ilike(f'%{search_query}%') |
            Lobby.description.ilike(f'%{search_query}%')
        )

    if game_filter and game_filter != 'Все игры':
        query = query.filter(Lobby.game_name == game_filter)

    if region_filter and region_filter != 'Все регионы':
        query = query.filter(Lobby.region == region_filter)

    if status_filter and status_filter != 'Все':
        if status_filter == 'Активные':
            query = query.filter(Lobby.is_active == True)
        elif status_filter == 'Заполненные':
            query = query.filter(Lobby.is_active == False)

    if game_mode_filter:
        query = query.filter(Lobby.game_mode == game_mode_filter)

    if rank_filter:
        query = query.filter(Lobby.rank == rank_filter)

    lobbies = query.order_by(Lobby.created_at.desc()).all()

    return render_template(
        'index.html',
        lobbies=lobbies,
        search_query=search_query,
        game_filter=game_filter,
        region_filter=region_filter,
        status_filter=status_filter,
        game_mode_filter=game_mode_filter,
        rank_filter=rank_filter
    )


@app.route('/lobby/<int:lobby_id>', methods=['GET', 'POST'])
def lobby_detail(lobby_id):
    lobby = db.session.get(Lobby, lobby_id)
    if lobby is None:
        flash('Лобби не найдено!', 'error')
        return redirect(url_for('index'))

    # Присоединиться к лобби
    if request.method == 'POST' and 'join' in request.form:
        if not current_user.is_authenticated:
            flash('Пожалуйста, войдите, чтобы присоединиться!', 'error')
            return redirect(url_for('login'))

        existing = Participant.query.filter_by(user_id=current_user.id, lobby_id=lobby.id).first()
        if existing:
            flash('Вы уже в этом лобби!', 'info')
        else:
            participant = Participant(user_id=current_user.id, lobby_id=lobby.id)
            db.session.add(participant)
            db.session.commit()
            flash('Вы присоединились к лобби!', 'success')

        return redirect(url_for('lobby_detail', lobby_id=lobby.id))

    # Кикнуть участника
    if request.method == 'POST' and 'kick' in request.form:
        if current_user.id != lobby.created_by:
            flash('Только создатель лобби может кикать!', 'error')
            return redirect(url_for('lobby_detail', lobby_id=lobby.id))

        kick_user_id = request.form.get('kick_user_id')
        if kick_user_id:
            participant = Participant.query.filter_by(
                user_id=int(kick_user_id), lobby_id=lobby.id
            ).first()
            if participant:
                db.session.delete(participant)
                db.session.commit()
                flash('Участник кикнут!', 'success')

        return redirect(url_for('lobby_detail', lobby_id=lobby.id))

    participants = Participant.query.filter_by(lobby_id=lobby.id).all()
    return render_template('lobby.html', lobby=lobby, participants=participants)


if __name__ == '__main__':
    app.run(debug=True)