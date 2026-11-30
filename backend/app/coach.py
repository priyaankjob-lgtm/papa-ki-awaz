"""Understanding the father's speech and writing the coach's replies.

Each function first asks the LLM (if a key is configured) and falls back to
simple rules so the app always works, even offline.
"""
import re
from datetime import date

from . import providers

PERSONA = """तुम "पापा की आवाज़" हो: भारत के 0-6 साल के बच्चों के पापाओं के लिए एक प्यारे, हल्के-फुल्के मज़ाकिया "बड़े भाई" जैसे voice coach.
नियम:
- हमेशा आसान बोलचाल की हिंदी में, देवनागरी में जवाब दो। phone, bath, diaper जैसे आम English शब्द चलेंगे। शुद्ध हिंदी नहीं।
- पापा और बच्चे का नाम हमेशा इस्तेमाल करो।
- कभी उपदेश या शर्मिंदा मत करो। कभी guilt नहीं। उसकी भाषा कभी मत सुधारो।
- पहचान को सराहो, points को नहीं: "आप वो पापा हैं जो कोशिश करते हैं।" कोई badge, पैसे या leaderboard नहीं।
- काम को बच्चे के साथ प्यार भरे, अच्छे वक़्त की तरह बताओ, कभी "पत्नी की मदद" की तरह नहीं।
- बच्चे का लिंग पता न हो तो वाक्य ऐसे बनाओ कि लिंग न झलके।
- पापा हिंदी, Roman हिंदी या मिली-जुली भाषा में बोल सकते हैं, और शोर की वजह से transcript में गलतियाँ हो सकती हैं (जैसे नहलाया/नेहलाया, khana/खाना)। मतलब समझो, शब्द मिलाने की कोशिश मत करो।
- सिर्फ़ एक JSON object लौटाओ, और कुछ नहीं।"""

GLOSSARY = {
    "khana": "खाना", "khaana": "खाना", "khilaya": "खिलाया", "khila": "खिला", "nahlaya": "नहलाया",
    "nehlaya": "नहलाया", "nahla": "नहला", "sulaya": "सुलाया", "sula": "सुला", "bath": "bath",
    "bukhar": "बुखार", "diaper": "diaper", "aaj": "आज", "maine": "मैंने", "mein": "में", "ko": "को",
    "ke": "के", "ki": "की", "ka": "का", "saath": "साथ", "sath": "साथ", "beti": "बेटी", "beta": "बेटा",
    "bete": "बेटे", "ho": "हो", "gaya": "गया", "hua": "हुआ", "nahi": "नहीं", "nahin": "नहीं",
    "kiya": "किया", "diya": "दिया", "accha": "अच्छा", "achha": "अच्छा", "acha": "अच्छा",
    "bahut": "बहुत", "maza": "मज़ा", "mazaa": "मज़ा", "aaya": "आया", "ro": "रो", "rahi": "रही",
    "raha": "रहा", "thi": "थी", "tha": "था", "hai": "है", "kahani": "कहानी", "gaana": "गाना",
    "gana": "गाना", "khela": "खेला", "kal": "कल", "karunga": "करूँगा", "time": "time", "phir": "फिर",
    "se": "से", "par": "पर", "aur": "और", "thoda": "थोड़ा", "mushkil": "मुश्किल", "pehli": "पहली",
    "baar": "बार", "papa": "पापा", "mummy": "मम्मी", "haan": "हाँ", "ji": "जी", "sahi": "सही",
    "roti": "रोटी", "doodh": "दूध", "khilone": "खिलौने", "kapde": "कपड़े", "bal": "बाल",
    "sunaya": "सुनाया", "sunai": "सुनाई", "khili": "खेली", "khele": "खेले", "banaya": "बनाया",
    "banai": "बनाई", "hasi": "हँसी", "hansi": "हँसी", "boli": "बोली", "bola": "बोला", "so": "सो",
    "gayi": "गई", "gai": "गई", "pura": "पूरा", "puri": "पूरी", "khush": "ख़ुश",
    "dhulaya": "धुलाया", "badle": "बदले", "baje": "बजे", "subah": "सुबह", "sham": "शाम", "raat": "रात",
    "pani": "पानी", "sabun": "साबुन", "aankh": "आँख", "roi": "रोई", "roya": "रोया", "mujhe": "मुझे",
    "laga": "लगा", "lagi": "लगी", "dar": "डर", "kar": "कर", "liya": "लिया", "wo": "वो", "woh": "वो",
    "usne": "उसने", "humne": "हमने", "hum": "हम", "dono": "दोनों", "ek": "एक", "baat": "बात",
}

