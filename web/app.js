(() => {
  const $ = id => document.getElementById(id);
  const log = $("log");
  const subtitle = $("subtitle");
  const micBtn = $("micBtn");
  const micHint = $("micHint");

  const tts = new WebSpeechTTS();
  const avatar = new SvgAvatar($("avatar"));

  let ws = null;
  let seq = 0;
  let serverCurrent = null;      // id the server is working on
  const sent = new Map();        // id -> {t0, source, firstSentenceAt, spokeAt}
  const done = new Set();        // ids the server finished generating
  const acked = new Set();       // ids we sent "spoken" for
  const hostBubbles = new Map(); // id -> chat bubble element
  const waiting = new Set();     // queued, not started yet

  // ---------- chat log ----------
  function addMsg(kind, text, who, extraClass = "") {
    const li = document.createElement("li");
    li.className = `msg ${kind} ${extraClass}`.trim();
    const w = document.createElement("span");
    w.className = "who";
    w.textContent = who;
    const body = document.createElement("span");
    body.className = "body";
    body.textContent = text; // textContent: user text is never parsed as HTML
    li.append(w, body);
    log.append(li);
    log.scrollTop = log.scrollHeight;
    return li;
  }
  const system = text => addMsg("system", text, "");
  const updateQueue = () => { $("queueCount").textContent = waiting.size; };

  // ---------- WebSocket ----------
  function connect() {
    const proto = location.protocol === "https:" ? "wss" : "ws";
    ws = new WebSocket(`${proto}://${location.host}/ws`);
    ws.onopen = () => { $("conn").textContent = "연결됨"; $("conn").className = "conn on"; };
    ws.onclose = () => {
      $("conn").textContent = "재연결 중…"; $("conn").className = "conn off";
      tts.cancel(); avatar.setSpeaking(false);
      serverCurrent = null; waiting.clear(); updateQueue();
      setTimeout(connect, 1500);
    };
    ws.onmessage = e => onServer(JSON.parse(e.data));
  }
  const send = msg => { if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(msg)); };

  function onServer(m) {
    switch (m.type) {
      case "queued":
        if (m.busy || m.position > 1) { waiting.add(m.id); updateQueue(); }
        break;
      case "start": {
        waiting.delete(m.id); updateQueue();
        serverCurrent = m.id;
        const label = m.mode === "echo" ? "AI 쇼호스트 (그대로 읽기)" : "AI 쇼호스트";
        const b = addMsg("host", "", label);
        hostBubbles.set(m.id, b);
        break;
      }
      case "sentence": {
        const info = sent.get(m.id);
        if (info && m.ack) info.hadAck = true;
        if (info && !m.ack && !info.firstSentenceAt) info.firstSentenceAt = performance.now();
        if (info && latencyId !== m.id) { latencyId = m.id; showLatency(m.id, info); }
        const b = hostBubbles.get(m.id);
        if (b) {
          const body = b.querySelector(".body");
          body.textContent = (body.textContent ? body.textContent + " " : "") + m.text;
          log.scrollTop = log.scrollHeight;
        }
        tts.speak(m.id, m.text, { ack: !!m.ack });
        break;
      }
      case "done":
        done.add(m.id);
        maybeAck(m.id);
        break;
      case "stopped": {
        tts.cancel(m.id);
        if (serverCurrent === m.id) serverCurrent = null;
        const b = hostBubbles.get(m.id);
        if (b) b.querySelector(".who").textContent += m.reason === "interrupt" ? " · 끼어들기로 중단" : " · 멈춤";
        acked.add(m.id);
        afterAnswer();
        break;
      }
      case "error":
        system(m.message || "오류가 발생했습니다.");
        waiting.delete(m.id); updateQueue();
        break;
    }
  }

  let bargingIn = false; // true while we cut speech on purpose (stop / barge-in)

  function maybeAck(id) {
    if (bargingIn) return;
    if (done.has(id) && !acked.has(id) && !tts.hasPending(id)) {
      acked.add(id);
      send({ type: "spoken", id });
      if (serverCurrent === id) serverCurrent = null;
      afterAnswer();
    }
  }

  // ---------- TTS + avatar + latency ----------
  // Latency panel: both times run from the same input moment to each utterance's onstart.
  // The acknowledgement time is shown apart so it never hides the real answer latency.
  let latencyId = null; // only the latest input updates the panel
  function showLatency(id, info) {
    if (id !== latencyId) return;
    const ms = t => (t ? `${Math.round(t - info.t0)} ms` : "–");
    $("latAck").textContent = info.ackSpokeAt ? ms(info.ackSpokeAt) : info.hadAck ? "–" : "생략";
    $("latency").textContent = info.answerSpokeAt ? ms(info.answerSpokeAt) : "– ms";
    $("latencyDetail").textContent =
      `${info.source === "mic" ? "마이크" : "채팅"} · 서버 첫 문장 도착 ${ms(info.firstSentenceAt)}`;
  }

  tts.onStart = (id, text, meta = {}) => {
    avatar.setSpeaking(true);
    subtitle.textContent = text;
    pauseRecognition(); // never listen to our own voice
    send({ type: "speaking", id }); // keeps the server waiting while long text is read
    const info = sent.get(id);
    if (!info) return;
    const now = performance.now();
    if (meta.ack && !info.ackSpokeAt) info.ackSpokeAt = now;
    if (!meta.ack && !info.answerSpokeAt) info.answerSpokeAt = now;
    showLatency(id, info);
  };
  tts.onBoundary = () => avatar.pulse();
  tts.onEnd = id => { avatar.setSpeaking(false); maybeAck(id); };
  tts.onIdle = () => {
    avatar.setSpeaking(false);
    setTimeout(() => { if (!tts.speaking) subtitle.textContent = ""; }, 1500);
    afterAnswer();
  };

  // ---------- input ----------
  function currentMode() { return document.querySelector("input[name=mode]:checked").value; }

  function sendInput(text, source) {
    text = text.trim();
    if (!text) return;
    const id = `c${++seq}`;
    const mode = source === "mic" ? currentMode() : "answer";
    sent.set(id, { t0: performance.now(), source });
    const who = source === "mic" ? (mode === "echo" ? "나 (마이크 · 그대로 읽기)" : "나 (마이크)") : "나";
    addMsg("user", text, who, source === "mic" ? "mic" : "");
    send({ type: "input", id, source, mode, text });
  }

  $("chatForm").addEventListener("submit", e => {
    e.preventDefault();
    const input = $("chatInput");
    sendInput(input.value, "chat");
    input.value = "";
  });

  $("stopBtn").addEventListener("click", () => {
    const id = serverCurrent;
    if (!id) return; // nothing is being answered; never send a stop that could hit the next item
    bargingIn = true; // the stopped event, not our own ack, closes this answer
    tts.cancel(id);
    bargingIn = false;
    avatar.setSpeaking(false);
    subtitle.textContent = "";
    send({ type: "stop", id });
  });

  // ---------- microphone (Web Speech API) ----------
  const Rec = window.SpeechRecognition || window.webkitSpeechRecognition;
  let rec = null;
  let micOn = false;       // user wants the mic
  let listening = false;   // recognition is running
  let awaitingAnswer = false;
  let gotResult = false;

  function setMicUI() {
    micBtn.classList.toggle("listening", micOn && listening);
    micBtn.classList.toggle("paused", micOn && !listening);
    if (!micOn) micBtn.textContent = "🎤 마이크 켜기";
    else if (listening) micBtn.textContent = "🎤 듣는 중… (끄기)";
    else micBtn.textContent = "🎤 끼어들기";
    micHint.textContent = !micOn ? "" : listening ? "말씀하세요. 말이 끝나면 자동으로 보냅니다."
      : "AI가 말하는 동안에는 듣지 않아요. 누르면 말을 끊고 바로 듣습니다.";
  }

  function startRecognition() {
    if (!rec || listening || tts.speaking || awaitingAnswer) return;
    gotResult = false;
    try { rec.start(); listening = true; } catch { /* already started */ }
    setMicUI();
  }
  function pauseRecognition() {
    if (rec && listening) { listening = false; try { rec.abort(); } catch {} }
    setMicUI();
  }
  function afterAnswer() {
    // called when an answer finished or was stopped
    if (awaitingAnswer && !tts.speaking && serverCurrent === null) awaitingAnswer = false;
    if (micOn && !tts.speaking && !awaitingAnswer) setTimeout(startRecognition, 250);
    setMicUI();
  }

  if (Rec) {
    rec = new Rec();
    rec.lang = "ko-KR";
    rec.interimResults = true;
    rec.continuous = false;
    rec.onresult = e => {
      let finalText = "", interim = "";
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const r = e.results[i];
        if (r.isFinal) finalText += r[0].transcript; else interim += r[0].transcript;
      }
      if (interim) micHint.textContent = `인식 중: ${interim}`;
      if (finalText.trim()) {
        gotResult = true;
        awaitingAnswer = true;
        sendInput(finalText, "mic");
      }
    };
    rec.onerror = e => {
      if (e.error === "not-allowed" || e.error === "service-not-allowed") {
        micOn = false;
        system("마이크 권한이 필요합니다. 주소창 왼쪽 자물쇠 아이콘에서 마이크를 허용해 주세요. 채팅은 계속 쓸 수 있어요.");
      }
    };
    rec.onend = () => {
      const was = listening;
      listening = false;
      if (was && !gotResult) send({ type: "mic_end" });
      setMicUI();
      if (micOn && !tts.speaking && !awaitingAnswer) setTimeout(startRecognition, 300);
    };
  } else {
    micBtn.disabled = true;
    micHint.textContent = "이 브라우저는 음성 인식을 지원하지 않습니다. Chrome을 사용해 주세요.";
  }

  micBtn.addEventListener("click", () => {
    if (!rec) return;
    if (micOn && listening) { micOn = false; pauseRecognition(); send({ type: "mic_end" }); return; }
    micOn = true;
    if (tts.speaking || serverCurrent) {
      // intentional barge-in: tell the server first, then cut local speech
      // (no "spoken" ack for the cut answer; the server answers with "stopped")
      send({ type: "mic_start" });
      bargingIn = true;
      tts.cancel();
      bargingIn = false;
      avatar.setSpeaking(false);
      subtitle.textContent = "";
      awaitingAnswer = false;
    }
    startRecognition();
  });

  // ---------- product bar ----------
  fetch("/api/product").then(r => r.json()).then(p => {
    if (!p || !p.name) return;
    const bar = $("productBar");
    const name = document.createElement("span");
    name.textContent = p.name;
    const price = document.createElement("span");
    price.className = "price";
    if (p.regular && p.broadcast) {
      const s = document.createElement("s");
      s.textContent = `${p.regular.toLocaleString("ko-KR")}원`;
      price.append(s, `방송가 ${p.broadcast.toLocaleString("ko-KR")}원`);
    } else if (p.regular) {
      price.textContent = `${p.regular.toLocaleString("ko-KR")}원`;
    }
    bar.append(name, price);
  }).catch(() => {});

  // while reading, tell the server every 10s so long text is not cut by the 60s fallback
  setInterval(() => {
    if (tts.speaking && tts.current) send({ type: "speaking", id: tts.current.id });
  }, 10000);

  setMicUI();
  connect();
})();
