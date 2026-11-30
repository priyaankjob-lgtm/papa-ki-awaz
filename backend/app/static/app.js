// Papa Ki Awaz: voice-first client.
// Input: Wispr Flow (or the mic button) types speech into the box; we auto-submit
// 1.5 s after the text stops changing. Output: every reply is spoken aloud.

const $ = (s) => document.querySelector(s);
const el = (tag, cls, html) => { const e = document.createElement(tag); if (cls) e.className = cls; if (html != null) e.innerHTML = html; return e; };
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

let S = null;            // server state
let tab = "today";
let flow = null;         // temporary flow: {mode, extra}
let fails = {};          // unclear-input count per mode
let timer = null;
let busy = false;
let audioEl = null;
let music = null;
let lastSpoken = "";
let askLog = [];
let lastShare = null;
let lastText = "";

const CHIP_CODES = {
  "हो गया ✅": "did", "नहीं हुआ 😕": "didnt", "कल करूँगा": "later",
  "ठीक है 👍": "accept", "कुछ और 🔄": "more", "पहला 1️⃣": "pick1", "दूसरा 2️⃣": "pick2",
  "हाँ ✅": "yes", "नहीं ❌": "no", "शाबाश! 👏": "shabash",
};
const ASK_CHIPS = ["बच्चा रात को बार-बार उठता है, क्या करूँ?", "बच्चा खाना नहीं खाता", "लोग कहेंगे ये औरतों का काम है"];
const TAB_INTRO = {
  potli: "ये आपकी पोटली है। कहानी सुननी हो तो 'कहानी' बोलिए।",
  circle: "ये हैं आप जैसे पापा। किसी को हौसला देना हो तो 'शाबाश' बोलिए।",
  ask: "कुछ भी पूछिए। जैसे, बच्चा रात को बार-बार उठता है, क्या करूँ?",
};