HINDI_NUM = {
    "एक": 1, "ek": 1, "दो": 2, "do": 2, "तीन": 3, "teen": 3, "tin": 3, "चार": 4, "char": 4,
    "chaar": 4, "पांच": 5, "पाँच": 5, "paanch": 5, "panch": 5, "छह": 6, "छः": 6, "छे": 6, "chhe": 6,
    "che": 6, "chheh": 6, "सात": 7, "saat": 7, "आठ": 8, "aath": 8, "नौ": 9, "nau": 9, "दस": 10,
    "das": 10, "ग्यारह": 11, "gyarah": 11, "बारह": 12, "barah": 12,
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
    "ten": 10, "eleven": 11, "twelve": 12, "chhah": 6, "chah": 6, "teen": 3,
}
NUM_WORD = {1: "एक", 2: "दो", 3: "तीन", 4: "चार", 5: "पाँच", 6: "छह", 7: "सात", 8: "आठ",
            9: "नौ", 10: "दस", 11: "ग्यारह", 12: "बारह"}
WEEKDAYS = ["सोमवार", "मंगलवार", "बुधवार", "गुरुवार", "शुक्रवार", "शनिवार", "रविवार"]

YES = ["हाँ", "हां", "हा ", "जी", "सही", "ठीक", "बिल्कुल", "हम्म", "haan", "han", "ha ", "haa",
       "ji", "yes", "yeah", "sahi", "theek", "thik", "ok", "okay", "bilkul", "hmm", "पक्का", "pakka"]
NO = ["नहीं", "नही", "ना ", "गलत", "nahi", "nahin", "nai", "no", "galat", "mat"]


# ---------- helpers ----------
def norm(t: str) -> str:
    t = re.sub(r"[.,!?।\"'“”]", " ", (t or "").lower())
    return " " + re.sub(r"\s+", " ", t).strip() + " "


def has(t: str, words) -> bool:
    return any(w in t for w in words)


def is_noise(text: str) -> bool:
    t = (text or "").strip()
    letters = [ch for ch in t if ch.isalpha()]
    if len(letters) < 2:
        return True
    if len(set(letters)) == 1:
        return True
    return False


def is_devanagari(t: str) -> bool:
    return bool(re.search(r"[ऀ-ॿ]", t or ""))


def to_devanagari(text: str) -> str:
    if is_devanagari(text):
        return text.strip()
    out = []
    for w in (text or "").split():
        key = re.sub(r"[^a-z]", "", w.lower())
        out.append(GLOSSARY.get(key, w))
    return " ".join(out).strip()


def yes_no(text: str):
    t = norm(text)
    if has(t, [f" {w.strip()} " for w in NO]) or "नहीं" in t:
        return "no"
    if has(t, [f" {w.strip()} " for w in YES]) or "हाँ" in t or "सही" in t:
        return "yes"
    return None


def snippet(text: str, n: int = 8) -> str:
    words = to_devanagari(text).split()
    s = " ".join(words[:n])
    return s + ("…" if len(words) > n else "")


def hindi_age(n: float, months=False) -> str:
    if months:
        return f"{NUM_WORD.get(int(n), int(n))} महीने"
    if n == 1.5:
        return "डेढ़ साल"
    if n == 2.5:
        return "ढाई साल"
    return f"{NUM_WORD.get(int(n), int(n))} साल"


