// Papa Ki Awaz: voice-only client.
// Input: the phone/browser mic (hands-free in "आज का काम" until the task is settled), or Wispr Flow,
// which types speech into a hidden box. Text is sent 1.5 s after it stops changing.
// Output: every reply is spoken aloud with a large Devanagari caption.

const $ = (s) => document.querySelector(s);
const el = (tag, cls, html) => { const e = document.createElement(tag); if (cls) e.className = cls; if (html != null) e.innerHTML = html; return e; };
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

let S = null;            // server state
let tab = "today";
let flow = null;         // temporary flow: {mode, extra, chips}
let fails = {};          // unclear-input count per mode
let timer = null;        // 1.5 s auto-submit timer
let busy = false;
let audioEl = null;
let music = null;
let lastSpoken = "";
let askLog = [];
let lastText = "";
let handsFree = false;   // keep listening after each reply
let clockOffset = 0;     // server clock - browser clock (ms)
let started = false;
// Wispr mode: only Wispr Flow types into the hidden box; the browser mic stays off.
// On by default on computers (no touch screen), off on phones.
let wisprMode = (() => {
  try { const v = localStorage.getItem("wisprMode"); if (v !== null) return v === "1"; } catch (e) {}
  return !("ontouchstart" in window);
})();

const CHIP_CODES = {
  "हो गया ✅": "did", "नहीं हुआ 😕": "didnt", "कल करूँगा": "later",
  "ठीक है 👍": "accept", "कुछ और 🔄": "more", "पहला 1️⃣": "pick1", "दूसरा 2️⃣": "pick2",
  "हाँ ✅": "yes", "नहीं ❌": "no", "शाबाश! 👏": "shabash",
};
const ASK_CHIPS = ["बच्चा रात को बार-बार उठता है, क्या करूँ?", "बच्चा खाना नहीं खाता", "लोग कहेंगे ये औरतों का काम है"];
const TAB_INTRO = {
  potli: "ये आपकी पोटली है। कहानी सुननी हो तो 'कहानी' बोलिए।",
  rewards: "ये हैं आपके इनाम। काम पूरा करने पर और रोज़ लगातार करने पर नए इनाम खुलते हैं। पूछिए, 'मेरा अगला इनाम क्या है?'",
  ask: "बच्चे के बारे में कुछ भी पूछिए। जैसे, बच्चा रात को बार-बार उठता है, क्या करूँ?",
};

