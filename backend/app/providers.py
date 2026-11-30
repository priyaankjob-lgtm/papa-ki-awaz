"""External providers. All optional.

Input speech is dictated as text by Wispr Flow (or the browser mic button), so
the server only needs:
  - an LLM (any OpenAI-compatible chat API) to understand Hinglish and write replies
  - a Hindi male TTS voice (Sarvam bulbul) to speak replies

Without keys the app still runs: rule-based understanding + the browser's
built-in hi-IN speech synthesis.
"""
import json
import os
import re

import httpx

SARVAM_API_KEY = os.getenv("SARVAM_API_KEY", "").strip()
SARVAM_TTS_MODEL = os.getenv("SARVAM_TTS_MODEL", "bulbul:v3")
SARVAM_TTS_SPEAKER = os.getenv("SARVAM_TTS_SPEAKER", "shubh")

ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "").strip()
ANTHROPIC_MODEL = os.getenv("ANTHROPIC_MODEL", "claude-haiku-5-5")

LLM_API_KEY = os.getenv("LLM_API_KEY", "").strip()
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/")
LLM_MODEL = os.getenv("LLM_MODEL", "gpt-4o-mini")

TIMEOUT = httpx.Timeout(40.0)


OPENAI_TTS_KEY = os.getenv("OPENAI_TTS_KEY", "").strip() or (
    LLM_API_KEY if "api.openai.com" in LLM_BASE_URL else ""
)
OPENAI_TTS_MODEL = os.getenv("OPENAI_TTS_MODEL", "gpt-4o-mini-tts")
OPENAI_TTS_VOICE = os.getenv("OPENAI_TTS_VOICE", "onyx")


ELEVENLABS_API_KEY = os.getenv("ELEVENLABS_API_KEY", "").strip()
ELEVENLABS_VOICE_ID = os.getenv("ELEVENLABS_VOICE_ID", "").strip()
ELEVENLABS_MODEL = os.getenv("ELEVENLABS_MODEL", "eleven_multilingual_v2")
_eleven_voice: str | None = ELEVENLABS_VOICE_ID or None


async def _pick_eleven_voice(client: httpx.AsyncClient) -> str | None:
    """No voice id configured: pick a male voice from the account, preferring Hindi/Indian ones."""
    global _eleven_voice
    if _eleven_voice:
        return _eleven_voice
    r = await client.get("https://api.elevenlabs.io/v1/voices", headers={"xi-api-key": ELEVENLABS_API_KEY})
    r.raise_for_status()
    best, best_score = None, -1
    for v in r.json().get("voices", []):
        labels = {k: str(val).lower() for k, val in (v.get("labels") or {}).items()}
        text = " ".join([v.get("name", "").lower(), *labels.values()])
        score = 0
        if labels.get("gender") == "male" or " male" in f" {text}":
            score += 4
        if "female" in text:
            score -= 10
        if any(w in text for w in ("hindi", "indian", "india")):
            score += 5
        if any(w in text for w in ("warm", "calm", "conversational", "friendly")):
            score += 1
        if score > best_score:
            best, best_score = v.get("voice_id"), score
    _eleven_voice = best
    print(f"[tts] elevenlabs voice: {best}", flush=True)
    return best


async def _eleven_tts(text: str) -> str | None:
    import base64

    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            voice = await _pick_eleven_voice(client)
            if not voice:
                return None
            r = await client.post(
                f"https://api.elevenlabs.io/v1/text-to-speech/{voice}?output_format=mp3_44100_128",
                headers={"xi-api-key": ELEVENLABS_API_KEY},
                json={
                    "text": text[:2500],
                    "model_id": ELEVENLABS_MODEL,
                    "voice_settings": {"stability": 0.5, "similarity_boost": 0.75},
                },
            )
            r.raise_for_status()
            return base64.b64encode(r.content).decode()
    except Exception as e:  # noqa: BLE001
        print(f"[tts] elevenlabs failed: {e}", flush=True)
        return None