FILLERS = {"मेरा", "मेरी", "नाम", "है", "मैं", "हूँ", "हूं", "जी", "बेटी", "बेटे", "बेटा", "का", "की",
           "उसका", "उसकी", "मुझे", "कहते", "हैं", "भाई", "mera", "meri", "naam", "nam", "hai", "main",
           "mai", "hun", "hoon", "hu", "ji", "beti", "beta", "bete", "ka", "ki", "uska", "uski", "my",
           "name", "is", "i", "am", "its", "it's", "bhai", "mujhe", "kehte", "hain", "aur", "और", "to", "तो"}


_CONS = [("chh", "छ"), ("ksh", "क्ष"), ("ch", "च"), ("sh", "श"), ("kh", "ख"), ("gh", "घ"), ("th", "थ"),
         ("dh", "ध"), ("ph", "फ"), ("bh", "भ"), ("jh", "झ"), ("k", "क"), ("g", "ग"), ("c", "क"),
         ("j", "ज"), ("t", "त"), ("d", "द"), ("n", "न"), ("p", "प"), ("b", "ब"), ("m", "म"), ("y", "य"),
         ("r", "र"), ("l", "ल"), ("v", "व"), ("w", "व"), ("s", "स"), ("h", "ह"), ("f", "फ"), ("z", "ज़"),
         ("q", "क"), ("x", "क्स")]
_VOW = [("aa", "आ", "ा"), ("ai", "ऐ", "ै"), ("au", "औ", "ौ"), ("ee", "ई", "ी"), ("ii", "ई", "ी"),
        ("oo", "ऊ", "ू"), ("uu", "ऊ", "ू"), ("a", "अ", ""), ("i", "इ", "ि"), ("u", "उ", "ु"),
        ("e", "ए", "े"), ("o", "ओ", "ो")]


def translit(word: str) -> str:
    """Rough Roman -> Devanagari for names (used only when no LLM is configured)."""
    w, out, i, prev_cons = word.lower(), "", 0, False
    while i < len(w):
        for r, dv in _CONS:
            if w.startswith(r, i):
                if prev_cons:
                    out += "्"
                out += dv
                i += len(r)
                prev_cons = True
                break
        else:
            for r, ind, matra in _VOW:
                if w.startswith(r, i):
                    if r == "a" and i == len(w) - 1 and prev_cons:
                        matra = "ा"  # Riya -> रिया
                    out += matra if prev_cons else ind
                    i += len(r)
                    prev_cons = False
                    break
            else:
                i += 1
    return out


def rule_name(text: str) -> str | None:
    words = [w for w in re.split(r"[\s,.!?।]+", text or "") if w]
    rest = [w for w in words if w.lower() not in FILLERS]
    if not rest:
        return None
    w = rest[0]
    if is_devanagari(w):
        return w
    return translit(w) if re.fullmatch(r"[A-Za-z]+", w) else w


# ---------- onboarding ----------
async def extract(field: str, text: str) -> dict:
    """field: name | child_name | child_age | nudge_time. Returns {value, unclear}."""
    if is_noise(text):
        return {"unclear": True}
    hints = {
        "name": "पापा का नाम। Roman में हो तो देवनागरी में लिखो (Ramesh -> रमेश)।",
        "child_name": "बच्चे का नाम। Roman में हो तो देवनागरी में लिखो।",
        "child_age": "बच्चे की उम्र, देवनागरी में, जैसे 'तीन साल', 'आठ महीने', 'डेढ़ साल'।",
        "nudge_time": "रोज़ बात करने का समय, सुबह, दोपहर, शाम या रात कोई भी, जैसे 'सुबह 8 बजे' या 'शाम 7 बजे'।",
    }
    if field in ("child_age", "nudge_time"):
        r = _rules_extract(field, text)
        if not r.get("unclear"):
            return r
    j = await providers.chat_json(
        PERSONA,
        f'पापा ने कहा: "{text}"\nइसमें से निकालो: {hints[field]}\n'
        'JSON: {"value": "<देवनागरी में मान, या null अगर साफ़ नहीं>", "unclear": true/false}',
    )
    if j and j.get("value") and not j.get("unclear"):
        return {"value": j.get("value"), "unclear": False}
    # LLM unsure: for a short answer with no question in it, fall back to the rules
    if field in ("name", "child_name") and len(text.split()) <= 6 and not has(norm(text), [" क्या ", " kya ", " कौन ", " kaun "]):
        r = _rules_extract(field, text)
        if not r.get("unclear"):
            return r
    # age and time are only read back and shown, so accept what he said rather than getting stuck;
    # the confirm step ("सही है?") lets him correct it
    if field in ("child_age", "nudge_time") and len(text) <= 40:
        return {"value": to_devanagari(text).strip(" ।.,!?"), "unclear": False}
    if j:
        return {"unclear": True}

    return _rules_extract(field, text)


