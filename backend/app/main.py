import hmac
import os
import uuid
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import coach, db, providers, rewards
from .curriculum import MAX_IDX, alternatives, render

app = FastAPI(title="Papa Ki Awaz")
STATIC = Path(__file__).parent / "static"


ADMIN_KEY = os.getenv("ADMIN_KEY", "").strip()
COOKIE = "pka_uid"


@app.on_event("startup")
def startup():
    if not db.MULTI_USER:
        db.init()


@app.middleware("http")
async def per_user(request: Request, call_next):
    """MULTI_USER: each browser gets a random id in a cookie and its own database."""
    if not db.MULTI_USER or not request.url.path.startswith("/api/") or request.url.path.startswith("/api/admin"):
        return await call_next(request)
    uid = request.cookies.get(COOKIE)
    new = not db.valid_uid(uid)
    if new:
        uid = uuid.uuid4().hex
    db.use_user(uid)
    response = await call_next(request)
    if new:
        response.set_cookie(COOKIE, uid, max_age=60 * 60 * 24 * 365, httponly=True, samesite="lax",
                            secure=request.url.scheme == "https")
    return response


@app.get("/api/admin/export")
def admin_export(key: str = ""):
    """Field team only: all fathers' data as JSON. Needs ADMIN_KEY."""
    if not ADMIN_KEY or not hmac.compare_digest(key, ADMIN_KEY):
        raise HTTPException(status_code=403)
    if not db.MULTI_USER:
        return {"users": {"single": db.export_current()}}
    users = {}
    for uid in db.all_user_ids():
        db.use_user(uid)
        users[uid[:8]] = db.export_current()
    return JSONResponse({"users": users, "count": len(users)})


# ---------------- helpers ----------------
def week_key(d=None):
    d = d or db.today()
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


ONBOARD_PROMPTS = {
    "name": "नमस्ते! मैं हूँ पापा की आवाज़। आपका नाम क्या है?",
    "child_name": "{name} भाई, बहुत बढ़िया! आपके बच्चे का नाम क्या है?",
    "child_age": "वाह, {child}! प्यारा नाम है। {child} की उम्र कितनी है?",
    "nudge_time": "रोज़ मैं एक छोटा सा काम सुनाऊँगा। किस समय सुनना पसंद करेंगे? जैसे, सुबह 8 बजे या शाम 7 बजे।",
    "confirm": "तो आप {name} हैं, और {child} की उम्र {age} है। रोज़ {time} बात करेंगे। सही है?",
    "consent": "एक बात और। आपकी बातें आपकी पोटली में, सिर्फ़ आपके लिए, प्राइवेट सेव करूँ?",
}
ONBOARD_CHIPS = {"confirm": ["हाँ ✅", "नहीं ❌"], "consent": ["हाँ ✅", "नहीं ❌"],
                 "child_age": ["1 साल", "2 साल", "3 साल", "4 साल", "5 साल"],
                 "nudge_time": ["सुबह 8 बजे", "शाम 7 बजे", "रात 9 बजे"]}


def onboard_prompt(p):
    return ONBOARD_PROMPTS[p["stage"]].format(
        name=p.get("name"), child=p.get("child_name"), age=p.get("child_age"), time=p.get("nudge_time")
    )


TASK_HOURS = float(os.getenv("TASK_HOURS", "12"))
REMINDER_HOURS = float(os.getenv("REMINDER_HOURS", str(TASK_HOURS / 2)))
CHECKIN_CHIPS = ["हो गया ✅", "नहीं हुआ 😕", "कल करूँगा"]


def iso(dt):
    return dt.isoformat() if dt else None


def parse(s):
    return datetime.fromisoformat(s) if s else None


