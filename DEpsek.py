# -*- coding: utf-8 -*-
"""ربات بازی روبیکا - تومان‌ها فقط مجازی‌اند و خرید و فروش نمی‌شوند."""
import json
import os
import random
import time

import requests

TOKEN = "DAIABB0RUXFHTDNALIKJCSTGYTAZJKZIKYKIBVFKNRGUWVRJGTRJOMGGDGLVAEWU"      # توکن ربات
ADMIN_ID = "u0JOz7t0a8d09162251d94d759fa7c41"   # شناسه مدیر (در پی‌وی ربات بنویسید: آیدی من)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_FILE = os.path.join(BASE_DIR, "data.json")

BOT = "BOT"
FEE_PERCENT = 1
JOIN_TIMEOUT = 600  # مهلت ورود حریف
IDLE_TIMEOUT = 600  # مهلت بی‌حرکتی در بازی شروع‌شده
UNIT = 1  # مبلغ‌ها عدد صحیح تومان هستند

TITLES = {"dice": "🎲 تاس", "rps": "✊ سنگ‌کاغذقیچی", "bj": "🃏 بلک‌جک",
          "gol": "🌹 گل یا پوچ", "bomb": "💣 بمب",
          "roulette": "🔫 رولت روسی", "hokm": "👑 حکم"}
MAX_ROUNDS = {"dice": 20, "rps": 5, "bj": 5, "gol": 5, "bomb": 1, "roulette": 10, "hokm": 1}
BOT_ROUNDS = {"dice": 3, "rps": 3, "bj": 1, "gol": 3, "bomb": 1, "roulette": 1, "hokm": 1}
RPS = ["سنگ", "کاغذ", "قیچی"]
BEATS = {"سنگ": "قیچی", "کاغذ": "سنگ", "قیچی": "کاغذ"}
HANDS = ["چپ", "راست"]

db = {"users": {}, "games": {}, "offset": None, "fees": 0, "v": 2}
ctx = {"chat": None, "mid": None}  # پیامی که ربات به آن ریپلای می‌زند


# ---------- ذخیره‌سازی ----------
def load():
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, encoding="utf-8") as f:
            data = json.load(f)
        if data.get("v") != 2:  # فایل قدیمی: هر تومان ۱۰۰ واحد بود
            for u in data.get("users", {}).values():
                u["balance"] //= 100
            for g in data.get("games", {}).values():
                g["stake"] //= 100
            data["fees"] = data.get("fees", 0) // 100
            data["v"] = 2
        db.update(data)


def save():
    tmp = DATA_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(db, f, ensure_ascii=False)
    os.replace(tmp, DATA_FILE)


# ---------- ارتباط با روبیکا ----------
class RateLimit(Exception):
    """خطای TOO_REQUESTS روبیکا: درخواست‌ها بیش از حد سریع بوده‌اند."""


MIN_GAP = 0.4  # حداقل فاصله بین دو درخواست به روبیکا (ثانیه)
_last_call = [0.0]


def api(method, data):
    wait = MIN_GAP - (time.time() - _last_call[0])
    if wait > 0:
        time.sleep(wait)
    _last_call[0] = time.time()
    url = f"https://botapi.rubika.ir/v3/{TOKEN}/{method}"
    r = requests.post(url, json=data, timeout=30)
    res = r.json()
    if res.get("status") == "TOO_REQUESTS":
        raise RateLimit(f"{method}: {res}")
    if res.get("status") != "OK":
        raise RuntimeError(f"{method}: {res}")
    return res.get("data", {})


def safe_error(e):
    text = str(e)
    return text.replace(TOKEN, "***") if TOKEN else text


def keypad(rows):
    return {"rows": [{"buttons": [{"id": t, "type": "Simple", "button_text": t}
                                  for t in row]} for row in rows],
            "resize_keyboard": True, "on_time_keyboard": False}


def utf16(text):
    return len(text.encode("utf-16-le")) // 2


def send(chat_id, text, rows=None, mono=None, mentions=None):
    """mono: متن قابل کپی | mentions: کاربرانی که نامشان منشن می‌شود (فقط گروه)."""
    if not chat_id:
        return None
    base = {"chat_id": chat_id, "text": text}
    if rows:
        base["chat_keypad"] = keypad(rows)
        base["chat_keypad_type"] = "New"
    parts = []
    cur = 0
    for m in ([mono] if isinstance(mono, str) else list(mono or [])):
        pos = text.find("\n" + m + "\n", cur)
        pos = pos + 1 if pos >= 0 else text.find(m, cur)
        if pos >= 0:
            parts.append({"type": "Mono", "from_index": utf16(text[:pos]),
                          "length": utf16(m)})
            cur = pos + len(m)
    if mentions and chat_id.startswith("g"):
        for uid in dict.fromkeys(mentions):
            nm = name(uid)
            pos = text.find(nm) if uid != BOT else -1
            if pos >= 0:
                parts.append({"type": "MentionText", "from_index": utf16(text[:pos]),
                              "length": utf16(nm), "mention_text_user_id": uid})
    meta = {"meta_data_parts": sorted(parts, key=lambda p: p["from_index"])} if parts else None
    reply = str(ctx["mid"]) if ctx["mid"] and chat_id == ctx["chat"] else None
    tried = []
    for use_meta, use_reply in ((True, True), (False, True), (False, False)):
        d = dict(base)
        if use_meta and meta:
            d["metadata"] = meta
        if use_reply and reply:
            d["reply_to_message_id"] = reply
        if d in tried:
            continue
        tried.append(d)
        limited = False
        for attempt in range(4):
            try:
                return str(api("sendMessage", d).get("message_id") or "")
            except RateLimit:
                limited = True
                time.sleep(1.5 * (attempt + 1))  # صبر و تلاش دوباره با همان پیام
            except Exception as e:
                limited = False
                print("خطای ارسال:", safe_error(e))
                break
        if limited:
            print("⚠️ محدودیت تعداد درخواست روبیکا؛ یک پیام ارسال نشد.")
            return None
    return None


# ---------- کاربران ----------
def name(uid):
    if uid == BOT:
        return "🤖 ربات"
    return db["users"].get(uid, {}).get("name") or "کاربر"


def pm(uid, text, rows=None, mono=None):
    if uid != BOT:
        send(db["users"][uid].get("pm"), text, rows, mono)


def coins(amount):
    return f"{int(amount):,}"


def ensure_code(u):
    """هر کاربر یک کد یکتای ۶ رقمی دارد."""
    if not u.get("code"):
        used = {x.get("code") for x in db["users"].values()}
        while True:
            code = str(random.randint(100000, 999999))
            if code not in used:
                break
        u["code"] = code


