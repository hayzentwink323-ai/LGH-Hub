"""
Script: migrate_ranks.py
Migration to add mode, rank_name, rank_tier columns and clean old data.
Safe: checks column existence before adding.
"""
import sqlite3
import os

DB_PATH = os.path.join(os.path.dirname(__file__), 'instance', 'lfg.db')


def column_exists(cursor, table_name, column_name):
    cursor.execute(f"PRAGMA table_info({table_name})")
    columns = [row[1] for row in cursor.fetchall()]
    return column_name in columns


def migrate():
    if not os.path.exists(DB_PATH):
        print(f"DB not found: {DB_PATH}")
        print("Run the app first (flask run / python app.py) to create the DB.")
        return

    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    print("Checking lobby table...")

    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='lobbies'")
    if not cursor.fetchone():
        print("Table lobbies not found. Create DB first.")
        conn.close()
        return

    new_columns = {
        'mode': 'VARCHAR(40)',
        'rank_name': 'VARCHAR(80)',
        'rank_tier': 'VARCHAR(10)',
    }

    for col_name, col_type in new_columns.items():
        if not column_exists(cursor, 'lobbies', col_name):
            print(f"Adding column {col_name} ({col_type})...")
            cursor.execute(f"ALTER TABLE lobbies ADD COLUMN {col_name} {col_type}")
        else:
            print(f"Column {col_name} already exists.")

    print("Cleaning old data...")

    cursor.execute("""
        SELECT id, game_name, rank, game_mode FROM lobbies
        WHERE rank IN ('10', '8', '9', 'None', 'Любой регион', 'Европа', '')
           OR rank IS NULL
    """)
    old_lobbies = cursor.fetchall()
    print(f"  Found {len(old_lobbies)} lobbies with outdated data.")

    for lobby_id, game_name, old_rank, old_mode in old_lobbies:
        if game_name == 'Minecraft':
            cursor.execute("UPDATE lobbies SET rank_name = 'Любой', mode = NULL, rank = 'Любой' WHERE id = ?", (lobby_id,))
        elif game_name == 'CS2':
            if old_rank in ('10', '8', '9'):
                cursor.execute(
                    "UPDATE lobbies SET rank_name = ?, mode = 'Faceit', rank = ? WHERE id = ?",
                    (old_rank, old_rank, lobby_id)
                )
            elif old_rank in ('Global Elite',):
                cursor.execute(
                    "UPDATE lobbies SET rank_name = ?, mode = 'Matchmaking' WHERE id = ?",
                    (old_rank, lobby_id)
                )
            else:
                cursor.execute(
                    "UPDATE lobbies SET rank_name = 'Silver I', mode = 'Matchmaking', rank = 'Silver I' WHERE id = ?",
                    (lobby_id,)
                )
        elif game_name == 'Dota 2':
            cursor.execute(
                "UPDATE lobbies SET rank_name = 'Рекрут', rank_tier = 'I', rank = 'Рекрут I' WHERE id = ?",
                (lobby_id,)
            )
        elif game_name == 'Valorant':
            cursor.execute(
                "UPDATE lobbies SET rank_name = 'Железо', rank_tier = '1', rank = 'Железо 1' WHERE id = ?",
                (lobby_id,)
            )
        elif game_name == 'Fortnite':
            cursor.execute(
                "UPDATE lobbies SET rank_name = 'Бронза', rank = 'Бронза' WHERE id = ?",
                (lobby_id,)
            )

    conn.commit()
    conn.close()
    print("Migration completed successfully!")


if __name__ == '__main__':
    migrate()