// ---------------- API ----------------
async function api(path, body) {
  const r = await fetch(path, body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  return r.json();
}
const serverNow = () => Date.now() + clockOffset;
const ts = (s) => (s ? Date.parse(s) : null);

// ---------------- indicator ----------------
function setIndicator(kind, text) {
  $("#indicator").className = "indicator " + kind;
  $("#indicatorText").textContent = text || {
    idle: "बोलने के लिए 🎙️ दबाइए", listening: "सुन रहा हूँ… बोलिए", speaking: "बोल रहा हूँ…", thinking: "समझ रहा हूँ…",
  }[kind];
}

// ---------------- speech output ----------------
function stopSpeaking() {
  if (audioEl) { audioEl.onended = null; audioEl.pause(); audioEl = null; }
  if (window.speechSynthesis) speechSynthesis.cancel();
  stopMusic();
}

function pickHindiVoice() {
  const vs = speechSynthesis.getVoices().filter((v) => v.lang && v.lang.toLowerCase().startsWith("hi"));
  return vs.find((v) => /male|madhur|hemant|prabhat/i.test(v.name) && !/female/i.test(v.name)) || vs[0] || null;
}

async function speak(text, opts = {}) {
  stopListening();
  stopSpeaking();
  lastSpoken = text;
  if (!text) return afterSpeech();
  setIndicator("speaking");
  if (opts.music) startMusic();
  const done = () => { stopMusic(); afterSpeech(); };
  if (S && S.status && S.status.tts !== "browser") {
    try {
      const r = await api("/api/tts", { text });
      if (r.audio) {
        audioEl = new Audio(`data:${r.mime || "audio/wav"};base64,${r.audio}`);
        audioEl.onended = done;
        await audioEl.play();
        return;
      }
    } catch (e) { console.warn("tts failed", e); }
  }
  if (!window.speechSynthesis) return done();
  const u = new SpeechSynthesisUtterance(text);
  u.lang = "hi-IN";
  const v = pickHindiVoice();
  if (v) u.voice = v;
  u.rate = 0.95;
  u.pitch = 0.9;
  u.onend = done;
  u.onerror = done;
  speechSynthesis.speak(u);
}

function afterSpeech() {
  setIndicator("idle");
  focusBox();
  // small pause so the mic doesn't catch the tail of our own voice
  if (handsFree) setTimeout(() => { if (handsFree && !busy && !audioEl) startListening(); }, 700);
}

// ignore text that is just our own last reply picked up by the mic (echo)
function isEcho(text) {
  const words = (t) => (t || "").replace(/[^\u0900-\u097Fa-zA-Z0-9\s]/g, " ").split(/\s+/).filter((w) => w.length > 1);
  const said = words(text);
  if (!said.length || !lastSpoken) return false;
  const spoken = new Set(words(lastSpoken));
  const hit = said.filter((w) => spoken.has(w)).length;
  return said.length >= 3 && hit / said.length >= 0.7;
}

function say(text, opts) {
  $("#captionText").textContent = text;
  return speak(text, opts);
}

// soft music bed for the Sunday story (Web Audio, no files needed)
function startMusic() {
  try {
    const ctx = new (window.AudioContext || window.webkitAudioContext)();
    const gain = ctx.createGain();
    gain.gain.value = 0.035;
    gain.connect(ctx.destination);
    const chords = [[261.6, 329.6, 392.0], [220.0, 261.6, 329.6], [174.6, 220.0, 261.6], [196.0, 246.9, 293.7]];
    let i = 0;
    const play = () => {
      const t = ctx.currentTime;
      chords[i % chords.length].forEach((f, k) => {
        const o = ctx.createOscillator();
        const g = ctx.createGain();
        o.type = "sine";
        o.frequency.value = f;
        g.gain.setValueAtTime(0, t + k * 0.35);
        g.gain.linearRampToValueAtTime(1, t + k * 0.35 + 0.4);
        g.gain.linearRampToValueAtTime(0, t + 2.8);
        o.connect(g); g.connect(gain);
        o.start(t + k * 0.35); o.stop(t + 3);
      });
      i++;
    };
    play();
    music = { ctx, id: setInterval(play, 2800) };
  } catch (e) { /* no audio */ }
}
function stopMusic() {
  if (!music) return;
  clearInterval(music.id);
  music.ctx.close();
  music = null;
}

// ---------------- speech input ----------------
const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
let rec = null;
let silentTries = 0;

function focusBox() { if (started) $("#speech").focus({ preventScroll: true }); }

function startListening() {
  if (wisprMode) { setIndicator("listening", "Wispr Flow से बोलिए…"); focusBox(); return; }
  if (!SR || rec || busy) { setIndicator("listening", SR ? undefined : "बोलिए (Wispr Flow से)"); focusBox(); return; }
  rec = new SR();
  rec.lang = "hi-IN";
  rec.interimResults = true;
  rec.continuous = false;
  let heardSomething = false;
  $("#mic").className = "mic-orb on";
  setIndicator("listening");
  rec.onresult = (e) => {
    heardSomething = true;
    const t = Array.from(e.results).map((r) => r[0].transcript).join(" ");
    $("#speech").value = t;
    onTextChanged();
  };
  rec.onerror = () => {};
  rec.onend = () => {
    rec = null;
    $("#mic").className = "mic-orb";
    const pending = $("#speech").value.trim();
    if (pending) { submit(pending); return; }
    if (handsFree && !heardSomething && silentTries < 3) { silentTries++; startListening(); return; }
    silentTries = 0;
    setIndicator("idle");
  };
  try { rec.start(); } catch (e) { rec = null; }
}

function stopListening() {
  if (rec) { rec.onend = null; try { rec.abort(); } catch (e) {} rec = null; }
  $("#mic").className = "mic-orb";
}

function onTextChanged() {
  const v = $("#speech").value;
  if (!v.trim()) return;
  if (audioEl || (window.speechSynthesis && speechSynthesis.speaking)) stopSpeaking(); // barge-in
  setIndicator("listening");
  $("#heard").textContent = `🎙️ ${v}`;
  clearTimeout(timer);
  timer = setTimeout(() => submit($("#speech").value), 1500);
}

$("#speech").addEventListener("input", () => {   // Wispr Flow typing
  if (rec) stopListening();   // don't let the browser mic and Wispr Flow both write
  onTextChanged();
});
$("#speech").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); submit($("#speech").value); }
});
$("#mic").onclick = (e) => {
  e.stopPropagation();
  if (wisprMode) { focusBox(); setIndicator("listening", "Wispr Flow का hotkey दबाकर बोलिए…"); return; }
  if (rec) { handsFree = false; stopListening(); setIndicator("idle"); return; }
  stopSpeaking();
  silentTries = 0;
  startListening();
};
$("#replay").onclick = (e) => { e.stopPropagation(); speak(lastSpoken); };
document.addEventListener("click", (e) => { if (!e.target.closest("a")) focusBox(); });