def register(uid, chat_id):
    u = db["users"].setdefault(uid, {"name": "", "balance": 0, "pm": None, "step": None,
                                     "w": 0, "l": 0, "d": 0})
    ensure_code(u)
    u["pm"] = chat_id
    if not u.get("name") or time.time() - u.get("t", 0) > 3600:
        try:
            c = api("getChat", {"chat_id": chat_id}).get("chat", {})
            full = f"{c.get('first_name') or ''} {c.get('last_name') or ''}".strip()
            if full:
                u["name"] = full
            u["username"] = c.get("username") or ""
            u["t"] = time.time()
        except Exception as e:
            print("خطای دریافت نام:", safe_error(e))
    return u


def profile_text(uid):
    u = db["users"][uid]
    lines = [f"👤 {name(uid)}"]
    if u.get("username"):
        lines.append(f"🆔 آیدی: @{u['username']}")
    lines += ["", "🔑 کد یکتای شما:", u["code"], "",
              f"💰 موجودی: {coins(u['balance'])} تومان",
              f"🏆 برد: {u.get('w', 0)}  |  ❌ باخت: {u.get('l', 0)}  |  🤝 مساوی: {u.get('d', 0)}"]
    return "\n".join(lines)


def welcome_text(uid):
    return (f"{LINE}\n🎮 به ربات بازی خوش آمدید\n{LINE}\n{profile_text(uid)}\n{LINE}\n"
            f"👆 روی کد بزنید تا کپی شود.\n📖 برای آموزش «راهنما» را بزنید.")


def active_game(uid):
    for g in db["games"].values():
        if uid in g["players"]:
            return g
    return None


# ---------- منوها ----------
def main_menu(uid):
    rows = [["🎮 بازی با ربات", "📖 راهنما"], ["💰 موجودی"]]
    if uid == ADMIN_ID:
        rows.append(["⚙️ مدیریت"])
    return rows


ADMIN_MENU = [["➕ افزایش موجودی", "➖ کاهش موجودی"],
              ["👥 لیست کاربران", "🔄 ریست کل"], ["🔙 بازگشت"]]
BOT_MENU = [["🎲 تاس", "✊ سنگ‌کاغذقیچی"], ["🂡 بلک‌جک", "🌹 گل یا پوچ"],
            ["💣 بمب", "🔫 رولت روسی"], ["👑 حکم", "🔙 بازگشت"]]

LINE = "━━━━━━━━━━━━━━"

HELP = f"""{LINE}
📖 راهنمای ربات
{LINE}
🔰 شروع
۱. در پی‌وی ربات /start بزنید و کد خود را بگیرید.
۲. موجودی را از مدیر بگیرید.

🎮 ساخت بازی دونفره (در گروه)
[بازی] [مبلغ] [دور]
مثال: تاس 10 5

بازی‌ها و حداکثر دور:
🎲 تاس ← ۲۰ دور
✊ سنگ ← ۵ دور
🃏 بلک‌جک ← ۵ دور
🌹 گل ← ۵ دور
💣 بمب ← یک دور
🔫 رولت ← تا ۱۰ دور
👑 حکم ← یک دور (هر که زودتر ۷ دست ببرد)
(بمب فقط مبلغ می‌خواهد: بمب 10)

🔑 ورود: کد بازی را در همان گروه بفرستید.
❌ لغو (پیش از شروع): روی پیام کد ریپلای بزنید و بنویسید «لغو»

⏱ اگر ظرف ۱۰ دقیقه کسی وارد نشود، بازی لغو و مبلغ برگردانده می‌شود.

🕹 حرکت‌ها (در پی‌وی ربات)
🎲 تاس: «تاس» (همه دورها یک‌جا)
✊ سنگ: «سنگ»، «کاغذ»، «قیچی»
🃏 بلک‌جک: «بزن»، «وایستا»
🌹 گل: «چپ»، «راست»
💣 بمب: شماره خانه (۱ تا ۹)
🔫 رولت: «چرخاندن» (فقط می‌چرخاند)، «شلیک»
👑 حکم: خال حکم را انتخاب کنید، بعد کارت‌ها را با دکمه بزنید
🚪 «انصراف»: خروج از بازی (باخت)

💰 مالی
کارمزد ۱٪ از مجموع شرط است.
مساوی یا لغو: برگشت کامل، بدون کارمزد.
تومان‌ها مجازی‌اند.
🤖 بازی با ربات رایگان است.
{LINE}"""

HOW = {
    "dice": "🎲 هر بازیکن در پی‌وی ربات «تاس» بفرستد؛ همه دورها یک‌جا می‌افتد و جمع تاس‌ها حساب می‌شود.",
    "rps": "✊ هر دور در پی‌وی «سنگ»، «کاغذ» یا «قیچی» بفرستید.",
    "bj": "🃏 کارت‌ها در پی‌وی می‌آید؛ «بزن» یا «وایستا». نزدیک‌تر به ۲۱ برنده است.",
    "gol": "🌹 ربات می‌گوید چه کسی گل را پنهان کند؛ دیگری در پی‌وی «چپ» یا «راست» حدس می‌زند.",
    "bomb": "💣 در پی‌وی شماره خانه را بفرستید؛ هر که خانه بمب را بزند می‌بازد.",
    "hokm": "👑 حکم دونفره: حاکم بعد از دیدن ۵ کارت اول، خال حکم را انتخاب می‌کند. هر که زودتر ۷ دست ببرد برنده بازی است. در پی‌وی کارت‌ها را با دکمه بزنید.",
    "roulette": "🔫 هفت‌تیر ۶ خانه و یک گلوله دارد. نوبتی در پی‌وی «شلیک» بفرستید یا با «چرخاندن» خانه‌ها را بچرخانید؛ هر که گلوله بخورد می‌بازد.",
}
EMOJI = {"سنگ": "✊", "کاغذ": "✋", "قیچی": "✌️"}

ALIASES = {"تاس": "dice", "سنگ": "rps", "سنگکاغذقیچی": "rps", "بلکجک": "bj",
           "۲۱": "bj", "21": "bj", "گل": "gol", "گلیاپوچ": "gol", "بمب": "bomb",
           "رولت": "roulette", "رولتروسی": "roulette", "حکم": "hokm"}


def key(text):
    """فقط حرف، عدد و خال‌های ♠♥♦♣؛ نویسه‌های نامرئی و ایموجی حذف می‌شوند."""
    return "".join(ch for ch in text if ch.isalnum() or ch in "♠♥♦♣")


def clean(text):
    table = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩يك", "01234567890123456789یک")
    return " ".join((text or "").translate(table).split())