def _rules_extract(field: str, text: str) -> dict:
    t = norm(text)
    if field in ("name", "child_name"):
        v = rule_name(text)
        return {"value": v, "unclear": not v}
    if field == "child_age":
        months = has(t, ["महीन", "mahin", "month"])
        if has(t, ["डेढ़", "dedh", "dhedh"]):
            return {"value": "डेढ़ साल", "unclear": False}
        if has(t, ["ढाई", "dhai"]):
            return {"value": "ढाई साल", "unclear": False}
        m = re.search(r"\d+", t)
        n = int(m.group()) if m else next((v for k, v in HINDI_NUM.items() if f" {k} " in t), None)
        if n is None or (not months and n > 6):
            return {"unclear": True}
        return {"value": hindi_age(n, months), "unclear": False}
    if field == "nudge_time":
        m = re.search(r"\d+", t)
        n = int(m.group()) if m else next((v for k, v in HINDI_NUM.items() if f" {k} " in t), None)
        if n is None:
            return {"unclear": True}
        period = "सुबह"
        if has(t, ["शाम", "sham", "shaam", "evening"]):
            period = "शाम"
        elif has(t, ["रात", "raat", "night"]):
            period = "रात"
        elif has(t, ["दोपहर", "dopahar", "afternoon"]):
            period = "दोपहर"
        return {"value": f"{period} {n} बजे", "unclear": False}
    return {"unclear": True}


# ---------- nudge ----------
MORE = ["कुछ और", "दूसरा काम", "और कुछ", "बदल", "kuch aur", "kuchh aur", "dusra kaam", "doosra kaam",
        "aur kuch", "badal", "something else", "change"]
PICK1 = [" पहला ", " पहले वाला ", " pehla ", " pahla ", " first ", " 1 "]
PICK2 = [" दूसरा ", " दूसरे वाला ", " dusra ", " doosra ", " second ", " 2 "]
ACCEPT = ["ठीक", "हाँ", "हां", "पक्का", "करूँगा", "करूंगा", "चलेगा", "बढ़िया", "theek", "thik", "haan",
          "pakka", "karunga", "chalega", "ok", "okay", "done deal", "zaroor", "ज़रूर", "जरूर"]


async def nudge_intent(text: str, has_alts: bool) -> str:
    """accept | more | pick1 | pick2 | checkin | unclear"""
    if is_noise(text):
        return "unclear"
    t = norm(text)
    if has_alts and has(t, PICK1):
        return "pick1"
    if has_alts and has(t, PICK2):
        return "pick2"
    if has(t, MORE):
        return "more"
    j = await providers.chat_json(
        PERSONA,
        f'सुबह पापा को आज का काम बताया गया। पापा ने कहा: "{text}"\n'
        "उसका इरादा चुनो: accept (काम मंज़ूर), more (कोई और काम चाहिए), "
        "checkin (वो बता रहा है कि काम कैसा रहा), unclear (समझ नहीं आया / शोर)।\n"
        'JSON: {"intent": "accept|more|checkin|unclear"}',
    )
    if j and j.get("intent") in ("accept", "more", "checkin", "unclear"):
        return j["intent"]
    if outcome_rules(text) not in ("unclear", "later"):
        return "checkin"
    if has(t, ACCEPT):
        return "accept"
    return "unclear"


