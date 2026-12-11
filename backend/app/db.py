import contextvars
import json
import os
import re
import sqlite3
from datetime import date, datetime, timedelta, timezone

DB_PATH = os.getenv("DB_PATH", "/data/papa.db")
# MULTI_USER=1: every phone/browser gets its own SQLite file under DATA_DIR/users/.
MULTI_USER = os.getenv("MULTI_USER", "0") == "1"
# FIELD_MODE=1: for real fathers (formative test). No demo data, no fake "other fathers",
# demo toggle and clock-skip are switched off.
FIELD_MODE = os.getenv("FIELD_MODE", "0") == "1"
DATA_DIR = os.getenv("DATA_DIR", os.path.dirname(DB_PATH) or "/data")
USERS_DIR = os.path.join(DATA_DIR, "users")
_current_path: contextvars.ContextVar[str] = contextvars.ContextVar("db_path", default=DB_PATH)
_UID_RE = re.compile(r"^[a-f0-9]{32}$")


def valid_uid(uid: str | None) -> bool:
    return bool(uid and _UID_RE.match(uid))


def user_path(uid: str) -> str:
    return os.path.join(USERS_DIR, f"{uid}.db")


def use_user(uid: str):
    """Point every db call in this request at this user's own database (creating it if new)."""
    path = user_path(uid)
    _current_path.set(path)
    if not os.path.exists(path):
        init()


def all_user_ids() -> list[str]:
    if not os.path.isdir(USERS_DIR):
        return []
    return sorted(f[:-3] for f in os.listdir(USERS_DIR) if f.endswith(".db") and valid_uid(f[:-3]))