def tts_provider() -> str:
    if ELEVENLABS_API_KEY:
        return "elevenlabs"
    if SARVAM_API_KEY:
        return "sarvam"
    if OPENAI_TTS_KEY:
        return "openai"
    return "browser"


def status() -> dict:
    llm = ANTHROPIC_MODEL if ANTHROPIC_API_KEY else (LLM_MODEL if LLM_API_KEY else None)
    return {"llm": llm, "tts": tts_provider()}


async def speak(text: str) -> dict | None:
    """Returns {"audio": base64, "mime": ...} or None so the browser speaks instead."""
    if not text:
        return None
    if ELEVENLABS_API_KEY:
        b64 = await _eleven_tts(text)
        if b64:
            return {"audio": b64, "mime": "audio/mpeg"}
    if SARVAM_API_KEY:
        b64 = await _sarvam_tts(text)
        if b64:
            return {"audio": b64, "mime": "audio/wav"}
    if OPENAI_TTS_KEY:
        b64 = await _openai_tts(text)
        if b64:
            return {"audio": b64, "mime": "audio/mpeg"}
    return None


async def _openai_tts(text: str) -> str | None:
    import base64

    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            r = await client.post(
                "https://api.openai.com/v1/audio/speech",
                headers={"Authorization": f"Bearer {OPENAI_TTS_KEY}"},
                json={
                    "model": OPENAI_TTS_MODEL,
                    "voice": OPENAI_TTS_VOICE,
                    "input": text[:4000],
                    "instructions": "Speak in natural, warm, conversational Hindi like a friendly elder brother from North India. Relaxed pace.",
                    "response_format": "mp3",
                },
            )
            r.raise_for_status()
            return base64.b64encode(r.content).decode()
    except Exception as e:  # noqa: BLE001
        print(f"[tts] openai failed: {e}", flush=True)
        return None


async def _sarvam_tts(text: str) -> str | None:
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            r = await client.post(
                "https://api.sarvam.ai/text-to-speech",
                headers={"api-subscription-key": SARVAM_API_KEY},
                json={
                    "text": text[:2400],
                    "language_code": "hi-IN",
                    "speaker": SARVAM_TTS_SPEAKER,
                    "model": SARVAM_TTS_MODEL,
                },
            )
            r.raise_for_status()
            audios = r.json().get("audios") or []
            return audios[0] if audios else None
    except Exception as e:  # noqa: BLE001
        print(f"[tts] sarvam failed: {e}", flush=True)
        return None


def _parse(content: str) -> dict | None:
    m = re.search(r"\{.*\}", content or "", re.S)
    return json.loads(m.group(0)) if m else None


async def _anthropic(system: str, user: str) -> dict | None:
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            r = await client.post(
                "https://api.anthropic.com/v1/messages",
                headers={"x-api-key": ANTHROPIC_API_KEY, "anthropic-version": "2023-06-01"},
                json={
                    "model": ANTHROPIC_MODEL,
                    "max_tokens": 1500,
                    "thinking": {"type": "disabled"},
                    "system": system,
                    "messages": [{"role": "user", "content": user}],
                },
            )
            r.raise_for_status()
            text = "".join(b.get("text", "") for b in r.json().get("content", []))
            return _parse(text)
    except Exception as e:  # noqa: BLE001
        print(f"[llm] anthropic failed: {e}", flush=True)
        return None


async def chat_json(system: str, user: str) -> dict | None:
    """LLM call that must return one JSON object. Claude first, then any OpenAI-compatible API."""
    if ANTHROPIC_API_KEY:
        return await _anthropic(system, user)
    if not LLM_API_KEY:
        return None
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            r = await client.post(
                f"{LLM_BASE_URL}/chat/completions",
                headers={"Authorization": f"Bearer {LLM_API_KEY}"},
                json={
                    "model": LLM_MODEL,
                    "temperature": 0.5,
                    "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                },
            )
            r.raise_for_status()
            content = r.json()["choices"][0]["message"]["content"]
            m = re.search(r"\{.*\}", content, re.S)
            return json.loads(m.group(0)) if m else None
    except Exception as e:  # noqa: BLE001
        print(f"[llm] failed: {e}", flush=True)
        return None