// ---------------- chips ----------------
function setChips(list, attention = false) {
  const box = $("#chips");
  box.innerHTML = "";
  box.classList.toggle("attention", attention);
  (list || []).forEach((label) => {
    const b = el("button", "chip", esc(label));
    b.onclick = (e) => { e.stopPropagation(); onChip(label); };
    box.appendChild(b);
  });
}

function defaultChips() {
  if (flow) return flow.chips || [];
  if (!S.onboarded) return S.chips || [];
  if (tab === "today") return S.today.chips;
  if (tab === "potli") return ["कहानी सुनाओ 📖", "मम्मी की बात 💬"];
  if (tab === "rewards") return ["अगला इनाम? 🎁"];
  if (tab === "ask") return ASK_CHIPS;
  return [];
}

function onChip(label) {
  if (label === "कहानी सुनाओ 📖") return playStory();
  if (label === "मम्मी की बात 💬") return startMother();
  if (label === "भैया से पूछो 🙋") return switchTab("ask");
  if (label === "अगला इनाम? 🎁") return submit("मेरा अगला इनाम क्या है");
  if (label === "इनाम देखें 🎁") return switchTab("rewards");
  if (tab === "ask" && !CHIP_CODES[label]) return submit(label);
  submit(label.replace(/[^\u0900-\u097F0-9\s]/g, "").trim(), CHIP_CODES[label]);
}

// ---------------- turns ----------------
function currentMode() {
  if (flow) return flow.mode;
  if (!S.onboarded) return "onboard";
  return { today: "today", ask: "ask", rewards: "rewards", potli: "potli" }[tab];
}

async function submit(text, chip) {
  text = (text || "").trim();
  clearTimeout(timer);
  if (busy || (!text && !chip)) return;
  if (!chip && isEcho(text)) {
    $("#speech").value = "";
    if (handsFree) setTimeout(startListening, 300);
    return;
  }
  busy = true;
  stopListening();
  stopSpeaking();
  $("#speech").value = "";
  lastText = text;
  if (text) $("#heard").textContent = `आपने कहा: “${text}”`;
  setIndicator("thinking");
  const mode = currentMode();
  try {
    if (mode === "potli") { busy = false; return potliVoice(text); }
    const r = await api("/api/turn", { mode, text, chip: chip || null, extra: flow ? flow.extra : null });
    busy = false;
    await handleReply(mode, r);
  } catch (e) {
    console.error(e);
    busy = false;
    say("माफ़ कीजिए, कुछ गड़बड़ हो गई। फिर से बोलिए?");
  }
}

