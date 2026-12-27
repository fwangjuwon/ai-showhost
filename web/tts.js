/*
 * TTS adapter. The app only uses this interface:
 *   tts.speak(id, text, meta)  queue one sentence for answer `id` (meta is passed back to onStart)
 *   tts.cancel(id?)       stop now (only answer `id` when given)
 *   tts.hasPending(id)    still speaking or queued for `id`?
 *   tts.speaking          true while audio plays
 *   callbacks: onStart(id, text, meta), onEnd(id, text), onBoundary(), onIdle()
 * To use ElevenLabs etc. later, write another class with the same shape
 * (e.g. fetch audio from the server and play it) and swap it in app.js.
 */
class WebSpeechTTS {
  constructor({ lang = "ko-KR", rate = 1.05, pitch = 1.05 } = {}) {
    this.lang = lang;
    this.rate = rate;
    this.pitch = pitch;
    this.queue = [];
    this.current = null; // {id, text, utter}
    this.speaking = false;
    this.voice = null;
    this.onStart = () => {};
    this.onEnd = () => {};
    this.onBoundary = () => {};
    this.onIdle = () => {};
    this.supported = "speechSynthesis" in window;
    if (this.supported) {
      const pick = () => {
        const voices = speechSynthesis.getVoices().filter(v => v.lang && v.lang.replace("_", "-").startsWith("ko"));
        this.voice = voices.find(v => /google/i.test(v.name)) || voices[0] || null;
      };
      pick();
      speechSynthesis.addEventListener("voiceschanged", pick);
    }
  }

  speak(id, text, meta = {}) {
    if (!this.supported || !text) return;
    this.queue.push({ id, text, meta });
    if (!this.current) this._next();
  }

  hasPending(id) {
    return (this.current && this.current.id === id) || this.queue.some(q => q.id === id);
  }

  cancel(id) {
    if (id === undefined) {
      this.queue = [];
    } else {
      this.queue = this.queue.filter(q => q.id !== id);
      if (!this.current || this.current.id !== id) return;
    }
    if (this.current) {
      const cur = this.current;
      this.current = null; // ignore the end/error event cancel() fires
      speechSynthesis.cancel();
      this._setSpeaking(false);
      this.onEnd(cur.id, cur.text, true);
    }
    this._next();
  }

  _next() {
    const item = this.queue.shift();
    if (!item) {
      this.current = null;
      this._setSpeaking(false);
      this.onIdle();
      return;
    }
    const u = new SpeechSynthesisUtterance(item.text);
    u.lang = this.lang;
    u.rate = this.rate;
    u.pitch = this.pitch;
    if (this.voice) u.voice = this.voice;
    const entry = { ...item, utter: u }; // keep a reference (Chrome can drop utterances)
    this.current = entry;
    u.onstart = () => {
      if (this.current !== entry) return;
      this._setSpeaking(true);
      this.onStart(item.id, item.text, item.meta);
    };
    u.onboundary = () => { if (this.current === entry) this.onBoundary(); };
    const finish = () => {
      if (this.current !== entry) return;
      this.current = null;
      this.onEnd(item.id, item.text, false);
      this._next();
    };
    u.onend = finish;
    u.onerror = finish;
    speechSynthesis.speak(u);
  }

  _setSpeaking(v) { this.speaking = v; }
}
window.WebSpeechTTS = WebSpeechTTS;
