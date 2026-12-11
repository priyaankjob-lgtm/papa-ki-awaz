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
| `TASK_HOURS`, `REMINDER_HOURS` | Optional | Task window (default 12 h) and when the reminder plays (default 6 h) |

Voice order: ElevenLabs → Sarvam → OpenAI → browser `speechSynthesis` (hi-IN). Data is stored in SQLite in the `papa-data` Docker volume.

### Field test mode (real fathers)

For a formative study with a small group of fathers, run with:

```bash
MULTI_USER=1 FIELD_MODE=1 ADMIN_KEY=<long-random-string> docker compose up --build
```

- **MULTI_USER=1**: each phone gets a random id in a cookie and its own SQLite file (`/data/users/<id>.db`). Fathers never see each other's data. If a father clears his browser data or switches phone, he starts fresh.
- **FIELD_MODE=1**: hides the demo toggle, the clock-skip button and the AI status pill, blocks `/api/demo` and `/api/skip`, and does not load the sample "other fathers".
- **ADMIN_KEY**: the field team can download everyone's data as JSON from `/api/admin/export?key=<ADMIN_KEY>` (ids are shortened). Keep the key private.

`render.yaml` deploys this mode on Render with a persistent disk.

---

## How the voice works

- **Voice only, no typing.** There is no visible text box. In **आज का काम** the mic is **hands-free**: after every spoken reply the app starts listening again by itself, until the task is settled (onboarding → task → accepted). Check-in, reminders and the next task restart the conversation.
- **Wispr Flow:** a hidden, always-focused input receives Wispr Flow dictation, and the app **auto-submits 1.5 seconds after the text stops changing**. On phones without Wispr Flow, the browser's Hindi speech recognition (hi-IN) does the same job.
- **Output:** every reply is **spoken automatically** in a Hindi male voice, with a large Devanagari caption and a 🔊 replay button. Listening pauses while the app speaks, and starting to speak interrupts it.
- **Indicator:** "सुन रहा हूँ…" while listening, "समझ रहा हूँ…" while thinking, "बोल रहा हूँ…" while the reply plays.
- **Mixed language:** accepts Devanagari, Roman Hindi or both. The original words are kept and a Devanagari version is stored. The coach always replies in simple spoken Hindi and never corrects his language.
- **Noise:** if a transcript is empty, too short or nonsensical, the app doesn't guess. It says "थोड़ा शोर है, फिर से बोलिए?". After two failures it highlights big tap chips.
- **Fallback chips** after every step: "हो गया ✅", "नहीं हुआ 😕", "कल करूँगा" (and "ठीक है / कुछ और", "हाँ / नहीं" where relevant).

## What's built (and works in this repo)

1. **Voice onboarding (under 60 s):** name → child's name → age → nudge time → confirms back ("तो आप रमेश हैं, और रिया की उम्र तीन साल है। सही है?") → asks consent to save notes privately. Roman names are converted to Devanagari.
2. **🎯 आज का काम (time-bound task):** one task from a **25-step ladder**: खेल → खाना खिलाना → सीखना-सिखाना (कहानी, गिनती, रंग) → सुलाना → घर के काम. Saying "कुछ और" offers two alternatives. When he says yes, a **12-hour timer** starts (`TASK_HOURS`), with **one spoken reminder half-way** (`REMINDER_HOURS`, also a browser notification). The next task arrives only when the timer ends.
3. **Check-in:** "आज का काम कैसा रहा?" The LLM classifies **did it / struggled / didn't / later** plus his feeling.
   - Did it → celebrates using his own words, saves to पोटली, marks a category's first success as **⭐ पहली बार**, moves one step up the ladder.
   - Struggled → "पहली बार सबके साथ ऐसा होता है।" + one tip + an easier version next time.
   - Didn't → "कोई बात नहीं, कल छोटी सी कोशिश करें?" + a smaller task. Never guilt.
   After the check-in, **आज का काम is locked with a countdown to the next task**; only **भैया से पूछो** is used until then.