async function handleReply(mode, r) {
  if (r.unclear) {
    fails[mode] = (fails[mode] || 0) + 1;
    if (fails[mode] >= 2) {
      setChips(r.chips || defaultChips(), true);
      return say("कोई बात नहीं, नीचे बटन दबा दीजिए।");
    }
    setChips(r.chips || defaultChips());
    return say(r.reply || "थोड़ा शोर है, फिर से बोलिए?");
  }
  fails[mode] = 0;

  if (r.next_mode === "today") flow = null;
  else if (r.next_mode) flow = { mode: r.next_mode, extra: r.extra || null, chips: r.chips || [] };

  if (mode === "ask") {
    askLog.unshift({ q: lastText, a: r.reply, medical: r.medical, distress: r.distress });
    renderAsk();
  }
  if (r.refresh) await refresh();
  // hands-free: keep the conversation going in "आज का काम" until the task is settled
  if (mode === "onboard" || mode === "today") handsFree = r.listen !== undefined ? r.listen : !S.onboarded || S.today.phase === "nudge";
  else if (mode === "mother_did") handsFree = true;
  else handsFree = false;
  setChips(r.chips && r.chips.length ? r.chips : defaultChips());
  say(r.reply);
}

function potliVoice(text) {
  if (/कहानी|kahani|story/i.test(text)) return playStory();
  if (/मम्मी|माँ|mummy|mom|maa/i.test(text)) return startMother();
  fails.potli = (fails.potli || 0) + 1;
  if (fails.potli >= 2) { setChips(defaultChips(), true); return say("कोई बात नहीं, नीचे बटन दबा दीजिए।"); }
  say("कहानी सुनने के लिए 'कहानी' बोलिए, या मम्मी की बात के लिए 'मम्मी' बोलिए।");
}

function startMother() {
  if (tab !== "potli") switchTab("potli", true);
  flow = { mode: "mother_did", chips: [] };
  handsFree = true;
  setChips([]);
  say("नमस्ते! इस हफ़्ते पापा ने क्या-क्या किया?");
}

function startCheckin() {
  handsFree = true;
  setChips(S.today.chips);
  say(S.today.checkin_question);
}

// ---------------- rendering ----------------
const fmtDate = (d) => new Intl.DateTimeFormat("hi-IN", { day: "numeric", month: "long", weekday: "long" }).format(new Date(d + "T00:00:00"));
const pad = (n) => String(n).padStart(2, "0");
function countdown(ms) {
  if (ms <= 0) return "00:00:00";
  const s = Math.floor(ms / 1000);
  return `${pad(Math.floor(s / 3600))}:${pad(Math.floor((s % 3600) / 60))}:${pad(s % 60)}`;
}

function renderHeader() {
  const st = S.status;
  const llm = st.llm ? `AI: ${st.llm}` : "AI key नहीं: नियम वाला मोड";
  const tts = { elevenlabs: "आवाज़: ElevenLabs", sarvam: "आवाज़: Sarvam", openai: "आवाज़: OpenAI", browser: "आवाज़: browser" }[st.tts];
  $("#statusPill").textContent = `${llm} · ${tts}`;
  $("#demoToggle").checked = !!S.demo;
  if (S.field) {
    $("#demoToggle").closest("label").style.display = "none";
    $("#skip").style.display = "none";
    $("#statusPill").style.display = "none";
  }
  document.querySelectorAll("#tabs button").forEach((b) => { b.disabled = !S.onboarded && b.dataset.tab !== "today"; });
}