TZ_OFFSET_MIN = int(os.getenv("TZ_OFFSET_MIN", "330"))  # India Standard Time

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS profile (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  name TEXT, child_name TEXT, child_age TEXT, nudge_time TEXT,
  consent INTEGER DEFAULT 0, stage TEXT DEFAULT 'name',
  ladder_idx INTEGER DEFAULT 0, next_easy INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS day (
  d TEXT PRIMARY KEY, task_idx INTEGER, easy INTEGER DEFAULT 0,
  phase TEXT DEFAULT 'nudge', outcome TEXT, alts TEXT
);
CREATE TABLE IF NOT EXISTS entries (
  id INTEGER PRIMARY KEY AUTOINCREMENT, d TEXT, task_idx INTEGER, category TEXT,
  original TEXT, text_dev TEXT, outcome TEXT, feeling TEXT, caption TEXT,
  first_time INTEGER DEFAULT 0, shared INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS circle (
  id INTEGER PRIMARY KEY AUTOINCREMENT, author TEXT, place TEXT, text TEXT,
  shabash INTEGER DEFAULT 0, gave INTEGER DEFAULT 0, own INTEGER DEFAULT 0, d TEXT
);
CREATE TABLE IF NOT EXISTS mother (
  id INTEGER PRIMARY KEY AUTOINCREMENT, d TEXT, did_text TEXT, message TEXT
);
CREATE TABLE IF NOT EXISTS story (week TEXT PRIMARY KEY, text TEXT);
CREATE TABLE IF NOT EXISTS cycle (
  id INTEGER PRIMARY KEY AUTOINCREMENT, task_idx INTEGER, easy INTEGER DEFAULT 0,
  phase TEXT DEFAULT 'nudge', outcome TEXT, alts TEXT,
  given_at TEXT, remind_at TEXT, due_at TEXT
);
CREATE TABLE IF NOT EXISTS leaders (
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, place TEXT, tasks INTEGER,
  firsts INTEGER DEFAULT 0, shabash INTEGER DEFAULT 0, gave INTEGER DEFAULT 0
);
"""


def conn() -> sqlite3.Connection:
    path = _current_path.get()
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    c = sqlite3.connect(path)
    c.row_factory = sqlite3.Row
    return c


def init():
    with conn() as c:
        c.executescript(SCHEMA)
    if FIELD_MODE:
        return
    if not circle_notes():
        seed_circle()
    if not leaders():
        seed_leaders()


def get_setting(key, default=None):
    with conn() as c:
        r = c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return json.loads(r["value"]) if r else default


def set_setting(key, value):
    with conn() as c:
        c.execute("INSERT OR REPLACE INTO settings VALUES (?,?)", (key, json.dumps(value)))


def now() -> datetime:
    """Server clock plus a demo offset (the demo's "समय आगे" button moves it forward)."""
    local = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(minutes=TZ_OFFSET_MIN)
    return local.replace(microsecond=0) + timedelta(seconds=get_setting("time_offset", 0))


def today() -> date:
    return now().date()


# ---------- profile ----------
def profile():
    with conn() as c:
        r = c.execute("SELECT * FROM profile WHERE id=1").fetchone()
    return dict(r) if r else None


def ensure_profile():
    with conn() as c:
        c.execute("INSERT OR IGNORE INTO profile (id) VALUES (1)")
    return profile()


def update_profile(**kw):
    ensure_profile()
    cols = ", ".join(f"{k}=?" for k in kw)
    with conn() as c:
        c.execute(f"UPDATE profile SET {cols} WHERE id=1", tuple(kw.values()))
    return profile()


# ---------- day ----------
def get_day(d: str):
    with conn() as c:
        r = c.execute("SELECT * FROM day WHERE d=?", (d,)).fetchone()
    return dict(r) if r else None


def upsert_day(d: str, **kw):
    with conn() as c:
        c.execute("INSERT OR IGNORE INTO day (d) VALUES (?)", (d,))
        if kw:
            cols = ", ".join(f"{k}=?" for k in kw)
            c.execute(f"UPDATE day SET {cols} WHERE d=?", (*kw.values(), d))
    return get_day(d)


# ---------- entries (पोटली) ----------
def add_entry(**kw) -> int:
    cols = ", ".join(kw)
    q = ", ".join("?" for _ in kw)
    with conn() as c:
        cur = c.execute(f"INSERT INTO entries ({cols}) VALUES ({q})", tuple(kw.values()))
        return cur.lastrowid


def entries(since: str | None = None):
    with conn() as c:
        if since:
            rows = c.execute("SELECT * FROM entries WHERE d>=? ORDER BY d DESC, id DESC", (since,))
        else:
            rows = c.execute("SELECT * FROM entries ORDER BY d DESC, id DESC")
        return [dict(r) for r in rows]


def category_done_before(category: str) -> bool:
    with conn() as c:
        r = c.execute(
            "SELECT 1 FROM entries WHERE category=? AND outcome IN ('did','struggled') LIMIT 1",
            (category,),
        ).fetchone()
    return bool(r)


def get_entry(eid: int):
    with conn() as c:
        r = c.execute("SELECT * FROM entries WHERE id=?", (eid,)).fetchone()
    return dict(r) if r else None


def mark_shared(eid: int):
    with conn() as c:
        c.execute("UPDATE entries SET shared=1 WHERE id=?", (eid,))


# ---------- circle (दोस्त) ----------
SEED_CIRCLE = [
    ("सुरेश भाई", "कानपुर", "आज पहली बार बेटे को किताब से कहानी सुनाई। ठीक से पढ़ना नहीं आता, तो तस्वीरें देखकर ख़ुद बना ली। वो हँसता रहा।", 12),
    ("इमरान भाई", "लखनऊ", "ड्यूटी से लौटकर गुड़िया को दाल-चावल खिलाया। आधा मेरी शर्ट पर था, पर मज़ा आया।", 9),
    ("राजू भाई", "जयपुर", "बेटी को लोरी सुनाई। मेरी आवाज़ बेसुरी है, फिर भी वो सो गई!", 15),
    ("मनोज भाई", "पटना", "पहले लगता था ये औरतों का काम है। अब शाम को बेटे के खिलौने हम दोनों मिलकर समेटते हैं।", 21),
    ("विकास भाई", "इंदौर", "रात को बच्चा उठा तो इस बार मैं उठा। पत्नी ने सुबह चाय बनाकर दी, बोली थैंक यू।", 18),
    ("असलम भाई", "भोपाल", "ऑटो चलाता हूँ, टाइम कम मिलता है। पर रोज़ 5 मिनट बेटी के साथ छुपन-छुपाई पक्का।", 11),
    ("दिनेश भाई", "आगरा", "बेटे के साथ पहली बार रोटी बनाई। गोल नहीं बनी, नक्शा बन गया, पर उसने पूरी खाई।", 14),
]


def seed_circle():
    with conn() as c:
        for a, p, t, s in SEED_CIRCLE:
            c.execute("INSERT INTO circle (author, place, text, shabash) VALUES (?,?,?,?)", (a, p, t, s))


def circle_notes():
    with conn() as c:
        return [dict(r) for r in c.execute("SELECT * FROM circle ORDER BY own DESC, id DESC")]


def give_shabash(cid: int):
    with conn() as c:
        c.execute("UPDATE circle SET shabash=shabash+1, gave=1 WHERE id=? AND gave=0", (cid,))


def add_circle(author, place, text):
    with conn() as c:
        c.execute(
            "INSERT INTO circle (author, place, text, own, d) VALUES (?,?,?,1,?)",
            (author, place, text, today().isoformat()),
        )


# ---------- mother ----------
def add_mother(did_text, message):
    with conn() as c:
        c.execute(
            "INSERT INTO mother (d, did_text, message) VALUES (?,?,?)",
            (today().isoformat(), did_text, message),
        )


def mother_notes():
    with conn() as c:
        return [dict(r) for r in c.execute("SELECT * FROM mother ORDER BY id DESC")]


# ---------- story ----------
def get_story(week: str):
    with conn() as c:
        r = c.execute("SELECT text FROM story WHERE week=?", (week,)).fetchone()
    return r["text"] if r else None


def set_story(week: str, text: str):
    with conn() as c:
        c.execute("INSERT OR REPLACE INTO story VALUES (?,?)", (week, text))


# ---------- task cycles (one task window at a time) ----------
def current_cycle():
    with conn() as c:
        r = c.execute("SELECT * FROM cycle ORDER BY id DESC LIMIT 1").fetchone()
    return dict(r) if r else None


def new_cycle(**kw) -> dict:
    cols = ", ".join(kw)
    q = ", ".join("?" for _ in kw)
    with conn() as c:
        cur = c.execute(f"INSERT INTO cycle ({cols}) VALUES ({q})", tuple(kw.values()))
        cid = cur.lastrowid
    return update_cycle(cid)


def update_cycle(cid: int, **kw) -> dict:
    with conn() as c:
        if kw:
            cols = ", ".join(f"{k}=?" for k in kw)
            c.execute(f"UPDATE cycle SET {cols} WHERE id=?", (*kw.values(), cid))
        return dict(c.execute("SELECT * FROM cycle WHERE id=?", (cid,)).fetchone())


# ---------- leaderboard ----------
SEED_LEADERS = [
    ("मनोज भाई", "पटना", 27, 5), ("विकास भाई", "इंदौर", 24, 5), ("राजू भाई", "जयपुर", 21, 4),
    ("असलम भाई", "भोपाल", 18, 4), ("सुरेश भाई", "कानपुर", 15, 3), ("इमरान भाई", "लखनऊ", 11, 3),
    ("दिनेश भाई", "आगरा", 8, 2), ("गुरप्रीत भाई", "लुधियाना", 5, 1),
]


def seed_leaders():
    with conn() as c:
        for n, p, t, f in SEED_LEADERS:
            c.execute("INSERT INTO leaders (name, place, tasks, firsts, shabash) VALUES (?,?,?,?,?)",
                      (n, p, t, f, t // 2))


def leaders():
    with conn() as c:
        return [dict(r) for r in c.execute("SELECT * FROM leaders ORDER BY tasks DESC")]


def give_leader_shabash(lid: int):
    with conn() as c:
        c.execute("UPDATE leaders SET shabash=shabash+1, gave=1 WHERE id=? AND gave=0", (lid,))


def wipe():
    with conn() as c:
        for t in ["settings", "profile", "day", "entries", "circle", "mother", "story", "cycle", "leaders"]:
            c.execute(f"DELETE FROM {t}")
    if FIELD_MODE:
        return
    seed_circle()
    seed_leaders()


def export_current() -> dict:
    """Everything stored for the current user, for the field team's analysis."""
    with conn() as c:
        out = {}
        for t in ["profile", "entries", "cycle", "mother", "story", "settings"]:
            out[t] = [dict(r) for r in c.execute(f"SELECT * FROM {t}")]
        return out
