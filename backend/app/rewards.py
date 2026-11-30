"""Rewards for finishing tasks and for regular use (streaks).

Rewards are things for father and child, never cash or points: a lullaby with the
child's name, a certificate to share, a personal story, a bonus game, a "hero" card.
"""
from datetime import date, timedelta

from . import db

# (id, kind, need, emoji, title, what it unlocks)
REWARDS = [
    ("first", "tasks", 1, "🌱", "पहला कदम", "{c} के नाम की लोरी"),
    ("five", "tasks", 5, "✋", "पाँच का पंच", "पापा का प्रमाणपत्र"),
    ("streak3", "streak", 3, "🔥", "3 दिन लगातार", "बोनस खेल: पापा कहें"),
    ("ten", "tasks", 10, "💪", "दस में दम", "{c} और पापा की कहानी"),
    ("streak7", "streak", 7, "🏅", "पूरा हफ़्ता लगातार", "हफ़्ते का हीरो कार्ड"),
    ("twenty", "tasks", 20, "🦸", "सुपर पापा", "परिवार के लिए सुपर पापा कार्ड"),
]


def content(rid: str, name: str, child: str, tasks: int) -> dict:
    """What the reward gives: text to speak, and optional text to share on WhatsApp."""
    if rid == "first":
        return {"speak": (f"{child} के लिए पापा की लोरी। "
                          f"सो जा {child}, चंदा आया, तारों का झूला लाया। "
                          f"पापा गाएँ धीमे-धीमे, सपनों में तू मुस्काया। "
                          f"आँखें मूँदो, साँस भरो, पापा यहीं पास हैं। "
                          f"{child} प्यारी नींद में, सुबह नई आस है।"),
                "share": None}
    if rid == "five":
        t = (f"🏆 प्रमाणपत्र\nये प्रमाणपत्र {name} भाई को दिया जाता है, जिन्होंने {child} के साथ "
             f"{tasks} छोटे-छोटे काम पूरे किए: खेलना, खिलाना, सिखाना, सुलाना।\n"
             f"आप वो पापा हैं जो कोशिश करते हैं। 💛\n— पापा की आवाज़")
        return {"speak": t.replace("🏆 ", "").replace("\n", " ").replace("💛", ""), "share": t}
    if rid == "streak3":
        return {"speak": (f"बोनस खेल: पापा कहें! आप बोलिए 'पापा कहें ताली बजाओ', तो {child} ताली बजाए। "
                          f"अगर आप 'पापा कहें' बोले बिना कहें 'कूदो', तो {child} को नहीं कूदना है। "
                          f"जो ग़लती करे, वो दूसरे को गुदगुदी करे! पाँच मिनट खेलिए, फिर बारी बदलिए: "
                          f"अब {child} बोलें और आप करें।"), "share": None}
    if rid == "ten":
        return {"speak": (f"एक बार की बात है, एक छोटे से घर में रहते थे {child} और {child} के पापा, {name} भाई। "
                          f"पापा रोज़ काम से थककर आते, पर एक दिन उन्होंने सोचा, आज {child} के साथ कुछ नया करेंगे। "
                          f"उस दिन दोनों ने साथ खेला, साथ खाया, और रात को पापा ने कहानी सुनाई। "
                          f"{child} ने पूछा, पापा, कल भी? पापा मुस्कुराए और बोले, हाँ, कल भी, और परसों भी। "
                          f"और उस दिन से {child} के दिल में बस गया कि पापा भी प्यार से ख़्याल रखते हैं। "
                          f"ये कहानी आपकी है, {name} भाई।"), "share": None}
    if rid == "streak7":
        t = (f"🏅 हफ़्ते का हीरो\n{name} भाई ने पूरे 7 दिन लगातार {child} के साथ एक काम किया।\n"
             f"हर दिन एक छोटा कदम, और {child} ने हर दिन देखा कि पापा भी प्यार से ख़्याल रखते हैं। 💛\n— पापा की आवाज़")
        return {"speak": t.replace("🏅 ", "").replace("\n", " ").replace("💛", ""), "share": t}
    if rid == "twenty":
        t = (f"🦸 सुपर पापा\n{name} भाई ने {child} के साथ {tasks} काम पूरे किए!\n"
             f"खाना खिलाया, कहानी सुनाई, गिनती सिखाई, लोरी गाकर सुलाया।\n"
             f"परिवार को गर्व है। 💛\n— पापा की आवाज़")
        return {"speak": t.replace("🦸 ", "").replace("\n", " ").replace("💛", ""), "share": t}
    return {"speak": "", "share": None}


def stats():
    es = [e for e in db.entries() if e["outcome"] in ("did", "struggled")]
    tasks = len(es)
    days = {date.fromisoformat(e["d"]) for e in es}
    today = db.today()
    start = today if today in days else today - timedelta(days=1)
    streak = 0
    while start in days:
        streak += 1
        start -= timedelta(days=1)
    return tasks, streak


def rewards_view():
    p = db.profile() or {}
    name, child = p.get("name") or "पापा", p.get("child_name") or "बच्चा"
    tasks, streak = stats()
    out = []
    for rid, kind, need, emoji, title, unlocks in REWARDS:
        have = tasks if kind == "tasks" else streak
        unlocked = have >= need or (kind == "streak" and rid in set(db.get_setting("streak_unlocked", [])))
        r = {"id": rid, "kind": kind, "need": need, "have": min(have, need), "emoji": emoji, "title": title,
             "unlocks": unlocks.replace("{c}", child), "unlocked": unlocked}
        if unlocked:
            r.update(content(rid, name, child, tasks))
        out.append(r)
    nxt = next((r for r in out if not r["unlocked"]), None)
    return {"tasks": tasks, "streak": streak, "rewards": out, "next": nxt}


def unlocked_ids():
    return {r["id"] for r in rewards_view()["rewards"] if r["unlocked"]}


def remember_streaks():
    """Streak rewards stay unlocked even if the streak later breaks."""
    v = rewards_view()
    ids = set(db.get_setting("streak_unlocked", []))
    ids |= {r["id"] for r in v["rewards"] if r["kind"] == "streak" and r["unlocked"]}
    db.set_setting("streak_unlocked", sorted(ids))