function renderToday() {
  const box = $("#tab-today");
  box.innerHTML = "";
  if (!S.onboarded) {
    box.appendChild(el("div", "card", `<div class="today-title">👋 पहली मुलाक़ात</div><div class="muted">बस 4 सवाल: आपका नाम, बच्चे का नाम, उम्र, और किस समय बात करें। सब बोलकर, बटन दबाने की ज़रूरत नहीं।</div>`));
    return;
  }
  const T = S.today;
  const t = T.task;
  const p = S.profile;
  const ladder = Array.from({ length: t.total }, (_, i) =>
    `<span class="${i < p.ladder_idx ? "done" : i === t.idx ? "now" : ""}"></span>`).join("");

  if (T.phase === "complete") {
    box.appendChild(el("div", "card locked", `
      <div class="today-title" style="justify-content:center">✅ आज का काम पूरा!</div>
      <div class="muted">अगला काम मिलेगा</div>
      <div class="big-clock" id="lockClock">--:--:--</div>
      <div class="muted">में। तब तक कोई सवाल हो तो 🙋 भैया से पूछो।</div>
      <button class="cta" id="goAsk" style="background:var(--primary)">🙋 भैया से पूछो</button>`));
    box.querySelector("#goAsk").onclick = (e) => { e.stopPropagation(); switchTab("ask"); };
  } else {
    const card = el("div", "card task-card", `
      <div class="today-title">🎯 आज का काम <small>${T.phase === "nudge" ? "नया" : "चल रहा है"}</small></div>
      <div class="task-meta"><span>सीढ़ी ${t.step}/${t.total} · ${esc(t.category)}${t.easy ? " · आसान" : ""}</span></div>
      <div class="task-text">${esc(t.text)}</div>
      <div class="tip">💡 ${esc(t.tip)}</div>
      ${T.phase === "checkin" ? `
        <div class="timer">
          <div class="t-row"><span>🔔 याद दिलाऊँगा</span><span class="clock" id="remindClock">--:--:--</span></div>
          <div class="t-row"><span>⏳ समय बचा</span><span class="clock" id="dueClock">--:--:--</span></div>
          <div class="bar"><span id="timeBar" style="width:0%"></span></div>
        </div>
        <button class="cta" id="checkinBtn">🎙️ बताइए, कैसा रहा?</button>` : `
        <div class="timer"><div class="t-row"><span>⏳ हाँ बोलते ही ${T.task_hours} घंटे का समय शुरू होगा</span></div></div>`}
      <div class="ladder">${ladder}</div>
      <div class="cats"><span>खेल</span><span>खाना</span><span>सीखना</span><span>सुलाना</span><span>घर</span></div>`);
    box.appendChild(card);
    const cb = card.querySelector("#checkinBtn");
    if (cb) cb.onclick = (e) => { e.stopPropagation(); startCheckin(); };
    if (T.alts) {
      T.alts.forEach((a, i) => box.appendChild(el("div", "card", `<span class="badge soft">${i === 0 ? "पहला" : "दूसरा"}</span><div class="task-text" style="font-size:18px">${esc(a.text)}</div>`)));
    }
  }
  box.appendChild(el("div", "card muted", `👨 ${esc(p.name)} भाई · 🧒 ${esc(p.child_name)} (${esc(p.child_age)}) · ⏰ ${esc(p.nudge_time)}${p.consent ? " · 🔒 प्राइवेट पोटली" : " · पोटली बंद"}`));
  tick();
}

// timers: countdown, the in-between reminder, and the next task
let remindedCycle = null;
let rolledCycle = null;
function tick() {
  if (!S || !S.onboarded) return;
  const T = S.today;
  const now = serverNow();
  const given = ts(T.given_at), remind = ts(T.remind_at), due = ts(T.due_at);
  const set = (id, v) => { const e = document.getElementById(id); if (e) e.textContent = v; };
  if (T.phase === "checkin" && due) {
    set("remindClock", now >= remind ? "हो गया ✓" : countdown(remind - now));
    set("dueClock", countdown(due - now));
    const bar = document.getElementById("timeBar");
    if (bar && given) bar.style.width = Math.min(100, ((now - given) / (due - given)) * 100) + "%";
    if (now >= remind && remindedCycle !== T.cycle && now < due) {
      remindedCycle = T.cycle;
      remind_(T.reminder + " अभी " + Math.ceil((due - now) / 3600000) + " घंटे बचे हैं।");
    }
  }
  if (T.phase === "complete" && due) set("lockClock", countdown(due - now));
  if (due && now >= due && rolledCycle !== T.cycle) {
    rolledCycle = T.cycle;
    nextWindow();
  }
}
setInterval(tick, 1000);

