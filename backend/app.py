import asyncio, json, secrets, string, hashlib, hmac, time
from urllib.parse import parse_qsl
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect, Header, Request

from fastapi.responses import HTMLResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
import aiosqlite
from pathlib import Path
from config import BOT_TOKEN, ADMIN_IDS, DEV_AUTH, DATABASE_PATH, WEBAPP_URL, WEBHOOK_SECRET
from aiogram.types import Update
from bot.bot import dp, create_bot
from backend.db import init_db, upsert_user, get_user, leaderboard, finish_match
from backend.game import Game, COLORS

BASE = Path(__file__).resolve().parent.parent
games = {}
room_members = {}
connections = {}

@asynccontextmanager
async def lifespan(app):
    await init_db()
    bot = create_bot()
    app.state.bot = bot

    try:
        if WEBHOOK_SECRET and WEBAPP_URL.startswith("https://"):
            await bot.set_webhook(
                url=f"{WEBAPP_URL.rstrip('/')}/telegram/webhook",
                secret_token=WEBHOOK_SECRET,
                drop_pending_updates=True
            )
        yield
    finally:
        await bot.session.close()

app = FastAPI(title="UNO ARENA API", version="1.0.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=str(BASE / "frontend")), name="static")

def verify_telegram(init_data: str):
    if not BOT_TOKEN:
        raise HTTPException(500, "BOT_TOKEN .env faylida sozlanmagan.")
    values = dict(parse_qsl(init_data, keep_blank_values=True))
    received_hash = values.pop("hash", None)
    if not received_hash:
        raise HTTPException(401, "Telegram ma’lumotlari topilmadi.")
    data_check = "\n".join(f"{k}={v}" for k, v in sorted(values.items()))
    secret = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
    calculated = hmac.new(secret, data_check.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(calculated, received_hash):
        raise HTTPException(401, "Telegram autentifikatsiyasi noto‘g‘ri.")
    if int(time.time()) - int(values.get("auth_date", "0")) > 86400:
        raise HTTPException(401, "Telegram sessiyasi eskirgan.")
    try:
        user = json.loads(values["user"])
    except Exception:
        raise HTTPException(401, "Telegram foydalanuvchisi aniqlanmadi.")
    return {"id": int(user["id"]), "username": user.get("username"),
            "first_name": user.get("first_name") or "Player"}

async def current_user(authorization: str | None):
    if authorization and authorization.startswith("tma "):
        user = verify_telegram(authorization[4:])
    elif DEV_AUTH:
        user = {"id": 100000001, "username": "local_test", "first_name": "Local Player"}
    else:
        raise HTTPException(401, "Telegram Mini App orqali kiring.")
    await upsert_user(user)
    return user

async def notify_room(code):
    members = room_members.get(code, [])
    for uid in list(members):
        ws = connections.get((code, uid))
        if ws and code in games:
            try:
                await ws.send_json(games[code].public_state(uid))
            except Exception:
                pass

def make_code():
    return "".join(secrets.choice(string.ascii_uppercase + string.digits) for _ in range(6))

class CreateRoom(BaseModel):
    max_players: int = Field(default=6, ge=2, le=6)

class JoinRoom(BaseModel):
    code: str

class PlayCard(BaseModel):
    index: int = Field(ge=0)
    color: str | None = None

class BuyItem(BaseModel):
    item_id: str

@app.post("/telegram/webhook")
async def telegram_webhook(request: Request):
    if not WEBHOOK_SECRET:
        raise HTTPException(503, "Webhook sozlanmagan.")

    received = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
    if not hmac.compare_digest(received, WEBHOOK_SECRET):
        raise HTTPException(403, "Ruxsat yo'q.")

    bot = request.app.state.bot
    data = await request.json()
    update = Update.model_validate(data, context={"bot": bot})
    await dp.feed_update(bot, update)
    return {"ok": True}


@app.get("/health")
async def health():
    return {"status": "ok", "service": "UNO ARENA"}

@app.get("/")
async def index():
    return FileResponse(BASE / "frontend" / "index.html")

@app.get("/admin")
async def admin_page():
    return FileResponse(BASE / "frontend" / "admin.html")

@app.get("/api/me")
async def me(authorization: str | None = Header(default=None)):
    user = await current_user(authorization)
    data = await get_user(user["id"])
    return data

@app.get("/api/leaderboard")
async def get_leaderboard():
    return await leaderboard()

@app.post("/api/rooms")
async def create_room(payload: CreateRoom, authorization: str | None = Header(default=None)):
    user = await current_user(authorization)
    code = make_code()
    async with aiosqlite.connect(DATABASE_PATH) as db:
        await db.execute("INSERT INTO rooms(code,host_id,max_players) VALUES(?,?,?)",
                         (code, user["id"], payload.max_players))
        await db.execute("INSERT INTO room_players(room_code,user_id,seat) VALUES(?,?,0)",
                         (code, user["id"]))
        await db.commit()
    room_members[code] = [user["id"]]
    return {"code": code, "max_players": payload.max_players}

@app.post("/api/rooms/join")
async def join_room(payload: JoinRoom, authorization: str | None = Header(default=None)):
    user = await current_user(authorization)
    code = payload.code.upper().strip()
    async with aiosqlite.connect(DATABASE_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM rooms WHERE code=? AND status='waiting'", (code,))
        room = await cur.fetchone()
        if not room:
            raise HTTPException(404, "Xona topilmadi yoki o‘yin boshlangan.")
        cur = await db.execute("SELECT COUNT(*) AS n FROM room_players WHERE room_code=?", (code,))
        count = (await cur.fetchone())["n"]
        if count >= room["max_players"]:
            raise HTTPException(409, "Xona to‘la.")
        cur = await db.execute("SELECT 1 FROM room_players WHERE room_code=? AND user_id=?", (code, user["id"]))
        if await cur.fetchone() is None:
            await db.execute("INSERT INTO room_players(room_code,user_id,seat) VALUES(?,?,?)",
                             (code, user["id"], count))
            await db.commit()
    room_members.setdefault(code, [])
    if user["id"] not in room_members[code]:
        room_members[code].append(user["id"])
    return {"code": code, "players": len(room_members[code])}

@app.post("/api/matchmaking")
async def matchmaking(authorization: str | None = Header(default=None)):
    user = await current_user(authorization)
    async with aiosqlite.connect(DATABASE_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("""SELECT r.code FROM rooms r
            WHERE r.status='waiting' AND
            (SELECT COUNT(*) FROM room_players p WHERE p.room_code=r.code)<r.max_players
            ORDER BY r.created_at LIMIT 1""")
        row = await cur.fetchone()
    if row:
        return await join_room(JoinRoom(code=row["code"]), authorization)
    return await create_room(CreateRoom(max_players=6), authorization)

@app.post("/api/rooms/{code}/start")
async def start_game(code: str, authorization: str | None = Header(default=None)):
    user = await current_user(authorization)
    async with aiosqlite.connect(DATABASE_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM rooms WHERE code=?", (code.upper(),))
        room = await cur.fetchone()
        if not room or room["host_id"] != user["id"]:
            raise HTTPException(403, "Faqat xona egasi boshlashi mumkin.")
        cur = await db.execute("""SELECT u.id,u.first_name FROM room_players p
            JOIN users u ON u.id=p.user_id WHERE p.room_code=? ORDER BY p.seat""", (code.upper(),))
        players = [dict(r) for r in await cur.fetchall()]
        if len(players) < 2:
            raise HTTPException(400, "O‘yin uchun kamida 2 kishi kerak.")
        if len(players) > 6:
            raise HTTPException(400, "Maksimal 6 o‘yinchi.")
        game = Game.new(code.upper(), players)
        games[code.upper()] = game
        room_members[code.upper()] = [p["id"] for p in players]
        await db.execute("UPDATE rooms SET status='playing' WHERE code=?", (code.upper(),))
        await db.commit()
    await notify_room(code.upper())
    return {"ok": True, "players": len(players)}

@app.post("/api/rooms/{code}/play")
async def play_card(code: str, payload: PlayCard, authorization: str | None = Header(default=None)):
    user = await current_user(authorization)
    game = games.get(code.upper())
    if not game:
        raise HTTPException(404, "O‘yin topilmadi.")
    try:
        game.play(user["id"], payload.index, payload.color)
    except ValueError as e:
        raise HTTPException(400, str(e))
    if game.status == "finished":
        await finish_match(code.upper(), game.players, game.winner)
        async with aiosqlite.connect(DATABASE_PATH) as db:
            await db.execute("UPDATE rooms SET status='finished' WHERE code=?", (code.upper(),))
            await db.commit()
    await notify_room(code.upper())
    return {"ok": True}

@app.post("/api/rooms/{code}/draw")
async def draw_card(code: str, authorization: str | None = Header(default=None)):
    user = await current_user(authorization)
    game = games.get(code.upper())
    if not game:
        raise HTTPException(404, "O‘yin topilmadi.")
    try:
        game.draw(user["id"])
    except ValueError as e:
        raise HTTPException(400, str(e))
    await notify_room(code.upper())
    return {"ok": True}

@app.post("/api/rooms/{code}/uno")
async def call_uno(code: str, authorization: str | None = Header(default=None)):
    user = await current_user(authorization)
    game = games.get(code.upper())
    if not game:
        raise HTTPException(404, "O‘yin topilmadi.")
    try:
        game.call_uno(user["id"])
    except ValueError as e:
        raise HTTPException(400, str(e))
    await notify_room(code.upper())
    return {"ok": True}

@app.websocket("/ws/{code}/{user_id}")
async def websocket_room(ws: WebSocket, code: str, user_id: int):
    await ws.accept()
    code = code.upper()
    connections[(code, user_id)] = ws
    try:
        if code in games and any(p["id"] == user_id for p in games[code].players):
            await ws.send_json(games[code].public_state(user_id))
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        connections.pop((code, user_id), None)

@app.get("/api/shop")
async def shop():
    return [
        {"id":"table_neon","name":"Neon stol","price":250,"type":"table"},
        {"id":"card_gold","name":"Oltin karta orqasi","price":400,"type":"skin"},
        {"id":"avatar_crown","name":"Toj avatar","price":150,"type":"avatar"}
    ]

@app.post("/api/shop/buy")
async def buy_item(payload: BuyItem, authorization: str | None = Header(default=None)):
    user = await current_user(authorization)
    items = {"table_neon":250, "card_gold":400, "avatar_crown":150}
    price = items.get(payload.item_id)
    if price is None:
        raise HTTPException(404, "Mahsulot topilmadi.")
    async with aiosqlite.connect(DATABASE_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT diamonds FROM users WHERE id=?", (user["id"],))
        row = await cur.fetchone()
        if row["diamonds"] < price:
            raise HTTPException(400, "Almaz yetarli emas.")
        await db.execute("UPDATE users SET diamonds=diamonds-? WHERE id=?", (price, user["id"]))
        await db.execute("INSERT INTO inventory(user_id,item_id,quantity) VALUES(?,?,1) ON CONFLICT(user_id,item_id) DO UPDATE SET quantity=quantity+1",
                         (user["id"], payload.item_id))
        await db.execute("INSERT INTO transactions(user_id,amount,reason) VALUES(?,?,?)",
                         (user["id"], -price, "Shop: "+payload.item_id))
        await db.commit()
    return {"ok": True, "message": "Xarid qilindi."}

def require_admin(user_id):
    if user_id not in ADMIN_IDS:
        raise HTTPException(403, "Admin ruxsati kerak.")

@app.get("/api/admin/stats")
async def admin_stats(authorization: str | None = Header(default=None)):
    user = await current_user(authorization)
    require_admin(user["id"])
    async with aiosqlite.connect(DATABASE_PATH) as db:
        cur = await db.execute("SELECT COUNT(*) FROM users")
        users = (await cur.fetchone())[0]
        cur = await db.execute("SELECT COUNT(*) FROM matches")
        matches = (await cur.fetchone())[0]
    return {"users": users, "matches": matches}

@app.get("/api/admin/users")
async def admin_users(authorization: str | None = Header(default=None)):
    user = await current_user(authorization)
    require_admin(user["id"])
    async with aiosqlite.connect(DATABASE_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT id,username,first_name,diamonds,wins,losses FROM users ORDER BY created_at DESC LIMIT 100")
        return [dict(r) for r in await cur.fetchall()]
