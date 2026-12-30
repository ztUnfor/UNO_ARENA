import aiosqlite
from pathlib import Path
from config import DATABASE_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY,
  username TEXT,
  first_name TEXT NOT NULL DEFAULT 'Player',
  diamonds INTEGER NOT NULL DEFAULT 100,
  wins INTEGER NOT NULL DEFAULT 0,
  losses INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS rooms (
  code TEXT PRIMARY KEY,
  host_id INTEGER NOT NULL,
  status TEXT NOT NULL DEFAULT 'waiting',
  max_players INTEGER NOT NULL DEFAULT 6,
  state TEXT,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS room_players (
  room_code TEXT NOT NULL,
  user_id INTEGER NOT NULL,
  seat INTEGER NOT NULL,
  PRIMARY KEY(room_code, user_id)
);
CREATE TABLE IF NOT EXISTS inventory (
  user_id INTEGER NOT NULL,
  item_id TEXT NOT NULL,
  quantity INTEGER NOT NULL DEFAULT 1,
  PRIMARY KEY(user_id, item_id)
);
CREATE TABLE IF NOT EXISTS transactions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL,
  amount INTEGER NOT NULL,
  reason TEXT NOT NULL,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS matches (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  room_code TEXT NOT NULL,
  winner_id INTEGER,
  players_json TEXT NOT NULL,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""

async def init_db():
    Path(DATABASE_PATH).parent.mkdir(parents=True, exist_ok=True)
    async with aiosqlite.connect(DATABASE_PATH) as db:
        await db.executescript(SCHEMA)
        await db.commit()

async def upsert_user(user):
    async with aiosqlite.connect(DATABASE_PATH) as db:
        await db.execute(
            """INSERT INTO users(id, username, first_name) VALUES(?,?,?)
            ON CONFLICT(id) DO UPDATE SET username=excluded.username,
            first_name=excluded.first_name""",
            (user["id"], user.get("username"), user.get("first_name") or "Player")
        )
        await db.commit()

async def get_user(user_id):
    async with aiosqlite.connect(DATABASE_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM users WHERE id=?", (user_id,))
        row = await cur.fetchone()
        return dict(row) if row else None

async def leaderboard(limit=20):
    async with aiosqlite.connect(DATABASE_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT id, first_name, wins, losses, diamonds FROM users ORDER BY wins DESC, diamonds DESC LIMIT ?",
            (limit,)
        )
        return [dict(r) for r in await cur.fetchall()]

async def finish_match(room_code, players, winner_id):
    import json
    async with aiosqlite.connect(DATABASE_PATH) as db:
        await db.execute(
            "INSERT INTO matches(room_code,winner_id,players_json) VALUES(?,?,?)",
            (room_code, winner_id, json.dumps(players))
        )
        for p in players:
            if p["id"] == winner_id:
                await db.execute("UPDATE users SET wins=wins+1, diamonds=diamonds+25 WHERE id=?", (p["id"],))
                await db.execute("INSERT INTO transactions(user_id,amount,reason) VALUES(?,?,?)",
                                 (p["id"], 25, "UNO match win"))
            else:
                await db.execute("UPDATE users SET losses=losses+1 WHERE id=?", (p["id"],))
        await db.commit()