function remind_(text) {
  try { if (window.Notification && Notification.permission === "granted") new Notification("पापा की आवाज़ 🔔", { body: text }); } catch (e) {}
  if (tab === "today" && !busy) { setChips(S.today.chips); say(text); }
}

async function nextWindow() {
  await refresh();
  if (tab !== "today" || !started) return;
  handsFree = S.today.phase === "nudge" || S.today.phase === "checkin";
  setChips(defaultChips());
  say(S.today.phase === "checkin" ? S.today.checkin_question : S.today.prompt);
}

async function renderPotli() {
  const box = $("#tab-potli");
  const r = await api("/api/potli");
  box.innerHTML = "";
  const story = el("div", "card story");
  story.innerHTML = `<h3>📖 इस हफ़्ते की कहानी ${r.is_sunday ? "(आज रविवार!)" : "(रविवार वाली)"}</h3>
    <p>${r.story ? esc(r.story) : "<span class='muted'>अभी कहानी नहीं बनी। इस हफ़्ते के check-ins से बनाइए।</span>"}</p>
    <div class="row">
      ${r.story ? `<button class="btn primary" id="playStory">▶ सुनिए</button>
      <a class="btn green" target="_blank" href="https://wa.me/?text=${encodeURIComponent("इस हफ़्ते की कहानी 💛\n\n" + r.story + "\n\n— पापा की आवाज़")}" style="text-decoration:none">WhatsApp पर भेजें</a>` : ""}
      <button class="btn light" id="makeStory">${r.story ? "नई बनाइए" : "कहानी बनाइए"}</button>
    </div>`;
  box.appendChild(story);
  if (r.story) story.querySelector("#playStory").onclick = (e) => { e.stopPropagation(); playStory(r.story); };
  story.querySelector("#makeStory").onclick = async (e) => {
    e.stopPropagation();
    say("कहानी बना रहा हूँ…");
    const s = await api("/api/story", {});
    await renderPotli();
    if (s.story) playStory(s.story);
  };

  const mom = el("div", "card");
  mom.innerHTML = `<h3>💬 मम्मी की बात</h3>` +
    (r.mother.length ? r.mother.slice(0, 2).map((m) => `<div style="margin:8px 0"><div class="muted">${fmtDate(m.d)}</div><div style="font-size:18px">“${esc(m.message)}”</div></div>`).join("")
      : `<div class="muted">हफ़्ते में एक बार, मम्मी बताएँ पापा ने क्या किया।</div>`) +
    `<div class="row"><button class="btn light" id="askMom">मम्मी से पूछिए</button></div>`;
  box.appendChild(mom);
  mom.querySelector("#askMom").onclick = (e) => { e.stopPropagation(); startMother(); };

  if (r.profile && !r.profile.consent) box.appendChild(el("div", "card muted", "आपने पोटली में सेव करने की इजाज़त नहीं दी है, इसलिए यहाँ पल सेव नहीं होते।"));
  const firsts = r.entries.filter((e) => e.first_time).length;
  box.appendChild(el("h3", "", `👝 सँभाले हुए पल (${r.entries.length}) · ⭐ पहली बार: ${firsts}`));
  if (!r.entries.length) box.appendChild(el("div", "empty", "पहला पल आज के काम से आएगा।"));
  r.entries.forEach((e) => {
    const c = el("div", "card entry" + (e.first_time ? " first" : ""));
    c.innerHTML = `<button class="play">▶</button>
      <div style="flex:1">
        ${e.first_time ? `<span class="badge">⭐ पहली बार</span>` : ""}
        ${e.outcome === "struggled" ? `<span class="badge soft">मुश्किल थी, फिर भी किया</span>` : ""}
        <div class="cap">${esc(e.caption)}</div>
        <div class="words">“${esc(e.text_dev)}”</div>
        <div class="date">${fmtDate(e.d)} · ${esc(e.feeling || "")}</div>
      </div>`;
    c.querySelector(".play").onclick = (ev) => { ev.stopPropagation(); say(`${e.caption}। ${S.profile.name} भाई ने कहा: ${e.text_dev}`); };
    box.appendChild(c);
  });
}