# ---------- مدیریت بازی ----------
def new_code():
    while True:
        code = str(random.randint(10000, 99999))
        if code not in db["games"]:
            return code


def new_game(kind, creator, stake, rounds, group):
    g = {"code": new_code(), "type": kind, "players": [creator], "stake": stake,
         "rounds": rounds, "group": group, "status": "waiting",
         "created": time.time(), "s": {}}
    db["games"][g["code"]] = g
    return g


def tell(g, text, rows=None):
    for p in g["players"]:
        pm(p, text, rows)


def announce(g, text):
    send(g["group"], text, mentions=g["players"])
    tell(g, text)


def cancel(g, reason):
    for p in g["players"]:
        if p != BOT:
            db["users"][p]["balance"] += g["stake"]
    db["games"].pop(g["code"], None)
    text = f"{LINE}\n❌ بازی {g['code']} لغو شد\nعلت: {reason}\n💰 مبلغ کامل برگشت.\n{LINE}"
    send(g["group"], text)
    for p in g["players"]:
        pm(p, text, main_menu(p))


def finish(g, winner, note=""):
    a, b = g["players"]
    lines = [LINE, f"🏁 پایان {TITLES[g['type']]}", LINE, f"👥 {name(a)} 🆚 {name(b)}"]
    if note:
        lines.append(note)
    if winner is None:
        lines.append("🤝 مساوی")
        for p in g["players"]:
            if p != BOT:
                db["users"][p]["balance"] += g["stake"]
    else:
        lines.append(f"🏆 برنده: {name(winner)}")
        if g["stake"]:
            pot = g["stake"] * 2
            fee = pot * FEE_PERCENT // 100
            db["users"][winner]["balance"] += pot - fee
            db["fees"] += fee
            lines.append(f"💰 جایزه: {coins(pot - fee)} تومان")
    lines.append(LINE)
    if BOT not in g["players"]:  # بازی با ربات در آمار حساب نمی‌شود
        for p in g["players"]:
            key = "d" if winner is None else "w" if p == winner else "l"
            db["users"][p][key] = db["users"][p].get(key, 0) + 1
    db["games"].pop(g["code"], None)
    send(g["group"], "\n".join(lines), mentions=g["players"])
    for p in g["players"]:
        pm(p, "\n".join(lines), main_menu(p))


def finish_by_score(g, note=""):
    a, b = g["players"]
    x, y = g["s"]["score"][a], g["s"]["score"][b]
    winner = a if x > y else b if y > x else None
    result = f"📊 امتیاز نهایی: {name(a)} {x} - {y} {name(b)}"
    finish(g, winner, (note + "\n" + result).strip())


def start(g):
    g["status"] = "playing"
    g["act"] = time.time()
    a, b = g["players"]
    g["s"] = {"round": 1, "score": {a: 0, b: 0}}
    stake = f"\n💰 شرط هر نفر: {coins(g['stake'])} تومان" if g["stake"] else ""
    announce(g, f"{LINE}\n🚀 شروع {TITLES[g['type']]}\n{LINE}\n"
                f"👥 {name(a)} 🆚 {name(b)}\n🔁 دور: {g['rounds']}{stake}\n"
                f"🔑 کد: {g['code']}\n{LINE}\n{HOW[g['type']]}")
    if g["type"] == "dice":
        g["s"]["rolls"] = {a: [], b: []}
        tell(g, f"برای انداختن همه تاس‌ها ({g['rounds']} دور) یک‌جا «تاس» بفرستید.",
             [["تاس"], ["انصراف"]])
        if b == BOT:
            g["s"]["rolls"][b] = [random.randint(1, 6) for _ in range(g["rounds"])]
    elif g["type"] == "bomb":
        g["s"].update(bomb=random.randint(1, 9), opened=[], turn=random.choice(g["players"]))
        bomb_turn(g)
    elif g["type"] == "hokm":
        hk_deal(g)
    elif g["type"] == "roulette":
        g["s"].update(bullet=random.randint(1, 6), shots=0, turn=random.choice(g["players"]))
        tell(g, "🔄 یک گلوله در هفت‌تیر گذاشته شد و خانه‌ها چرخید...")
        roulette_turn(g)
    else:
        new_round(g)


def new_round(g):
    s, kind = g["s"], g["type"]
    a, b = g["players"]
    title = f"دور {s['round']} از {g['rounds']}"
    if kind == "rps":
        s["choices"] = {}
        tell(g, f"{title}\nانتخاب کنید:", [RPS, ["انصراف"]])
    elif kind == "gol":
        s["hider"] = random.choice(g["players"])
        s["hidden"] = None
        guesser = b if s["hider"] == a else a
        tell(g, f"{title}\n🌹 {name(s['hider'])} گل را پنهان می‌کند و "
                f"{name(guesser)} حدس می‌زند.")
        if s["hider"] == BOT:
            s["hidden"] = random.choice(HANDS)
            pm(guesser, "ربات گل را پنهان کرد. کدام دست؟", [HANDS, ["انصراف"]])
        else:
            pm(s["hider"], "گل را در کدام دست پنهان می‌کنید؟", [HANDS, ["انصراف"]])
    elif kind == "bj":
        deck = [r + x for r in ["A", "2", "3", "4", "5", "6", "7", "8", "9", "10",
                                "J", "Q", "K"] for x in "♠♥♦♣"]
        random.shuffle(deck)
        s["deck"] = deck
        s["hands"] = {p: [deck.pop(), deck.pop()] for p in g["players"]}
        s["done"] = [p for p in g["players"] if total(s["hands"][p]) == 21]
        for p in g["players"]:
            pm(p, f"{title}\n{name(p)}، {show_hand(s['hands'][p])}",
               [["بزن", "وایستا"], ["انصراف"]])
        if b == BOT:
            while total(s["hands"][b]) < 17:
                s["hands"][b].append(deck.pop())
            if b not in s["done"]:
                s["done"].append(b)
        check_bj(g)


def next_round(g):
    if g["s"]["round"] >= g["rounds"]:
        finish_by_score(g)
    else:
        g["s"]["round"] += 1
        new_round(g)


def score_line(g):
    a, b = g["players"]
    sc = g["s"]["score"]
    return f"📊 {name(a)} {sc[a]} - {sc[b]} {name(b)}"


def total(cards):
    values = [c[:-1] for c in cards]
    t = sum(11 if v == "A" else 10 if v in "JQK" else int(v) for v in values)
    aces = values.count("A")
    while t > 21 and aces:
        t -= 10
        aces -= 1
    return t