// ---------------- API ----------------
async function api(path, body) {
  const r = await fetch(path, body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  return r.json();
}

// ---------------- speech output ----------------
function setIndicator(kind, text) {
  const ind = $("#indicator");
  ind.className = "indicator " + kind;
  $("#indicatorText").textContent = text || {
    idle: "बोलिए, मैं सुन रहा हूँ", listening: "सुन रहा हूँ…", speaking: "बोल रहा हूँ…", thinking: "समझ रहा हूँ…",
  }[kind];
}

function stopSpeaking() {
  if (audioEl) { audioEl.pause(); audioEl = null; }
  if (window.speechSynthesis) speechSynthesis.cancel();
  stopMusic();
}

function pickHindiVoice() {
  const vs = speechSynthesis.getVoices().filter((v) => v.lang && v.lang.toLowerCase().startsWith("hi"));
  return vs.find((v) => /male|madhur|hemant|prabhat/i.test(v.name) && !/female/i.test(v.name)) || vs[0] || null;
}

async function speak(text, opts = {}) {
  stopSpeaking();
  lastSpoken = text;
  if (!text) return;
  setIndicator("speaking");
  if (opts.music) startMusic();
  const done = () => { stopMusic(); setIndicator("idle"); $("#speech").focus(); };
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

function say(text, opts) {
  $("#captionText").textContent = text;
  speak(text, opts);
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

// ---------------- chips ----------------
function setChips(list, attention = false) {
  const box = $("#chips");
  box.innerHTML = "";
  box.classList.toggle("attention", attention);
  (list || []).forEach((label) => {
    const b = el("button", "chip", esc(label));
    b.onclick = () => onChip(label);
    box.appendChild(b);
  });
}

function defaultChips() {
  if (flow) return flow.chips || [];
  if (!S.onboarded) return S.chips || [];
  if (tab === "today") return S.today.chips;
  if (tab === "potli") return ["कहानी सुनाओ 📖", "मम्मी की बात 💬"];
  if (tab === "circle") return ["शाबाश! 👏"];
  if (tab === "ask") return ASK_CHIPS;
  return [];
}

function onChip(label) {
  if (label === "दोस्तों को बताएँ 🤝") return startShare(lastShare);
  if (label === "कहानी सुनाओ 📖") return playStory();
  if (label === "मम्मी की बात 💬") return startMother();
  if (tab === "ask" && !CHIP_CODES[label]) return submit(label);
  const code = CHIP_CODES[label];
  submit(label.replace(/[^ऀ-ॿ\s]/g, "").trim(), code);
}

// ---------------- input ----------------
function currentMode() {
  if (flow) return flow.mode;
  if (!S.onboarded) return "onboard";
  return { today: "today", ask: "ask", circle: "circle", potli: "potli" }[tab];
}

async function submit(text, chip) {
  text = (text || "").trim();
  clearTimeout(timer);
  if (busy || (!text && !chip)) return;
  busy = true;
  stopSpeaking();
  $("#speech").value = "";
  lastText = text;
  if (text) { $("#heard").textContent = `आपने कहा: "${text}"`; $("#heard").classList.remove("hidden"); }
  setIndicator("thinking");
  const mode = currentMode();
  try {
    if (mode === "potli") return await potliVoice(text);
    const r = await api("/api/turn", { mode, text, chip: chip || null, extra: flow ? flow.extra : null });
    await handleReply(mode, r);
  } catch (e) {
    console.error(e);
    say("माफ़ कीजिए, कुछ गड़बड़ हो गई। फिर से बोलिए?");
  } finally {
    busy = false;
  }
}

async function handleReply(mode, r) {
  if (r.unclear) {
    fails[mode] = (fails[mode] || 0) + 1;
    if (fails[mode] >= 2) {
      say("कोई बात नहीं, नीचे बटन दबा दीजिए।");
      setChips(r.chips || defaultChips(), true);
    } else {
      say(r.reply || "थोड़ा शोर है, फिर से बोलिए?");
      setChips(r.chips || defaultChips());
    }
    return;
  }
  fails[mode] = 0;

  if (r.next_mode === "today") flow = null;
  else if (r.next_mode) flow = { mode: r.next_mode, extra: r.extra || null, chips: r.chips || [] };

  lastShare = r.share_entry || null;

  if (mode === "ask") {
    askLog.unshift({ q: lastText, a: r.reply, medical: r.medical, distress: r.distress });
    renderAsk();
  }
  if (r.refresh) await refresh();
  say(r.reply);
  setChips(r.chips && r.chips.length ? r.chips : defaultChips());
}

// potli voice commands are handled on the client
async function potliVoice(text) {
  busy = false;
  if (/कहानी|kahani|story/i.test(text)) return playStory();
  if (/मम्मी|माँ|mummy|mom|maa/i.test(text)) return startMother();
  fails.potli = (fails.potli || 0) + 1;
  if (fails.potli >= 2) { say("कोई बात नहीं, नीचे बटन दबा दीजिए।"); setChips(defaultChips(), true); return; }
  say("कहानी सुनने के लिए 'कहानी' बोलिए, या मम्मी की बात के लिए 'मम्मी' बोलिए।");
}

function startMother() {
  tab !== "potli" && switchTab("potli", true);
  flow = { mode: "mother_did", chips: [] };
  say("नमस्ते! इस हफ़्ते पापा ने क्या-क्या किया?");
  setChips([]);
}

function startShare(entryId) {
  if (!entryId) return;
  flow = { mode: "share_confirm", extra: { entry_id: entryId }, chips: ["हाँ ✅", "नहीं ❌"] };
  say("ये पल दोस्तों को दिखाऊँ? सिर्फ़ आपका नाम दिखेगा। हाँ या नहीं?");
  setChips(flow.chips);
}

$("#speech").addEventListener("input", () => {
  const v = $("#speech").value;
  if (!v.trim()) { setIndicator("idle"); return; }
  if (audioEl || (window.speechSynthesis && speechSynthesis.speaking)) stopSpeaking(); // barge-in
  setIndicator("listening");
  clearTimeout(timer);
  timer = setTimeout(() => submit($("#speech").value), 1500);
});
$("#speech").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); submit($("#speech").value); }
});
$("#replay").onclick = () => speak(lastSpoken);

