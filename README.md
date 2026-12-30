# UNO ARENA

Telegram Mini App + Python backend starter with real-time UNO rooms.

## Included
- Telegram Mini App authentication using Telegram `initData` validation
- FastAPI backend and WebSocket room updates
- SQLite persistence for users, rooms, matches, inventory and transactions
- 2–6 player rooms, private room codes and quick matchmaking
- Server-authoritative UNO turn/card logic
- Profiles, leaderboard, virtual diamond shop and admin endpoints
- Aiogram bot with `/start` and Mini App launch button
- Responsive dark UI

## Requirements
- Python 3.11+
- A Telegram bot created with @BotFather
- Public HTTPS URL for Telegram Mini App deployment

## Windows local setup
1. Extract this folder to Desktop.
2. Copy `.env.example` to `.env` and set `BOT_TOKEN`, `BOT_USERNAME`, `WEBAPP_URL`, and your numeric `ADMIN_IDS`.
3. Open PowerShell in this folder:
   ```powershell
   py -3.11 -m venv venv
   .\venv\Scripts\Activate.ps1
   python -m pip install -r requirements.txt
   ```
4. Start API:
   ```powershell
   python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
   ```
5. In another PowerShell window start the bot:
   ```powershell
   python -m bot.bot
   ```
6. Open `http://127.0.0.1:8000/health` to check the API.

Telegram Mini Apps require HTTPS. `127.0.0.1` is only for local backend testing; configure a trusted HTTPS deployment URL in BotFather and `.env` before using the Mini App inside Telegram.

## Important security notes
- Never share your bot token or commit `.env`.
- Do not expose the admin endpoints publicly without HTTPS and a strong deployment setup.
- Telegram identity is validated from `initData` on the server. For local browser testing only, the backend has a clearly marked development mode controlled by `DEV_AUTH=true`.
- The virtual diamond shop is an in-app points system; no real-money payments are implemented.
- This is a complete functional foundation, but production deployment still needs HTTPS, backups, rate limiting, monitoring, and load testing.

## Admin
Set `ADMIN_IDS` to comma-separated Telegram numeric user IDs. Admin API routes are under `/api/admin`. The web admin view is available at `/admin` after Telegram authentication as an admin.

## Game rules
- 2–6 players, seven cards per player
- Number, color and action matching
- Skip, Reverse, Draw Two, Wild and Wild Draw Four
- Draw one card when no playable card is selected; if playable, it can be played immediately
- UNO call is required when a player has one card left
- Server controls turn order and validates every move