def show_hand(cards):
    return f"کارت‌های شما: {' '.join(cards)} (جمع {total(cards)})"


def check_bj(g):
    s = g["s"]
    a, b = g["players"]
    if len(s["done"]) < 2:
        return
    pa, pb = (total(s["hands"][p]) if total(s["hands"][p]) <= 21 else 0 for p in (a, b))
    winner = a if pa > pb else b if pb > pa else None
    if winner:
        s["score"][winner] += 1
    text = "\n".join(f"{name(p)}: {' '.join(s['hands'][p])} = {total(s['hands'][p])}"
                     for p in (a, b))
    announce(g, f"🃏 نتیجه دور {s['round']} از {g['rounds']}\n{text}\n"
                + (f"✅ برنده دور: {name(winner)}" if winner else "🤝 دور مساوی")
                + f"\n{score_line(g)}")
    next_round(g)


def bomb_turn(g):
    s = g["s"]
    while True:
        free = [n for n in range(1, 10) if n not in s["opened"]]
        if s["turn"] != BOT:
            break
        pick = random.choice(free)
        if open_cell(g, BOT, pick):
            return
    board = [["✅" if n in s["opened"] else str(n) for n in range(i, i + 3)]
             for i in (1, 4, 7)]
    tell(g, "💣 خانه‌ها:\n" + "\n".join(" | ".join(r) for r in board)
         + f"\nنوبت: {name(s['turn'])}")
    pm(s["turn"], "شماره یک خانه را انتخاب کنید:",
       [[str(n) for n in free[i:i + 3]] for i in range(0, len(free), 3)] + [["انصراف"]])


def open_cell(g, uid, n):
    """اگر بازی تمام شود True برمی‌گرداند."""
    s = g["s"]
    other = next(p for p in g["players"] if p != uid)
    if n == s["bomb"]:
        finish(g, other, f"💥 {name(uid)} خانه {n} را انتخاب کرد و بمب بود!")
        return True
    s["opened"].append(n)
    tell(g, f"✅ {name(uid)} خانه {n} را باز کرد؛ امن بود.")
    s["turn"] = other
    return False


def dice_text(g, uid):
    rolls = g["s"]["rolls"][uid]
    lines = [f"🎲 {name(uid)}"]
    lines += [f"دور {i}: {r} 🎲" for i, r in enumerate(rolls, 1)]
    lines.append(f"📊 جمع: {sum(rolls)}")
    return "\n".join(lines)


def shoot(g, uid, spin=False):
    """اگر بازی تمام شود True برمی‌گرداند. spin: چرخاندن خانه‌ها پیش از شلیک."""
    s = g["s"]
    other = next(p for p in g["players"] if p != uid)
    if spin:
        s["bullet"], s["shots"] = random.randint(1, 6), 0
        tell(g, f"🔄 {name(uid)} خانه‌های هفت‌تیر را چرخاند...")
    s["shots"] += 1
    if s["shots"] == s["bullet"]:
        hit = f"🔫 {name(uid)} شلیک کرد... 💥 گلوله خورد!"
        if g["rounds"] == 1:
            finish(g, other, hit)
            return True
        s["score"][other] += 1
        announce(g, f"{hit}\n🏁 پایان دور {s['round']} از {g['rounds']}\n{score_line(g)}")
        if s["round"] >= g["rounds"]:
            finish_by_score(g)
            return True
        s["round"] += 1
        s["bullet"], s["shots"] = random.randint(1, 6), 0
        s["turn"] = random.choice(g["players"])
        tell(g, f"🔄 دور {s['round']} از {g['rounds']} | گلوله جدید گذاشته شد...")
        return False
    tell(g, f"🔫 {name(uid)} شلیک کرد... 😮‍💨 خالی بود!")
    s["turn"] = other
    return False


def roulette_turn(g):
    s = g["s"]
    while s["turn"] == BOT:
        if shoot(g, BOT, spin=random.random() < 0.3):
            return
    tell(g, f"🔫 نوبت: {name(s['turn'])}\n🔘 خانه‌های باقی‌مانده: {6 - s['shots']} از ۶")
    pm(s["turn"], "«شلیک»: شلیک می‌شود و نوبت می‌رود\n«چرخاندن»: فقط خانه‌ها می‌چرخند و شلیک نمی‌شود؛ هر چند بار خواستید می‌توانید بچرخانید",
       [["شلیک", "🔄 چرخاندن"], ["انصراف"]])


SUITS = "♠♥♦♣"
RANKS = ["2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K", "A"]


def hk_rank(c):
    return RANKS.index(c[:-1])


def hk_sort(cards):
    return sorted(cards, key=lambda c: (SUITS.index(c[-1]), -hk_rank(c)))


def hk_show(cards):
    lines = []
    for x in SUITS:
        r = [c[:-1] for c in hk_sort(cards) if c[-1] == x]
        if r:
            lines.append(f"{x} " + " ".join(r))
    return "\n".join(lines)


def hk_beats(f, l, trump):
    """آیا کارت پاسخ‌دهنده f کارت شروع‌کننده l را می‌برد؟"""
    return hk_rank(f) > hk_rank(l) if f[-1] == l[-1] else f[-1] == trump


def hk_legal(s, uid):
    hand = s["hands"][uid]
    if s["table"]:
        led = s["table"][s["lead"]][-1]
        same = [c for c in hand if c[-1] == led]
        return same or list(hand)
    return list(hand)


def hk_deal(g):
    s = g["s"]
    a, b = g["players"]
    deck = [r + x for r in RANKS for x in SUITS]
    random.shuffle(deck)
    s["hands"] = {a: deck[:13], b: deck[13:26]}
    s.setdefault("hakem", random.choice(g["players"]))
    s.update(phase="trump", trump=None, table={}, tricks={a: 0, b: 0}, trick_no=1)
    hk = s["hakem"]
    other = b if hk == a else a
    first5 = s["hands"][hk][:5]
    pm(other, f"👑 {name(hk)} حاکم است و خال حکم را انتخاب می‌کند...")
    if hk == BOT:
        suit = max(SUITS, key=lambda x: (sum(c[-1] == x for c in first5), random.random()))
        hk_set_trump(g, suit)
    else:
        pm(hk, "👑 شما حاکم هستید\n"
               f"۵ کارت اول شما:\n{hk_show(first5)}\n\nخال حکم را انتخاب کنید:",
           [list(SUITS), ["انصراف"]])


def hk_set_trump(g, suit):
    s = g["s"]
    s["trump"], s["phase"], s["turn"] = suit, "play", s["hakem"]
    for p in g["players"]:
        pm(p, f"👑 حکم: {suit}\n🃏 کارت‌های شما:\n{hk_show(s['hands'][p])}")
    hk_prompt(g)


