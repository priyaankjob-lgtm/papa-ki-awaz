from datetime import timedelta
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import coach, db, providers
from .curriculum import MAX_IDX, alternatives, render

app = FastAPI(title="Papa Ki Awaz")
STATIC = Path(__file__).parent / "static"


@app.on_event("startup")
def startup():
    db.init()


# ---------------- helpers ----------------
def week_key(d=None):
    d = d or db.today()
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


ONBOARD_PROMPTS = {
    "name": "नमस्ते! मैं हूँ पापा की आवाज़। आपका नाम क्या है?",
    "child_name": "{name} भाई, बहुत बढ़िया! आपके बच्चे का नाम क्या है?",
    "child_age": "वाह, {child}! प्यारा नाम है। {child} की उम्र कितनी है?",
    "nudge_time": "रोज़ सुबह मैं एक छोटा सा काम सुनाऊँगा। किस समय सुनना पसंद करेंगे? जैसे, सुबह 8 बजे।",
    "confirm": "तो आप {name} हैं, और {child} की उम्र {age} है। रोज़ {time} बात करेंगे। सही है?",
    "consent": "एक बात और। आपकी बातें आपकी पोटली में, सिर्फ़ आपके लिए, प्राइवेट सेव करूँ?",
}
ONBOARD_CHIPS = {"confirm": ["हाँ ✅", "नहीं ❌"], "consent": ["हाँ ✅", "नहीं ❌"]}


def onboard_prompt(p):
    return ONBOARD_PROMPTS[p["stage"]].format(
        name=p.get("name"), child=p.get("child_name"), age=p.get("child_age"), time=p.get("nudge_time")
    )


def today_row(p):
    d = db.today().isoformat()
    row = db.get_day(d)
    if not row:
        row = db.upsert_day(d, task_idx=p["ladder_idx"], easy=p["next_easy"], phase="nudge")
    return row


def today_view(p):
    row = today_row(p)
    task = render(row["task_idx"], p["child_name"], bool(row["easy"]))
    alts = None
    if row["alts"]:
        alts = [render(int(i), p["child_name"]) for i in row["alts"].split(",")]
    name = p["name"]
    if row["phase"] == "nudge":
        prompt = f"सुप्रभात {name} भाई! {task['text']}"
        chips = ["ठीक है 👍", "कुछ और 🔄"] if not alts else ["पहला 1️⃣", "दूसरा 2️⃣"]
    elif row["phase"] == "checkin":
        prompt = f"{name} भाई, आज का काम कैसा रहा?"
        chips = ["हो गया ✅", "नहीं हुआ 😕", "कल करूँगा"]
    else:
        nxt = render(p["ladder_idx"], p["child_name"], bool(p["next_easy"]))
        prompt = f"आज के लिए बस इतना। कल का काम: {nxt['text']}"
        chips = []
    return {"date": row["d"], "phase": row["phase"], "task": task, "alts": alts,
            "outcome": row["outcome"], "prompt": prompt, "chips": chips}


def state():
    p = db.profile()
    out = {"status": providers.status(), "demo": db.get_setting("demo", False),
           "today_date": db.today().isoformat()}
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
    if t.mode == "share_confirm":
        eid = int((t.extra or {}).get("entry_id", 0))
        yn = {"yes": "yes", "no": "no"}.get(t.chip or "") or coach.yes_no(t.text)
        if yn is None:
            return {"unclear": True, "reply": NOISE, "chips": ["हाँ ✅", "नहीं ❌"]}
        if yn == "yes":
            share_entry(eid)
            return {"reply": "दोस्तों तक पहुँचा दिया। आप जैसे पापा दूसरों का हौसला बनते हैं!", "refresh": True,
                    "next_mode": "today"}
        return {"reply": "ठीक है, ये पल सिर्फ़ आपकी पोटली में रहेगा।", "next_mode": "today"}
    if t.mode == "circle":
        return circle_turn(t)
    return {"reply": "समझ नहीं आया।", "unclear": True}