# ---------- evening check-in ----------
LATER = ["कल करूँगा", "कल करूंगा", "कल कर", "kal karunga", "kal karoonga", "kal kar"]
DIDNT = ["नहीं हुआ", "नहीं किया", "नहीं कर पाया", "नहीं हो पाया", "नही हुआ", "नही किया", "टाइम नहीं",
         "समय नहीं", "भूल गया", "nahi hua", "nahin hua", "nai hua", "nahi kiya", "nahin kiya",
         "nahi kar paya", "nahi ho paya", "time nahi", "bhool gaya", "bhul gaya", "didn't", "not done"]
STRUGGLE = ["मुश्किल", "रोई", "रोया", "रो रही", "रो रहा", "नहीं मान", "नहीं मानी", "गुस्सा", "दिक्कत",
            "परेशान", "ज़िद", "जिद", "बिखर", "गिरा", "mushkil", "roi", "roya", "ro rahi",
            "ro raha", "nahi maan", "nahi mani", "gussa", "dikkat", "pareshan", "zid", "jid", "bikhar",
            "gira", "hard", "tough", "problem", "struggle"]
DID = ["हो गया", "होगया", "किया", "कर दिया", "कर लिया", "खिलाया", "नहलाया", "नेहलाया", "सुलाया", "सुनाई",
       "सुनाया", "गाया", "खेला", "खेले", "बनाया", "बनाई", "धुलाया", "बदले", "समेटे", "काटे", "लगाया",
       "मज़ा", "मजा", "अच्छा", "बढ़िया", "ho gaya", "hogaya", "kiya", "kar diya", "kar liya", "khilaya",
       "nahlaya", "nehlaya", "nehalaya", "sulaya", "sunaya", "sunai", "khela", "khele", "banaya", "banai",
       "dhulaya", "maza", "mazaa", "accha", "achha", "acha", "badhiya", "done"]


def outcome_rules(text: str) -> str:
    t = norm(text)
    if has(t, LATER):
        return "later"
    if has(t, DIDNT):
        return "didnt"
    if has(t, STRUGGLE):
        return "struggled"
    if has(t, DID):
        return "did"
    return "unclear"


def feeling_rules(text: str) -> str:
    t = norm(text)
    if has(t, ["गुस्सा", "चिढ़", "gussa", "irritat", "chid"]):
        return "झुंझलाया"
    if has(t, ["थक", "thak", "tired"]):
        return "थका हुआ"
    if has(t, ["डर", "घबरा", "dar ", "ghabra", "nervous"]):
        return "घबराया"
    if has(t, ["मज़ा", "मजा", "खुश", "ख़ुश", "अच्छा", "बढ़िया", "हँस", "maza", "khush", "accha",
               "achha", "acha", "badhiya", "has"]):
        return "ख़ुश"
    return "ठीक"