def hk_prompt(g):
    s = g["s"]
    a, b = g["players"]
    turn = s["turn"]
    if turn == BOT:
        hk_bot(g)
        return
    text = (f"🎴 دست {s['trick_no']} | حکم {s['trump']}\n"
            f"📊 دست‌ها: {name(a)} {s['tricks'][a]} - {s['tricks'][b]} {name(b)} (هدف: ۷ دست)")
    if s["table"]:
        text += f"\n🃏 حریف بازی کرد: {s['table'][s['lead']]}"
    text += "\nکارت خود را انتخاب کنید:"
    legal = hk_sort(hk_legal(s, turn))
    pm(turn, text, [legal[i:i + 4] for i in range(0, len(legal), 4)] + [["انصراف"]])


def hk_bot(g):
    s = g["s"]
    legal = hk_legal(s, BOT)
    trump = s["trump"]
    if s["table"]:
        lead = s["table"][s["lead"]]
        wins = [c for c in legal if hk_beats(c, lead, trump)]
        card = min(wins or legal, key=lambda c: (c[-1] == trump, hk_rank(c)))
    else:
        card = max(legal, key=lambda c: (c[-1] != trump, hk_rank(c), random.random()))
    hk_play(g, BOT, card)


def hk_play(g, uid, card):
    s = g["s"]
    a, b = g["players"]
    other = b if uid == a else a
    if uid != s["turn"]:
        pm(uid, "الان نوبت شما نیست.")
        return
    if card not in s["hands"][uid]:
        pm(uid, "این کارت را ندارید؛ از دکمه‌ها انتخاب کنید.")
        return
    if card not in hk_legal(s, uid):
        pm(uid, f"باید از خال {s['table'][s['lead']][-1]} بازی کنید.")
        return
    if not s["table"]:
        s["lead"] = uid
    s["hands"][uid].remove(card)
    s["table"][uid] = card
    tell(g, f"🃏 {name(uid)}: {card}")
    if len(s["table"]) < 2:
        s["turn"] = other
        hk_prompt(g)
        return
    lead = s["lead"]
    foll = b if lead == a else a
    winner = foll if hk_beats(s["table"][foll], s["table"][lead], s["trump"]) else lead
    s["tricks"][winner] += 1
    s["table"], s["turn"] = {}, winner
    s["trick_no"] += 1
    tell(g, f"✅ {name(winner)} این دست را برد ({s['tricks'][a]} - {s['tricks'][b]})")
    if s["tricks"][winner] >= 7:
        finish(g, winner, f"👑 {name(winner)} به ۷ دست رسید!\n"
                          f"📊 دست‌ها: {name(a)} {s['tricks'][a]} - {s['tricks'][b]} {name(b)}")
    else:
        hk_prompt(g)


def hk_move(g, uid, text):
    s = g["s"]
    if s["phase"] == "trump":
        if uid != s["hakem"]:
            resend(g, uid)
        elif text in tuple(SUITS):
            hk_set_trump(g, text)
        else:
            resend(g, uid)
    elif text[-1:] in SUITS and text[:-1].upper() in RANKS:
        hk_play(g, uid, text[:-1].upper() + text[-1])
    else:
        resend(g, uid)


def snapshot(g):
    return json.dumps(g["s"], sort_keys=True, ensure_ascii=False)


def move(g, uid, text):
    """اجرای حرکت؛ فقط حرکتِ پذیرفته‌شده زمان آخرین فعالیت بازی را تازه می‌کند."""
    before = snapshot(g)
    _move(g, uid, text)
    if g["code"] in db["games"] and snapshot(g) != before:
        g["act"] = time.time()


def idle_players(g):
    """بازیکنانی که الان باید حرکت کنند (ربات هرگز حساب نمی‌شود)."""
    s, kind = g["s"], g["type"]
    a, b = g["players"]
    if kind == "dice":
        p = [x for x in g["players"] if not s["rolls"][x]]
    elif kind == "rps":
        p = [x for x in g["players"] if x not in s.get("choices", {})]
    elif kind == "bj":
        p = [x for x in g["players"] if x not in s.get("done", [])]
    elif kind == "gol":
        p = [s["hider"]] if s["hidden"] is None else [b if s["hider"] == a else a]
    elif kind == "hokm":
        p = [s["hakem"]] if s["phase"] == "trump" else [s["turn"]]
    else:  # bomb, roulette
        p = [s["turn"]]
    return [x for x in p if x != BOT]


def resend(g, uid):
    """وضعیت بازی را یادآوری می‌کند و دکمه‌های همان بازی را دوباره می‌فرستد."""
    s, kind = g["s"], g["type"]
    a, b = g["players"]
    wait = (["«منتظر حریف باشید.»"], [])
    hint, rows = "منتظر حرکت حریف باشید.", []
    if kind == "dice" and not s["rolls"][uid]:
        hint, rows = "برای انداختن همه تاس‌ها «تاس» را بزنید.", [["تاس"]]
    elif kind == "rps" and uid not in s.get("choices", {}):
        hint, rows = "یکی را انتخاب کنید:", [RPS]
    elif kind == "bj" and uid not in s.get("done", []):
        hint, rows = show_hand(s["hands"][uid]), [["بزن", "وایستا"]]
    elif kind == "gol" and ((s["hidden"] is None and uid == s["hider"])
                            or (s["hidden"] is not None and uid != s["hider"])):
        hint, rows = "کدام دست؟", [HANDS]
    elif kind == "bomb" and s["turn"] == uid:
        free = [str(n) for n in range(1, 10) if n not in s["opened"]]
        hint, rows = "شماره یک خانه را انتخاب کنید:", [free[i:i + 3] for i in range(0, len(free), 3)]
    elif kind == "roulette" and s["turn"] == uid:
        hint, rows = "«شلیک» یا «چرخاندن»:", [["شلیک", "🔄 چرخاندن"]]
    elif kind == "hokm":
        if s["phase"] == "trump" and uid == s["hakem"]:
            hint, rows = f"۵ کارت اول شما:\n{hk_show(s['hands'][uid][:5])}\nخال حکم؟", [list(SUITS)]
        elif s["phase"] == "play" and uid == s["turn"]:
            legal = hk_sort(hk_legal(s, uid))
            hint = f"حکم {s['trump']} | کارت خود را انتخاب کنید:"
            rows = [legal[i:i + 4] for i in range(0, len(legal), 4)]
    pm(uid, f"🎮 شما در بازی {TITLES[kind]} هستید.\n{hint}\n"
            f"برای خروج «انصراف» را بزنید.", rows + [["انصراف"]])