// optional mic (browser speech recognition) for phones without Wispr Flow
const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
let rec = null;
if (!SR) $("#mic").classList.add("hidden");
$("#mic").onclick = () => {
  if (rec) { rec.stop(); return; }
  stopSpeaking();
  rec = new SR();
  rec.lang = "hi-IN";
  rec.interimResults = true;
  rec.continuous = false;
  $("#mic").classList.add("on");
  setIndicator("listening");
  rec.onresult = (e) => {
    const t = Array.from(e.results).map((r) => r[0].transcript).join(" ");
    $("#speech").value = t;
    $("#speech").dispatchEvent(new Event("input"));
  };
  rec.onend = () => { $("#mic").classList.remove("on"); rec = null; };
  rec.onerror = () => { $("#mic").classList.remove("on"); rec = null; };
  rec.start();
};

// ---------------- rendering ----------------
const fmtDate = (d) => new Intl.DateTimeFormat("hi-IN", { day: "numeric", month: "long", weekday: "long" }).format(new Date(d + "T00:00:00"));

function renderHeader() {
  const st = S.status;
  const llm = st.llm ? `AI: ${st.llm}` : "AI key नहीं: नियम वाला मोड";
  const tts = { sarvam: "आवाज़: Sarvam", openai: "आवाज़: OpenAI", browser: "आवाज़: browser" }[st.tts];
  $("#statusPill").textContent = `${llm} · ${tts}`;
  $("#demoToggle").checked = !!S.demo;
  document.querySelectorAll("#tabs button").forEach((b) => { b.disabled = !S.onboarded && b.dataset.tab !== "today"; });
}