4. **🙋 भैया से पूछो (Ask):** short spoken answers to everyday questions. Medical questions are always sent to a doctor or ASHA worker, and medicine doses are never given. If he sounds distressed, the coach responds with care and suggests talking to someone he trusts (Tele-MANAS 14416).
5. **👝 पोटली (Diary):** saved moments with date, Hindi caption, his own words, a ▶ play button, and highlighted "पहली बार" moments.
6. **इस हफ़्ते की कहानी:** a ~60-second spoken story built only from the week's real check-ins (and the mother's note), with soft background music (Web Audio) and a **WhatsApp share** button.
7. **🎁 इनाम (Rewards):** rewards for finishing tasks (1, 5, 10, 20 tasks) and for regular use (3-day and 7-day streaks). They are things for father and child, never cash: a lullaby with the child's name, a papa certificate to share on WhatsApp, a personal story, a bonus game ("पापा कहें"), a "हफ़्ते का हीरो" card. A new reward is announced by voice right after the check-in that unlocks it. Ask "मेरा अगला इनाम क्या है?" any time.
8. **Mother check-in (weekly, optional):** "इस हफ़्ते पापा ने क्या-क्या किया?" then a short appreciation message for him, which appears in पोटली and the Sunday story.
9. **Demo toggle:** preloads रमेश and रिया (3 years) with two weeks of check-ins, four "पहली बार" moments, a mother's note and a ready Sunday story. **समय आगे ⏩** jumps the clock to the reminder, then to the next task, so judges see the whole loop in 2 minutes.

### Coach persona
A warm, gently funny "बड़े भाई". Simple spoken Hindi in Devanagari, always uses the father's and child's names, praises identity ("आप वो पापा हैं जो कोशिश करते हैं।"). Rewards are moments with the child (a lullaby, a story, a certificate), not money or points. Tasks are framed as fun with the child, never as "helping the wife". Task wording is gender-neutral so it works for a son or a daughter.

### Prototype limits (honest list)
- It is a mobile-first **web app**. The reminder and next-task nudges play while the app is open (and as browser notifications). Pushing them to a closed phone as WhatsApp voice notes is on the roadmap.
- There is no multi-user backend yet (single family per install).
- Without an LLM key, understanding uses keyword rules, so accents and unusual phrasing are handled much better with a key.

---

## Architecture

```
Browser (mobile web, Devanagari UI)
  ├─ Wispr Flow / 🎙️ browser STT ──► text box ──(1.5 s idle)──► POST /api/turn
  └─ ◄── reply text ──► POST /api/tts ──► ElevenLabs / Sarvam / OpenAI ──► audio  (fallback: browser hi-IN voice)

FastAPI (backend/app)
  ├─ main.py        API + onboarding / timed task / ask / rewards / mother flows
  ├─ coach.py       LLM prompts (persona, safety) + rule-based fallback, noise detection, Roman→Devanagari
  ├─ curriculum.py  25-task ladder with easier versions and tips
  ├─ providers.py   Claude / OpenAI-compatible LLM, ElevenLabs / Sarvam / OpenAI TTS
  ├─ rewards.py     task + streak rewards (lullaby, certificate, story, game, hero card)
  ├─ demo.py        रमेश + रिया demo data
  └─ db.py          SQLite (profile, task windows, पोटली entries, mother notes, stories)
```

Downstream dependencies: **Wispr Flow** (speech input), **Anthropic Claude** (understanding and replies), **ElevenLabs** (Hindi voice), browser Web Speech API (fallback STT/TTS).

## API (for reference)

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/state` | Profile, onboarding stage, today's task and phase |
| POST | `/api/turn` | One spoken turn: `{mode, text, chip?, extra?}` with mode `onboard`, `today`, `ask`, `rewards`, `mother_did`, `mother_msg` |
| POST | `/api/tts` | `{text}` → base64 audio (or null for browser voice) |
| GET | `/api/potli` | Diary entries, this week's story, mother notes |
| POST | `/api/story` | Build this week's story from real check-ins |
| GET | `/api/rewards` | Task and streak rewards, unlocked content |
| POST | `/api/demo`, `/api/skip` | Demo toggle, jump the clock to the next reminder / task |

## Built with Wispr Flow
The product requirements and prompts to the AI coding tool were dictated with Wispr Flow, and the app's own input is designed around Wispr Flow dictation.