def _move(g, uid, text):
    k = key(text)
    s, kind = g["s"], g["type"]
    a, b = g["players"]
    other = b if uid == a else a
    if "انصراف" in k:
        finish(g, other, f"🚪 {name(uid)} انصراف داد.")
    elif kind == "dice" and "تاس" in k:
        if s["rolls"][uid]:
            pm(uid, "تاس‌های شما انداخته شده؛ منتظر حریف بمانید.")
            return
        s["rolls"][uid] = [random.randint(1, 6) for _ in range(g["rounds"])]
        tell(g, dice_text(g, uid))
        if all(s["rolls"][p] for p in g["players"]):
            s["score"] = {p: sum(s["rolls"][p]) for p in g["players"]}
            finish_by_score(g)
    elif kind == "rps" and any(w in k for w in RPS):
        text = next(w for w in RPS if w in k)
        if uid in s["choices"]:
            pm(uid, "انتخاب شما ثبت شده است.")
            return
        s["choices"][uid] = text
        if other == BOT:
            s["choices"][BOT] = random.choice(RPS)
        if len(s["choices"]) < 2:
            pm(uid, "✅ ثبت شد. منتظر حریف...")
            return
        ca, cb = s["choices"][a], s["choices"][b]
        winner = None if ca == cb else a if BEATS[ca] == cb else b
        if winner:
            s["score"][winner] += 1
        announce(g, f"✊ نتیجه دور {s['round']} از {g['rounds']}\n"
                    f"{name(a)}: {EMOJI[ca]} {ca}\n{name(b)}: {EMOJI[cb]} {cb}\n"
                    + (f"✅ برنده دور: {name(winner)}" if winner else "🤝 دور مساوی")
                    + f"\n{score_line(g)}")
        next_round(g)
    elif kind == "gol" and any(w in k for w in HANDS):
        text = next(w for w in HANDS if w in k)
        if s["hidden"] is None:
            if uid != s["hider"]:
                pm(uid, "منتظر بمانید تا حریف گل را پنهان کند.")
                return
            s["hidden"] = text
            pm(uid, "✅ گل پنهان شد.")
            if other == BOT:
                guess(g, BOT, random.choice(HANDS))
            else:
                pm(other, f"{name(uid)} گل را پنهان کرد. کدام دست؟", [HANDS, ["انصراف"]])
        elif uid != s["hider"]:
            guess(g, uid, text)
        else:
            pm(uid, "منتظر حدس حریف بمانید.")
    elif kind == "bj" and ("بزن" in k or "وایستا" in k):
        text = "وایستا" if "وایستا" in k else "بزن"
        if uid in s["done"]:
            pm(uid, "منتظر حریف بمانید.")
            return
        if text == "بزن":
            hand = s["hands"][uid]
            hand.append(s["deck"].pop())
            pm(uid, show_hand(hand))
            if total(hand) < 21:
                return
        s["done"].append(uid)
        pm(uid, "✅ نوبت شما در این دور تمام شد.")
        check_bj(g)
    elif kind == "bomb" and k.isdigit():
        n = int(k)
        if uid != s["turn"]:
            pm(uid, "الان نوبت شما نیست.")
        elif n not in range(1, 10) or n in s["opened"]:
            pm(uid, "این خانه قابل انتخاب نیست.")
        elif not open_cell(g, uid, n):
            bomb_turn(g)
    elif kind == "hokm":
        hk_move(g, uid, k)
    elif kind == "roulette" and ("شلیک" in k or "چرخاندن" in k):
        if uid != s["turn"]:
            pm(uid, "الان نوبت شما نیست.")
        elif "چرخاندن" in k:
            s["bullet"], s["shots"] = random.randint(1, 6), 0
            tell(g, f"🔄 {name(uid)} خانه‌های هفت‌تیر را چرخاند...")
            pm(uid, "خانه‌ها چرخید و هنوز شلیک نشده.\n«شلیک» یا دوباره «چرخاندن»",
               [["شلیک", "🔄 چرخاندن"], ["انصراف"]])
        elif not shoot(g, uid):
            roulette_turn(g)
    else:
        print(f"⚠️ متن نامفهوم در بازی {kind}: {text!r}")
        resend(g, uid)


def guess(g, uid, hand):
    s = g["s"]
    winner = uid if hand == s["hidden"] else s["hider"]
    s["score"][winner] += 1
    announce(g, f"🌹 نتیجه دور {s['round']} از {g['rounds']}\n{name(uid)} دست {hand} را "
                f"انتخاب کرد؛ گل در دست {s['hidden']} بود.\n✅ برنده دور: {name(winner)}"
                f"\n{score_line(g)}")
    next_round(g)


# ---------- پیام گروه ----------
def parse_create(parts):
    """نمونه: تاس 10 5  ->  ('dice', [10, 5])"""
    words = list(parts[1:] if parts and parts[0] == "بساز" else parts)
    nums = []
    while words and words[-1].isdecimal() and len(nums) < 2:
        nums.insert(0, int(words.pop()))
    kind = ALIASES.get("".join(words).replace("\u200c", "").replace("-", ""))
    return (kind, nums) if kind and nums else None


def find_game(group, uid, parts, reply_to):
    if len(parts) == 2:
        g = db["games"].get(parts[1])
    elif reply_to:
        g = next((x for x in db["games"].values()
                  if x.get("msg_id") == str(reply_to)), None)
    else:  # بدون ریپلای: بازی در انتظار خود سازنده
        g = next((x for x in db["games"].values() if x["group"] == group
                  and x["status"] == "waiting" and x["players"][0] == uid), None)
    return g if g and g["group"] == group else None


GROUP_CMDS = ["تاس 10000 1", "سنگ 10000 3", "بلک\u200cجک 10000 1", "گل 10000 3",
              "بمب 10000", "رولت 10000 3", "حکم 10000"]


def group_help(group):
    c = GROUP_CMDS
    text = "\n".join([
        LINE, "📖 راهنمای بازی در گروه", LINE,
        "🎮 ساخت بازی: روی دستور بزنید تا کپی شود، مبلغ و دور را عوض کنید و بفرستید.", "",
        "🎲 تاس (تا ۲۰ دور)", c[0], "",
        "✊ سنگ‌کاغذقیچی (تا ۵ دور)", c[1], "",
        "🃏 بلک‌جک (تا ۵ دور)", c[2], "",
        "🌹 گل یا پوچ (تا ۵ دور)", c[3], "",
        "💣 بمب (یک دور)", c[4], "",
        "🔫 رولت روسی (تا ۱۰ دور)", c[5], "",
        "👑 حکم (هر که زودتر ۷ دست ببرد)", c[6], LINE,
        "🔑 ورود: کد بازی را در همین گروه بفرستید.",
        "❌ لغو: روی پیام بازی ریپلای بزنید و بنویسید «لغو»",
        "⏱ اگر ظرف ۱۰ دقیقه کسی وارد نشود، بازی لغو و مبلغ برمی‌گردد.",
        "📩 حرکت‌ها در پی‌وی ربات انجام می‌شود.", LINE])
    send(group, text, mono=c)


