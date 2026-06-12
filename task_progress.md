# Task Progress - LFG Hub Design Migration

## Completed
- [x] Tailwind infrastructure (`tailwind.config.js`, `input.css`, `app.css`)
- [x] Layout shell (sidebar + topbar)
- [x] Страница «Лобби» + `lobby_card` macro
- [x] Overview (`/overview`)
- [x] My Lobbies, Favorites, Notifications, Profile, Profile Edit, Settings
- [x] Master-detail layout + стили в `input.css`
- [x] Удалены legacy CSS (только `app.css`)
- [x] `lobby_card.html` — счётчик игроков (`lobby-card__player-count`)
- [x] `lobby.html` — использует макрос `lobby_card`
- [x] `lobby_master_detail.html` — JSON-ключи и участники из БД
- [x] `app.py` — master-detail route с participants и icon_url
- [x] Избранное — session + toggle с карточки лобби
- [x] Каскадное удаление LobbyMember при удалении лобби

## Optional next steps
- [ ] Модель Favorite в БД (вместо session)
- [ ] Модель Notification с реальными данными
- [ ] Многошаговый wizard в profile/edit (шаги 2–3)