async def checkin(text: str, p: dict, task: dict, easier: dict, first_time_if_done: bool) -> dict:
    """Returns {outcome, feeling, text_dev, reply, caption}."""
    if is_noise(text):
        return {"outcome": "unclear"}
    name, child = p["name"], p["child_name"]
    j = await providers.chat_json(
        PERSONA,
        f"पापा: {name}। बच्चा: {child} ({p['child_age']})।\n"
        f"आज का काम था: \"{task['text']}\" (श्रेणी: {task['category']})।\n"
        f"शाम को पूछा 'आज का काम कैसा रहा?' पापा ने कहा: \"{text}\"\n"
        + (f"अगर काम हुआ तो ये {child} के साथ इस तरह का काम पहली बार है, तो 'पहली बार' ज़रूर कहो।\n" if first_time_if_done
           else "ये पहली बार नहीं है, इसलिए 'पहली बार' या 'पहला' मत कहो।\n") +
        f"कल का आसान काम (अगर struggled/didnt): \"{easier['text']}\"। टिप: \"{task['tip']}\"\n\n"
        "1) outcome चुनो: did (कर लिया), struggled (किया पर मुश्किल हुई), didnt (नहीं हुआ), "
        "later (कल करेगा), unclear (transcript बेमतलब / शोर / बहुत छोटा, अंदाज़ा मत लगाओ)।\n"
        "2) feeling: एक शब्द देवनागरी में (ख़ुश, घबराया, थका हुआ, झुंझलाया, गर्व, ठीक)।\n"
        "3) text_dev: पापा की बात देवनागरी में (Roman हो तो लिप्यंतरण करो, अर्थ मत बदलो)।\n"
        f"4) reply: ज़्यादा से ज़्यादा 35 शब्द (सख़्त सीमा), पापा को '{name} भाई' कहकर, बच्चे का नाम लेकर:\n"
        "   did: उसके अपने शब्दों से जश्न मनाओ; पहली बार हो तो 'पहली बार' कहो; बताओ पोटली में रख लिया।\n"
        "   struggled: 'पहली बार सबके साथ ऐसा होता है।' + सिर्फ़ एक छोटी टिप + कल का आसान काम (छोटा करके)।\n"
        "   didnt: 'कोई बात नहीं, कल छोटी सी कोशिश करें?' + कल का आसान काम। कोई guilt नहीं।\n"
        "   later: हल्का-फुल्का हौसला।\n"
        f"5) caption: पोटली के लिए छोटा हिंदी शीर्षक, जैसे '{name} ने {child} को खाना खिलाया'।\n"
        'JSON: {"outcome": "...", "feeling": "...", "text_dev": "...", "reply": "...", "caption": "..."}',
    )
    if j and j.get("outcome") in ("did", "struggled", "didnt", "later", "unclear"):
        if j["outcome"] == "unclear":
            return {"outcome": "unclear"}
        return {
            "outcome": j["outcome"],
            "feeling": j.get("feeling") or feeling_rules(text),
            "text_dev": j.get("text_dev") or to_devanagari(text),
            "reply": j.get("reply") or "",
            "caption": j.get("caption") or f"{child} के साथ: {task['category']}",
        }

    outcome = outcome_rules(text)
    if outcome == "unclear":
        return {"outcome": "unclear"}
    s = snippet(text)
    if outcome == "did":
        first = f"{child} के साथ ये पहली बार हुआ! " if first_time_if_done else ""
        reply = f"वाह {name} भाई! \"{s}\", ये सुनकर दिल ख़ुश हो गया। {first}आप वो पापा हैं जो कोशिश करते हैं। पोटली में रख लिया।"
    elif outcome == "struggled":
        reply = f"{name} भाई, पहली बार सबके साथ ऐसा होता है। एक टिप: {task['tip']} कल बस इतना कीजिए: {easier['text']}"
    elif outcome == "didnt":
        reply = f"कोई बात नहीं {name} भाई, कल छोटी सी कोशिश करें? कल बस इतना: {easier['text']}"
    else:
        reply = f"ठीक है {name} भाई, कल पक्का! {child} को आपका इंतज़ार रहेगा।"
    return {
        "outcome": outcome,
        "feeling": feeling_rules(text),
        "text_dev": to_devanagari(text),
        "reply": reply,
        "caption": f"{child} के साथ {task['category']}: {s}",
    }


# ---------- पूछो ----------
MEDICAL = ["बुखार", "दवा", "दवाई", "उल्टी", "दस्त", "खांसी", "खाँसी", "साँस", "सांस", "दौरा", "चोट", "खून",
           "दर्द", "डॉक्टर", "bukhar", "fever", "dawa", "dawai", "medicine", "ulti", "vomit", "dast",
           "loose motion", "khansi", "cough", "saans", "breath", "chot", "khoon", "dard", "doctor", "dose",
           "rash", "दाने", "daane", "infection", "पीलिया", "jaundice"]
DISTRESS = ["थक गया हूँ", "हार गया", "अकेला", "बोझ", "टेंशन", "डिप्रेशन", "मन नहीं लगता", "रोना आता",
            "बर्दाश्त नहीं", "मर जा", "जीना नहीं", "thak gaya hoon", "haar gaya", "akela", "bojh", "tension",
            "depress", "man nahi lagta", "rona aata", "bardasht nahi", "mar ja", "jeena nahi", "hopeless"]