def group_welcome(group, uid):
    u = db["users"].setdefault(uid, {"name": "", "balance": 0, "pm": None, "step": None,
                                     "w": 0, "l": 0, "d": 0})
    ensure_code(u)
    seen = u.setdefault("gw", [])
    if group in seen:
        return
    seen.append(group)
    lines = [LINE, f"👋 سلام {name(uid)}، به گروه خوش آمدی!", LINE]
    if u.get("username"):
        lines.append(f"🆔 آیدی: @{u['username']}")
    lines += ["🔑 کد یکتای شما:", u["code"], LINE,
              "📖 برای دیدن راهنما و دستورهای ساخت بازی بنویسید: راهنما"]
    if not u.get("pm"):
        lines += ["", "📩 برای بازی، اول در پی‌وی ربات یک پیام بفرستید."]
    lines.append(LINE)
    send(group, "\n".join(lines), mentions=[uid], mono=u["code"])


def handle_group(group, uid, text, reply_to=None):
    parts = text.split()
    if not parts:
        return
    if parts == ["راهنما"]:
        group_help(group)
        return
    if parts[:2] == ["لغو", "بازی"]:
        parts = ["لغو"]
    if parts[0] == "لغو" and len(parts) <= 2:
        g = find_game(group, uid, parts, reply_to)
        if not g:
            act = active_game(uid)
            if act and act["group"] == group and act["status"] == "playing":
                send(group, "بازی شروع شده و دستی لغو نمی‌شود. اگر یکی از بازیکن‌ها "
                            "۱۰ دقیقه حرکت نکند، همان بازیکن می‌بازد.")
            return
        if uid == ADMIN_ID:
            cancel(g, "توسط مدیر")
        elif g["status"] == "waiting" and uid == g["players"][0]:
            cancel(g, f"توسط {name(uid)}")
        else:
            send(group, "فقط سازنده، آن هم پیش از شروع، می‌تواند لغو کند.")
        return
    if len(parts) == 1 and parts[0] in db["games"]:
        g = db["games"][parts[0]]
        if g["group"] != group or g["status"] != "waiting":
            return
        u = db["users"].get(uid)
        if time.time() - g["created"] >= JOIN_TIMEOUT:
            cancel(g, "پایان مهلت ۱۰ دقیقه")
        elif not u or not u.get("pm"):
            send(group, "اول در پی‌وی ربات یک پیام بفرستید.")
        elif active_game(uid):
            send(group, f"{name(uid)}، شما یک بازی فعال دارید.")
        elif u["balance"] < g["stake"]:
            send(group, f"{name(uid)}، موجودی کافی نیست ({coins(u['balance'])} تومان).")
        else:
            u["balance"] -= g["stake"]
            g["players"].append(uid)
            start(g)
        return
    parsed = parse_create(parts)
    if not parsed:
        if parts[0] == "بساز":
            send(group, "نمونه: تاس 10 5\n(بازی، مبلغ، تعداد دور)")
        return
    kind, nums = parsed
    u = db["users"].get(uid)
    stake = nums[0] * UNIT
    rounds = 1 if kind in ("bomb", "hokm") else (nums[1] if len(nums) > 1 else 1)
    if not u or not u.get("pm"):
        send(group, "اول در پی‌وی ربات یک پیام بفرستید.")
    elif stake <= 0 or not 1 <= rounds <= MAX_ROUNDS[kind]:
        send(group, f"مبلغ باید بیشتر از صفر و دور از 1 تا {MAX_ROUNDS[kind]} باشد.")
    elif active_game(uid):
        send(group, f"{name(uid)}، شما یک بازی فعال دارید.")
    elif u["balance"] < stake:
        send(group, f"{name(uid)}، موجودی کافی نیست ({coins(u['balance'])} تومان).")
    else:
        u["balance"] -= stake
        g = new_game(kind, uid, stake, rounds, group)
        g["msg_id"] = send(
            group, f"{LINE}\n🎮 بازی جدید\n{LINE}\n{TITLES[kind]}\n"
                   f"👤 سازنده: {name(uid)}\n💰 شرط هر نفر: {coins(stake)} تومان\n"
                   f"🔁 تعداد دور: {rounds}\n{LINE}\n🔑 کد بازی:\n{g['code']}\n\n"
                   f"👆 روی کد بزنید تا کپی شود و برای ورود در گروه بفرستید\n"
                   f"⏱ مهلت ورود: ۱۰ دقیقه\n❌ لغو: روی همین پیام ریپلای بزنید و بنویسید «لغو»",
            mono=g["code"], mentions=[uid])


# ---------- پیام پی‌وی ----------
def user_list():
    return [(i, uid) for i, uid in enumerate(db["users"], 1)]


ADMIN_TEXTS = {"⚙️ مدیریت", "➕ افزایش موجودی", "➖ کاهش موجودی", "👥 لیست کاربران", "🔄 ریست کل"}


