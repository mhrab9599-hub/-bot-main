# -*- coding: utf-8 -*-
"""ربات بازی روبیکا - تومان‌ها فقط مجازی‌اند و خرید و فروش نمی‌شوند."""
import json
import os
import random
import re
import signal
import sys
import threading
import time

import requests

# ---- تنظیمات: مقدار را بین گیومه بنویسید؛ اگر خالی بماند از متغیر محیطی خوانده می‌شود ----
TOKEN = "DCIICC0RPEZNLEZAIUJFRUEATZAVFTACLWANIFOQNQDBQFWYGYSPERTCZGEVKHLO"         # توکن ربات
ADMIN_ID = "u0JOz7t0a8d09162251d94d759fa7c41"      # شناسه مدیر (در پی‌وی ربات بنویسید: آیدی من)
SUPABASE_URL = ""  # مثل https://xxxx.supabase.co
SUPABASE_KEY = ""  # کلید service_role

TOKEN = (TOKEN or os.getenv("BOT_TOKEN", "")).strip()
ADMIN_ID = (ADMIN_ID or os.getenv("ADMIN_ID", "")).strip()
SUPABASE_URL = (SUPABASE_URL or os.getenv("SUPABASE_URL", "")).strip().rstrip("/")
SUPABASE_KEY = (SUPABASE_KEY or os.getenv("SUPABASE_KEY", "")).strip()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
# پوشه‌ی ذخیره‌ی داده: اگر پوشه‌ی دائمی /data وصل باشد همان؛ وگرنه کنار فایل ربات
_want = os.getenv("DATA_DIR") or "/data"
DATA_DIR = _want if os.path.isdir(_want) and os.access(_want, os.W_OK) else BASE_DIR
DB_ROW = int(os.getenv("DB_ROW", "1") or 1)  # برای اجرای ربات دوم: ردیف و فایل جدا
DATA_FILE = os.path.join(DATA_DIR, "data.json" if DB_ROW == 1 else f"data{DB_ROW}.json")

BOT = "BOT"
FEE_PERCENT = 1  # کارمزد پیش‌فرض بازی‌ها (درصد)؛ مدیر از داخل ربات عوضش می‌کند
EV_FEE = 5       # کارمزد پیش‌فرض رویدادها (درصد)
JOIN_TIMEOUT = 600  # مهلت ورود حریف
IDLE_TIMEOUT = 600  # مهلت بی‌حرکتی در بازی شروع‌شده
UNIT = 1  # مبلغ‌ها عدد صحیح تومان هستند

GROUP_ID = "@ROYALBET_Group"
GROUP_LINK = "https://rubika.ir/joing/BCAJCAGBH0BRZCWHRIDIDDAAOQRFKHIA"
ADMIN_USERNAME = "@iD_PV_mi"

TITLES = {"dice": "🎲 تاس", "rps": "✊ سنگ‌کاغذقیچی", "bj": "🃏 بلک‌جک",
          "gol": "🌹 گل یا پوچ", "bomb": "💣 بمب",
          "roulette": "🔫 رولت روسی", "hokm": "👑 حکم", "xo": "⭕ دوز"}
MAX_ROUNDS = {"dice": 30, "rps": 10, "bj": 5, "gol": 5, "bomb": 1, "roulette": 10, "hokm": 1, "xo": 1}
BOT_ROUNDS = {"dice": 3, "rps": 3, "bj": 1, "gol": 3, "bomb": 1, "roulette": 1, "hokm": 1, "xo": 1}
RPS = ["سنگ", "کاغذ", "قیچی"]
BEATS = {"سنگ": "قیچی", "کاغذ": "سنگ", "قیچی": "کاغذ"}
HANDS = ["چپ", "راست"]

db = {"users": {}, "games": {}, "offset": None, "fees": 0, "v": 2,
      "min_bet": 10, "ref_inviter": 0, "ref_invitee": 0, "alive": None,
      "events": {}, "groups": [], "seen": [], "tagm": {}, "tagnames": {}, "tag_t": {}, "tag_gap": 600,
      "fee_g": 0, "fee_e": 0, "fee_taken": 0,
      "fee_game": FEE_PERCENT, "fee_event": EV_FEE,
      "user_win": 20, "bot_mult": 200, "house": 0, "admins": [], "learn": {}, "tx": [], "txsum": {}, "ref_min": 10, "ref_max": 5}
ctx = {"chat": None, "mid": None}  # پیامی که ربات به آن ریپلای می‌زند


# ---------- ذخیره‌سازی ----------
# اگر SUPABASE_URL و SUPABASE_KEY تنظیم باشد، داده‌ها در جدول bot_data (ردیف id=1) ذخیره می‌شود؛
# وگرنه فقط فایل data.json.  ساخت جدول (یک‌بار در SQL Editor سوپابیس):
#   create table if not exists bot_data (id int primary key, data jsonb not null);
#   insert into bot_data (id, data) values (1, '{}') on conflict (id) do nothing;
USE_DB = bool(SUPABASE_URL and SUPABASE_KEY)
DB_TABLE = "bot_data"
SAVE_GAP = 3  # چند تغییر پشت‌سرهم در یک ذخیره جمع می‌شود (ثانیه)
_sv = {"text": None, "lock": threading.Lock(), "wlock": threading.Lock(),
       "event": threading.Event(), "thread": None}


def _db_headers(extra=None):
    h = {"apikey": SUPABASE_KEY, "Content-Type": "application/json"}
    if SUPABASE_KEY.startswith("eyJ"):  # کلید قدیمی (JWT)
        h["Authorization"] = f"Bearer {SUPABASE_KEY}"
    h.update(extra or {})
    return h


def db_read():
    """None یعنی ردیفی وجود ندارد."""
    r = requests.get(f"{SUPABASE_URL}/rest/v1/{DB_TABLE}",
                     params={"id": f"eq.{DB_ROW}", "select": "data"},
                     headers=_db_headers(), timeout=30)
    if r.status_code != 200:
        raise RuntimeError(f"Supabase {r.status_code}: {r.text[:200]}")
    rows = r.json()
    return rows[0]["data"] if rows else None


def db_write(text):
    body = ('{"id":%d,"data":' % DB_ROW + text + "}").encode("utf-8")
    r = requests.post(f"{SUPABASE_URL}/rest/v1/{DB_TABLE}", params={"on_conflict": "id"},
                      headers=_db_headers({"Prefer": "resolution=merge-duplicates,return=minimal"}),
                      data=body, timeout=30)
    if r.status_code not in (200, 201, 204):
        raise RuntimeError(f"Supabase {r.status_code}: {r.text[:200]}")


def _push(text):
    with _sv["wlock"]:
        db_write(text)


def _worker():
    while True:
        _sv["event"].wait()
        time.sleep(SAVE_GAP)
        _sv["event"].clear()
        with _sv["lock"]:
            text, _sv["text"] = _sv["text"], None
        if text is None:
            continue
        try:
            _push(text)
        except Exception as e:
            print("⚠️ ذخیره در دیتابیس نشد؛ دوباره تلاش می‌شود:", safe_error(e))
            with _sv["lock"]:
                if _sv["text"] is None:
                    _sv["text"] = text
            _sv["event"].set()
            time.sleep(5)


def load():
    """اگر داده‌ای پیدا شد True برمی‌گرداند."""
    data = None
    while USE_DB:  # بدون خواندن دیتابیس شروع نمی‌کنیم تا داده‌ی قبلی رونویسی نشود
        try:
            data = db_read()
            break
        except Exception as e:
            print("⚠️ اتصال به دیتابیس برقرار نشد؛ تلاش دوباره...", safe_error(e))
            time.sleep(5)
    if not data and os.path.exists(DATA_FILE):
        with open(DATA_FILE, encoding="utf-8") as f:
            data = json.load(f)
    if not data:
        return False
    if data.get("v") != 2:  # فایل قدیمی: هر تومان ۱۰۰ واحد بود
        for u in data.get("users", {}).values():
            u["balance"] //= 100
        for g in data.get("games", {}).values():
            g["stake"] //= 100
        data["fees"] = data.get("fees", 0) // 100
        data["v"] = 2
    for e in list(data.get("events", {}).values()):
        if "home" not in e:  # رویداد قدیمی بدون نتیجه‌ی دقیق
            for uid, b in e.get("bets", {}).items():
                data["users"][uid]["balance"] += b["amt"]
            data["events"].pop(e["id"], None)
    db.update(data)
    return True


def save():
    text = json.dumps(db, ensure_ascii=False)  # در رشته‌ی اصلی؛ تصویر یکدست از وضعیت
    try:
        tmp = DATA_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, DATA_FILE)
    except OSError as e:
        print("⚠️ ذخیره در فایل نشد:", e)
    if USE_DB:
        with _sv["lock"]:
            _sv["text"] = text
        if _sv["thread"] is None:
            _sv["thread"] = threading.Thread(target=_worker, daemon=True)
            _sv["thread"].start()
        _sv["event"].set()


def flush():
    """آخرین تصویر ذخیره‌نشده را همین حالا در دیتابیس می‌نویسد (هنگام خاموشی)."""
    if not USE_DB:
        return
    with _sv["lock"]:
        text, _sv["text"] = _sv["text"], None
    if text:
        try:
            _push(text)
        except Exception as e:
            print("⚠️ ذخیره‌ی نهایی در دیتابیس نشد:", safe_error(e))


# ---------- ارتباط با روبیکا ----------
class RateLimit(Exception):
    """خطای TOO_REQUESTS روبیکا: درخواست‌ها بیش از حد سریع بوده‌اند."""


class AccessDenied(Exception):
    """خطای INVALID_ACCESS: ربات به این چت دسترسی ندارد؛ تلاش دوباره فایده‌ای ندارد."""


_denied = {}


def note_denied(chat_id):
    """هر چت را در هر ساعت فقط یک‌بار در لاگ گزارش می‌دهد."""
    if time.time() - _denied.get(chat_id, 0) > 3600:
        _denied[chat_id] = time.time()
        print(f"⚠️ ربات به چت {chat_id} دسترسی ندارد (کاربر ربات را مسدود کرده، یا توکن/ربات با "
              "داده‌ی ذخیره‌شده نمی‌خواند). پیام‌ها به این چت فعلاً نادیده گرفته می‌شود.")


MIN_GAP = 0.15  # کمترین فاصله بین دو درخواست (ثانیه)؛ با خطای TOO_REQUESTS خودکار بیشتر می‌شود
_gap = [MIN_GAP]
_last_call = [0.0]
SESSION = requests.Session()  # اتصال را نگه می‌دارد تا هر درخواست دست‌دهی تازه نخواهد


def api(method, data):
    global SESSION
    wait = _gap[0] - (time.time() - _last_call[0])
    if wait > 0:
        time.sleep(wait)
    _last_call[0] = time.time()
    url = f"https://botapi.rubika.ir/v3/{TOKEN}/{method}"
    try:
        r = SESSION.post(url, json=data, timeout=30)
    except requests.exceptions.ConnectionError:  # اتصال قدیمی بسته شده بود
        SESSION = requests.Session()
        r = SESSION.post(url, json=data, timeout=30)
    res = r.json()
    if res.get("status") == "TOO_REQUESTS":
        _gap[0] = min(1.5, _gap[0] * 1.5)
        raise RateLimit(f"{method}: {res}")
    if "INVALID_ACCESS" in str(res.get("status")) or "INVALID_ACCESS" in str(res.get("status_det")):
        raise AccessDenied(f"{method}: {res}")
    if res.get("status") != "OK":
        raise RuntimeError(f"{method}: {res}")
    _gap[0] = max(MIN_GAP, _gap[0] * 0.98)
    return res.get("data", {})


def safe_error(e):
    text = str(e)
    for secret in (TOKEN, SUPABASE_KEY):
        if secret:
            text = text.replace(secret, "***")
    return text


CHAT = [
    ({"سلام", "سلامم", "درود", "hi", "hello", "های"},
     ["سلام {n} 👋", "سلام {n}، خوش اومدی 🌹", "درود {n} ✋", "سلام {n}، حالت چطوره؟"]),
    ({"خوبی", "چطوری", "چطوریی", "حالتچطوره", "خوبید", "چخبر", "چهخبر"},
     ["مرسی {n}، تو خوبی؟ 😊", "عالیم! برای بازی آماده‌ای؟ 🎮", "خوبم {n}، یه دست بازی چطوره؟ 🎲"]),
    ({"ربات", "بات", "رباتی", "کجایی", "هستی", "ربات‌جان"},
     ["جانم {n}؟ 🤖", "اینجام {n}! برای دیدن دستورها بنویس: راهنما", "بله {n}؟ بفرما 😎"]),
    ({"ممنون", "مرسی", "تشکر", "مچکر", "دمتگرم", "دمت‌گرم", "ممنونم", "مرسیی"},
     ["قابلی نداشت {n} 🌹", "خواهش می‌کنم {n} 😊", "وظیفه‌ست {n} ✌️"]),
    ({"صبحبخیر", "صبحتبخیر", "صبحخوش"}, ["صبح تو هم بخیر {n} ☀️", "صبح بخیر {n}، روز خوبی داشته باشی 🌞"]),
    ({"شببخیر", "شبخوش", "شبتبخیر"}, ["شب بخیر {n} 🌙", "شبت بخیر {n}، خوب بخوابی 😴"]),
    ({"خداحافظ", "بای", "بایبای", "فعلا", "خدانگهدار", "بدرود"}, ["خداحافظ {n} 👋", "فعلاً {n}، زود برگرد 🌹"]),
    ({"عالی", "آفرین", "ایول", "حرفنداره", "باحال", "خفن"}, ["ایول {n} 🔥", "قربانت {n} 😎"]),
    ({"بازی", "بازیکنیم", "کیبازیمیکنه", "بازیکنیمیه", "کیهستبازیکنیم", "حالبازی"},
     ["بازی؟ بنویس: راهنما، دستورهای گروه رو ببین 🎮", "آره {n}! مثلاً بنویس: تاس 100 تا حریف بیاد 🎲"]),
    ({"خندهدار", "هههه", "ههه", "هه", "خخخ", "خخ", "😂"}, ["😂😂", "خنده‌دار بود {n} 😄"]),
    ({"اسمتچیه", "توکیهستی", "کیهستی", "تکیستی", "تکیه", "معرفیکن"},
     ["من ربات بازی این گروهم 🤖 تاس و رولت و بمب و خیلی چیزای دیگه دارم. بنویس: راهنما",
      "من ربات بازی‌ام {n}، با تومان مجازی بازی می‌کنیم 🎮"]),
    ({"چیکارمیکنی", "چیکارمیکنیی", "چهمیکنی", "چکارمیکنی", "چیمیکنی"},
     ["منتظر یه بازی خوبم 😎", "دارم تاس‌ها رو آماده می‌کنم 🎲", "هیچی {n}، منتظر شما هستم 🤖"]),
    ({"حوصلهمسررفت", "بیحوصلهام", "حوصلمسررفته", "حوصلهنداریم", "کسلم", "حوصلمنیست"},
     ["بیا یه دست بازی کنیم {n}! بنویس: تاس 100 🎲", "با یه رولت حالت جا میاد 🔫 بنویس: راهنما"]),
    ({"خستهام", "خستهم", "خستم", "خستهشدم"}, ["استراحت کن {n} 🌿", "یه چایی بخور خستگیت در بره ☕"]),
    ({"گشنمه", "گرسنمه", "گشنهمه", "گرسنهام"}, ["یه چیزی بخور {n} 🍕", "پیتزا بگیر، بعد بریم سراغ بازی 😄"]),
    ({"خوابمیاد", "خوابالودم", "خوابم", "میخوابم"}, ["برو بخواب {n} 😴", "شب بخیر {n} 🌙"]),
    ({"باختم", "باختمبابا", "دوباربباختم", "بازنده", "سوختم"},
     ["ناراحت نباش {n}، بار بعد نوبت توئه 💪", "شانس یه روز میاد {n} 🍀", "یه دست دیگه بزن {n}! 😉"]),
    ({"بردم", "بردمم", "بردمبابا", "برندهشدم", "بردمایول"}, ["آفرین {n} 🏆", "تبریک {n}! 🎉", "ایول به شانست {n} 🔥"]),
    ({"شانس", "شانسمبده", "شانسبده", "چقدرشانسدارم"}, ["شانس با کسیه که بازی کنه 🍀", "فقط بازی کن {n}، شانس خودش میاد 🎲"]),
    ({"کمک", "کمکمکن", "کمککنید", "نمیدونم", "چطوربازیکنم", "چطوری‌بازیکنم", "چهجوربازیکنم"},
     ["بنویس: راهنما تا دستورها رو ببینی 📖", "برای شروع بنویس: تاس 100 🎲 یا «راهنما»"]),
    ({"دوستتدارم", "عاشقتم", "قربانت", "فدات", "دوستدارم", "عشقمی"},
     ["منم دوستت دارم {n} ❤️", "قربونت {n} 🌹", "لطف داری {n} 🥰"]),
    ({"احمق", "بیشعور"}, ["آروم باش {n} 🙂", "بیا یه بازی کنیم دلت خنک شه 😄"]),
    ({"سلامبههمه", "سلامبهشما", "سلامدوستان", "سلامبچهها", "سلامعلیکم", "سلامبرهمه"},
     ["سلام به همه 👋", "سلام عزیزان 🌹 برای بازی بنویسید: راهنما"]),
    ({"کیه", "کیمیاد", "کیآنلاینه", "کیاینجاست", "کسیهست", "کسیهستش", "کسیاینجاست"},
     ["من هستم 🤖 بقیه هم میان {n}", "من که اینجام! بقیه رو بیارید بازی کنیم 🎮"]),
]
_chat_t = {}
MSG_SENDER = {}  # فرستنده‌ی پیام‌های اخیر گروه (برای شارژ با ریپلای)
MSG_TEXT = {}  # متن پیام‌های اخیر گروه (برای ریپلای «یاد بگیر»)


