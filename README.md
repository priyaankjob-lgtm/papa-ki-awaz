# पापा की आवाज़ (Papa Ki Awaz)

**A Hindi voice coach that helps Indian fathers of children aged 0–6 take on daily childcare, one small task at a time. Everything works by speaking and listening.**

Built for the Wispr × Scaler Hackathon, Round 2. Theme: **Inclusive education** (early childhood and gender roles at home).

In most Indian homes, feeding, bathing and putting a child to sleep is still "mother's work". Children learn gender roles by watching their parents before they ever start school. Parenting workshops reach a father once, on paper. Papa Ki Awaz is what shows up every day: a 30-second morning task, an evening voice check-in, and a warm "बड़े भाई" voice that celebrates him, in his own Hinglish.

---

## Run it

```bash
docker compose up
```

Then open **http://localhost:8000** (Chrome works best).

No keys are needed to start. Without keys the app understands speech with built-in Hindi/Hinglish rules and speaks with the browser's Hindi voice. To get the full experience, copy `.env.example` to `.env` and add keys:

```bash
cp .env.example .env   # then fill in the keys
docker compose up --build
```

### Environment variables

| Variable | Needed? | What it does |
|---|---|---|
| `ANTHROPIC_API_KEY` | Recommended | Claude understands Hinglish/Roman Hindi, classifies check-ins, writes replies, answers questions, writes the Sunday story |
| `ANTHROPIC_MODEL` | Optional | Default `claude-haiku-5-5` |
| `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL` | Optional | Use any OpenAI-compatible API instead of Claude (OpenAI, Groq, Gemini) |
| `ELEVENLABS_API_KEY` | Recommended | Natural Hindi male voice for every reply |
| `ELEVENLABS_VOICE_ID` | Optional | Choose the voice. If empty, a male voice (preferring Hindi/Indian) is picked from your account |
| `ELEVENLABS_MODEL` | Optional | Default `eleven_multilingual_v2` |
| `SARVAM_API_KEY`, `SARVAM_TTS_SPEAKER` | Optional | Alternative Hindi voice (Sarvam bulbul) |
| `OPENAI_TTS_KEY` | Optional | Alternative voice (OpenAI TTS, "onyx") |

Voice order: ElevenLabs → Sarvam → OpenAI → browser `speechSynthesis` (hi-IN). Data is stored in SQLite in the `papa-data` Docker volume.

---

## How the voice works

- **Input:** the father speaks and **Wispr Flow** dictates it as text into one large, auto-focused box ("बोलिए…"). The app **auto-submits 1.5 seconds after the text stops changing**, so nothing needs to be typed or tapped. On phones without Wispr Flow, the 🎙️ button uses the browser's Hindi speech recognition and feeds the same box.
- **Output:** every reply is **spoken automatically** in a Hindi male voice, with a large Devanagari caption and a 🔊 replay button.
- **Indicator:** "सुन रहा हूँ…" while he is speaking, "समझ रहा हूँ…" while thinking, "बोल रहा हूँ…" while the reply plays. Starting to speak interrupts the reply.
- **Mixed language:** accepts Devanagari, Roman Hindi or both. The original words are kept and a Devanagari version is stored. The coach always replies in simple spoken Hindi and never corrects his language.
- **Noise:** if a transcript is empty, too short or nonsensical, the app doesn't guess. It says "थोड़ा शोर है, फिर से बोलिए?". After two failures it highlights big tap chips.
- **Fallback chips** after every step: "हो गया ✅", "नहीं हुआ 😕", "कल करूँगा" (and "ठीक है / कुछ और", "हाँ / नहीं" where relevant).

## What's built (and works in this repo)

1. **Voice onboarding (under 60 s):** name → child's name → age → nudge time → confirms back ("तो आप रमेश हैं, और रिया की उम्र तीन साल है। सही है?") → asks consent to save notes privately. Roman names are converted to Devanagari.
2. **आज (Today):** one task from a **25-step ladder**: खेल → खाना खिलाना → सीखना-सिखाना (कहानी, गिनती, रंग) → सुलाना → घर के काम. Saying "कुछ और" offers two alternatives ("पहला / दूसरा").
3. **Evening check-in:** "आज का काम कैसा रहा?" The LLM classifies **did it / struggled / didn't / later** plus his feeling.
   - Did it → celebrates using his own words, saves to पोटली, marks a category's first success as **⭐ पहली बार**, moves one step up the ladder.
   - Struggled → "पहली बार सबके साथ ऐसा होता है।" + one tip + an easier version tomorrow.
   - Didn't → "कोई बात नहीं, कल छोटी सी कोशिश करें?" + a smaller task. Never guilt.