def hours_text(delta: timedelta) -> str:
    mins = max(1, int(delta.total_seconds() // 60))
    if mins < 60:
        return f"{mins} मिनट"
    h = round(mins / 60)
    return f"{h} घंटे"


def greeting() -> str:
    h = db.now().hour
    return "सुप्रभात" if h < 12 else ("नमस्ते" if h < 17 else "शुभ संध्या")


def cycle_for(p):
    """The current task window. A new one starts once the last is checked in and its time is up."""
    c = db.current_cycle()
    now = db.now()
    if c is None or (c["phase"] == "complete" and (not c["due_at"] or now >= parse(c["due_at"]))):
        c = db.new_cycle(task_idx=p["ladder_idx"], easy=p["next_easy"], phase="nudge")
    return c


def start_timer(cid: int, **kw):
    now = db.now()
    return db.update_cycle(cid, given_at=iso(now), remind_at=iso(now + timedelta(hours=REMINDER_HOURS)),
                           due_at=iso(now + timedelta(hours=TASK_HOURS)), **kw)


def today_view(p):
    c = cycle_for(p)
    task = render(c["task_idx"], p["child_name"], bool(c["easy"]))
    alts = [render(int(i), p["child_name"]) for i in c["alts"].split(",")] if c["alts"] else None
    name = p["name"]
    now, remind, due = db.now(), parse(c["remind_at"]), parse(c["due_at"])
    reminder = f"{name} भाई, याद है ना? आज का काम: {task['text']}"
    if c["phase"] == "nudge":
        prompt = f"{greeting()} {name} भाई! आज का काम: {task['text']}"
        chips = ["ठीक है 👍", "कुछ और 🔄"] if not alts else ["पहला 1️⃣", "दूसरा 2️⃣"]
    elif c["phase"] == "checkin":
        if due and now >= due:
            prompt = f"{name} भाई, समय पूरा हुआ! आज का काम कैसा रहा?"
        elif remind and now >= remind:
            prompt = f"{reminder} अभी {hours_text(due - now)} बचे हैं। हो जाए तो बताइएगा, कैसा रहा।"
        else:
            prompt = f"आज का काम: {task['text']} हो जाए तो बताइएगा, कैसा रहा।"
        chips = CHECKIN_CHIPS
    else:
        left = hours_text(due - now) if due else "थोड़ी देर"
        prompt = f"शाबाश {name} भाई! अगला काम {left} में मिलेगा। तब तक कोई सवाल हो तो 'भैया से पूछो' में पूछिए।"
        chips = ["भैया से पूछो 🙋"]
    return {"cycle": c["id"], "phase": c["phase"], "task": task, "alts": alts, "outcome": c["outcome"],
            "prompt": prompt, "chips": chips, "reminder": reminder,
            "checkin_question": f"{name} भाई, आज का काम कैसा रहा?",
            "given_at": c["given_at"], "remind_at": c["remind_at"], "due_at": c["due_at"],
            "task_hours": TASK_HOURS}


def state():
    p = db.profile()
    out = {"status": providers.status(), "demo": db.get_setting("demo", False), "field": db.FIELD_MODE,
           "today_date": db.today().isoformat(), "server_now": iso(db.now())}
    if not p or p["stage"] != "done":
        p = p or db.ensure_profile()
        out.update(onboarded=False, prompt=onboard_prompt(p), chips=ONBOARD_CHIPS.get(p["stage"], []),
                   stage=p["stage"])
        return out
    out.update(onboarded=True, profile=p, today=today_view(p))
    return out


NOISE = "थोड़ा शोर है, फिर से बोलिए?"


# ---------------- API ----------------
class Turn(BaseModel):
    mode: str
    text: str = ""
    chip: str | None = None
    extra: dict | None = None


@app.get("/api/state")
def get_state():
    return state()


@app.post("/api/turn")
async def turn(t: Turn):
    if t.mode == "onboard":
        return await onboard_turn(t)
    if t.mode == "today":
        return await today_turn(t)
    if t.mode == "ask":
        return await ask_turn(t)
    if t.mode == "mother_did":
        if coach.is_noise(t.text):
            return {"unclear": True, "reply": NOISE}
        return {"reply": "शुक्रिया! पापा के लिए कोई छोटा सा संदेश?", "next_mode": "mother_msg",
                "extra": {"did_text": coach.to_devanagari(t.text)}}
    if t.mode == "mother_msg":
        if coach.is_noise(t.text):
            return {"unclear": True, "reply": NOISE}
        did = (t.extra or {}).get("did_text", "")
        db.add_mother(did, coach.to_devanagari(t.text))
        p = db.profile() or {}
        return {"reply": f"आपका संदेश {p.get('name', 'पापा')} भाई तक पहुँचा दिया। शुक्रिया!", "next_mode": "today",
                "refresh": True}
    if t.mode == "leaders":
        return leaders_turn(t)
    if t.mode == "rewards":
        return rewards_turn(t)
    return {"reply": "समझ नहीं आया।", "unclear": True}


async def onboard_turn(t: Turn):
    p = db.ensure_profile()
    stage = p["stage"]
    if stage in ("name", "child_name", "child_age", "nudge_time"):
        r = await coach.extract(stage, t.text)
        if r.get("unclear"):
            return {"unclear": True, "reply": NOISE, "chips": ONBOARD_CHIPS.get(stage, [])}
        p = db.update_profile(**{stage: r["value"]}, stage={
            "name": "child_name", "child_name": "child_age", "child_age": "nudge_time",
            "nudge_time": "confirm"}[stage])
    elif stage == "confirm":
        yn = {"yes": "yes", "no": "no"}.get(t.chip or "") or coach.yes_no(t.text)
        if yn is None:
            return {"unclear": True, "reply": NOISE, "chips": ONBOARD_CHIPS["confirm"]}
        if yn == "no":
            p = db.update_profile(stage="name", name=None, child_name=None, child_age=None, nudge_time=None)
            return {"reply": "कोई बात नहीं, फिर से शुरू करते हैं। आपका नाम क्या है?", "chips": []}
        p = db.update_profile(stage="consent")
    elif stage == "consent":
        yn = {"yes": "yes", "no": "no"}.get(t.chip or "") or coach.yes_no(t.text)
        if yn is None:
            return {"unclear": True, "reply": NOISE, "chips": ONBOARD_CHIPS["consent"]}
        p = db.update_profile(consent=1 if yn == "yes" else 0, stage="done", ladder_idx=0, next_easy=0)
        v = today_view(p)
        pre = "पक्का, सब प्राइवेट रहेगा। " if yn == "yes" else "ठीक है, मैं कुछ सेव नहीं करूँगा। "
        return {"reply": pre + v["prompt"], "chips": v["chips"], "refresh": True, "next_mode": "today"}
    return {"reply": onboard_prompt(p), "chips": ONBOARD_CHIPS.get(p["stage"], [])}


CHIP_OUTCOME = {"did": "हो गया", "didnt": "नहीं हुआ", "later": "कल करूँगा"}


async def today_turn(t: Turn):
    p = db.profile()
    if not p or p["stage"] != "done":
        return await onboard_turn(t)
    c = cycle_for(p)
    name, child = p["name"], p["child_name"]

    if c["phase"] == "nudge":
        if t.chip in ("accept", "more", "pick1", "pick2"):
            intent = t.chip
        elif t.chip in CHIP_OUTCOME:
            intent = "checkin"
        else:
            intent = await coach.nudge_intent(t.text, bool(c["alts"]))
        if intent == "unclear":
            return {"unclear": True, "reply": NOISE}
        if intent == "more":
            alts = alternatives(c["task_idx"])
            db.update_cycle(c["id"], alts=",".join(map(str, alts)))
            a = [render(i, child) for i in alts]
            return {"reply": f"ठीक है! ये दो भी हैं। पहला: {a[0]['text']} दूसरा: {a[1]['text']} कौन सा करेंगे?",
                    "chips": ["पहला 1️⃣", "दूसरा 2️⃣"], "refresh": True, "listen": True}
        if intent in ("pick1", "pick2"):
            alts = [int(i) for i in (c["alts"] or "").split(",") if i]
            if not alts:
                return {"unclear": True, "reply": NOISE}
            chosen = alts[0 if intent == "pick1" else 1]
            start_timer(c["id"], task_idx=chosen, easy=0, alts=None, phase="checkin")
            task = render(chosen, child)
            return {"reply": f"बढ़िया चुनाव, {name} भाई! {task['text']} आपके पास {hours_text(timedelta(hours=TASK_HOURS))} हैं। बीच में एक बार याद दिलाऊँगा।",
                    "chips": CHECKIN_CHIPS, "refresh": True, "listen": False}
        if intent == "accept":
            start_timer(c["id"], phase="checkin", alts=None)
            return {"reply": f"पक्का, {name} भाई! {child} के साथ अच्छा वक़्त बिताइए। आपके पास {hours_text(timedelta(hours=TASK_HOURS))} हैं, बीच में एक बार याद दिलाऊँगा। हो जाए तो बताइएगा, कैसा रहा।",
                    "chips": CHECKIN_CHIPS, "refresh": True, "listen": False}
        c = start_timer(c["id"], phase="checkin", alts=None)

    if c["phase"] == "checkin":
        text = CHIP_OUTCOME.get(t.chip or "", t.text)
        return await do_checkin(p, c, text)

    v = today_view(p)
    return {"reply": v["prompt"], "chips": v["chips"], "listen": False}


async def do_checkin(p, c, text):
    child = p["child_name"]
    idx, was_easy = c["task_idx"], bool(c["easy"])
    task = render(idx, child, was_easy)
    easier_idx = idx if not was_easy else max(0, idx - 1)
    easier = render(easier_idx, child, True)
    first_time = not db.category_done_before(task["category"])

    r = await coach.checkin(text, p, task, easier, first_time)
    if r["outcome"] == "unclear":
        return {"unclear": True, "reply": NOISE, "listen": True}
    outcome = r["outcome"]
    before = rewards.unlocked_ids()
    if outcome in ("did", "struggled") and p["consent"]:
        db.add_entry(
            d=db.today().isoformat(), task_idx=idx, category=task["category"], original=text,
            text_dev=r["text_dev"], outcome=outcome, feeling=r["feeling"], caption=r["caption"],
            first_time=1 if first_time else 0,
        )
    if outcome == "did":
        db.update_profile(ladder_idx=min(MAX_IDX, max(p["ladder_idx"], idx + 1)), next_easy=0)
    elif outcome in ("struggled", "didnt"):
        db.update_profile(ladder_idx=easier_idx if was_easy else idx, next_easy=1)
    else:  # later
        db.update_profile(ladder_idx=idx, next_easy=0)
    if not c["due_at"]:
        c = start_timer(c["id"])
    db.update_cycle(c["id"], phase="complete", outcome=outcome)
    due = parse(c["due_at"])
    left = hours_text(due - db.now()) if due > db.now() else "थोड़ी देर"
    rewards.remember_streaks()
    new = [x for x in rewards.rewards_view()["rewards"] if x["unlocked"] and x["id"] not in before]
    gift = "".join(f" 🎁 नया इनाम खुला: {x['title']}! {x['unlocks']}।" for x in new)
    chips = (["इनाम देखें 🎁"] if new else []) + ["भैया से पूछो 🙋"]
    return {"reply": f"{r['reply']}{gift} अगला काम {left} में मिलेगा।", "outcome": outcome, "feeling": r["feeling"],
            "first_time": first_time and outcome in ("did", "struggled"), "text_dev": r["text_dev"],
            "new_rewards": [x["id"] for x in new], "refresh": True, "chips": chips, "listen": False}


async def ask_turn(t: Turn):
    p = db.profile() or {}
    r = await coach.answer(t.text, p)
    if r.get("unclear"):
        return {"unclear": True, "reply": NOISE}
    return {"reply": r["answer"], "medical": r.get("medical", False), "distress": r.get("distress", False)}


def my_score(p):
    since = (db.today() - timedelta(days=29)).isoformat()
    es = [e for e in db.entries(since) if e["outcome"] in ("did", "struggled")]
    return len(es), sum(1 for e in es if e["first_time"])


def leaderboard_rows():
    rows = [dict(r, me=False) for r in db.leaders()]
    p = db.profile()
    if p and p.get("stage") == "done":
        tasks, firsts = my_score(p)
        rows.append({"id": 0, "name": f"{p['name']} भाई (आप)", "place": "", "tasks": tasks, "firsts": firsts,
                     "shabash": db.get_setting("my_shabash", 0), "gave": 1, "me": True})
    rows.sort(key=lambda r: (-r["tasks"], not r["me"]))
    for i, r in enumerate(rows):
        r["rank"] = i + 1
    return rows


def leaders_turn(t: Turn):
    norm = coach.norm(t.text)
    rows = leaderboard_rows()
    if t.chip == "shabash" or any(w in norm for w in ["शाबाश", "shabash", "शाबास", "sabash", "वाह", "wah"]):
        cands = [r for r in rows if not r["me"] and not r["gave"]]
        target = next((r for r in cands if r["name"].split()[0] in t.text), None) or (cands[0] if cands else None)
        if not target:
            return {"reply": "आपने सबको शाबाशी दे दी है। वाह!"}
        db.give_leader_shabash(target["id"])
        return {"reply": f"आपकी शाबाशी {target['name']} तक पहुँच गई!", "refresh": True}
    if any(w in norm for w in ["नंबर", "रैंक", "कौन से", "number", "rank", "kaun se"]):
        me = next((r for r in rows if r["me"]), None)
        if me:
            return {"reply": f"आप {me['rank']} नंबर पर हैं, इस महीने {me['tasks']} काम पूरे किए। अगला कदम, अगला काम!"}
    if coach.is_noise(t.text):
        return {"unclear": True, "reply": NOISE}
    return {"reply": "किसी पापा को हौसला देना हो तो 'शाबाश' बोलिए। अपना नंबर जानना हो तो पूछिए, 'मेरा नंबर क्या है?'"}


class TTS(BaseModel):
    text: str


@app.post("/api/tts")
async def tts(body: TTS):
    r = await providers.speak(body.text)
    return r or {"audio": None}


@app.get("/api/potli")
def potli():
    p = db.profile()
    return {
        "entries": db.entries(),
        "story": db.get_story(week_key()),
        "mother": db.mother_notes(),
        "is_sunday": db.today().weekday() == 6,
        "profile": p,
    }


@app.post("/api/story")
async def make_story():
    p = db.profile()
    if not p or p["stage"] != "done":
        return {"story": None}
    since = (db.today() - timedelta(days=6)).isoformat()
    text = await coach.weekly_story(p, db.entries(since), db.mother_notes())
    db.set_story(week_key(), text)
    return {"story": text}


def rewards_turn(t: Turn):
    v = rewards.rewards_view()
    if coach.is_noise(t.text):
        return {"unclear": True, "reply": NOISE}
    got = [x for x in v["rewards"] if x["unlocked"]]
    nxt = v["next"]
    msg = f"आपने अब तक {v['tasks']} काम पूरे किए हैं, और {v['streak']} दिन लगातार। "
    msg += f"{len(got)} इनाम खुल चुके हैं। " if got else "अभी कोई इनाम नहीं खुला, पहला काम करते ही खुलेगा। "
    if nxt:
        left = nxt["need"] - nxt["have"]
        unit = "काम" if nxt["kind"] == "tasks" else "दिन लगातार"
        msg += f"बस {left} {unit} और, और खुलेगा: {nxt['unlocks']}।"
    return {"reply": msg}


@app.get("/api/rewards")
def get_rewards():
    return rewards.rewards_view()


@app.get("/api/leaderboard")
def leaderboard():
    return {"rows": leaderboard_rows()}


@app.post("/api/leaders/{lid}/shabash")
def leader_shabash(lid: int):
    db.give_leader_shabash(lid)
    return {"ok": True}


@app.post("/api/skip")
def skip():
    """Demo only: move the clock to the next event (reminder, then next task)."""
    if db.FIELD_MODE:
        raise HTTPException(status_code=403)
    c = db.current_cycle()
    now = db.now()
    target = None
    if c:
        for key in ("remind_at", "due_at"):
            t = parse(c[key])
            if t and t > now and not (key == "remind_at" and c["phase"] == "complete"):
                target = t
                break
    if target:
        db.set_setting("time_offset", db.get_setting("time_offset", 0) + int((target - now).total_seconds()) + 1)
    return state()


class Demo(BaseModel):
    on: bool


@app.post("/api/demo")
def demo(body: Demo):
    if db.FIELD_MODE:
        raise HTTPException(status_code=403)
    db.wipe()
    if body.on:
        from .demo import seed
        seed()
    db.set_setting("demo", body.on)
    return state()


@app.get("/")
def index(request: Request):
    resp = FileResponse(STATIC / "index.html")
    # Give a new phone its id on the first page load, before the app's parallel API calls.
    if db.MULTI_USER and not db.valid_uid(request.cookies.get(COOKIE)):
        resp.set_cookie(COOKIE, uuid.uuid4().hex, max_age=60 * 60 * 24 * 365, httponly=True, samesite="lax",
                        secure=request.url.scheme == "https")
    return resp


app.mount("/static", StaticFiles(directory=STATIC), name="static")