async function playStory(text) {
  if (!text) {
    const r = await api("/api/potli");
    text = r.story;
    if (!text) { const s = await api("/api/story", {}); text = s.story; await renderPotli(); }
  }
  if (tab !== "potli") switchTab("potli", true);
  handsFree = false;
  say(text, { music: true });
}

async function renderRewards() {
  const box = $("#tab-rewards");
  const v = await api("/api/rewards");
  box.innerHTML = "";
  const nxt = v.next;
  const nextLine = nxt
    ? `अगला इनाम: <b>${nxt.emoji} ${esc(nxt.title)}</b> → ${esc(nxt.unlocks)}<div class="bar" style="margin-top:8px"><span style="width:${Math.round((nxt.have / nxt.need) * 100)}%"></span></div><div class="muted">${nxt.have}/${nxt.need} ${nxt.kind === "tasks" ? "काम" : "दिन लगातार"}</div>`
    : "सारे इनाम खुल गए! 🎉";
  box.appendChild(el("div", "card reward-head", `
    <div class="today-title">🎁 आपके इनाम</div>
    <div class="reward-stats"><div><b>${v.tasks}</b><span>काम पूरे ✅</span></div><div><b>${v.streak}</b><span>दिन लगातार 🔥</span></div></div>
    <div class="timer">${nextLine}</div>`));
  const groups = [["tasks", "✅ काम पूरा करने के इनाम"], ["streak", "🔥 रोज़ करने के इनाम"]];
  groups.forEach(([kind, label]) => {
    box.appendChild(el("h3", "", label));
    v.rewards.filter((r) => r.kind === kind).forEach((r) => {
      const c = el("div", "card reward" + (r.unlocked ? " open" : " locked-r"));
      const need = kind === "tasks" ? `${r.need} काम` : `${r.need} दिन लगातार`;
      c.innerHTML = `<div class="r-emoji">${r.unlocked ? r.emoji : "🔒"}</div>
        <div style="flex:1">
          <b>${esc(r.title)}</b> <span class="muted">· ${need}</span>
          <div class="r-unlocks">${esc(r.unlocks)}</div>
          ${r.unlocked ? `<div class="row">
              <button class="btn primary r-play">▶ सुनिए</button>
              ${r.share ? `<a class="btn green" target="_blank" style="text-decoration:none" href="https://wa.me/?text=${encodeURIComponent(r.share)}">WhatsApp पर भेजें</a>` : ""}
            </div>` : `<div class="muted">${r.have}/${r.need}</div>`}
        </div>`;
      const pb = c.querySelector(".r-play");
      if (pb) pb.onclick = (e) => { e.stopPropagation(); handsFree = false; say(r.speak, { music: r.id === "first" }); };
      box.appendChild(c);
    });
  });
}

function renderAsk() {
  const box = $("#tab-ask");
  box.innerHTML = "";
  box.appendChild(el("div", "card", `<div class="today-title">🙋 भैया से पूछो</div><div class="muted">बच्चे से जुड़ा कुछ भी बोलकर पूछिए। सेहत की बात पर हम हमेशा डॉक्टर या आशा दीदी के पास भेजेंगे, दवा की डोज़ कभी नहीं बताएँगे।</div>`));
  askLog.forEach((x) => {
    box.appendChild(el("div", "card qa", `<div class="q">🙋 ${esc(x.q)}</div>
      ${x.medical ? `<div class="flag">🩺 सेहत की बात: डॉक्टर/आशा दीदी से मिलें</div>` : ""}
      ${x.distress ? `<div class="flag">💛 आप अकेले नहीं हैं</div>` : ""}
      <div class="a">${esc(x.a)}</div>`));
  });
}