def admin(uid, text):
    u = db["users"][uid]
    if text == "⚙️ مدیریت":
        u["step"] = None
        pm(uid, "⚙️ مدیریت", ADMIN_MENU)
    elif text in ("➕ افزایش موجودی", "➖ کاهش موجودی", "👥 لیست کاربران"):
        lines = [f"{i}) {name(x)} | 🆔 {ensure_code(db['users'][x]) or db['users'][x]['code']}"
                 f" | {coins(db['users'][x]['balance'])} تومان" for i, x in user_list()]
        for i in range(0, len(lines), 40):
            pm(uid, "👥 کاربران\n" + "\n".join(lines[i:i + 40]))
        if text != "👥 لیست کاربران":
            u["step"] = "add" if text.startswith("➕") else "sub"
            pm(uid, "شماره یا کد کاربر و مبلغ را بفرستید.\nنمونه: 2 50  یا  482915 50")
    elif text == "🔄 ریست کل":
        u["step"] = "reset"
        pm(uid, "⚠️ ریست کل:\nموجودی، برد، باخت و مساوی همه صفر می‌شود و بازی‌های فعال "
                "لغو می‌شوند (شرط‌ها پیش از صفر شدن برمی‌گردند).\nبرای تأیید بنویسید: تایید")
    elif u["step"] == "reset" and text in ("تایید", "تأیید"):
        for g in list(db["games"].values()):
            cancel(g, "ریست کل")
        for x in db["users"].values():
            x["balance"] = x["w"] = x["l"] = x["d"] = 0
        db["fees"] = 0
        u["step"] = None
        pm(uid, "✅ ریست کل انجام شد: موجودی و آمار همه صفر شد.", ADMIN_MENU)
    elif u["step"] in ("add", "sub"):
        parts = text.split()
        ids = {str(i): x for i, x in user_list()}
        ids.update({x.get("code"): k for k, x in db["users"].items()})
        if len(parts) != 2 or not all(p.isdecimal() for p in parts) \
                or parts[0] not in ids or int(parts[1]) <= 0:
            u["step"] = None
            pm(uid, "ورودی نادرست بود. دوباره از منو انتخاب کنید.", ADMIN_MENU)
            return True
        target = db["users"][ids[parts[0]]]
        amount = int(parts[1]) * UNIT
        if u["step"] == "add":
            target["balance"] += amount
        else:
            target["balance"] = max(0, target["balance"] - amount)
        u["step"] = None
        pm(uid, f"✅ موجودی {target['name'] or 'کاربر'}: {coins(target['balance'])} تومان",
           ADMIN_MENU)
    else:
        return False
    return True


def handle_private(chat_id, uid, text):
    new = uid not in db["users"]
    u = register(uid, chat_id)
    if new or text in ("/start", "شروع"):  # خوش‌آمدگویی اولین پیام ربات است
        u["step"] = None
        pm(uid, welcome_text(uid), main_menu(uid), mono=u["code"])
        return
    if text == "آیدی من":
        pm(uid, f"شناسه شما:\n{uid}")
        return
    if text == "🔙 بازگشت":
        u["step"] = None
        pm(uid, "🏠 منوی اصلی", main_menu(uid))
        return
    if text in ("📖 راهنما", "راهنما"):
        pm(uid, HELP)
        return
    if text in ("💰 موجودی", "موجودی"):
        pm(uid, f"{LINE}\n{profile_text(uid)}\n{LINE}", mono=u["code"])
        return
    if uid == ADMIN_ID and (text in ADMIN_TEXTS or u.get("step") in ("add", "sub", "reset")):
        if admin(uid, text):  # مدیر حتی وسط بازی به پنل مدیریت دسترسی دارد
            return
    g = active_game(uid)
    if g:
        if g["status"] == "playing":
            move(g, uid, text)
        elif text.startswith("لغو"):
            cancel(g, f"توسط {name(uid)}")
        else:
            pm(uid, f"⏳ بازی {g['code']} منتظر حریف است.\nبرای لغو «لغو» را بزنید.", [["لغو"]])
        return
    if uid == ADMIN_ID and admin(uid, text):
        return
    if text == "🎮 بازی با ربات":
        pm(uid, "یک بازی انتخاب کنید:", BOT_MENU)
        return
    for kind, title in TITLES.items():
        if text in (title, title.replace("🃏", "🂡")):
            g = new_game(kind, uid, 0, BOT_ROUNDS[kind], None)
            g["players"].append(BOT)
            start(g)
            return
    pm(uid, "از منو انتخاب کنید.", main_menu(uid))


# ---------- حلقه اصلی ----------
def handle_update(update):
    if update.get("type") != "NewMessage":
        return
    msg = update.get("new_message") or {}
    uid, chat_id = msg.get("sender_id"), update.get("chat_id", "")
    if not uid or msg.get("sender_type") == "Bot":
        return
    text = clean(msg.get("text") or (msg.get("aux_data") or {}).get("button_id"))
    ctx["chat"], ctx["mid"] = chat_id, msg.get("message_id")
    try:
        if chat_id.startswith("g"):
            group_welcome(chat_id, uid)
            handle_group(chat_id, uid, text, msg.get("reply_to_message_id"))
        elif chat_id.startswith("b"):
            handle_private(chat_id, uid, text)
    finally:
        ctx["chat"] = ctx["mid"] = None


def check_timeouts():
    now = time.time()
    for g in list(db["games"].values()):
        if g["status"] == "waiting":
            if now - g["created"] >= JOIN_TIMEOUT:
                cancel(g, "پایان مهلت ۱۰ دقیقه")
                save()
            continue
        if now - g.setdefault("act", now) < IDLE_TIMEOUT:
            continue
        idle = idle_players(g)
        if BOT in g["players"]:  # بازی با ربات: بی‌صدا بسته می‌شود
            db["games"].pop(g["code"], None)
            for p in g["players"]:
                pm(p, "⏱ بازی به‌دلیل ۱۰ دقیقه بی‌حرکتی بسته شد.", main_menu(p))
        elif len(idle) == 1:
            winner = next(p for p in g["players"] if p != idle[0])
            finish(g, winner, f"⏱ {name(idle[0])} ۱۰ دقیقه حرکتی نزد و بازنده شد.")
        else:
            cancel(g, "۱۰ دقیقه بی‌حرکتی هر دو بازیکن")
        save()


def poll():
    payload = {"limit": 50}
    if db["offset"]:
        payload["offset_id"] = db["offset"]
    data = api("getUpdates", payload)
    for update in data.get("updates", []):
        try:
            handle_update(update)
        except Exception as e:
            print("خطا در پردازش:", safe_error(e))
    db["offset"] = data.get("next_offset_id") or db["offset"]
    if data.get("updates"):
        save()


def skip_old_messages():
    """در اولین اجرا پیام‌های قدیمی نادیده گرفته می‌شوند."""
    for _ in range(100):
        payload = {"limit": 100}
        if db["offset"]:
            payload["offset_id"] = db["offset"]
        data = api("getUpdates", payload)
        nxt = data.get("next_offset_id")
        if not data.get("updates") or not nxt or nxt == db["offset"]:
            db["offset"] = nxt or db["offset"]
            break
        db["offset"] = nxt
    save()


def main():
    if not TOKEN:
        print("توکن را داخل TOKEN بنویسید.")
        return
    first_run = not os.path.exists(DATA_FILE)
    load()
    while first_run:
        try:
            skip_old_messages()
            break
        except Exception as e:
            print("خطا:", safe_error(e))
            time.sleep(5)
    print("ربات روشن شد")
    while True:
        try:
            check_timeouts()
            poll()
        except Exception as e:
            print("خطا:", safe_error(e))
            time.sleep(5)
        time.sleep(1)


if __name__ == "__main__":
    main()
