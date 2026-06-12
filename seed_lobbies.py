"""
Script: seed_lobbies.py
Creates test lobbies with proper mode/rank_name/rank_tier for all games.
"""
import sqlite3
import os
from datetime import datetime

DB_PATH = os.path.join(os.path.dirname(__file__), 'instance', 'lfg.db')

# Test user IDs (based on existing users)
USERS = [1, 1, 1, 1, 1, 1]

lobbies = [
    # CS2 - Faceit Level 7
    {
        'game_name': 'CS2',
        'game_mode': 'Faceit',
        'rank': '7',
        'mode': 'Faceit',
        'rank_name': '7',
        'rank_tier': None,
        'region': 'EU West',
        'age_restriction': 18,
        'description': 'Looking for Faceit premade',
        'created_by': 1,
        'is_active': 1,
        'role_needed': 'AWPer',
        'voice_preference': 'Discord',
        'contact_link': 'https://discord.gg/test1',
    },
    # CS2 - Premier 15000-19999
    {
        'game_name': 'CS2',
        'game_mode': 'Premier',
        'rank': '15000-19999',
        'mode': 'Premier',
        'rank_name': '15000-19999',
        'rank_tier': None,
        'region': 'EU West',
        'age_restriction': 18,
        'description': 'Premier grind',
        'created_by': 1,
        'is_active': 1,
        'role_needed': 'IGL',
        'voice_preference': 'Discord',
        'contact_link': 'https://discord.gg/test2',
    },
    # CS2 - Matchmaking Global Elite
    {
        'game_name': 'CS2',
        'game_mode': 'Matchmaking',
        'rank': 'Global Elite',
        'mode': 'Matchmaking',
        'rank_name': 'Global Elite',
        'rank_tier': None,
        'region': 'EU',
        'age_restriction': 16,
        'description': 'Global Elite lobby',
        'created_by': 1,
        'is_active': 1,
        'role_needed': 'Rifler',
        'voice_preference': 'In-game',
        'contact_link': 'https://discord.gg/test3',
    },
    # Dota 2 - Божество V
    {
        'game_name': 'Dota 2',
        'game_mode': None,
        'rank': 'Божество V',
        'mode': None,
        'rank_name': 'Божество',
        'rank_tier': 'V',
        'region': 'RU',
        'age_restriction': 16,
        'description': 'Нужен саппорт',
        'created_by': 1,
        'is_active': 1,
        'role_needed': 'Support',
        'voice_preference': 'Discord',
        'contact_link': 'https://discord.gg/test4',
    },
    # Valorant - Алмаз 3
    {
        'game_name': 'Valorant',
        'game_mode': None,
        'rank': 'Алмаз 3',
        'mode': None,
        'rank_name': 'Алмаз',
        'rank_tier': '3',
        'region': 'EU West',
        'age_restriction': 18,
        'description': 'Diamond lobby',
        'created_by': 1,
        'is_active': 1,
        'role_needed': 'Duelist',
        'voice_preference': 'Discord',
        'contact_link': 'https://discord.gg/test5',
    },
    # Fortnite - Чемпион
    {
        'game_name': 'Fortnite',
        'game_mode': None,
        'rank': 'Чемпион',
        'mode': None,
        'rank_name': 'Чемпион',
        'rank_tier': None,
        'region': 'EU',
        'age_restriction': 13,
        'description': 'Champion lobby',
        'created_by': 1,
        'is_active': 1,
        'role_needed': 'Builder',
        'voice_preference': 'In-game',
        'contact_link': 'https://discord.gg/test6',
    },
    # Minecraft - Любой
    {
        'game_name': 'Minecraft',
        'game_mode': None,
        'rank': 'Любой',
        'mode': None,
        'rank_name': 'Любой',
        'rank_tier': None,
        'region': 'RU',
        'age_restriction': 0,
        'description': 'Anarchy server',
        'created_by': 1,
        'is_active': 1,
        'role_needed': 'Builder',
        'voice_preference': 'In-game',
        'contact_link': 'https://discord.gg/test7',
    },
]


def seed():
    if not os.path.exists(DB_PATH):
        print(f"DB not found: {DB_PATH}")
        return

    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    # Clear existing test lobbies
    cursor.execute("DELETE FROM lobbies WHERE description LIKE 'Looking for%' OR description LIKE '%lobby%' OR description LIKE '%premade%' OR description LIKE '%grind%' OR description LIKE '%саппорт%' OR description LIKE '%сервер%'")
    
    now = datetime.utcnow().isoformat()

    for l in lobbies:
        cursor.execute("""
            INSERT INTO lobbies 
            (game_name, game_mode, rank, mode, rank_name, rank_tier,
             region, age_restriction, description, created_by, is_active,
             role_needed, voice_preference, contact_link, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            l['game_name'], l['game_mode'], l['rank'],
            l['mode'], l['rank_name'], l['rank_tier'],
            l['region'], l['age_restriction'], l['description'],
            l['created_by'], l['is_active'],
            l['role_needed'], l['voice_preference'], l['contact_link'],
            now
        ))
        print(f"Created {l['game_name']} lobby: {l['rank']}")

    conn.commit()
    conn.close()
    print("Seed completed!")


if __name__ == '__main__':
    seed()