def norm_key(text):
    return key(clean(text)).lower()


def learn_parse(text):
    m = re.match(r"^یاد\s*بگیر\s*[:：]?\s*(?:بگو\s*[:：]?\s*)?(.+)$", text)
    return m.group(1).strip() if m else None


def forget_word(text):
    """«فراموش کن» (با ریپلای) -> ""، «فراموش کن سلام» -> "سلام"؛ غیر از این None."""
    m = re.match(r"^فراموش\s*کن(?:ش)?(?:\s+(.+))?$", text)
    return None if not m else (m.group(1) or "")


def learn_cmd(group, uid, text, reply_to):
    """مدیر روی یک پیام ریپلای می‌زند: «یاد بگیر بگو ...» یا «فراموش کن»."""
    ans = learn_parse(text)
    word = forget_word(text)
    forget = word is not None
    if ans is None and not forget:
        return False
    src = word or (MSG_TEXT.get((group, str(reply_to))) if reply_to else None)
    k = norm_key(src or "")
    if not src or not k or len(k) > 40:
        send(group, "این پیام را نمی‌توانم یاد بگیرم (پیام باید متنی، کوتاه و بعد از روشن شدن ربات باشد).")
        return True
    learn = db.setdefault("learn", {})
    if forget:
        if learn.pop(k, None) is not None:
            send(group, f"🗑 جواب «{src}» فراموش شد.")
        else:
            send(group, "برای این پیام جوابی یاد نگرفته بودم.")
    elif len(ans) > 300:
        send(group, "جواب خیلی بلند است (حداکثر ۳۰۰ نویسه).")
    elif k not in learn and len(learn) >= 300:
        send(group, "حافظه‌ی یادگیری پر است؛ چند مورد را در پنل مدیریت پاک کنید.")
    else:
        lst = learn.setdefault(k, {"t": src, "a": []})["a"]
        if ans not in lst:
            lst.append(ans)
            del lst[:-5]
        send(group, f"✅ یاد گرفتم: «{src}» ← «{ans}»")
    return True


def learned_reply(chat_id, uid, text, group):
    answers = db.get("learn", {}).get(norm_key(text), {}).get("a")
    if not answers:
        return False
    now = time.time()
    if group and now - _chat_t.get(("L", chat_id), 0) < 5:
        return True
    _chat_t[("L", chat_id)] = now
    send(chat_id, random.choice(answers).replace("{n}", name(uid)), mentions=[uid] if group else None)
    return True


def chat_reply(chat_id, uid, text, group):
    """جواب کوتاه به چند جمله‌ی ساده؛ در گروه هر ۲۰ ثانیه حداکثر یک جواب."""
    if learned_reply(chat_id, uid, text, group):
        return True
    k = key(clean(text)).lower()
    if not k or len(k) > 20:
        return False
    for words, answers in CHAT:
        ws = {key(w).lower() for w in words}
        if k in ws or any(len(w) >= 4 and k.startswith(w) and len(k) <= len(w) + 3 for w in ws):
            now = time.time()
            if group and now - _chat_t.get(chat_id, 0) < 20:
                return True
            _chat_t[chat_id] = now
            msg = random.choice(answers).replace("{n}", name(uid))
            send(chat_id, msg, mentions=[uid] if group else None)
            return True
    return False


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
            except AccessDenied:
                note_denied(chat_id)
                return None
            except Exception as e:
                limited = False
                print("خطای ارسال:", safe_error(e))
                break
        if limited:
            print("⚠️ محدودیت تعداد درخواست روبیکا؛ یک پیام ارسال نشد.")
            return None
    return None


# ---------- کاربران ----------
def is_owner(uid):
    return bool(ADMIN_ID) and uid == ADMIN_ID


def is_admin(uid):
    return uid == ADMIN_ID or uid in db.get("admins", [])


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
    if time.time() - u.get("t", 0) > 3600:  # نام هر ساعت یک‌بار تازه می‌شود (شکست هم حساب است)
        try:
            c = api("getChat", {"chat_id": chat_id}).get("chat", {})
            full = f"{c.get('first_name') or ''} {c.get('last_name') or ''}".strip()
            if full:
                u["name"] = full
            u["username"] = c.get("username") or ""
            u["t"] = time.time()
        except AccessDenied:
            note_denied(chat_id)
            u["t"] = time.time() - 3300  # حدود ۵ دقیقه‌ی دیگر دوباره امتحان می‌شود
        except Exception as e:
            print("خطای دریافت نام:", safe_error(e))
            u["t"] = time.time() - 3300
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
    rows = [["🎮 بازی با ربات", "📖 راهنما"],
            ["💰 موجودی"] + (["🎁 کد معرف"] if ref_ok(uid) else []), ["🎯 رویدادها"]]
    if is_admin(uid):
        rows.append(["⚙️ مدیریت"])
    return rows


ADMIN_MENU = [["➕ افزایش موجودی", "➖ کاهش موجودی"],
              ["👥 لیست کاربران", "🔄 ریست کل"],
              ["💰 حداقل شرط", "🎁 پاداش کد معرف"],
              ["🎯 رویداد جدید", "📋 مدیریت رویدادها"],
              ["💰 کارمزد", "🤖 تنظیم بازی با ربات"],
              ["📈 سود", "👮 ادمین‌ها"], ["🧠 یادگرفته‌ها", "📜 تراکنش‌ها"], ["🔙 بازگشت"]]


SUB_MENU = [["➕ افزایش موجودی", "➖ کاهش موجودی"], ["🎯 رویداد جدید", "📋 مدیریت رویدادها"],
            ["🔙 بازگشت"]]
SUB_TEXTS = {"⚙️ مدیریت", "➕ افزایش موجودی", "➖ کاهش موجودی", "👥 لیست کاربران",
             "🎯 رویداد جدید", "📋 مدیریت رویدادها"}
SUB_STEPS = {"add", "sub", "ev_teams", "ev_time", "ev_cmd", "ev_confirm"}


def adm_menu(uid):
    return ADMIN_MENU if uid == ADMIN_ID else SUB_MENU
BOT_MENU = [["🎲 تاس", "✊ سنگ‌کاغذقیچی"], ["🂡 بلک‌جک", "🌹 گل یا پوچ"],
            ["💣 بمب", "🔫 رولت روسی"], ["👑 حکم", "⭕ دوز"], ["🔙 بازگشت"]]

LINE = "━━━━━━━━━━━━━━"
SEP = "╼━━━━━━━━━━━━━╾"

HELP = f"""{LINE}
📖 راهنمای ربات
{LINE}
🔰 شروع
۱. در پی‌وی ربات /start بزنید.
۲. موجودی را از مدیر بگیرید.

🎮 ساخت بازی (در گروه)
بنویسید: [بازی] [مبلغ] [دور]
مثال: تاس 10 5
🔑 ورود: کد بازی را در همان گروه بفرستید.
❌ لغو (پیش از شروع): روی پیام بازی ریپلای بزنید و «لغو» بنویسید.
⏱ اگر ظرف ۱۰ دقیقه کسی وارد نشود، بازی لغو و مبلغ برمی‌گردد.

🤖 بازی با ربات
«🎮 بازی با ربات» را بزنید، بازی را انتخاب و مبلغ شرط را بفرستید.

🕹 بازی‌ها (حرکت‌ها در پی‌وی ربات)
🎲 تاس ← تا ۳۰ دور
   «تاس» = همه دورهای مانده | «تاس 7» = ۷ تاس
✊ سنگ‌کاغذقیچی ← تا ۵ دور
🃏 بلک‌جک ← تا ۵ دور («بزن» / «وایستا»)
🌹 گل یا پوچ ← تا ۵ دور («چپ» / «راست»)
💣 بمب ← یک دور (شماره خانه ۱ تا ۹؛ مثال: بمب 10)
🔫 رولت ← «شلیک» / «چرخاندن»؛ هر که گلوله بخورد می‌بازد
👥 چندنفره (تا ۴ نفر): رولت 100 4 | بمب 100 3 | تاس 100 5 4 (شرط، دور، نفرات)
👑 حکم ← هر که زودتر ۷ دست ببرد
⭕ دوز ← یک دور (شماره خانه ۱ تا ۹؛ مثال: دوز 10)
🚪 «انصراف» = خروج از بازی (باخت)

⚽ رویدادهای فوتبال
«رویدادها» را بزنید و در پی‌وی شرط ببندید:
شرط [کد رویداد] [نتیجه] [مبلغ]
مثال: شرط 1234 2-1 100
هر که نتیجه‌ی دقیق را بگوید، مجموع شرط‌ها بین برنده‌ها تقسیم می‌شود. اگر کسی دقیق نگفته باشد، نصف هر شرط برمی‌گردد. اگر فقط یک نفر شرط ببندد یا رویداد لغو شود، شرط‌ها کامل برمی‌گردد.

🎁 کد معرف
«کد معرف» بعد از شارژ حساب فعال می‌شود. دوستتان که عضو گروه است کد ۶ رقمی را در گروه می‌فرستد؛ هر کد حداکثر برای ۵ نفر.

💰 مالی
کارمزد درصدی از مجموع شرط است (مدیر تعیین می‌کند). مساوی یا لغو: برگشت کامل.
تومان‌ها مجازی‌اند و ارزش واقعی ندارند.
{LINE}"""

HOW = {
    "dice": "🎲 در پی‌وی «تاس» بفرستید تا همه دورها بیفتد، یا مثلاً «تاس 7» برای ۷ تاس (هر چند بار که خواستید). جمع تاس‌ها حساب می‌شود.",
    "rps": "✊ هر دور در پی‌وی «سنگ»، «کاغذ» یا «قیچی» بفرستید.",
    "bj": "🃏 کارت‌ها در پی‌وی می‌آید؛ «بزن» یا «وایستا». نزدیک‌تر به ۲۱ برنده است.",
    "gol": "🌹 ربات می‌گوید چه کسی گل را پنهان کند؛ دیگری در پی‌وی «چپ» یا «راست» حدس می‌زند.",
    "bomb": "💣 در پی‌وی شماره خانه را بفرستید؛ هر که خانه بمب را بزند می‌بازد.",
    "hokm": "👑 حکم دونفره: حاکم بعد از دیدن ۵ کارت اول، خال حکم را انتخاب می‌کند. هر که زودتر ۷ دست ببرد برنده بازی است. در پی‌وی کارت‌ها را با دکمه بزنید.",
    "xo": "⭕ دوز: در پی‌وی شماره‌ی خانه (۱ تا ۹) را بفرستید. هر که اول سه خانه‌ی هم‌ردیف بگیرد برنده است؛ پر شدن صفحه = مساوی.",
    "roulette": "🔫 هفت‌تیر ۶ خانه و یک گلوله دارد. نوبتی در پی‌وی «شلیک» بفرستید یا با «چرخاندن» خانه‌ها را بچرخانید؛ هر که گلوله بخورد می‌بازد.",
}
EMOJI = {"سنگ": "✊", "کاغذ": "✋", "قیچی": "✌️"}

ALIASES = {"تاس": "dice", "سنگ": "rps", "سنگکاغذقیچی": "rps", "بلکجک": "bj",
           "۲۱": "bj", "21": "bj", "گل": "gol", "گلیاپوچ": "gol", "بمب": "bomb",
           "رولت": "roulette", "رولتروسی": "roulette", "حکم": "hokm", "دوز": "xo"}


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


def make_plan(rounds, fate, draws):
    """نتیجه‌ی هر دور از پیش معلوم می‌شود تا جمع دورها با نتیجه‌ی کل جور باشد."""
    opts = ["u", "b", "d"] if draws else ["u", "b"]
    for _ in range(500):
        plan = [random.choice(opts) for _ in range(rounds)]
        if (fate == "user" and plan.count("u") > plan.count("b")) or \
                (fate == "bot" and plan.count("b") > plan.count("u")):
            return plan
    return (["u"] if fate == "user" else ["b"]) * rounds


def build_rolls(n, tot):
    rolls, extra = [1] * n, tot - n
    while extra > 0:
        i = random.randrange(n)
        if rolls[i] < 6:
            rolls[i] += 1
            extra -= 1
    return rolls


def dice_bot_fill(g):
    s = g["s"]
    n, user = g["rounds"], g["players"][0]
    us, fate = sum(s["rolls"][user]), g.get("fate", "bot")
    if fate == "bot" and us < 6 * n:
        t = min(6 * n, us + random.randint(1, max(2, n)))
    elif fate == "user" and us > n:
        t = max(n, us - random.randint(1, max(2, n)))
    else:
        t = random.randint(n, 6 * n)
    s["rolls"][BOT] = build_rolls(n, t)


def bj_bot_fill(g):
    s = g["s"]
    user, bot = g["players"]
    pu = total(s["hands"][user])
    pu = pu if pu <= 21 else 0
    fate = g.get("fate", "bot")
    cards = list(s["deck"]) + list(s["hands"][bot])
    for attempt in range(300):
        pool = cards[:]
        random.shuffle(pool)
        hand = [pool.pop(), pool.pop()]
        while total(hand) < 17:
            hand.append(pool.pop())
        pb = total(hand)
        pb = pb if pb <= 21 else 0
        if (fate == "bot" and pb > pu) or (fate == "user" and pb < pu) or attempt == 299:
            s["hands"][bot] = hand
            s["deck"] = [c for c in cards if c not in hand]
            return


def new_game(kind, creator, stake, rounds, group):
    g = {"code": new_code(), "type": kind, "players": [creator], "stake": stake,
         "rounds": rounds, "group": group, "status": "waiting",
         "created": time.time(), "s": {}}
    db["games"][g["code"]] = g
    return g


def tell(g, text, rows=None):
    for p in g["players"]:
        pm(p, text, rows)


_later = []  # پیام‌های گروه: بعد از دکمه‌های پی‌وی فرستاده می‌شوند تا دکمه زودتر برسد


def group_later(chat, text, mentions):
    _later.append((chat, text, mentions, ctx["chat"], ctx["mid"]))


def flush_later():
    while _later:
        chat, text, mentions, c_chat, c_mid = _later.pop(0)
        saved = (ctx["chat"], ctx["mid"])
        ctx["chat"], ctx["mid"] = c_chat, c_mid
        try:
            send(chat, text, mentions=mentions)
        finally:
            ctx["chat"], ctx["mid"] = saved


def gsay(g, text):
    """فقط در گروه می‌فرستد (حرکت بازیکن در پی‌وی ← یک پیام در گروه)."""
    if g.get("group"):
        group_later(g["group"], text, g["players"])


def announce(g, text):
    tell(g, text)
    group_later(g["group"], text, g["players"])


def cancel(g, reason):
    for p in g["players"]:
        if p != BOT:
            db["users"][p]["balance"] += g["stake"]
    db["games"].pop(g["code"], None)
    text = f"{LINE}\n❌ بازی {g['code']} لغو شد\nعلت: {reason}\n💰 مبلغ کامل برگشت.\n{LINE}"
    for p in g["players"]:
        pm(p, text, main_menu(p))
    group_later(g["group"], text, None)