4. **पूछो (Ask):** short spoken answers to everyday questions. Medical questions are always sent to a doctor or ASHA worker, and medicine doses are never given. If he sounds distressed, the coach responds with care and suggests talking to someone he trusts (Tele-MANAS 14416).
5. **पोटली (Diary):** saved moments with date, Hindi caption, his own words, a ▶ play button, and highlighted "पहली बार" moments.
6. **इस हफ़्ते की कहानी:** a ~60-second spoken story built only from the week's real check-ins (and the mother's note), with soft background music (Web Audio) and a **WhatsApp share** button.
7. **दोस्त (Dad Circle, mocked):** 7 seeded notes from other fathers. He can say or tap "शाबाश!". Sharing his own moment asks for consent every time.
8. **Mother check-in (weekly, optional):** "इस हफ़्ते पापा ने क्या-क्या किया?" then a short appreciation message for him, which appears in पोटली and the Sunday story.
9. **Demo toggle:** preloads रमेश and रिया (3 years) with two weeks of check-ins, four "पहली बार" moments, a mother's note and a ready Sunday story. The **अगला दिन ⏭** button moves to the next day so judges can see the full loop in 2 minutes.

### Coach persona
A warm, gently funny "बड़े भाई". Simple spoken Hindi in Devanagari, always uses the father's and child's names, praises identity ("आप वो पापा हैं जो कोशिश करते हैं।"), not points. No badges, cash or leaderboards. Tasks are framed as fun with the child, never as "helping the wife". Task wording is gender-neutral so it works for a son or a daughter.

### Prototype limits (honest list)
- It is a mobile-first **web app**. Real morning nudges at his chosen time (WhatsApp voice note / push) are on the roadmap. Today the nudge appears when he opens the app.
- Dad Circle posts are seeded samples. There is no multi-user backend yet (single family per install).
- Without an LLM key, understanding uses keyword rules, so accents and unusual phrasing are handled much better with a key.

---

## Architecture

```
Browser (mobile web, Devanagari UI)
  ├─ Wispr Flow / 🎙️ browser STT ──► text box ──(1.5 s idle)──► POST /api/turn
  └─ ◄── reply text ──► POST /api/tts ──► ElevenLabs / Sarvam / OpenAI ──► audio  (fallback: browser hi-IN voice)

FastAPI (backend/app)
  ├─ main.py        API + onboarding / today / ask / circle / mother flows
  ├─ coach.py       LLM prompts (persona, safety) + rule-based fallback, noise detection, Roman→Devanagari
  ├─ curriculum.py  25-task ladder with easier versions and tips
  ├─ providers.py   Claude / OpenAI-compatible LLM, ElevenLabs / Sarvam / OpenAI TTS
  ├─ demo.py        रमेश + रिया demo data
  └─ db.py          SQLite (profile, days, पोटली entries, circle, mother notes, stories)
```

Downstream dependencies: **Wispr Flow** (speech input), **Anthropic Claude** (understanding and replies), **ElevenLabs** (Hindi voice), browser Web Speech API (fallback STT/TTS).

## API (for reference)

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/state` | Profile, onboarding stage, today's task and phase |
| POST | `/api/turn` | One spoken turn: `{mode, text, chip?, extra?}` with mode `onboard`, `today`, `ask`, `circle`, `mother_did`, `mother_msg`, `share_confirm` |
| POST | `/api/tts` | `{text}` → base64 audio (or null for browser voice) |
| GET | `/api/potli` | Diary entries, this week's story, mother notes |
| POST | `/api/story` | Build this week's story from real check-ins |
| GET / POST | `/api/circle`, `/api/circle/{id}/shabash` | Dad Circle |
| POST | `/api/demo`, `/api/next-day` | Demo toggle, move to next day |

## Built with Wispr Flow
The product requirements and prompts to the AI coding tool were dictated with Wispr Flow, and the app's own input is designed around Wispr Flow dictation.