async def onboard_turn(t: Turn):
    p = db.ensure_profile()
    stage = p["stage"]
    if stage in ("name", "child_name", "child_age", "nudge_time"):
        r = await coach.extract(stage, t.text)
        if r.get("unclear"):
            return {"unclear": True, "reply": NOISE}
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
    row = today_row(p)
    d = row["d"]
    name, child = p["name"], p["child_name"]

    if row["phase"] == "nudge":
        if t.chip in ("accept", "more", "pick1", "pick2"):
            intent = t.chip
        elif t.chip in CHIP_OUTCOME:
            intent = "checkin"
        else:
            intent = await coach.nudge_intent(t.text, bool(row["alts"]))
        if intent == "unclear":
            return {"unclear": True, "reply": NOISE}
        if intent == "more":
            alts = alternatives(row["task_idx"])
            db.upsert_day(d, alts=",".join(map(str, alts)))
            a = [render(i, child) for i in alts]
            return {"reply": f"ठीक है! ये दो भी हैं। पहला: {a[0]['text']} दूसरा: {a[1]['text']} कौन सा करेंगे?",
                    "chips": ["पहला 1️⃣", "दूसरा 2️⃣"], "refresh": True}
        if intent in ("pick1", "pick2"):
            alts = [int(i) for i in (row["alts"] or "").split(",") if i]
            if not alts:
                return {"unclear": True, "reply": NOISE}
            chosen = alts[0 if intent == "pick1" else 1]
            db.upsert_day(d, task_idx=chosen, easy=0, alts=None, phase="checkin")
            task = render(chosen, child)
            return {"reply": f"बढ़िया चुनाव, {name} भाई! {task['text']} शाम को पूछूँगा, कैसा रहा।",
                    "chips": ["हो गया ✅", "नहीं हुआ 😕", "कल करूँगा"], "refresh": True}
        if intent == "accept":
            db.upsert_day(d, phase="checkin", alts=None)
            return {"reply": f"पक्का, {name} भाई! {child} के साथ अच्छा वक़्त बिताइए। शाम को पूछूँगा, आज का काम कैसा रहा?",
                    "chips": ["हो गया ✅", "नहीं हुआ 😕", "कल करूँगा"], "refresh": True}
        row = db.upsert_day(d, phase="checkin", alts=None)

    if row["phase"] == "checkin":
        text = CHIP_OUTCOME.get(t.chip or "", t.text)
        return await do_checkin(p, row, text)

    return {"reply": f"आज का काम हो चुका, {name} भाई। कल सुबह नया काम मिलेगा! कुछ पूछना हो तो 'पूछो' में जाइए।"}


async def do_checkin(p, row, text):
    child = p["child_name"]
    idx, was_easy = row["task_idx"], bool(row["easy"])
    task = render(idx, child, was_easy)
    easier_idx = idx if not was_easy else max(0, idx - 1)
    easier = render(easier_idx, child, True)
    first_time = not db.category_done_before(task["category"])

    r = await coach.checkin(text, p, task, easier, first_time)
    if r["outcome"] == "unclear":
        return {"unclear": True, "reply": NOISE}
    outcome = r["outcome"]
    entry_id = None
    if outcome in ("did", "struggled"):
        if p["consent"]:
            entry_id = db.add_entry(
                d=row["d"], task_idx=idx, category=task["category"], original=text,
                text_dev=r["text_dev"], outcome=outcome, feeling=r["feeling"], caption=r["caption"],
                first_time=1 if first_time else 0,
            )
    if outcome == "did":
        db.update_profile(ladder_idx=min(MAX_IDX, max(p["ladder_idx"], idx + 1)), next_easy=0)
    elif outcome in ("struggled", "didnt"):
        db.update_profile(ladder_idx=easier_idx if was_easy else idx, next_easy=1)
    else:  # later
        db.update_profile(ladder_idx=idx, next_easy=0)
    db.upsert_day(row["d"], phase="complete", outcome=outcome)

    out = {"reply": r["reply"], "outcome": outcome, "feeling": r["feeling"], "first_time": first_time and outcome in ("did", "struggled"),
           "text_dev": r["text_dev"], "refresh": True, "chips": []}
    if entry_id and outcome == "did":
        out["share_entry"] = entry_id
        out["chips"] = ["दोस्तों को बताएँ 🤝"]
    return out


async def ask_turn(t: Turn):
    p = db.profile() or {}
    r = await coach.answer(t.text, p)
    if r.get("unclear"):
        return {"unclear": True, "reply": NOISE}
    return {"reply": r["answer"], "medical": r.get("medical", False), "distress": r.get("distress", False)}


def circle_turn(t: Turn):
    norm = coach.norm(t.text)
    if t.chip == "shabash" or any(w in norm for w in ["शाबाश", "shabash", "शाबास", "sabash", "वाह", "wah"]):
        notes = [n for n in db.circle_notes() if not n["gave"] and not n["own"]]
        target = None
        for n in notes:
            first = n["author"].split()[0]
            if first in t.text or first.lower() in norm:
                target = n
                break
        target = target or (notes[0] if notes else None)
        if not target:
            return {"reply": "आपने सबको शाबाशी दे दी है। वाह!"}
        db.give_shabash(target["id"])
        return {"reply": f"आपकी शाबाशी {target['author']} तक पहुँच गई!", "refresh": True}
    if coach.is_noise(t.text):
        return {"unclear": True, "reply": NOISE}
    return {"reply": "किसी पापा को हौसला देना हो तो बस 'शाबाश' बोलिए।"}


def share_entry(eid: int):
    e = db.get_entry(eid)
    p = db.profile()
    if not e or e["shared"]:
        return
    db.add_circle(f"{p['name']} भाई (आप)", "", e["text_dev"])
    db.mark_shared(eid)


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


@app.get("/api/circle")
def circle():
    return {"notes": db.circle_notes()}


@app.post("/api/circle/{cid}/shabash")
def shabash(cid: int):
    db.give_shabash(cid)
    return {"ok": True}


@app.post("/api/next-day")
def next_day():
    db.set_setting("day_offset", db.get_setting("day_offset", 0) + 1)
    return state()


class Demo(BaseModel):
    on: bool


@app.post("/api/demo")
def demo(body: Demo):
    db.wipe()
    if body.on:
        from .demo import seed
        seed()
    db.set_setting("demo", body.on)
    return state()


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")