def tehran_day(offset=0):
    return time.strftime("%Y-%m-%d", time.gmtime(time.time() + 12600 + offset * 86400))


def to_jalali(gy, gm, gd):
    gdm = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    gy2 = gy + 1 if gm > 2 else gy
    days = 355666 + 365 * gy + (gy2 + 3) // 4 - (gy2 + 99) // 100 + (gy2 + 399) // 400 + gd + gdm[gm - 1]
    jy = -1595 + 33 * (days // 12053)
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    if days < 186:
        jm, jd = 1 + days // 31, 1 + days % 31
    else:
        jm, jd = 7 + (days - 186) // 30, 1 + (days - 186) % 30
    return jy, jm, jd


def jalali_text(day):
    y, m, d = (int(x) for x in day.split("-"))
    return "%d/%02d/%02d" % to_jalali(y, m, d)


def stat_add(g, winners, net):
    """بازی بین انسان‌ها در آمار روز و آمار کل ثبت می‌شود. net: سود یا زیان هر نفر."""
    st = db.setdefault("stats", {})
    for key_ in (tehran_day(), "all"):
        d = st.setdefault(key_, {"n": {}, "u": {}, "big": None})
        d["n"][g["type"]] = d["n"].get(g["type"], 0) + 1
        for p in g["players"]:
            row = d["u"].setdefault(p, [0, 0, 0])
            row[0] += 1
            row[1] += 1 if p in winners and len(winners) < len(g["players"]) else 0
            row[2] += net.get(p, 0)
        if not d["big"] or g["stake"] > d["big"]["s"]:
            d["big"] = {"s": g["stake"], "t": g["type"], "p": list(g["players"])}
    for old in sorted(k for k in st if k != "all")[:-45]:
        del st[old]


MEDALS = ["🥇", "🥈", "🥉"]


def top3(rows, unit):
    return "\n".join(f"{MEDALS[i]} {name(p)} — {coins(v)} {unit}" for i, (p, v) in enumerate(rows[:3]))


def stats_arg(parts):
    w = parts[1] if len(parts) > 1 else ""
    return "yesterday" if w == "دیروز" else "all" if w in ("کل", "کلی", "همه") else "today"


def stats_text(which="today"):
    key_, label = {"today": (tehran_day(), "📅 امروز"), "yesterday": (tehran_day(-1), "📅 دیروز"),
                   "all": ("all", "🗓 از ابتدا")}[which]
    d = db.get("stats", {}).get(key_)
    if key_ != "all":
        label += f" ({jalali_text(key_)})"
    head = f"🎮 آمار بازی‌ها · {label}\n{LINE}"
    if not d or not d["n"]:
        return head + "\nهنوز بازی‌ای ثبت نشده است."
    total_n = sum(d["n"].values())
    kinds = "، ".join(f"{TITLES[k]} {n}" for k, n in sorted(d["n"].items(), key=lambda x: -x[1]))
    out = [head, f"🎮 مجموع: {total_n} بازی ({kinds})"]
    wins = sorted(((p, r[1]) for p, r in d["u"].items() if r[1] > 0), key=lambda x: -x[1])
    if wins:
        out += ["", "🏆 برترین‌ها · برد", top3(wins, "برد")]
    played = sorted(((p, r[0]) for p, r in d["u"].items()), key=lambda x: -x[1])
    out += ["", "🎮 پربازی‌ترین", top3(played, "بازی")]
    profit = sorted(((p, r[2]) for p, r in d["u"].items() if r[2] > 0), key=lambda x: -x[1])
    if profit:
        out += ["", "💰 بیشترین سود", top3(profit, "تومان")]
    if d["big"]:
        b = d["big"]
        out += ["", "💎 بیشترین ورودی · یک بازی", f"💰 مبلغ ورودی: {coins(b['s'])} تومان",
                f"{TITLES[b['t']]}\n👥 " + " × ".join(name(p) for p in b["p"])]
    return "\n".join(out)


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
        if BOT in g["players"]:
            if g["stake"] and winner == BOT:
                db["house"] += g["stake"]
                lines.append("💸 شرط شما از دست رفت.")
            elif g["stake"]:
                pay = int(g["stake"] * db["bot_mult"] / 100)
                db["users"][winner]["balance"] += pay
                db["house"] += g["stake"] - pay
                lines.append(f"💰 جایزه: {coins(pay)} تومان")
        elif g["stake"]:
            pot = g["stake"] * 2
            fee = pot * db["fee_game"] // 100
            db["users"][winner]["balance"] += pot - fee
            db["fees"] += fee
            db["fee_g"] = db.get("fee_g", 0) + fee
            lines.append(f"💰 جایزه: {coins(pot - fee)} تومان")
    lines.append(LINE)
    if BOT not in g["players"]:  # بازی با ربات در آمار حساب نمی‌شود
        if winner is None:
            net = {}
        else:
            pot = g["stake"] * 2
            net = {winner: pot - pot * db["fee_game"] // 100 - g["stake"]}
            net.update({p: -g["stake"] for p in g["players"] if p != winner})
        stat_add(g, [] if winner is None else [winner], net)
        for p in g["players"]:
            key = "d" if winner is None else "w" if p == winner else "l"
            db["users"][p][key] = db["users"][p].get(key, 0) + 1
    db["games"].pop(g["code"], None)
    for p in g["players"]:
        pm(p, "\n".join(lines), main_menu(p))
    group_later(g["group"], "\n".join(lines), g["players"])


def finish_by_score(g, note=""):
    a, b = g["players"]
    x, y = g["s"]["score"][a], g["s"]["score"][b]
    winner = a if x > y else b if y > x else None
    result = f"📊 امتیاز نهایی: {name(a)} {x} - {y} {name(b)}"
    finish(g, winner, (note + "\n" + result).strip())


def start(g):
    if g.get("multi"):
        start_multi(g)
        return
    g["status"] = "playing"
    g["act"] = time.time()
    a, b = g["players"]
    g["s"] = {"round": 1, "score": {a: 0, b: 0}}
    stake = f"\n💰 شرط هر نفر: {coins(g['stake'])} تومان" if g["stake"] else ""
    announce(g, f"{LINE}\n🚀 شروع {TITLES[g['type']]}\n{LINE}\n"
                f"👥 {name(a)} 🆚 {name(b)}\n🔁 دور: {g['rounds']}{stake}\n"
                f"{'' if BOT in g['players'] else '🔑 کد: ' + g['code'] + chr(10)}{LINE}\n{HOW[g['type']]}")
    if g["type"] == "dice":
        g["s"]["rolls"] = {a: [], b: []}
        tell(g, f"🎲 {g['rounds']} دور دارید.\n«تاس» = همه دورهای مانده یک‌جا\n"
                f"«تاس 7» = ۷ تاس (می‌توانید چند بار بفرستید)",
             [["تاس"], ["انصراف"]])
    elif g["type"] == "bomb":
        g["s"].update(bomb=random.randint(1, 9), opened=[], turn=random.choice(g["players"]))
        if BOT in g["players"]:  # خانه‌ی بمب موقع انتخابِ بازنده تعیین می‌شود
            loser = BOT if g.get("fate") == "user" else g["players"][0]
            g["s"].update(bomb=None, loser=loser, picks={},
                          bomb_j=random.randint(1, 5 if loser == g["s"]["turn"] else 4))
        bomb_turn(g)
    elif g["type"] == "xo":
        g["s"].update(board=[None] * 9, turn=random.choice(g["players"]))
        xo_turn(g)
    elif g["type"] == "hokm":
        hk_deal(g)
    elif g["type"] == "roulette":
        g["s"].update(bullet=random.randint(1, 6), shots=0, turn=random.choice(g["players"]))
        if BOT in g["players"]:
            g["s"]["loser"] = BOT if g.get("fate") == "user" else g["players"][0]
        tell(g, "🔄 یک گلوله در هفت‌تیر گذاشته شد و خانه‌ها چرخید...")
        roulette_turn(g)
    else:
        new_round(g)


def new_round(g):
    s, kind = g["s"], g["type"]
    a, b = g["players"]
    if BOT in g["players"] and kind in ("rps", "gol") and "plan" not in s:
        s["plan"] = make_plan(g["rounds"], g.get("fate", "bot"), kind == "rps")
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
        s["done"] = [p for p in g["players"] if p != BOT and total(s["hands"][p]) == 21]
        for p in g["players"]:
            pm(p, f"{title}\n{name(p)}، {show_hand(s['hands'][p])}",
               [["بزن", "وایستا"], ["انصراف"]])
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
    if b == BOT and a in s["done"] and b not in s["done"]:
        bj_bot_fill(g)
        s["done"].append(b)
    if len(s["done"]) < 2:
        return
    pa, pb = (total(s["hands"][p]) if total(s["hands"][p]) <= 21 else 0 for p in (a, b))
    winner = a if pa > pb else b if pb > pa else None
    if winner:
        s["score"][winner] += 1
    text = "\n".join(f"{name(p)}: {' '.join(s['hands'][p])} = {total(s['hands'][p])}"
                     for p in (a, b))
    announce(g, f"{SEP}\n🃏 بلک‌جک | دور {s['round']} از {g['rounds']}\n{SEP}\n{text}\n{SEP}\n"
                + (f"🏅 برنده‌ی دور: {name(winner)}" if winner else "🤝 این دور مساوی شد")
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
    if s.get("loser") is not None:  # بازی با ربات
        s["picks"][uid] = s["picks"].get(uid, 0) + 1
        if uid == s["loser"] and s["picks"][uid] == s["bomb_j"]:
            s["bomb"] = n
    if n == s["bomb"]:
        finish(g, other, f"💥 {name(uid)} خانه {n} را انتخاب کرد و بمب بود!")
        return True
    s["opened"].append(n)
    announce(g, f"💣 {name(uid)} خانه {n} را باز کرد...\n✅ امن بود!")
    s["turn"] = other
    return False


def dice_text(g, uid, batch):
    rolls = g["s"]["rolls"][uid]
    done = len(rolls)
    left = g["rounds"] - done
    lines = [f"🎲 {name(uid)} {len(batch)} تاس انداخت", " ".join(str(x) for x in batch),
             f"📊 جمع این دفعه: {sum(batch)} | جمع کل: {sum(rolls)}",
             f"🔁 {done} از {g['rounds']} دور" + (f" ({left} دور مانده)" if left else " ✅ تمام شد")]
    return "\n".join(lines)


def shoot(g, uid, spin=False):
    """اگر بازی تمام شود True برمی‌گرداند. spin: چرخاندن خانه‌ها پیش از شلیک."""
    s = g["s"]
    other = next(p for p in g["players"] if p != uid)
    if spin:
        s["bullet"], s["shots"] = random.randint(1, 6), 0
        announce(g, f"🔄 {name(uid)} خانه‌های هفت‌تیر را چرخاند...")
    s["shots"] += 1
    if s.get("loser") is not None:  # بازی با ربات: فقط بازنده گلوله می‌خورد
        is_hit = uid == s["loser"] and random.random() < 1 / max(1, 7 - s["shots"])
    else:
        is_hit = s["shots"] == s["bullet"]
    if is_hit:
        hit = f"🔫 {name(uid)} شلیک کرد... 💥 گلوله خورد!"
        if g["rounds"] == 1:
            finish(g, other, hit)
            return True
        s["score"][other] += 1
        announce(g, f"{SEP}\n{hit}\n{SEP}\n🏁 پایان دور {s['round']} از {g['rounds']}\n{score_line(g)}")
        if s["round"] >= g["rounds"]:
            finish_by_score(g)
            return True
        s["round"] += 1
        s["bullet"], s["shots"] = random.randint(1, 6), 0
        s["turn"] = random.choice(g["players"])
        tell(g, f"🔄 دور {s['round']} از {g['rounds']} | گلوله جدید گذاشته شد...")
        return False
    announce(g, f"🔫 {name(uid)} ماشه را کشید...\n😮‍💨 خالی بود! نفس راحتی کشید.")
    s["turn"] = other
    return False


def roulette_turn(g):
    s = g["s"]
    while s["turn"] == BOT:
        if shoot(g, BOT, spin=random.random() < 0.3):
            return
    tell(g, f"🔫 نوبت: {name(s['turn'])}\n🔘 خانه‌های باقی‌مانده: {max(0, 6 - s['shots'])} از ۶")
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
    if BOT in g["players"]:  # دست قوی‌تر به برنده‌ی از پیش‌تعیین‌شده می‌رسد
        power = lambda h: sum(RANKS.index(c[:-1]) for c in h)
        if (power(s["hands"][b]) > power(s["hands"][a])) != (g.get("fate", "bot") == "bot"):
            s["hands"][a], s["hands"][b] = s["hands"][b], s["hands"][a]
    s.setdefault("hakem", random.choice(g["players"]))
    s.update(phase="trump", trump=None, table={}, tricks={a: 0, b: 0}, trick_no=1)
    hk = s["hakem"]
    other = b if hk == a else a
    first5 = s["hands"][hk][:5]
    pm(other, f"👑 {name(hk)} حاکم است و خال حکم را انتخاب می‌کند...")
    if hk == BOT:
        pick = max if g.get("fate", "bot") == "bot" else min
        suit = pick(SUITS, key=lambda x: (sum(c[-1] == x for c in first5), random.random()))
        hk_set_trump(g, suit)
    else:
        pm(hk, "👑 شما حاکم هستید\n"
               f"۵ کارت اول شما:\n{hk_show(first5)}\n\nخال حکم را انتخاب کنید:",
           [list(SUITS), ["انصراف"]])


def hk_set_trump(g, suit):
    s = g["s"]
    s["trump"], s["phase"], s["turn"] = suit, "play", s["hakem"]
    gsay(g, f"👑 {name(s['hakem'])} حکم را {suit} انتخاب کرد.")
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
    win = g.get("fate", "bot") == "bot"
    cheap = lambda c: (c[-1] == trump, hk_rank(c))
    strong = lambda c: (c[-1] == trump, hk_rank(c), random.random())
    if s["table"]:
        lead = s["table"][s["lead"]]
        wins = [c for c in legal if hk_beats(c, lead, trump)]
        if win:
            card = min(wins or legal, key=cheap)
        else:
            card = min([c for c in legal if c not in wins] or legal, key=cheap)
    elif win:
        uh = s["hands"][g["players"][0]]

        def safe(c):  # کارتی که کاربر نتواند ببرد
            reply = [x for x in uh if x[-1] == c[-1]] or uh
            return not any(hk_beats(x, c, trump) for x in reply)

        cand = [c for c in legal if safe(c)]
        card = min(cand, key=cheap) if cand else max(legal, key=strong)
    else:
        card = min(legal, key=cheap)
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
    announce(g, f"🃏 {name(uid)} بازی کرد: {card}")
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
    announce(g, f"🏅 {name(winner)} این دست را برد\n📊 {name(a)} {s['tricks'][a]} - {s['tricks'][b]} {name(b)}")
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


MULTI = ("dice", "roulette", "bomb")  # بازی‌هایی که در گروه تا ۴ نفر می‌شوند
MULTI_MAX = 4
MULTI_WAIT = 45  # بعد از هر ورود، این‌قدر صبر می‌کنیم تا نفر بعدی بیاید (ثانیه)


def alive_next(g, uid):
    order = [p for p in g["players"] if p in g["s"]["alive"]]
    if uid in order:
        return order[(order.index(uid) + 1) % len(order)]
    after = g["players"][g["players"].index(uid):] + g["players"]
    return next(p for p in after if p in order)


def names_list(g):
    return "\n".join(f"{i}) {name(p)}" for i, p in enumerate(g["players"], 1))


def finish_multi(g, winners, note=""):
    n = len(g["players"])
    pot = g["stake"] * n
    fee = pot * db["fee_game"] // 100
    prize = pot - fee
    share = prize // len(winners)
    fee += prize - share * len(winners)
    for w in winners:
        db["users"][w]["balance"] += share
    db["fees"] += fee
    db["fee_g"] = db.get("fee_g", 0) + fee
    lines = [LINE, f"🏁 پایان {TITLES[g['type']]}", LINE, f"👥 {n} بازیکن"]
    if note:
        lines.append(note)
    lines.append("🏆 " + ("برنده: " if len(winners) == 1 else "برنده‌ها: ") + "، ".join(name(w) for w in winners))
    lines.append(f"💰 جایزه‌ی هر برنده: {coins(share)} تومان")
    lines.append(LINE)
    stat_add(g, winners, {p: (share if p in winners else 0) - g["stake"] for p in g["players"]})
    for p in g["players"]:
        k = "d" if len(winners) == n else "w" if p in winners else "l"
        db["users"][p][k] = db["users"][p].get(k, 0) + 1
    db["games"].pop(g["code"], None)
    for p in g["players"]:
        pm(p, "\n".join(lines), main_menu(p))
    group_later(g["group"], "\n".join(lines), g["players"])


def start_multi(g):
    g["status"] = "playing"
    g["act"] = time.time()
    s = g["s"] = {"round": 1, "alive": list(g["players"]), "out": []}
    stake = f"\n💰 شرط هر نفر: {coins(g['stake'])} تومان" if g["stake"] else ""
    extra = f"\n🔁 دور: {g['rounds']}" if g["type"] == "dice" else ""
    announce(g, f"{LINE}\n🚀 شروع {TITLES[g['type']]}\n{LINE}\n👥 بازیکن‌ها ({len(g['players'])}):\n"
                f"{names_list(g)}{extra}{stake}\n🔑 کد: {g['code']}\n{LINE}\n{HOW[g['type']]}")
    if g["type"] == "dice":
        s["rolls"] = {p: [] for p in g["players"]}
        tell(g, f"🎲 {g['rounds']} دور دارید.\n«تاس» = همه دورهای مانده یک‌جا\n"
                f"«تاس 7» = ۷ تاس (می‌توانید چند بار بفرستید)", [["تاس"], ["انصراف"]])
    elif g["type"] == "roulette":
        s.update(bullet=random.randint(1, 6), shots=0, spins=0, turn=random.choice(g["players"]))
        tell(g, "🔄 یک گلوله در هفت‌تیر گذاشته شد و خانه‌ها چرخید...")
        rl_prompt(g)
    else:
        s.update(bomb=random.randint(1, 9), opened=[], turn=random.choice(g["players"]))
        bm_prompt(g)


def rl_prompt(g):
    s = g["s"]
    tell(g, f"🔫 نوبت: {name(s['turn'])}\n👥 زنده‌ها: {len(s['alive'])} نفر\n"
            f"🔘 خانه‌های باقی‌مانده: {max(0, 6 - s['shots'])} از ۶")
    pm(s["turn"], "«شلیک»: شلیک می‌شود و نوبت می‌رود\n«چرخاندن»: فقط خانه‌ها می‌چرخند",
       [["شلیک", "🔄 چرخاندن"], ["انصراف"]])


def rl_shoot(g, uid):
    """اگر بازی تمام شود True برمی‌گرداند."""
    s = g["s"]
    nxt = alive_next(g, uid)
    s["shots"] += 1
    if s["shots"] == s["bullet"]:
        s["alive"].remove(uid)
        announce(g, f"{SEP}\n🔫 {name(uid)} ماشه را کشید...\n💥 گلوله خورد و از بازی حذف شد!\n"
                    f"👥 باقی‌مانده: {len(s['alive'])} نفر")
        if len(s["alive"]) == 1:
            finish_multi(g, list(s["alive"]), "🎯 آخرین بازمانده")
            return True
        s["bullet"], s["shots"], s["turn"] = random.randint(1, 6), 0, nxt
        tell(g, "🔄 گلوله‌ی جدید گذاشته شد...")
    else:
        announce(g, f"🔫 {name(uid)} ماشه را کشید...\n😮‍💨 خالی بود! نفس راحتی کشید.")
        s["turn"] = nxt
    return False


def bm_prompt(g):
    s = g["s"]
    free = [n for n in range(1, 10) if n not in s["opened"]]
    board = [["✅" if n in s["opened"] else str(n) for n in range(i, i + 3)] for i in (1, 4, 7)]
    tell(g, "💣 خانه‌ها:\n" + "\n".join(" | ".join(r) for r in board)
         + f"\nنوبت: {name(s['turn'])} | 👥 زنده‌ها: {len(s['alive'])}")
    pm(s["turn"], "شماره یک خانه را انتخاب کنید:",
       [[str(n) for n in free[i:i + 3]] for i in range(0, len(free), 3)] + [["انصراف"]])


def bm_open(g, uid, n):
    """اگر بازی تمام شود True برمی‌گرداند."""
    s = g["s"]
    nxt = alive_next(g, uid)
    if n == s["bomb"]:
        s["alive"].remove(uid)
        announce(g, f"{SEP}\n💣 {name(uid)} خانه {n} را باز کرد...\n💥 بمب بود و حذف شد!\n"
                    f"👥 باقی‌مانده: {len(s['alive'])} نفر")
        if len(s["alive"]) == 1:
            finish_multi(g, list(s["alive"]), "🎯 آخرین بازمانده")
            return True
        s["bomb"], s["opened"], s["turn"] = random.randint(1, 9), [], nxt
        tell(g, "🔄 صفحه‌ی تازه با یک بمب جدید چیده شد...")
    else:
        s["opened"].append(n)
        announce(g, f"💣 {name(uid)} خانه {n} را باز کرد...\n✅ امن بود!")
        s["turn"] = nxt
    return False


def dice_multi_check(g):
    """وقتی همه‌ی بازیکنان فعال تاس‌هایشان را انداختند، برنده‌ها مشخص می‌شوند."""
    s = g["s"]
    act = [p for p in g["players"] if p not in s["out"]]
    if not all(len(s["rolls"][p]) >= g["rounds"] for p in act):
        return False
    tot = {p: sum(s["rolls"][p]) for p in act}
    best = max(tot.values())
    board = "\n".join(f"{name(p)}: {tot[p]}" for p in sorted(act, key=lambda x: -tot[x]))
    finish_multi(g, [p for p in act if tot[p] == best], f"📊 جمع تاس‌ها:\n{board}")
    return True


def multi_drop(g, uid, note):
    """بازیکن (با انصراف یا بی‌حرکتی) از بازی چندنفره بیرون می‌رود."""
    s = g["s"]
    g["act"] = time.time()
    if g["type"] == "dice":
        s["out"].append(uid)
        act = [p for p in g["players"] if p not in s["out"]]
        announce(g, note)
        pm(uid, "از بازی خارج شدید.", main_menu(uid))
        if len(act) == 1:
            finish_multi(g, act, "🎯 بقیه خارج شدند")
        else:
            dice_multi_check(g)
        return
    nxt = alive_next(g, uid) if s["turn"] == uid else s["turn"]
    s["alive"].remove(uid)
    announce(g, note)
    pm(uid, "از بازی خارج شدید.", main_menu(uid))
    if len(s["alive"]) == 1:
        finish_multi(g, list(s["alive"]), "🎯 آخرین بازمانده")
        return
    s["turn"] = nxt
    if g["type"] == "roulette":
        s["bullet"], s["shots"] = random.randint(1, 6), 0
        rl_prompt(g)
    else:
        bm_prompt(g)


def multi_resend(g, uid):
    s, kind = g["s"], g["type"]
    hint, rows = "منتظر حرکت دیگران باشید.", []
    if kind == "dice" and len(s["rolls"][uid]) < g["rounds"]:
        left = g["rounds"] - len(s["rolls"][uid])
        hint, rows = f"{left} دور مانده؛ «تاس» (همه) یا مثلاً «تاس 5».", [["تاس"]]
    elif kind == "roulette" and s["turn"] == uid:
        hint, rows = "«شلیک» یا «چرخاندن»:", [["شلیک", "🔄 چرخاندن"]]
    elif kind == "bomb" and s["turn"] == uid:
        free = [str(n) for n in range(1, 10) if n not in s["opened"]]
        hint, rows = "شماره یک خانه را انتخاب کنید:", [free[i:i + 3] for i in range(0, len(free), 3)]
    pm(uid, f"🎮 شما در بازی {TITLES[kind]} هستید.\n{hint}\nبرای خروج «انصراف» را بزنید.",
       rows + [["انصراف"]])


def multi_move(g, uid, text):
    k = key(text)
    s, kind = g["s"], g["type"]
    if uid not in s["alive"] and kind != "dice" or uid in s["out"]:
        pm(uid, "شما از این بازی بیرون هستید.", main_menu(uid))
    elif "انصراف" in k:
        multi_drop(g, uid, f"🚪 {name(uid)} انصراف داد.")
    elif kind == "dice" and "تاس" in k:
        left = g["rounds"] - len(s["rolls"][uid])
        if left <= 0:
            pm(uid, "همه‌ی تاس‌های شما انداخته شده؛ منتظر بقیه بمانید.")
            return
        m = re.search(r"\d+", k)
        n = min(int(m.group()), left) if m else left
        if n < 1:
            pm(uid, f"تعداد باید از ۱ تا {left} باشد (مثال: تاس 7).")
            return
        batch = [random.randint(1, 6) for _ in range(n)]
        s["rolls"][uid] += batch
        text = dice_text(g, uid, batch)
        gsay(g, text)
        if len(s["rolls"][uid]) < g["rounds"]:
            pm(uid, text + "\n\nادامه: «تاس» (همه) یا «تاس 5» ...", [["تاس"], ["انصراف"]])
        else:
            pm(uid, text)
        dice_multi_check(g)
    elif kind == "roulette" and ("شلیک" in k or "چرخاندن" in k):
        if uid != s["turn"]:
            pm(uid, "الان نوبت شما نیست.")
        elif "چرخاندن" in k:
            s["bullet"], s["shots"] = random.randint(1, 6), 0
            s["spins"] += 1
            announce(g, f"🔄 {name(uid)} خانه‌های هفت‌تیر را چرخاند...")
            pm(uid, "خانه‌ها چرخید و هنوز شلیک نشده.\n«شلیک» یا دوباره «چرخاندن»",
               [["شلیک", "🔄 چرخاندن"], ["انصراف"]])
        elif not rl_shoot(g, uid):
            rl_prompt(g)
    elif kind == "bomb" and k.isdigit():
        n = int(k)
        if uid != s["turn"]:
            pm(uid, "الان نوبت شما نیست.")
        elif n not in range(1, 10) or n in s["opened"]:
            pm(uid, "این خانه قابل انتخاب نیست.")
        elif not bm_open(g, uid, n):
            bm_prompt(g)
    else:
        multi_resend(g, uid)


XO_LINES = [(0, 1, 2), (3, 4, 5), (6, 7, 8), (0, 3, 6), (1, 4, 7), (2, 5, 8), (0, 4, 8), (2, 4, 6)]
XO_NUMS = ["1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣", "9️⃣"]


def xo_winner(board):
    for x, y, z in XO_LINES:
        if board[x] is not None and board[x] == board[y] == board[z]:
            return board[x]
    return None


def xo_board(g):
    a, b = g["players"]
    cells = [("❌" if c == a else "⭕") if c is not None else XO_NUMS[i]
             for i, c in enumerate(g["s"]["board"])]
    return "\n".join(" ".join(cells[i:i + 3]) for i in (0, 3, 6))


def xo_score(board, me, you, turn):
    """نتیجه‌ی بازی کامل از دید me: ۱ برد، ۰ مساوی، -۱ باخت."""
    w = xo_winner(board)
    if w is not None:
        return 1 if w == me else -1
    free = [i for i, c in enumerate(board) if c is None]
    if not free:
        return 0
    best = -2 if turn == me else 2
    for i in free:
        board[i] = turn
        v = xo_score(board, me, you, you if turn == me else me)
        board[i] = None
        best = max(best, v) if turn == me else min(best, v)
    return best


def xo_bot_pick(g):
    s = g["s"]
    board, user = s["board"], g["players"][0]
    free = [i for i, c in enumerate(board) if c is None]

    def wins(who):
        out = []
        for i in free:
            board[i] = who
            if xo_winner(board) == who:
                out.append(i)
            board[i] = None
        return out

    if g.get("fate", "bot") == "bot":  # بازی کامل
        if len(free) == 9:
            return random.choice([0, 2, 4, 6, 8]) + 1
        best, picks = -2, []
        for i in free:
            board[i] = BOT
            v = xo_score(board, BOT, user, user)
            board[i] = None
            if v > best:
                best, picks = v, [i]
            elif v == best:
                picks.append(i)
        return random.choice(picks) + 1
    bad = set(wins(BOT)) | set(wins(user))  # کاربر باید ببرد: ربات نه می‌برد و نه جلوی برد را می‌گیرد
    return random.choice([i for i in free if i not in bad] or free) + 1


def xo_place(g, uid, n):
    """اگر بازی تمام شود True برمی‌گرداند."""
    s = g["s"]
    other = next(p for p in g["players"] if p != uid)
    s["board"][n - 1] = uid
    mark = "❌" if uid == g["players"][0] else "⭕"
    announce(g, f"{SEP}\n⭕ دوز | {name(uid)} ({mark}) خانه {n} را گرفت\n{SEP}\n{xo_board(g)}")
    if xo_winner(s["board"]) == uid:
        finish(g, uid, f"🎯 {name(uid)} سه خانه‌ی هم‌ردیف گرفت!\n{xo_board(g)}")
        return True
    if all(c is not None for c in s["board"]):
        finish(g, None, f"صفحه پر شد.\n{xo_board(g)}")
        return True
    s["turn"] = other
    return False


def xo_turn(g):
    s = g["s"]
    while s["turn"] == BOT:
        if xo_place(g, BOT, xo_bot_pick(g)):
            return
    free = [str(i + 1) for i, c in enumerate(s["board"]) if c is None]
    mark = "❌" if s["turn"] == g["players"][0] else "⭕"
    pm(s["turn"], f"⭕ دوز | نوبت شما ({mark})\n{xo_board(g)}\nشماره‌ی یک خانه را انتخاب کنید:",
       [free[i:i + 3] for i in range(0, len(free), 3)] + [["انصراف"]])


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
    if g.get("multi"):
        s = g["s"]
        if g["type"] == "dice":
            return [p for p in g["players"] if p not in s["out"] and len(s["rolls"][p]) < g["rounds"]]
        return [s["turn"]]
    s, kind = g["s"], g["type"]
    a, b = g["players"]
    if kind == "dice":
        p = [x for x in g["players"] if len(s["rolls"][x]) < g["rounds"]]
    elif kind == "rps":
        p = [x for x in g["players"] if x not in s.get("choices", {})]
    elif kind == "bj":
        p = [x for x in g["players"] if x not in s.get("done", [])]
    elif kind == "gol":
        p = [s["hider"]] if s["hidden"] is None else [b if s["hider"] == a else a]
    elif kind == "hokm":
        p = [s["hakem"]] if s["phase"] == "trump" else [s["turn"]]
    else:  # bomb, roulette, xo
        p = [s["turn"]]
    return [x for x in p if x != BOT]


def resend(g, uid):
    """وضعیت بازی را یادآوری می‌کند و دکمه‌های همان بازی را دوباره می‌فرستد."""
    if g.get("multi"):
        multi_resend(g, uid)
        return
    s, kind = g["s"], g["type"]
    a, b = g["players"]
    wait = (["«منتظر حریف باشید.»"], [])
    hint, rows = "منتظر حرکت حریف باشید.", []
    if kind == "dice" and len(s["rolls"][uid]) < g["rounds"]:
        left = g["rounds"] - len(s["rolls"][uid])
        hint, rows = f"{left} دور مانده؛ «تاس» (همه) یا مثلاً «تاس 5».", [["تاس"]]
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
    elif kind == "xo" and s["turn"] == uid:
        free = [str(i + 1) for i, c in enumerate(s["board"]) if c is None]
        hint, rows = xo_board(g) + "\nشماره‌ی یک خانه را انتخاب کنید:", [free[i:i + 3] for i in range(0, len(free), 3)]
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
    if g.get("multi"):
        multi_move(g, uid, text)
        return
    k = key(text)
    s, kind = g["s"], g["type"]
    a, b = g["players"]
    other = b if uid == a else a
    if "انصراف" in k:
        finish(g, other, f"🚪 {name(uid)} انصراف داد.")
    elif kind == "dice" and "تاس" in k:
        left = g["rounds"] - len(s["rolls"][uid])
        if left <= 0:
            pm(uid, "همه‌ی تاس‌های شما انداخته شده؛ منتظر حریف بمانید.")
            return
        m = re.search(r"\d+", k)
        n = min(int(m.group()), left) if m else left
        if n < 1:
            pm(uid, f"تعداد باید از ۱ تا {left} باشد (مثال: تاس 7).")
            return
        batch = [random.randint(1, 6) for _ in range(n)]
        s["rolls"][uid] += batch
        text = dice_text(g, uid, batch)
        gsay(g, text)
        if len(s["rolls"][uid]) < g["rounds"]:
            pm(uid, text + f"\n\nادامه: «تاس» (همه) یا «تاس 5» ...", [["تاس"], ["انصراف"]])
        else:
            pm(uid, text)
        if BOT in g["players"] and len(s["rolls"][uid]) >= g["rounds"] and not s["rolls"][BOT]:
            dice_bot_fill(g)
        if all(len(s["rolls"][p]) >= g["rounds"] for p in g["players"]):
            s["score"] = {p: sum(s["rolls"][p]) for p in g["players"]}
            finish_by_score(g)
    elif kind == "rps" and any(w in k for w in RPS):
        text = next(w for w in RPS if w in k)
        if uid in s["choices"]:
            pm(uid, "انتخاب شما ثبت شده است.")
            return
        s["choices"][uid] = text
        if other == BOT:
            want = s["plan"][s["round"] - 1]
            s["choices"][BOT] = (text if want == "d" else BEATS[text] if want == "u"
                                 else next(m for m in RPS if BEATS[m] == text))
        if len(s["choices"]) < 2:
            pm(uid, "✅ ثبت شد. منتظر حریف...")
            gsay(g, f"✅ {name(uid)} انتخاب خود را ثبت کرد.")
            return
        ca, cb = s["choices"][a], s["choices"][b]
        winner = None if ca == cb else a if BEATS[ca] == cb else b
        if winner:
            s["score"][winner] += 1
        announce(g, f"{SEP}\n✊ سنگ‌کاغذقیچی | دور {s['round']} از {g['rounds']}\n{SEP}\n"
                    f"{name(a)}: {EMOJI[ca]} {ca}\n{name(b)}: {EMOJI[cb]} {cb}\n{SEP}\n"
                    + (f"🏅 برنده‌ی دور: {name(winner)}" if winner else "🤝 این دور مساوی شد")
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
            gsay(g, f"🌹 {name(uid)} گل را پنهان کرد.")
            if other == BOT:  # اگر کاربر باید ببرد، ربات اشتباه حدس می‌زند
                right = s["plan"][s["round"] - 1] == "b"
                guess(g, BOT, text if right else next(h for h in HANDS if h != text))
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
                gsay(g, f"🃏 {name(uid)} یک کارت دیگر کشید ({len(hand)} کارت دارد).")
                return
            gsay(g, f"🃏 {name(uid)} کارت گرفت و نوبتش تمام شد.")
        else:
            gsay(g, f"✋ {name(uid)} ایستاد و کارت‌هایش را نگه داشت.")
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
    elif kind == "xo" and k.isdigit():
        n = int(k)
        if uid != s["turn"]:
            pm(uid, "الان نوبت شما نیست.")
        elif n not in range(1, 10) or s["board"][n - 1] is not None:
            pm(uid, "این خانه قابل انتخاب نیست.")
        elif not xo_place(g, uid, n):
            xo_turn(g)
    elif kind == "hokm":
        hk_move(g, uid, k)
    elif kind == "roulette" and ("شلیک" in k or "چرخاندن" in k):
        if uid != s["turn"]:
            pm(uid, "الان نوبت شما نیست.")
        elif "چرخاندن" in k:
            s["bullet"], s["shots"] = random.randint(1, 6), 0
            s["spins"] = s.get("spins", 0) + 1  # هر چرخاندن فعالیت حساب شود
            announce(g, f"🔄 {name(uid)} خانه‌های هفت‌تیر را چرخاند...")
            pm(uid, "خانه‌ها چرخید و هنوز شلیک نشده.\n«شلیک» یا دوباره «چرخاندن»",
               [["شلیک", "🔄 چرخاندن"], ["انصراف"]])
        elif not shoot(g, uid):
            roulette_turn(g)
    else:
        print(f"⚠️ متن نامفهوم در بازی {kind}: {text!r}")
        resend(g, uid)


def guess(g, uid, hand):
    s = g["s"]
    if s["hider"] == BOT and uid != BOT and "plan" in s:  # جای گل را بعد از حدس کاربر تعیین می‌کنیم
        user_wins = s["plan"][s["round"] - 1] == "u"
        s["hidden"] = hand if user_wins else next(h for h in HANDS if h != hand)
    winner = uid if hand == s["hidden"] else s["hider"]
    s["score"][winner] += 1
    announce(g, f"{SEP}\n🌹 گل یا پوچ | دور {s['round']} از {g['rounds']}\n{SEP}\n"
                f"{name(uid)} دست «{hand}» را انتخاب کرد.\nگل در دست «{s['hidden']}» بود.\n{SEP}\n"
                f"🏅 برنده‌ی دور: {name(winner)}\n{score_line(g)}")
    next_round(g)


# ---------- رویدادهای فوتبال (پیش‌بینی نتیجه، استخر مشترک) ----------
MAX_GOALS = 30
EV_STATUS = {"open": "🟢 باز", "closed": "🔒 بسته؛ منتظر نتیجه"}
SCORE_RE = re.compile(r"^(\d{1,2})[-:/–−]+(\d{1,2})$")


def parse_score(t):
    m = SCORE_RE.match(t or "")
    if not m:
        return None
    h, a = int(m.group(1)), int(m.group(2))
    return (h, a) if h <= MAX_GOALS and a <= MAX_GOALS else None


def ev_vs(e, h, a):
    return f"{e['home']} {h} - {a} {e['away']}"


def ev_new_id():
    while True:
        i = str(random.randint(1000, 9999))
        if i not in db["events"]:
            return i


def ev_total(e):
    return sum(b["amt"] for b in e["bets"].values())


def ev_left(e):
    if not e.get("close_at"):
        return "با تصمیم مدیر"
    sec = int(e["close_at"] - time.time())
    if sec <= 0:
        return "تمام شد"
    d, rem = divmod(sec, 86400)
    h, rem = divmod(rem, 3600)
    m = rem // 60
    bits = [f"{d} روز" if d else "", f"{h} ساعت" if h else "",
            f"{m} دقیقه" if m or not (d or h) else ""]
    return " و ".join(x for x in bits if x)


def ev_outcome(e, rh, ra):
    """(برنده‌ها، دلیل، نصف) — اگر دلیل باشد پول برمی‌گردد: کامل، یا نصف (وقتی کسی برنده نشده)."""
    bets = e["bets"]
    if not bets:
        return [], "کسی شرط نبسته بود", False
    if len(bets) < 2:
        return [], "فقط یک نفر شرط بسته بود", False
    winners = [u for u, b in bets.items() if b["h"] == rh and b["a"] == ra]
    if not winners:
        return [], "کسی نتیجه‌ی دقیق را نگفت", True
    if len(winners) == len(bets):
        return winners, "همه نتیجه‌ی یکسان گفته بودند", False
    return winners, None, False


def ev_text(e, uid=None):
    lines = [LINE, f"🎯 رویداد {e['id']}", LINE, f"⚽ {e['home']} 🆚 {e['away']}", "",
             f"👥 شرط‌بندها: {len(e['bets'])} نفر", f"💰 مجموع شرط‌ها: {coins(ev_total(e))} تومان"]
    if e["status"] == "open":
        lines.append(f"⏱ بسته شدن شرط‌بندی: {ev_left(e)}")
    else:
        lines.append("🔒 شرط‌بندی بسته است؛ منتظر اعلام نتیجه")
    b = e["bets"].get(uid) if uid else None
    if b:
        lines.append(f"✅ حدس شما: {ev_vs(e, b['h'], b['a'])} | {coins(b['amt'])} تومان")
    return "\n".join(lines)


def ev_cmd(e):
    return f"شرط {e['id']} 2-1 {max(db['min_bet'], 100)}"


def ev_announce(e):
    cmd = ev_cmd(e)
    text = (ev_text(e) + f"\n{LINE}\n🎮 شرط‌بندی فقط در پی‌وی ربات است. این دستور را کپی کنید، "
            f"نتیجه و مبلغ را عوض کنید و در پی‌وی ربات بفرستید:\n{cmd}\n"
            f"(اول گل‌های {e['home']}، بعد گل‌های {e['away']})\n"
            f"💡 هر که نتیجه‌ی دقیق را درست بگوید، کل مبلغ شرط‌ها بین برنده‌ها تقسیم می‌شود.\n{LINE}")
    for gid in db["groups"]:
        send(gid, text, mono=cmd)


def ev_close(e):
    e["status"] = "closed"
    text = f"🔒 شرط‌بندی رویداد {e['id']} بسته شد.\n" + ev_text(e)
    for gid in db["groups"]:
        send(gid, text)


def ev_cancel(e, reason):
    db["events"].pop(e["id"], None)
    text = (f"{LINE}\n❌ رویداد {e['id']} لغو شد\n⚽ {e['home']} 🆚 {e['away']}\n"
            f"علت: {reason}\n💰 همه‌ی شرط‌ها برگشت.\n{LINE}")
    for uid, b in e["bets"].items():
        db["users"][uid]["balance"] += b["amt"]
    for gid in db["groups"]:
        send(gid, text)
    for uid in e["bets"]:
        pm(uid, text)


def ev_settle(e, rh, ra):
    db["events"].pop(e["id"], None)
    bets, total = e["bets"], ev_total(e)
    winners, reason, half = ev_outcome(e, rh, ra)
    lines = [LINE, f"🏁 نتیجه رویداد {e['id']}", LINE, f"⚽ نتیجه‌ی بازی: {ev_vs(e, rh, ra)}"]
    payouts, top = {}, []
    if reason:
        if half:  # کسی برنده نشد: نصف هر شرط برمی‌گردد و نصف دیگر کارمزد است
            payouts = {u: b["amt"] // 2 for u, b in bets.items()}
            kept = total - sum(payouts.values())
            db["fees"] += kept
            db["fee_e"] = db.get("fee_e", 0) + kept
            lines.append(f"🤝 {reason}؛ نصف هر شرط برگشت.")
        else:
            payouts = {u: b["amt"] for u, b in bets.items()}
            lines.append(f"🤝 {reason}؛ همه‌ی شرط‌ها برگشت.")
    else:
        fee = total * db["fee_event"] // 100
        pot = total - fee
        win_total = sum(bets[u]["amt"] for u in winners)
        for u in winners:
            payouts[u] = pot * bets[u]["amt"] // win_total
        kept = fee + pot - sum(payouts.values())  # باقی‌مانده‌ی گردکردن هم به کارمزد می‌رود
        db["fees"] += kept
        db["fee_e"] = db.get("fee_e", 0) + kept
        lines += ["🎯 نتیجه‌ی دقیق را درست گفتند:",
                  f"💰 مجموع شرط‌ها: {coins(total)} تومان"]
        top = sorted(payouts, key=lambda x: -payouts[x])[:10]
        lines += [f"🏆 {name(u)} ({ev_vs(e, bets[u]['h'], bets[u]['a'])}): {coins(payouts[u])} تومان"
                  for u in top]
        if len(payouts) > len(top):
            lines.append(f"و {len(payouts) - len(top)} نفر دیگر")
    lines.append(LINE)
    for uid, amt in payouts.items():
        db["users"][uid]["balance"] += amt
    for gid in db["groups"]:
        send(gid, "\n".join(lines), mentions=top)
    for uid, b in bets.items():
        u = db["users"][uid]
        if reason:
            back = (f"نصف شرط شما ({coins(payouts[uid])} تومان از {coins(b['amt'])}) برگشت." if half
                    else f"شرط شما ({coins(b['amt'])} تومان) برگشت.")
            pm(uid, f"🎯 رویداد {e['id']} ({e['home']} 🆚 {e['away']}): {reason}؛ {back}")
        elif uid in payouts:
            u["w"] = u.get("w", 0) + 1
            pm(uid, f"🎉 برنده شدید!\n⚽ نتیجه: {ev_vs(e, rh, ra)}\n"
                    f"💰 {coins(payouts[uid])} تومان به موجودی‌تان اضافه شد.")
        else:
            u["l"] = u.get("l", 0) + 1
            pm(uid, f"😕 این بار نشد.\n⚽ نتیجه: {ev_vs(e, rh, ra)}\n"
                    f"حدس شما: {ev_vs(e, b['h'], b['a'])}")


def place_bet(uid, code, h, a, amt):
    """(موفق؟، متن پاسخ)"""
    e, u = db["events"].get(code), db["users"].get(uid)
    if not e:
        return False, "❌ رویداد پیدا نشد (یا تمام شده)."
    if not u or not u.get("pm"):
        return False, "اول در پی‌وی ربات یک پیام بفرستید."
    if e["status"] != "open" or (e.get("close_at") and time.time() >= e["close_at"]):
        return False, "🔒 شرط‌بندی این رویداد بسته شده است."
    if h > MAX_GOALS or a > MAX_GOALS:
        return False, f"تعداد گل حداکثر {MAX_GOALS} است."
    if amt <= 0:
        return False, "مبلغ باید بیشتر از صفر باشد."
    if amt < db["min_bet"]:
        return False, f"حداقل شرط {coins(db['min_bet'])} تومان است."
    if uid in e["bets"]:
        return False, "شما روی این رویداد قبلاً شرط بسته‌اید."
    if u["balance"] < amt:
        return False, f"موجودی کافی نیست ({coins(u['balance'])} تومان)."
    u["balance"] -= amt
    e["bets"][uid] = {"h": h, "a": a, "amt": amt}
    return True, (f"✅ شرط شما ثبت شد\n⚽ حدس شما: {ev_vs(e, h, a)}\n"
                  f"💰 {coins(amt)} تومان\n🎯 رویداد {code}")


def events_list(uid):
    """(متن، دستور قابل‌کپی) رویدادهای باز برای نمایش"""
    evs = sorted(db["events"].values(), key=lambda x: x["created"])[:5]
    if not evs:
        return "🎯 فعلاً رویدادی باز نیست.", None
    cmd = ev_cmd(evs[0])
    text = ("\n\n".join(ev_text(e, uid) for e in evs)
            + f"\n{LINE}\n🎮 شرط (در پی‌وی ربات): شرط [کد رویداد] [نتیجه] [مبلغ]\nمثال:\n{cmd}\n{LINE}")
    return text, cmd


BET_USAGE = ("نمونه: شرط 1234 2-1 100\n(کد رویداد، نتیجه، مبلغ)\n"
             "نتیجه: اول گل‌های تیم اول، بعد گل‌های تیم دوم")


def bet_command(uid, parts):
    """پاسخ دستور «شرط ...»: (موفق؟، متن)"""
    sc = amt = None
    if len(parts) == 4 and parts[3].isdecimal():
        sc, amt = parse_score(parts[2]), parts[3]
    elif len(parts) == 5 and all(x.isdecimal() for x in parts[2:]):
        sc, amt = (int(parts[2]), int(parts[3])), parts[4]
        if sc[0] > MAX_GOALS or sc[1] > MAX_GOALS:
            sc = None
    if parts[1:2] and parts[1].isdecimal() and sc:
        return place_bet(uid, parts[1], sc[0], sc[1], int(amt) * UNIT)
    return False, BET_USAGE


# ---------- پیام گروه ----------
CAP_WORDS = {"دو": 2, "سه": 3, "چهار": 4, "2": 2, "3": 3, "4": 4}


def parse_cap(parts):
    """«تاس 100 5 سه نفره» یا «تاس 100 3نفر» -> (3, بقیه‌ی کلمه‌ها)؛ بدون آن: (2, همان کلمه‌ها)."""
    text = " ".join(parts).replace("\u200c", "")
    m = re.search(r"(?:^|\s)(دو|سه|چهار|\d)\s*نفر(?:ه|ی)?(?=\s|$)", text)
    if not m:
        return None, list(parts)
    cap = CAP_WORDS.get(m.group(1), 0)
    return cap, (text[:m.start()] + " " + text[m.end():]).split()


def parse_create(parts):
    """نمونه: تاس 10 5  ->  ('dice', [10, 5])"""
    words = list(parts[1:] if parts and parts[0] == "بساز" else parts)
    nums = []
    while words and words[-1].isdecimal() and len(nums) < 3:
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


def ref_ok(uid):
    """کد معرف فقط برای کسی فعال است که دست‌کم «ref_min» تومان شارژ شده باشد."""
    return db["users"].get(uid, {}).get("charged", 0) >= db["ref_min"]


def ref_text(uid, group=False):
    if not ref_ok(uid):
        return (f"🔒 کد معرف بعد از شارژ حساب فعال می‌شود.\n"
                f"حداقل شارژ: {coins(db['ref_min'])} تومان (مدیر شارژ می‌کند).")
    u = db["users"][uid]
    ensure_code(u)
    lines = [LINE, "🎁 کد معرف شما", LINE, u["code"], "",
             f"👥 دعوت‌شده‌ها: {u.get('refs', 0)} از {db['ref_max']}",
             ] + ([] if group else [f"💰 مجموع پاداش دریافتی: {coins(u.get('ref_earn', 0))} تومان"]) + ["",
             "دوستتان که عضو گروه است این کد را بفرستد (فقط ۶ رقم، یا «معرف 123456»)."]
    if db["ref_inviter"] or db["ref_invitee"]:
        lines.append(f"🎁 پاداش: معرف {coins(db['ref_inviter'])} | مدعو {coins(db['ref_invitee'])} تومان")
    return "\n".join(lines + [LINE])


def try_referral(uid, code, group=None, explicit=False):
    """کد معرف را ثبت می‌کند. اگر پیام کد معرف بود True برمی‌گرداند."""
    owner = next((k for k, x in db["users"].items() if x.get("code") == code), None)

    def reply(text):
        send(group, text) if group else pm(uid, text)

    if not owner:
        if explicit:
            reply("❌ کد معرف نامعتبر است.")
        return explicit
    u = db["users"].get(uid)
    if not u or not u.get("pm"):
        reply("اول در پی‌وی ربات یک پیام بفرستید، بعد کد معرف را وارد کنید.")
    elif not group and not u.get("in_group"):
        reply("کد معرف فقط برای اعضای گروه است؛ اول در گروه پیام بدهید و کد را آنجا بفرستید.")
    elif not ref_ok(owner):
        reply("این کد معرف هنوز فعال نیست.")
    elif db["users"][owner].get("refs", 0) >= db["ref_max"]:
        reply("ظرفیت این کد معرف پر شده است.")
    elif u.get("ref_by"):
        reply("شما قبلاً کد معرف وارد کرده‌اید.")
    elif owner == uid:
        reply("نمی‌توانید کد خودتان را وارد کنید.")
    elif db["users"][owner].get("ref_by") == uid:
        reply("این کاربر قبلاً با کد شما وارد شده است.")
    else:
        o, a, b = db["users"][owner], db["ref_inviter"], db["ref_invitee"]
        u["ref_by"] = owner
        o["refs"] = o.get("refs", 0) + 1
        o["balance"] += a
        o["ref_earn"] = o.get("ref_earn", 0) + a
        u["balance"] += b
        u["ref_earn"] = u.get("ref_earn", 0) + b
        reply(f"✅ کد معرف ثبت شد. معرف شما: {name(owner)}"
              + (f"\n🎁 {coins(b)} تومان به موجودی شما اضافه شد." if b and not group else ""))
        if group and b:
            pm(uid, f"🎁 {coins(b)} تومان به موجودی شما اضافه شد.")
        pm(owner, f"🎁 {name(uid)} با کد معرف شما آمد."
                  + (f" {coins(a)} تومان به موجودی‌تان اضافه شد." if a else ""))
    return True


def shift_times(gap):
    """بعد از قطعی ربات، زمان بازی‌ها عقب می‌رود تا کسی اشتباهی بازنده نشود."""
    for g in db["games"].values():
        g["created"] += gap
        if "act" in g:
            g["act"] += gap


GROUP_CMDS = ["تاس 10000 1", "سنگ 10000 3", "بلک\u200cجک 10000 1", "گل 10000 3",
              "بمب 10000", "رولت 10000 2", "حکم 10000", "دوز 10000"]


def group_help(group):
    c = GROUP_CMDS
    text = "\n".join([
        LINE, "📖 راهنمای بازی در گروه", LINE,
        "🎮 روی دستور بزنید تا کپی شود؛ مبلغ و دور را عوض کنید و بفرستید.", "",
        "🎲 تاس (تا ۳۰ دور)", c[0], "",
        "✊ سنگ‌کاغذقیچی (تا ۵ دور)", c[1], "",
        "🃏 بلک‌جک (تا ۵ دور)", c[2], "",
        "🌹 گل یا پوچ (تا ۵ دور)", c[3], "",
        "💣 بمب (یک دور)", c[4], "",
        "🔫 رولت روسی (عدد آخر = تعداد نفرات، مثلاً ۲)", c[5], "",
        "👑 حکم (هر که زودتر ۷ دست ببرد)", c[6], LINE,
        "🔑 ورود: کد بازی را در همین گروه بفرستید.",
        "❌ لغو: روی پیام بازی ریپلای بزنید و «لغو» بنویسید.",
        "📊 «آمار»، «آمار دیروز»، «آمار کل»: آمار بازی‌های گروه",
        "⏱ بدون حریف تا ۱۰ دقیقه، بازی لغو و مبلغ برمی‌گردد.",
        "👥 چندنفره (فقط تاس، بمب، رولت): تعداد نفرات ۲ تا ۴ را آخر دستور بنویسید.",
        "رولت 100 4  |  بمب 100 3  |  تاس 100 5 4 (شرط، دور، نفرات)",
        "با ورود هر نفر ۴۵ ثانیه صبر می‌کند یا سازنده «شروع» بنویسد.",
        "📩 حرکت‌ها در پی‌وی ربات است و هر حرکت اینجا اعلام می‌شود.",
        "⚽ «رویدادها»: شرط‌بندی فوتبال در پی‌وی",
        "🎁 «کد معرف»: کد دعوت شما"]
        + ([f"💰 حداقل شرط: {coins(db['min_bet'])} تومان"] if db["min_bet"] else []) + [LINE])
    send(group, text, mono=c)


def group_title(group):
    titles = db.setdefault("gtitles", {})
    if group not in titles:
        try:
            titles[group] = api("getChat", {"chat_id": group}).get("chat", {}).get("title") or ""
        except Exception:
            return ""
    return titles[group]


def group_welcome(group, uid):
    u = db["users"].setdefault(uid, {"name": "", "balance": 0, "pm": None, "step": None,
                                     "w": 0, "l": 0, "d": 0})
    ensure_code(u)
    seen = u.setdefault("gw", [])
    if group in seen:
        return
    seen.append(group)
    title = group_title(group)
    where = f"به گروه «{title}»" if title else "به گروه"
    send(group, f"👋 {name(uid)} عزیز، {where} خوش آمدید.\n"
                "برای اطلاعات بیشتر «راهنما» را ارسال کنید.", mentions=[uid])


def charge_cmd(group, uid, parts, reply_to):
    """مدیر روی پیام کاربر ریپلای می‌زند: «افزایش 100» یا «کاهش 50»."""
    if len(parts) != 2 or parts[0] not in ("افزایش", "کاهش") or not parts[1].isdecimal() or int(parts[1]) <= 0:
        return False
    tid = MSG_SENDER.get((group, str(reply_to)))
    t = db["users"].get(tid) if tid else None
    if not tid:
        send(group, "این پیام را نمی‌شناسم؛ روی پیام تازه‌تر ریپلای بزنید.")
    elif tid == uid and not is_owner(uid):
        send(group, "ادمین نمی‌تواند به خودش شارژ کند.")
    elif tid == BOT or not t:
        send(group, "این کاربر هنوز در ربات ثبت‌نام نکرده؛ باید یک بار در پی‌وی ربات /start بزند.")
    else:
        amount = int(parts[1]) * UNIT
        if parts[0] == "افزایش":
            t["balance"] += amount
            tx_add(uid, tid, amount, "group")
            send(group, f"✅ {coins(amount)} تومان به {name(tid)} اضافه شد.", mentions=[tid])
            if t.get("pm"):
                pm(tid, f"💰 {coins(amount)} تومان به حساب شما اضافه شد.")
        else:
            took = min(t["balance"], amount)
            t["balance"] -= took
            tx_add(uid, tid, -took, "group")
            send(group, f"✅ {coins(took)} تومان از {name(tid)} کم شد.", mentions=[tid])
            if t.get("pm"):
                pm(tid, f"💰 {coins(took)} تومان از حساب شما کم شد.")
    return True


def handle_group(group, uid, text, reply_to=None):
    parts = text.split()
    if not parts:
        return
    if is_owner(uid) and (reply_to or forget_word(text)) and learn_cmd(group, uid, text, reply_to):
        return
    if is_owner(uid) and re.match(r"^(?:یادگرفته‌?ها|یاد\s*گرفته‌?ها)$", text):
        send(group, learn_text().replace("حذف: حذف 1", "حذف: حذف یادگرفته 1"))
        return
    if is_owner(uid) and len(parts) == 3 and parts[0] == "حذف" and parts[1] in ("یادگرفته", "یادگرفته‌ها") \
            and parts[2].isdigit():
        keys = list(db["learn"])
        if 1 <= int(parts[2]) <= len(keys):
            del db["learn"][keys[int(parts[2]) - 1]]
            send(group, "✅ حذف شد.")
        else:
            send(group, "شماره‌ی نادرست است.")
        return
    if is_admin(uid) and reply_to and charge_cmd(group, uid, parts, reply_to):
        return
    if parts == ["راهنما"]:
        group_help(group)
        return
    if parts[0] == "آمار" and len(parts) <= 2:
        send(group, stats_text(stats_arg(parts)))
        return
    if parts == ["کد", "معرف"]:
        send(group, ref_text(uid, True), mono=db["users"][uid]["code"] if ref_ok(uid) else None)
        return
    if len(parts) == 1 and parts[0].isdigit() and len(parts[0]) == 6 \
            and try_referral(uid, parts[0], group):
        return
    if len(parts) == 2 and parts[0] == "معرف" and parts[1].isdigit():
        try_referral(uid, parts[1], group, explicit=True)
        return
    if parts[0] == "شرط":
        send(group, "⚽ شرط‌بندی رویدادها فقط در پی‌وی ربات انجام می‌شود؛ همین دستور را آنجا بفرستید.")
        return
    if parts in (["رویدادها"], ["رویداد"]):
        text, cmd = events_list(None)  # حدس شخصی در گروه نمایش داده نمی‌شود
        send(group, text, mono=cmd)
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
        if is_owner(uid):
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
            send(group, f"{name(uid)}، موجودی کافی نیست.")
        elif uid in g["players"]:
            send(group, f"{name(uid)}، شما در این بازی هستید.")
        else:
            u["balance"] -= g["stake"]
            g["players"].append(uid)
            if g.get("multi") and len(g["players"]) < g["max"]:
                g["start_at"] = time.time() + MULTI_WAIT
                send(group, f"✅ {name(uid)} وارد بازی {TITLES[g['type']]} شد.\n"
                            f"👥 {len(g['players'])} از {g['max']} نفر\n"
                            f"⏳ تا {MULTI_WAIT} ثانیه‌ی دیگر شروع می‌شود (سازنده: «شروع»).",
                     mentions=[uid])
            else:
                send(group, f"✅ {name(uid)} وارد بازی {TITLES[g['type']]} شد.", mentions=[uid])
                start(g)
        return
    if parts == ["شروع"]:
        g = next((x for x in db["games"].values() if x["group"] == group and x.get("multi")
                  and x["status"] == "waiting" and x["players"][0] == uid), None)
        if g and len(g["players"]) >= 2:
            start(g)
        elif g:
            send(group, "برای شروع حداقل دو نفر لازم است.")
        return
    cap, parts = parse_cap(parts)
    parsed = parse_create(parts)
    if not parsed:
        if parts[0] == "بساز":
            send(group, "نمونه: تاس 10 5\n(بازی، مبلغ، تعداد دور)")
        else:
            chat_reply(group, uid, text, True)
        return
    kind, nums = parsed
    u = db["users"].get(uid)
    # عدد دوم: برای تاس تعداد دور؛ برای رولت و بمب تعداد نفرات. عدد سوم (فقط تاس): تعداد نفرات
    extra = None
    if kind in ("roulette", "bomb"):
        rounds, extra = 1, (nums[1] if len(nums) > 1 else None)
        if len(nums) > 2:
            extra = -1
    elif kind == "dice":
        rounds = nums[1] if len(nums) > 1 else 1
        extra = nums[2] if len(nums) > 2 else None
    else:
        rounds = 1 if kind in ("hokm", "xo") else (nums[1] if len(nums) > 1 else 1)
        if kind not in ("hokm", "xo") and len(nums) > 2:
            extra = -1
    cap = cap or (2 if extra is None else extra)
    if not 2 <= cap <= MULTI_MAX or (cap > 2 and kind not in MULTI):
        send(group, f"تعداد نفرات از ۲ تا {MULTI_MAX} است و فقط تاس، بمب و رولت بیش از دو نفر می‌شوند.\n"
                    "نمونه: رولت 100 4\nتاس 100 5 4 (شرط، دور، نفرات)")
        return
    stake = nums[0] * UNIT
    if not u or not u.get("pm"):
        send(group, "اول در پی‌وی ربات یک پیام بفرستید.")
    elif stake <= 0 or not 1 <= rounds <= MAX_ROUNDS[kind]:
        send(group, f"مبلغ باید بیشتر از صفر و دور از 1 تا {MAX_ROUNDS[kind]} باشد.")
    elif stake < db["min_bet"]:
        send(group, f"حداقل شرط {coins(db['min_bet'])} تومان است.")
    elif active_game(uid):
        send(group, f"{name(uid)}، شما یک بازی فعال دارید.")
    elif u["balance"] < stake:
        send(group, f"{name(uid)}، موجودی کافی نیست.")
    else:
        u["balance"] -= stake
        g = new_game(kind, uid, stake, rounds, group)
        g["max"] = cap
        if cap > 2:
            g["multi"] = True
        who = f"👥 ظرفیت: {cap} نفر\n" if cap > 2 else ""
        rd = "" if kind == "bomb" or (kind == "roulette" and cap > 2) else f"🔁 تعداد دور: {rounds}\n"
        g["msg_id"] = send(
            group, f"{LINE}\n🎮 بازی جدید\n{LINE}\n{TITLES[kind]}\n"
                   f"👤 سازنده: {name(uid)}\n💰 شرط هر نفر: {coins(stake)} تومان\n"
                   f"{who}{rd}{LINE}\n🔑 کد بازی:\n{g['code']}\n\n"
                   f"👆 روی کد بزنید تا کپی شود و برای ورود در گروه بفرستید\n"
                   f"⏱ مهلت ورود: ۱۰ دقیقه\n❌ لغو: روی همین پیام ریپلای بزنید و بنویسید «لغو»",
            mono=g["code"], mentions=[uid])


# ---------- پیام پی‌وی ----------
def admins_text():
    lines = [f"{n}) {name(m)} | {m}" for n, m in enumerate(db["admins"], 1)] or ["هنوز ادمینی اضافه نشده."]
    return (f"{LINE}\n👮 ادمین‌ها\n{LINE}\n" + "\n".join(lines) + f"\n{LINE}\n"
            "افزودن: شناسه‌ی کاربر را بفرستید\n(او در پی‌وی ربات بنویسد «آیدی من» تا شناسه‌اش را بگیرد)\n"
            "حذف: حذف 1")


def learn_text():
    items = list(db["learn"].items())
    if not items:
        return ("🧠 هنوز چیزی یاد نگرفته‌ام.\n\nدر گروه یک پیام بنویس، روی آن ریپلای بزن و بنویس:\n"
                "یاد بگیر بگو (جواب)")
    lines = [f"{i}) «{v['t']}» ← " + " | ".join(v["a"]) for i, (k, v) in enumerate(items[:40], 1)]
    return (f"{LINE}\n🧠 یادگرفته‌ها ({len(items)})\n{LINE}\n" + "\n".join(lines) + f"\n{LINE}\nحذف: حذف 1")


def tx_add(by, to, amount, via):
    """تراکنش دستی مدیر: amount مثبت = افزایش، منفی = کاهش (همان مقداری که واقعاً اعمال شد)."""
    if not amount:
        return
    if amount > 0 and to in db["users"]:  # مجموع شارژ کاربر (شرط فعال شدن کد معرف)
        db["users"][to]["charged"] = db["users"][to].get("charged", 0) + amount
    now = time.time() + 12600
    db.setdefault("tx", []).append({"t": now, "by": by, "to": to, "a": amount, "via": via})
    del db["tx"][:-500]
    row = db.setdefault("txsum", {}).setdefault(by, {"in": 0, "out": 0, "n": 0})
    row["in" if amount > 0 else "out"] += abs(amount)
    row["n"] += 1


def tx_text():
    sums = db.get("txsum", {})
    if not sums:
        return f"{LINE}\n📜 تراکنش‌ها\n{LINE}\nهنوز تراکنشی ثبت نشده است."
    out = [LINE, "📜 تراکنش‌ها", LINE, "👤 خلاصه‌ی هر مدیر:"]
    for p, r_ in sorted(sums.items(), key=lambda x: -(x[1]["in"] + x[1]["out"])):
        tag = "👑 " if p == ADMIN_ID else ""
        out.append(f"{tag}{name(p)}\n   ➕ افزایش: {coins(r_['in'])} تومان | ➖ کاهش: {coins(r_['out'])} تومان | {r_['n']} بار")
    out += ["", "🕘 آخرین تراکنش‌ها:"]
    for t in reversed(db["tx"][-15:]):
        day = time.strftime("%Y-%m-%d", time.gmtime(t["t"]))
        clock = time.strftime("%H:%M", time.gmtime(t["t"]))
        sign = "➕" if t["a"] > 0 else "➖"
        out.append(f"{jalali_text(day)} {clock} | {name(t['by'])} {sign} {coins(abs(t['a']))} ← {name(t['to'])}")
    return "\n".join(out + [LINE])


def profit_text():
    fg, fe = db.get("fee_g", 0), db.get("fee_e", 0)
    house = db.get("house", 0)
    return (f"{LINE}\n📈 سود\n{LINE}\n"
            f"🎮 کارمزد بازی‌های دونفره: {coins(fg)} تومان\n"
            f"⚽ کارمزد رویدادها: {coins(fe)} تومان\n"
            f"🤖 سود بازی با ربات: {coins(house)} تومان\n{LINE}\n"
            f"💰 مجموع سود از ابتدا: {coins(fg + fe + house)} تومان\n"
            f"📤 برداشت ثبت‌شده: {coins(db.get('fee_taken', 0))} تومان\n{LINE}")


def bot_cfg_text():
    return (f"{LINE}\n🤖 تنظیم بازی با ربات\n{LINE}\n"
            f"🎯 شانس برد کاربر: {db['user_win']}٪\n"
            f"✖️ ضریب جایزه‌ی برد: {db['bot_mult'] / 100:g}\n"
            f"💼 سود/زیان ربات از این بازی‌ها: {coins(db['house'])} تومان\n{LINE}\n"
            "تغییر:\nشانس 20\nضریب 2")


def user_list():
    return [(i, uid) for i, uid in enumerate(db["users"], 1)]


ADMIN_TEXTS = {"⚙️ مدیریت", "🤖 تنظیم بازی با ربات", "📈 سود", "👮 ادمین‌ها", "🧠 یادگرفته‌ها", "📜 تراکنش‌ها", "➕ افزایش موجودی", "➖ کاهش موجودی", "👥 لیست کاربران", "🔄 ریست کل",
               "💰 حداقل شرط", "🎁 پاداش کد معرف", "🎯 رویداد جدید", "📋 مدیریت رویدادها",
               "💰 کارمزد"}
ADMIN_STEPS = {"add", "sub", "reset", "minbet", "refbonus", "fee", "botcfg", "adms", "lrn",
               "ev_teams", "ev_time", "ev_cmd", "ev_confirm"}


def fee_text():
    return (f"{LINE}\n💰 کارمزد\n{LINE}\n"
            f"📊 درصد کارمزد بازی‌ها: {db['fee_game']}٪ | رویدادها: {db['fee_event']}٪\n"
            f"موجود (ثبت‌نشده): {coins(db['fees'])} تومان\n"
            f"از بازی‌ها: {coins(db.get('fee_g', 0))} | از رویدادها: {coins(db.get('fee_e', 0))} "
            f"(مجموع از ابتدا)\n"
            f"ثبت‌شده تاکنون: {coins(db.get('fee_taken', 0))} تومان\n{LINE}\n"
            "تغییر درصد (۰ تا ۵۰):\nبازی 2\nرویداد 5\n"
            "ثبت برداشت از موجود:\nثبت 5000")


def admin(uid, text):
    u = db["users"][uid]
    AM = adm_menu(uid)
    if uid != ADMIN_ID and not (text in SUB_TEXTS or u.get("step") in SUB_STEPS):
        u["step"] = None
        return False  # ادمین فرعی فقط موجودی و یادگیری را می‌بیند
    if u.get("step") in ("ev_time", "ev_confirm") and not u.get("tmp") \
            and text not in ADMIN_TEXTS:
        u["step"] = None
        pm(uid, "⚠️ این مرحله منقضی شده؛ دوباره از منو شروع کنید.", AM)
        return True
    if text == "⚙️ مدیریت":
        u["step"] = None
        pm(uid, "⚙️ مدیریت", AM)
    elif text in ("➕ افزایش موجودی", "➖ کاهش موجودی", "👥 لیست کاربران"):
        lines = [f"{i}) {name(x)} | 🆔 {ensure_code(db['users'][x]) or db['users'][x]['code']}"
                 f" | {coins(db['users'][x]['balance'])} تومان" for i, x in user_list()]
        for i in range(0, len(lines), 40):
            pm(uid, "👥 کاربران\n" + "\n".join(lines[i:i + 40]))
        if text != "👥 لیست کاربران":
            u["step"] = "add" if text.startswith("➕") else "sub"
            pm(uid, "شماره یا کد کاربر و مبلغ را بفرستید.\nنمونه: 2 50  یا  482915 50")
    elif text == "💰 حداقل شرط":
        u["step"] = "minbet"
        cur = f"{coins(db['min_bet'])} تومان" if db["min_bet"] else "بدون حداقل"
        pm(uid, f"💰 حداقل شرط فعلی: {cur}\nمقدار جدید را به تومان بفرستید (0 = بدون حداقل).")
    elif text == "🎁 پاداش کد معرف":
        u["step"] = "refbonus"
        pm(uid, f"🎁 پاداش فعلی:\n👤 معرف: {coins(db['ref_inviter'])} تومان\n"
                f"🙋 مدعو: {coins(db['ref_invitee'])} تومان\n"
                "دو عدد بفرستید: اول مبلغ معرف، بعد مبلغ مدعو.\nنمونه: 500 300  (0 = بدون پاداش)")
    elif u["step"] == "minbet":
        u["step"] = None
        if text.isdigit():
            db["min_bet"] = int(text) * UNIT
            cur = f"{coins(db['min_bet'])} تومان" if db["min_bet"] else "بدون حداقل"
            pm(uid, f"✅ حداقل شرط: {cur}", AM)
        else:
            pm(uid, "ورودی نادرست بود. دوباره از منو انتخاب کنید.", AM)
    elif u["step"] == "refbonus":
        u["step"] = None
        parts = text.split()
        if len(parts) == 2 and all(p.isdigit() for p in parts):
            db["ref_inviter"], db["ref_invitee"] = int(parts[0]) * UNIT, int(parts[1]) * UNIT
            pm(uid, f"✅ پاداش کد معرف:\n👤 معرف: {coins(db['ref_inviter'])} تومان\n"
                    f"🙋 مدعو: {coins(db['ref_invitee'])} تومان", AM)
        else:
            pm(uid, "ورودی نادرست بود. دوباره از منو انتخاب کنید.", AM)
    elif text == "🤖 تنظیم بازی با ربات":
        u["step"] = "botcfg"
        pm(uid, bot_cfg_text(), [["🔙 بازگشت"]])
    elif u["step"] == "botcfg":
        parts = text.split()
        try:
            val = float(parts[1]) if len(parts) == 2 else None
        except ValueError:
            val = None
        u["step"] = None
        if val is None:
            pm(uid, "ورودی نادرست بود. نمونه: شانس 20", AM)
        elif parts[0] == "شانس" and 0 <= val <= 100:
            db["user_win"] = int(val)
            pm(uid, "✅ ثبت شد.\n\n" + bot_cfg_text(), AM)
        elif parts[0] == "ضریب" and 1 <= val <= 20:
            db["bot_mult"] = int(round(val * 100))
            pm(uid, "✅ ثبت شد.\n\n" + bot_cfg_text(), AM)
        else:
            pm(uid, "ورودی نادرست بود. نمونه: شانس 20 | ضریب 2", AM)
    elif (text == "👮 ادمین‌ها" or u["step"] == "adms") and uid != ADMIN_ID:
        u["step"] = None
        pm(uid, "این بخش فقط برای مدیر اصلی است.", AM)
    elif text == "👮 ادمین‌ها":
        u["step"] = "adms"
        pm(uid, admins_text(), [["🔙 بازگشت"]])
    elif u["step"] == "adms":
        parts = text.split()
        if len(parts) == 2 and parts[0] == "حذف" and parts[1].isdigit() \
                and 1 <= int(parts[1]) <= len(db["admins"]):
            m = db["admins"].pop(int(parts[1]) - 1)
            if db["users"].get(m, {}).get("pm"):
                db["users"][m]["step"] = None
                pm(m, "شما دیگر ادمین نیستید.", main_menu(m))
            pm(uid, "✅ ادمین حذف شد.\n\n" + admins_text(), [["🔙 بازگشت"]])
        elif len(parts) == 1 and parts[0].isalnum() and parts[0].isascii() and len(parts[0]) >= 10:
            new = parts[0]
            if new == ADMIN_ID or new in db["admins"]:
                pm(uid, "این شناسه از قبل ادمین است.", [["🔙 بازگشت"]])
            else:
                db["admins"].append(new)
                note = ""
                if db["users"].get(new, {}).get("pm"):
                    pm(new, "✅ شما ادمین شدید.", main_menu(new))
                else:
                    note = "\n(هنوز در پی‌وی ربات پیام نداده؛ باید /start بزند.)"
                pm(uid, "✅ ادمین اضافه شد." + note + "\n\n" + admins_text(), [["🔙 بازگشت"]])
        else:
            pm(uid, "شناسه یا دستور نادرست است.\n\n" + admins_text(), [["🔙 بازگشت"]])
    elif text == "📜 تراکنش‌ها":
        u["step"] = None
        pm(uid, tx_text(), AM)
    elif text == "🧠 یادگرفته‌ها":
        u["step"] = "lrn"
        pm(uid, learn_text(), [["🔙 بازگشت"]])
    elif u["step"] == "lrn":
        parts = text.split()
        keys = list(db["learn"])
        if len(parts) == 2 and parts[0] == "حذف" and parts[1].isdigit() and 1 <= int(parts[1]) <= len(keys):
            del db["learn"][keys[int(parts[1]) - 1]]
            pm(uid, "✅ حذف شد.\n\n" + learn_text(), [["🔙 بازگشت"]])
        else:
            pm(uid, "برای حذف بنویسید: حذف 1\n\n" + learn_text(), [["🔙 بازگشت"]])
    elif text == "📈 سود":
        u["step"] = None
        pm(uid, profit_text(), AM)
    elif text == "💰 کارمزد":
        u["step"] = "fee"
        pm(uid, fee_text())
    elif u["step"] == "fee":
        u["step"] = None
        parts = text.split()
        if len(parts) == 2 and parts[0] in ("بازی", "رویداد") and parts[1].isdecimal() \
                and int(parts[1]) <= 50:
            key_ = "fee_game" if parts[0] == "بازی" else "fee_event"
            db[key_] = int(parts[1])
            pm(uid, f"✅ کارمزد {parts[0]}‌ها: {db[key_]}٪\n\n" + fee_text(), AM)
        elif len(parts) == 2 and parts[0] == "ثبت" and parts[1].isdecimal() \
                and 0 < int(parts[1]) <= db["fees"]:
            n = int(parts[1])
            db["fees"] -= n
            db["fee_taken"] = db.get("fee_taken", 0) + n
            pm(uid, f"✅ برداشت {coins(n)} تومان ثبت شد.\n\n" + fee_text(), AM)
        else:
            pm(uid, "ورودی نادرست بود. نمونه: «بازی 2» یا «رویداد 5» (۰ تا ۵۰) یا «ثبت 5000».",
               AM)
    elif text == "🎯 رویداد جدید":
        u["step"], u["tmp"] = "ev_teams", None
        pm(uid, "⚽ رویداد جدید\nنام دو تیم را با «|» از هم جدا کنید.\nنمونه: بارسلونا | رئال")
    elif text == "📋 مدیریت رویدادها":
        evs = sorted(db["events"].values(), key=lambda x: x["created"])
        if not evs:
            u["step"] = None
            pm(uid, "رویداد فعالی نیست.", AM)
        else:
            for e in evs:
                pm(uid, ev_text(e) + f"\nوضعیت: {EV_STATUS[e['status']]}")
            u["step"] = "ev_cmd"
            pm(uid, "دستورها (کد رویداد را بنویسید):\nبستن 1234\n"
                    "نتیجه 1234 3-1   (اول گل‌های تیم اول، بعد تیم دوم)\n"
                    "لغو 1234   (برگشت همه‌ی شرط‌ها)", [["🔙 بازگشت"]])
    elif u["step"] == "ev_teams":
        teams = [x.strip() for x in text.replace("،", "|").split("|") if x.strip()]
        if len(teams) != 2 or any(len(x) > 30 for x in teams) or teams[0] == teams[1]:
            pm(uid, "دو تیم متفاوت (هر کدام تا ۳۰ نویسه) بفرستید و با | جدا کنید.\nنمونه: بارسلونا | رئال")
            return True
        u["tmp"], u["step"] = {"home": teams[0], "away": teams[1]}, "ev_time"
        pm(uid, "چند دقیقه‌ی دیگر شرط‌بندی بسته شود؟\nنمونه: 120 (دو ساعت)\n"
                "0 = خودم دستی با «بستن» می‌بندم.")
    elif u["step"] == "ev_time":
        if not text.isdecimal() or int(text) > 60 * 24 * 60:
            pm(uid, "یک عدد صحیح (دقیقه) بفرستید؛ حداکثر ۸۶۴۰۰.")
            return True
        mins, t = int(text), u["tmp"]
        e = {"id": ev_new_id(), "home": t["home"], "away": t["away"], "status": "open",
             "created": time.time(), "close_at": time.time() + mins * 60 if mins else None,
             "bets": {}}
        db["events"][e["id"]] = e
        u["step"], u["tmp"] = None, None
        ev_announce(e)
        note = "" if db["groups"] else ("\n⚠️ هنوز گروهی ثبت نشده؛ یک پیام در گروه بفرستید "
                                        "تا اعلام‌ها آنجا برود.")
        pm(uid, f"✅ رویداد ساخته شد و در گروه اعلام شد.\n🔑 کد: {e['id']}{note}", AM)
    elif u["step"] == "ev_cmd":
        parts = text.split()
        e = db["events"].get(parts[1]) if len(parts) >= 2 else None
        u["step"] = None
        if not e:
            pm(uid, "❌ رویداد پیدا نشد. دوباره از منو شروع کنید.", AM)
        elif parts[0] == "بستن" and len(parts) == 2:
            if e["status"] == "open":
                ev_close(e)
                pm(uid, f"🔒 شرط‌بندی رویداد {e['id']} بسته شد.", AM)
            else:
                pm(uid, "این رویداد از قبل بسته است.", AM)
        elif parts[0] == "نتیجه" and len(parts) == 3 and parse_score(parts[2]):
            rh, ra = parse_score(parts[2])
            winners, reason, half = ev_outcome(e, rh, ra)
            u["tmp"], u["step"] = {"id": e["id"], "res": [rh, ra]}, "ev_confirm"
            info = ((f"⚠️ {reason}؛ نصف هر شرط برمی‌گردد و نصف دیگر کارمزد می‌شود." if half
                     else f"⚠️ شرط‌ها کامل برگشت داده می‌شود ({reason}).") if reason else
                    f"🎯 برنده‌ها (نتیجه‌ی دقیق): {len(winners)} نفر")
            pm(uid, f"🏁 رویداد {e['id']}\n⚽ نتیجه‌ی بازی: {ev_vs(e, rh, ra)}\n"
                    f"👥 شرط‌بندها: {len(e['bets'])} | 💰 مجموع: {coins(ev_total(e))} تومان\n{info}\n"
                    "برای تأیید بنویسید: تایید\n(هر متن دیگر = انصراف)")
        elif parts[0] == "لغو" and len(parts) == 2:
            u["tmp"], u["step"] = {"id": e["id"], "res": None}, "ev_confirm"
            pm(uid, f"❌ لغو رویداد {e['id']} و برگشت همه‌ی شرط‌ها.\nبرای تأیید بنویسید: تایید")
        else:
            pm(uid, "دستور نادرست بود. دوباره از منو شروع کنید.", AM)
    elif u["step"] == "ev_confirm":
        t, u["tmp"], u["step"] = u["tmp"], None, None
        e = db["events"].get(t["id"])
        if text not in ("تایید", "تأیید") or not e:
            pm(uid, "انصراف شد.", AM)
        elif t["res"] is None:
            ev_cancel(e, "توسط مدیر")
            pm(uid, "✅ رویداد لغو شد و شرط‌ها برگشت.", AM)
        else:
            ev_settle(e, *t["res"])
            pm(uid, "✅ نتیجه اعلام شد و جایزه‌ها پخش شد.", AM)
    elif text == "🔄 ریست کل":
        u["step"] = "reset"
        pm(uid, "⚠️ ریست کل:\nموجودی، برد، باخت و مساوی همه صفر می‌شود و بازی‌های فعال "
                "لغو می‌شوند (شرط‌ها پیش از صفر شدن برمی‌گردند).\nبرای تأیید بنویسید: تایید")
    elif u["step"] == "reset":
        u["step"] = None
        if text not in ("تایید", "تأیید"):
            pm(uid, "ریست کل انجام نشد.", AM)
            return True
        for g in list(db["games"].values()):
            cancel(g, "ریست کل")
        for e in list(db["events"].values()):
            ev_cancel(e, "ریست کل")
        for x in db["users"].values():
            x["balance"] = x["w"] = x["l"] = x["d"] = 0
        db["fees"] = db["fee_g"] = db["fee_e"] = db["fee_taken"] = 0
        db["stats"] = {}
        pm(uid, "✅ ریست کل انجام شد: موجودی و آمار همه صفر شد.", AM)
    elif u["step"] in ("add", "sub"):
        parts = text.split()
        ids = {str(i): x for i, x in user_list()}
        ids.update({x.get("code"): k for k, x in db["users"].items()})
        if len(parts) != 2 or not all(p.isdecimal() for p in parts) \
                or parts[0] not in ids or int(parts[1]) <= 0:
            u["step"] = None
            pm(uid, "ورودی نادرست بود. دوباره از منو انتخاب کنید.", AM)
            return True
        tid = ids[parts[0]]
        target = db["users"][tid]
        amount = int(parts[1]) * UNIT
        if u["step"] == "add":
            target["balance"] += amount
            tx_add(uid, tid, amount, "panel")
        else:
            took = min(target["balance"], amount)
            target["balance"] -= took
            tx_add(uid, tid, -took, "panel")
        u["step"] = None
        pm(uid, f"✅ موجودی {target['name'] or 'کاربر'}: {coins(target['balance'])} تومان",
           AM)
    else:
        return False
    return True


def bet_prompt(kind):
    mx = MAX_ROUNDS[kind]
    if mx == 1:
        return f"{TITLES[kind]} با ربات\n💰 مبلغ شرط را بفرستید.\nنمونه: 100"
    return (f"{TITLES[kind]} با ربات\n💰 مبلغ شرط و (اختیاری) تعداد دور را بفرستید.\n"
            f"نمونه: 100 {min(5, mx)}\n🔁 دور: از 1 تا {mx} (اگر ننویسید {BOT_ROUNDS[kind]} دور)")


def bet_rows(uid):
    bal, m = db["users"][uid]["balance"], max(1, db["min_bet"])
    opts = [str(x) for x in dict.fromkeys([m, m * 5, m * 10, m * 50]) if x <= bal]
    return ([opts] if opts else []) + [["🔙 بازگشت"]]


def handle_private(chat_id, uid, text):
    if text == "آیدی من":  # مدیر پیش از هر چیز به شناسه‌اش نیاز دارد
        send(chat_id, f"شناسه شما:\n{uid}")
        return
    new = not (db["users"].get(uid) or {}).get("pm")  # کاربری که فقط در گروه دیده شده هم تازه است
    u = register(uid, chat_id)
    if new or text in ("/start", "شروع"):  # خوش‌آمدگویی اولین پیام ربات است
        u["step"] = None
        pm(uid, welcome_text(uid), main_menu(uid), mono=u["code"])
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
    if text in ("🎁 کد معرف", "کد معرف"):
        pm(uid, ref_text(uid), mono=u["code"] if ref_ok(uid) else None)
        return
    if is_owner(uid) and forget_word(text):  # «فراموش کن سلام» در پی‌وی
        word = forget_word(text)
        gone = db.get("learn", {}).pop(norm_key(word), None) is not None
        pm(uid, f"🗑 «{word}» فراموش شد." if gone else "این کلمه را یاد نگرفته بودم.", main_menu(uid))
        return
    if is_owner(uid) and text.split()[:2] == ["فاصله", "تگ"]:
        n = text.split()[-1]
        if len(text.split()) == 3 and n.isdigit() and 1 <= int(n) <= 1440:
            db["tag_gap"] = int(n) * 60
            send(chat_id, f"✅ فاصله‌ی تگ همگانی: {n} دقیقه", main_menu(uid))
        else:
            send(chat_id, "مثال: فاصله تگ 10 (به دقیقه)", main_menu(uid))
        return
    if is_admin(uid) and (text in ADMIN_TEXTS or u.get("step") in ADMIN_STEPS):
        if admin(uid, text):  # مدیر حتی وسط بازی به پنل مدیریت دسترسی دارد
            return
    if (u.get("step") or "").startswith("botbet:") and text != "🎮 بازی با ربات" \
            and text not in [t for t in TITLES.values()] + [t.replace("🃏", "🂡") for t in TITLES.values()]:
        kind = u["step"].split(":", 1)[1]
        if active_game(uid):
            u["step"] = None
        else:
            parts = text.split()
            mx = MAX_ROUNDS[kind]
            if not parts or len(parts) > 2 or not all(x.isdigit() for x in parts) or int(parts[0]) <= 0:
                pm(uid, bet_prompt(kind), bet_rows(uid))
                return
            rounds = int(parts[1]) if len(parts) == 2 else BOT_ROUNDS[kind]
            if len(parts) == 2 and mx == 1:
                rounds = 1
            if not 1 <= rounds <= mx:
                pm(uid, f"تعداد دور باید از 1 تا {mx} باشد.", bet_rows(uid))
                return
            stake = int(parts[0]) * UNIT
            if stake < db["min_bet"]:
                pm(uid, f"حداقل شرط {coins(db['min_bet'])} تومان است.", bet_rows(uid))
            elif stake > u["balance"]:
                pm(uid, "موجودی کافی نیست.", bet_rows(uid))
            else:
                u["step"] = None
                u["balance"] -= stake
                g = new_game(kind, uid, stake, rounds, None)
                g["players"].append(BOT)
                g["fate"] = "user" if random.random() * 100 < db["user_win"] else "bot"
                start(g)
            return
    if text.isdigit() and len(text) == 6 and try_referral(uid, text):
        return
    if text.startswith("معرف ") and text[5:].strip().isdigit():
        try_referral(uid, text[5:].strip(), explicit=True)
        return
    if key(text) in ("رویدادها", "رویداد"):
        txt, cmd = events_list(uid)
        pm(uid, txt, mono=cmd)
        return
    if text.split()[:1] == ["شرط"]:
        pm(uid, bet_command(uid, text.split())[1])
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
    if is_admin(uid) and admin(uid, text):
        return
    if text == "🎮 بازی با ربات":
        pm(uid, "یک بازی انتخاب کنید:", BOT_MENU)
        return
    for kind, title in TITLES.items():
        if text in (title, title.replace("🃏", "🂡")):
            u["step"] = "botbet:" + kind
            pm(uid, bet_prompt(kind), bet_rows(uid))
            return
    if not chat_reply(chat_id, uid, text, False):
        pm(uid, "از منو انتخاب کنید.", main_menu(uid))


# ---------- حلقه اصلی ----------

# ---------- تگ همگانی ----------
TAG_BATCH = 5  # تعداد منشن در هر پیام
TAG_MEMBERS_MAX = 400


def tag_say(chat_id, text, mentions):
    """پیام با منشن؛ mentions = [(uid, نام)]. اگر منشن خطا داد، ساده می‌فرستد."""
    parts, cur = [], 0
    for uid, nm in mentions:
        pos = text.find(nm, cur)
        if pos >= 0:
            parts.append({"type": "MentionText", "from_index": utf16(text[:pos]),
                          "length": utf16(nm), "mention_text_user_id": uid})
            cur = pos + len(nm)
    variants = [{"chat_id": chat_id, "text": text}]
    if parts:
        variants.insert(0, {"chat_id": chat_id, "text": text, "metadata": {"meta_data_parts": parts}})
    for d in variants:
        for attempt in range(4):
            try:
                return api("sendMessage", d)
            except RateLimit:
                time.sleep(1.5 * (attempt + 1))
            except AccessDenied:
                note_denied(chat_id)
                return None
            except Exception as e:
                print("خطای ارسال:", safe_error(e))
                break
    return None


def tag_name(uid):
    n = (db["users"].get(uid) or {}).get("name") or db["tagnames"].get(uid)
    if n:
        return n
    n = "کاربر"
    try:
        c = api("getChat", {"chat_id": uid}).get("chat", {})
        n = f"{c.get('first_name') or ''} {c.get('last_name') or ''}".strip() or n
    except Exception:
        pass
    db["tagnames"][uid] = n
    if len(db["tagnames"]) > 3000:
        for k in list(db["tagnames"])[:500]:
            db["tagnames"].pop(k, None)
    return n


def tag_seen(group, uid):
    m = db["tagm"].setdefault(group, {})
    if len(m) >= TAG_MEMBERS_MAX and uid not in m:
        m.pop(min(m, key=m.get), None)
    m[uid] = time.time()


def tag_all(group, text):
    left = db["tag_t"].get(group, 0) + db["tag_gap"] - time.time()
    if left > 0:
        send(group, f"تگ همگانی را به‌تازگی زده‌اند؛ {max(1, int(left // 60) + 1)} دقیقه‌ی دیگر دوباره امکان دارد.")
        return
    m = db["tagm"].get(group) or {}
    ids = [u for u, _ in sorted(m.items(), key=lambda x: -x[1])]
    if not ids:
        send(group, "هنوز عضوی ندیده‌ام. ربات فقط کسانی را تگ می‌کند که بعد از آمدن ربات پیام داده‌اند.")
        return
    db["tag_t"][group] = time.time()
    head = text.strip() or "همه بیایند گپ!"
    for i in range(0, len(ids), TAG_BATCH):
        names = [(u, tag_name(u)) for u in ids[i:i + TAG_BATCH]]
        body = "\n".join(f"▫️ {n}" for _, n in names)
        tag_say(group, (f"{head}\n" if i == 0 else "") + body, names)


def handle_update(update):
    if update.get("type") != "NewMessage":
        return
    msg = update.get("new_message") or {}
    uid, chat_id = msg.get("sender_id"), update.get("chat_id", "")
    if not uid or msg.get("sender_type") == "Bot":
        return
    mid = msg.get("message_id")
    if mid:  # پیامی که دوباره تحویل داده شود (مثلاً بعد از ری‌استارت) دو بار اجرا نشود
        sk = f"{chat_id}:{mid}"
        seen = db.setdefault("seen", [])
        if sk in seen:
            return
        seen.append(sk)
        del seen[:-300]
    if chat_id.startswith("g"):
        try:  # دستور گروهیِ خیلی قدیمی (مثلاً مانده از زمان خاموشی) اجرا نمی‌شود
            t = float(msg.get("time") or 0)
            t = t / 1000 if t > 1e11 else t
            if t > 1.5e9 and time.time() - t > 600:
                return
        except (TypeError, ValueError):
            pass
        if chat_id not in db.setdefault("groups", []):
            db["groups"].append(chat_id)
    text = clean(msg.get("text") or (msg.get("aux_data") or {}).get("button_id"))
    ctx["chat"], ctx["mid"] = chat_id, mid
    try:
        if chat_id.startswith("g"):
            tag_seen(chat_id, uid)
            if is_admin(uid) and text.split()[:2] == ["تگ", "همگانی"]:
                tag_all(chat_id, " ".join(text.split()[2:]))
                return
            group_welcome(chat_id, uid)
            if uid in db["users"]:
                db["users"][uid]["in_group"] = True
            if mid:
                MSG_SENDER[(chat_id, str(mid))] = uid
                if len(MSG_SENDER) > 3000:
                    for old in list(MSG_SENDER)[:1000]:
                        del MSG_SENDER[old]
            if text and mid and len(text) <= 80:
                MSG_TEXT[(chat_id, str(mid))] = text
                if len(MSG_TEXT) > 3000:
                    for old in list(MSG_TEXT)[:1000]:
                        del MSG_TEXT[old]
            handle_group(chat_id, uid, text, msg.get("reply_to_message_id"))
        elif chat_id.startswith("b"):
            handle_private(chat_id, uid, text)
    finally:
        try:
            flush_later()
        finally:
            ctx["chat"] = ctx["mid"] = None


def check_timeouts():
    now = time.time()
    for e in list(db["events"].values()):
        if e["status"] == "open" and e.get("close_at") and now >= e["close_at"]:
            ev_close(e)
            save()
    for g in list(db["games"].values()):
        if g["status"] == "waiting":
            if g.get("multi") and len(g["players"]) >= 2 and now >= g.get("start_at", 0):
                start(g)
                save()
                continue
            if now - g["created"] >= JOIN_TIMEOUT:
                cancel(g, "پایان مهلت ۱۰ دقیقه")
                save()
            continue
        if now - g.setdefault("act", now) < IDLE_TIMEOUT:
            continue
        idle = idle_players(g)
        if g.get("multi"):  # بازی چندنفره: بازیکنِ بی‌حرکت بیرون می‌رود
            if g["type"] == "dice" and len(idle) == len([p for p in g["players"] if p not in g["s"]["out"]]):
                cancel(g, "۱۰ دقیقه بی‌حرکتی همه")
            else:
                for p in idle:
                    if g["code"] in db["games"]:
                        multi_drop(g, p, f"⏱ {name(p)} ۱۰ دقیقه حرکتی نزد و از بازی خارج شد.")
        elif BOT in g["players"]:  # بازی با ربات: بی‌حرکتی یعنی باخت
            finish(g, BOT, "⏱ ۱۰ دقیقه حرکتی نزدید و بازی بسته شد.")
        elif len(idle) == 1:
            winner = next(p for p in g["players"] if p != idle[0])
            finish(g, winner, f"⏱ {name(idle[0])} ۱۰ دقیقه حرکتی نزد و بازنده شد.")
        else:
            cancel(g, "۱۰ دقیقه بی‌حرکتی هر دو بازیکن")
        save()


LAST_OK = [time.time()]
LAST_SAVE = [0.0]


def poll():
    payload = {"limit": 50}
    if db["offset"]:
        payload["offset_id"] = db["offset"]
    data = api("getUpdates", payload)
    now = time.time()
    if now - LAST_OK[0] > 20:  # ربات مدتی به روبیکا وصل نبوده
        shift_times(now - LAST_OK[0])
    LAST_OK[0] = db["alive"] = now
    for update in data.get("updates", []):
        try:
            handle_update(update)
        except Exception as e:
            print("خطا در پردازش:", safe_error(e))
    db["offset"] = data.get("next_offset_id") or db["offset"]
    if data.get("updates") or now - LAST_SAVE[0] > 60:
        save()
        LAST_SAVE[0] = now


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
        print("توکن را در متغیر محیطی BOT_TOKEN (یا داخل TOKEN) بنویسید.")
        return
    if USE_DB:
        print(f"ذخیره‌سازی: Supabase (ردیف {DB_ROW})")
    else:
        print(f"ذخیره‌سازی: فایل {DATA_FILE}")
        if DATA_DIR == BASE_DIR:
            print("⚠️ پوشه‌ی دائمی /data (یا DATA_DIR) وجود ندارد؛ فضای ذخیره‌سازی وصل نیست و "
                  "با ری‌استارت همه‌ی داده‌ها پاک می‌شود.")
    first_run = not load()
    save()  # ردیف دیتابیس ساخته یا به‌روز شود
    if db.get("alive") and time.time() - db["alive"] > 20:  # ربات خاموش بوده است
        shift_times(time.time() - db["alive"])
    LAST_OK[0] = time.time()
    while first_run:
        try:
            skip_old_messages()
            break
        except Exception as e:
            print("خطا:", safe_error(e))
            time.sleep(5)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    print("ربات روشن شد")
    try:
        while True:
            try:
                poll()
                check_timeouts()  # فقط وقتی به روبیکا وصل هستیم
                flush_later()
            except Exception as e:
                print("خطا:", safe_error(e))
                time.sleep(5)
            time.sleep(0.1)
    except (KeyboardInterrupt, SystemExit):
        pass
    finally:
        flush()


if __name__ == "__main__":
    main()