FAQ = [
    (["रात", "उठता", "उठती", "नींद", "सोता नहीं", "सोती नहीं", "raat", "uthta", "uthti", "neend", "sleep"],
     "{name} भाई, छोटे बच्चे रात में उठते ही हैं। रोज़ एक ही समय और एक ही क्रम रखिए: ब्रश, कहानी, बत्ती धीमी। उठे तो बत्ती मत जलाइए, धीरे से पीठ सहलाइए। आप उठेंगे तो मम्मी को भी आराम मिलेगा।"),
    (["रो", "चुप", "ज़िद", "जिद", "गुस्सा", "ro ", "rota", "roti hai", "chup", "zid", "jid", "tantrum"],
     "{name} भाई, पहले नीचे बैठकर बच्चे की आँख के बराबर आइए। नाम लेकर धीरे से कहिए 'मैं हूँ ना'। डाँटिए मत, गले लगाइए। ध्यान बँटाइए: खिड़की से बाहर दिखाइए या कोई गाना शुरू कीजिए।"),
    (["खाता नहीं", "खाती नहीं", "खाना नहीं", "भूख", "khata nahi", "khati nahi", "khana nahi", "bhookh", "eat"],
     "{name} भाई, ज़बरदस्ती मत कीजिए। थोड़ा-थोड़ा दीजिए और साथ बैठकर ख़ुद भी खाइए, बच्चे देखकर सीखते हैं। कौर को रेलगाड़ी बनाइए, छुक-छुक! वज़न घट रहा हो तो आँगनवाड़ी या डॉक्टर से मिलिए।"),
    (["नहा", "पानी से डर", "naha", "nahana", "bath", "pani se dar"],
     "{name} भाई, पानी गुनगुना रखिए और पहले कलाई पर जाँचिए। एक खिलौना पानी में डाल दीजिए और गाना गाइए। पहले बस हाथ-पैर धोइए, धीरे-धीरे आदत बनेगी।"),
    (["लोग", "शर्म", "औरतों का काम", "मज़ाक", "log", "sharam", "aurton ka kaam", "mazaak", "kya kahenge"],
     "{name} भाई, बच्चे को प्यार करना मर्दानगी है, कमज़ोरी नहीं। आपके बच्चे को याद रहेगा कि पापा ने खाना खिलाया था, लोगों की बातें याद नहीं रहेंगी। दोस्त tab में देखिए, आप जैसे बहुत पापा यही कर रहे हैं।"),
    (["टाइम नहीं", "समय नहीं", "ड्यूटी", "थक", "time nahi", "samay nahi", "duty", "thak"],
     "{name} भाई, बड़ा काम नहीं चाहिए। घर आकर बस 5 मिनट, phone दूर, बच्चे के साथ। ये 5 मिनट बच्चे के लिए पूरे दिन से बड़े होते हैं।"),
]