function renderToday() {
  const box = $("#tab-today");
  box.innerHTML = "";
  if (!S.onboarded) {
    box.appendChild(el("div", "card", `<h3>पहली मुलाक़ात 👋</h3><div class="muted">बस 4 सवाल: आपका नाम, बच्चे का नाम, उम्र, और सुबह किस समय बात करें। सब बोलकर।</div>`));
    return;
  }
  const t = S.today.task;
  const p = S.profile;
  const phaseLabel = { nudge: "☀️ सुबह का काम", checkin: "🌙 शाम: कैसा रहा?", complete: "✅ आज का हो गया" }[S.today.phase];
  const ladder = Array.from({ length: t.total }, (_, i) =>
    `<span class="${i < p.ladder_idx ? "done" : i === t.idx ? "now" : ""}"></span>`).join("");
  const card = el("div", "card task-card", `
    <div class="task-meta"><span>${phaseLabel}</span><span>सीढ़ी ${t.step}/${t.total} · ${esc(t.category)}${t.easy ? " · आसान" : ""}</span></div>
    <div class="task-text">${esc(t.text)}</div>
    <div class="tip">💡 ${esc(t.tip)}</div>
    <div class="ladder">${ladder}</div>
    <div class="cats"><span>खेल</span><span>खाना</span><span>नहलाना</span><span>सुलाना</span><span>घर</span></div>`);
  box.appendChild(card);
  if (S.today.alts) {
    S.today.alts.forEach((a, i) => box.appendChild(el("div", "card", `<span class="badge soft">${i === 0 ? "पहला" : "दूसरा"}</span><div class="task-text" style="font-size:18px">${esc(a.text)}</div>`)));
  }
  box.appendChild(el("div", "card muted", `👨 ${esc(p.name)} भाई · 🧒 ${esc(p.child_name)} (${esc(p.child_age)}) · ⏰ ${esc(p.nudge_time)}${p.consent ? " · 🔒 प्राइवेट पोटली चालू" : " · पोटली बंद"}`));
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
  if (r.story) story.querySelector("#playStory").onclick = () => playStory(r.story);
  story.querySelector("#makeStory").onclick = async () => {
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
  mom.querySelector("#askMom").onclick = startMother;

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
        ${!e.shared && e.outcome === "did" ? `<div class="row"><button class="btn light share">दोस्तों से शेयर 🤝</button></div>` : e.shared ? `<div class="date">🤝 दोस्तों से शेयर किया</div>` : ""}
      </div>`;
    c.querySelector(".play").onclick = () => say(`${e.caption}। ${S.profile.name} भाई ने कहा: ${e.text_dev}`);
    const sh = c.querySelector(".share");
    if (sh) sh.onclick = () => startShare(e.id);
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
  say(text, { music: true });
}

async function renderCircle() {
  const box = $("#tab-circle");
  const r = await api("/api/circle");
  box.innerHTML = "";
  box.appendChild(el("div", "card muted", "🤝 आप जैसे पापा, आप जैसी कोशिशें। (प्रोटोटाइप में ये नमूना पोस्ट हैं)"));
  r.notes.forEach((n) => {
    const c = el("div", "card note");
    c.innerHTML = `<div class="who">${esc(n.author)} ${n.place ? `<span class="muted">· ${esc(n.place)}</span>` : ""}</div>
      <div class="text">${esc(n.text)}</div>
      ${n.own ? `<div class="muted">आपकी बात · 👏 ${n.shabash}</div>` :
        `<button class="shabash ${n.gave ? "given" : ""}">शाबाश! 👏 ${n.shabash}</button>`}`;
    const b = c.querySelector(".shabash");
    if (b && !n.gave) b.onclick = async () => {
      await api(`/api/circle/${n.id}/shabash`, {});
      say(`आपकी शाबाशी ${n.author} तक पहुँच गई!`);
      renderCircle();
    };
    box.appendChild(c);
  });
}

function renderAsk() {
  const box = $("#tab-ask");
  box.innerHTML = "";
  box.appendChild(el("div", "card muted", "❓ बच्चे से जुड़ा कुछ भी बोलकर पूछिए। सेहत की बात पर हम हमेशा डॉक्टर या आशा दीदी के पास भेजेंगे, दवा की डोज़ कभी नहीं बताएँगे।"));
  askLog.forEach((x) => {
    box.appendChild(el("div", "card qa", `<div class="q">🙋 ${esc(x.q)}</div>
      ${x.medical ? `<div class="flag">🩺 सेहत की बात: डॉक्टर/आशा दीदी से मिलें</div>` : ""}
      ${x.distress ? `<div class="flag">💛 आप अकेले नहीं हैं</div>` : ""}
      <div class="a">${esc(x.a)}</div>`));
  });
}

async function refresh() {
  S = await api("/api/state");
  renderHeader();
  renderToday();
  if (tab === "potli") await renderPotli();
  if (tab === "circle") await renderCircle();
}

function switchTab(name, silent) {
  tab = name;
  if (!(flow && name === "potli" && flow.mode.startsWith("mother"))) flow = null;
  document.querySelectorAll("#tabs button").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
  document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t.id === "tab-" + name));
  if (name === "potli") renderPotli();
  if (name === "circle") renderCircle();
  if (name === "ask") renderAsk();
  if (!silent) say(name === "today" ? (S.onboarded ? S.today.prompt : S.prompt) : TAB_INTRO[name]);
  setChips(defaultChips());
  $("#speech").focus();
}

document.querySelectorAll("#tabs button").forEach((b) => (b.onclick = () => switchTab(b.dataset.tab)));

$("#demoToggle").onchange = async (e) => {
  stopSpeaking();
  S = await api("/api/demo", { on: e.target.checked });
  flow = null; fails = {}; askLog = [];
  $("#heard").classList.add("hidden");
  renderHeader(); renderToday();
  switchTab("today", true);
  say(S.onboarded ? S.today.prompt : S.prompt);
};

$("#nextDay").onclick = async () => {
  if (!S.onboarded) return;
  S = await api("/api/next-day", {});
  flow = null;
  renderHeader(); renderToday();
  switchTab("today", true);
  say(S.today.prompt);
};

$("#start").onclick = () => {
  $("#splash").classList.add("hidden");
  if (window.speechSynthesis) speechSynthesis.getVoices();
  say(S.onboarded ? S.today.prompt : S.prompt);
  setChips(defaultChips());
  $("#speech").focus();
};

(async function init() {
  S = await api("/api/state");
  renderHeader();
  renderToday();
  $("#captionText").textContent = S.onboarded ? S.today.prompt : S.prompt;
  setChips(defaultChips());
  if (window.speechSynthesis) speechSynthesis.onvoiceschanged = () => {};
})();