async function refresh() {
  S = await api("/api/state");
  clockOffset = ts(S.server_now) - Date.now();
  renderHeader();
  renderToday();
  if (tab === "potli") await renderPotli();
  if (tab === "rewards") await renderRewards();
}

function switchTab(name, silent) {
  tab = name;
  if (!(flow && name === "potli" && flow.mode.startsWith("mother"))) flow = null;
  handsFree = name === "today" && (!S.onboarded || S.today.phase === "nudge");
  stopListening();
  $("#heard").textContent = "बोलने के लिए 🎙️ दबाइए, या Wispr Flow से बोलिए।";
  document.querySelectorAll("#tabs button").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
  document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t.id === "tab-" + name));
  if (name === "potli") renderPotli();
  if (name === "rewards") renderRewards();
  if (name === "ask") renderAsk();
  setChips(defaultChips());
  if (!silent) say(name === "today" ? (S.onboarded ? S.today.prompt : S.prompt) : TAB_INTRO[name]);
}

document.querySelectorAll("#tabs button").forEach((b) => (b.onclick = (e) => { e.stopPropagation(); switchTab(b.dataset.tab); }));

$("#wisprToggle").checked = wisprMode;
$("#wisprToggle").onchange = (e) => {
  wisprMode = e.target.checked;
  try { localStorage.setItem("wisprMode", wisprMode ? "1" : "0"); } catch (err) {}
  stopListening();
  $("#heard").textContent = wisprMode ? "Wispr Flow का hotkey दबाकर बोलिए।" : "बोलने के लिए 🎙️ दबाइए।";
  setIndicator(wisprMode ? "listening" : "idle", wisprMode ? "Wispr Flow से बोलिए…" : undefined);
  focusBox();
};

$("#demoToggle").onchange = async (e) => {
  stopSpeaking(); stopListening();
  S = await api("/api/demo", { on: e.target.checked });
  flow = null; fails = {}; askLog = []; remindedCycle = null; rolledCycle = null;
  $("#heard").textContent = "बोलने के लिए 🎙️ दबाइए, या Wispr Flow से बोलिए।";
  await refresh();
  switchTab("today");
};

$("#skip").onclick = async (e) => {
  e.stopPropagation();
  if (!S.onboarded) return;
  const before = S.today;
  S = await api("/api/skip", {});
  clockOffset = ts(S.server_now) - Date.now();
  if (tab !== "today") switchTab("today", true);
  renderHeader(); renderToday();
  const T = S.today;
  if (T.cycle !== before.cycle) { rolledCycle = before.cycle; handsFree = true; setChips(defaultChips()); say(T.prompt); }
  else if (T.phase === "checkin" && ts(T.remind_at) <= serverNow()) { remindedCycle = T.cycle; handsFree = false; remind_(T.prompt); }
  else { handsFree = false; say(T.prompt); }
};

$("#start").onclick = () => {
  started = true;
  $("#splash").classList.add("hidden");
  if (window.speechSynthesis) speechSynthesis.getVoices();
  try { if (window.Notification && Notification.permission === "default") Notification.requestPermission(); } catch (e) {}
  handsFree = !S.onboarded || S.today.phase === "nudge";
  setChips(defaultChips());
  say(S.onboarded ? S.today.prompt : S.prompt);
};

(async function init() {
  await refresh();
  $("#captionText").textContent = S.onboarded ? S.today.prompt : S.prompt;
  if (S.onboarded) {
    if (ts(S.today.remind_at) && ts(S.today.remind_at) <= serverNow()) remindedCycle = S.today.cycle;
    if (ts(S.today.due_at) && ts(S.today.due_at) <= serverNow()) rolledCycle = S.today.cycle;
  }
  setChips(defaultChips());
  if (window.speechSynthesis) speechSynthesis.onvoiceschanged = () => {};
})();