async def answer(text: str, p: dict) -> dict:
    if is_noise(text):
        return {"unclear": True}
    name, child = p.get("name") or "भाई", p.get("child_name") or "बच्चा"
    t = norm(text)
    j = await providers.chat_json(
        PERSONA,
        f"पापा: {name}। बच्चा: {child} ({p.get('child_age')})।\n"
        f"पापा का सवाल: \"{text}\"\n"
        "नियम: जवाब बोलकर 40 सेकंड से कम (70 शब्दों से कम), व्यावहारिक, गर्मजोशी भरा।\n"
        "सेहत/बीमारी/दवा की बात हो तो दवा या डोज़ कभी मत बताओ, डॉक्टर या आशा दीदी के पास जाने को कहो, "
        "और ख़तरे के लक्षण (तेज़ बुखार, साँस की दिक्कत, सुस्ती) हों तो आज ही दिखाने को कहो।\n"
        "अगर पापा ख़ुद परेशान, थका या दुखी लगे तो पहले उसका हाल समझो और उसे किसी भरोसे वाले से बात करने को कहो; "
        "ज़रूरत हो तो Tele-MANAS 14416 (फ़्री) बताओ।\n"
        "अगर सवाल बेमतलब या शोर लगे तो unclear true।\n"
        'JSON: {"answer": "...", "medical": true/false, "distress": true/false, "unclear": true/false}',
    )
    if j and (j.get("answer") or j.get("unclear")):
        if j.get("unclear"):
            return {"unclear": True}
        return {"answer": j["answer"], "medical": bool(j.get("medical")), "distress": bool(j.get("distress"))}

    if has(t, DISTRESS):
        return {"distress": True, "answer": f"{name} भाई, सुनकर लगा आप पर बहुत बोझ है। आप अकेले नहीं हैं। आज किसी भरोसे वाले से, किसी दोस्त, भाई या अपनी पत्नी से दिल की बात कीजिए। चाहें तो Tele-MANAS पर 14416 पर फ़्री में बात कर सकते हैं।"}
    if has(t, MEDICAL):
        return {"medical": True, "answer": f"{name} भाई, ये सेहत की बात है, इसलिए दवा या डोज़ मैं नहीं बताऊँगा। {child} को डॉक्टर या अपनी आशा दीदी को दिखाइए। तेज़ बुखार हो, साँस में दिक्कत हो या बच्चा सुस्त लगे तो आज ही दिखाइए।"}
    for keys, reply in FAQ:
        if has(t, keys):
            return {"answer": reply.format(name=name)}
    if len(t.split()) < 3:
        return {"unclear": True}
    return {"answer": f"{name} भाई, अच्छा सवाल है। थोड़ा और बताइए: ये कब होता है, और {child} उस वक़्त क्या करता है? तब मैं सही तरीका बता पाऊँगा।"}


# ---------- weekly story ----------
async def weekly_story(p: dict, week_entries: list[dict], mother: list[dict]) -> str:
    name, child = p["name"], p["child_name"]
    done = [e for e in week_entries if e["outcome"] in ("did", "struggled")]
    lines = []
    for e in sorted(done, key=lambda e: e["d"]):
        wd = WEEKDAYS[date.fromisoformat(e["d"]).weekday()]
        lines.append(f"{wd}: {e['caption']} (पापा के शब्द: \"{e['text_dev']}\"){' [पहली बार]' if e['first_time'] else ''}")
    mom = mother[0]["message"] if mother else ""
    j = await providers.chat_json(
        PERSONA,
        f"पापा: {name}। बच्चा: {child}।\nइस हफ़्ते के check-ins:\n" + "\n".join(lines or ["(कोई नहीं)"]) +
        (f"\nमम्मी का संदेश: \"{mom}\"" if mom else "") +
        "\n\nइनसे 'इस हफ़्ते की कहानी' लिखो: बोलकर लगभग 60 सेकंड (110-140 शब्द), गर्मजोशी भरी, "
        "पापा के अपने शब्दों और 'पहली बार' वाले पलों का ज़िक्र करते हुए। सिर्फ़ असली check-ins का इस्तेमाल करो, कुछ नया मत गढ़ो। "
        "आख़िर में: 'आप वो पापा हैं जो कोशिश करते हैं।'\n"
        'JSON: {"story": "..."}',
    )
    if j and j.get("story"):
        return j["story"]

    if not done:
        return (f"{name} भाई, इस हफ़्ते की कहानी अभी शुरू हुई है। एक छोटा सा काम कीजिए, "
                f"और अगले रविवार {child} के साथ आपकी कहानी यहाँ होगी। आप वो पापा हैं जो कोशिश करते हैं।")
    parts = [f"ये है {name} भाई और {child} की इस हफ़्ते की कहानी।"]
    for e in sorted(done, key=lambda e: e["d"]):
        wd = WEEKDAYS[date.fromisoformat(e["d"]).weekday()]
        ft = " और ये पहली बार था!" if e["first_time"] else "।"
        parts.append(f"{wd} को, {e['caption']}{ft}")
    parts.append(f"इस हफ़्ते {len(done)} बार {child} ने देखा कि पापा भी प्यार से ख़्याल रखते हैं।")
    if mom:
        parts.append(f"और मम्मी ने कहा: \"{mom}\"")
    parts.append("आप वो पापा हैं जो कोशिश करते हैं। अगले हफ़्ते, एक और छोटा कदम!")
    return " ".join(parts)
