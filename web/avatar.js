/*
 * Avatar adapter. The app only uses:
 *   avatar.setSpeaking(bool)  mouth moves while true, closes when false
 *   avatar.pulse()            a word boundary (opens the mouth a bit wider)
 * A LiveAvatar / video avatar can replace this class with the same two methods.
 */
class SvgAvatar {
  constructor(el) {
    this.el = el;
    el.innerHTML = SvgAvatar.svg();
    this.mouth = el.querySelector("#mouth");
    this.mouthInner = el.querySelector("#mouthInner");
    this.eyes = el.querySelectorAll(".eye");
    this.speaking = false;
    this.open = 0;
    this.target = 0;
    this._loop();
    this._blink();
  }

  setSpeaking(v) {
    this.speaking = v;
    if (!v) this.target = 0;
  }

  pulse() { if (this.speaking) this.target = 1; }

  _loop() {
    let last = 0;
    const tick = t => {
      if (this.speaking && t - last > 90) {
        last = t;
        this.target = Math.max(this.target * 0.4, 0.25 + Math.random() * 0.75);
      }
      this.open += (this.target - this.open) * 0.35;
      if (!this.speaking) this.target = 0;
      const ry = 2 + this.open * 16;
      this.mouth.setAttribute("ry", ry.toFixed(2));
      this.mouthInner.setAttribute("ry", Math.max(0, ry - 5).toFixed(2));
      requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  }

  _blink() {
    const go = () => {
      this.eyes.forEach(e => e.setAttribute("ry", "1.5"));
      setTimeout(() => this.eyes.forEach(e => e.setAttribute("ry", "11")), 130);
      setTimeout(go, 2500 + Math.random() * 3000);
    };
    setTimeout(go, 2000);
  }

  static svg() {
    return `
<svg viewBox="0 0 400 440" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="AI 가상 쇼호스트">
  <defs>
    <linearGradient id="hair" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#3b2a4f"/><stop offset="1" stop-color="#22172f"/>
    </linearGradient>
    <linearGradient id="jacket" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#ff4f7b"/><stop offset="1" stop-color="#c7305a"/>
    </linearGradient>
    <linearGradient id="skin" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#ffe2cf"/><stop offset="1" stop-color="#f6c7ab"/>
    </linearGradient>
  </defs>
  <!-- back hair -->
  <path d="M90 170 C80 60 320 60 310 170 L322 330 C300 350 100 350 78 330 Z" fill="url(#hair)"/>
  <!-- body -->
  <path d="M70 440 C70 360 120 330 200 330 C280 330 330 360 330 440 Z" fill="url(#jacket)"/>
  <path d="M170 332 L200 392 L230 332 Z" fill="#fff"/>
  <path d="M182 332 L200 368 L218 332 Z" fill="#f6c7ab"/>
  <!-- neck -->
  <rect x="178" y="285" width="44" height="52" rx="16" fill="#f3c0a3"/>
  <!-- face -->
  <ellipse cx="200" cy="200" rx="100" ry="112" fill="url(#skin)"/>
  <!-- ears + earrings -->
  <ellipse cx="100" cy="210" rx="14" ry="22" fill="#f6c7ab"/>
  <ellipse cx="300" cy="210" rx="14" ry="22" fill="#f6c7ab"/>
  <circle cx="101" cy="238" r="5" fill="#ffb547"/><circle cx="299" cy="238" r="5" fill="#ffb547"/>
  <!-- fringe -->
  <path d="M98 170 C110 90 200 70 250 95 C230 120 180 130 150 128 C140 150 118 165 98 170 Z" fill="url(#hair)"/>
  <path d="M302 170 C296 120 270 96 240 92 C262 120 282 140 302 170 Z" fill="url(#hair)"/>
  <!-- brows -->
  <path d="M138 160 Q160 148 182 158" stroke="#3b2a4f" stroke-width="5" fill="none" stroke-linecap="round"/>
  <path d="M218 158 Q240 148 262 160" stroke="#3b2a4f" stroke-width="5" fill="none" stroke-linecap="round"/>
  <!-- eyes -->
  <ellipse class="eye" cx="160" cy="192" rx="10" ry="11" fill="#2b1d3a"/>
  <ellipse class="eye" cx="240" cy="192" rx="10" ry="11" fill="#2b1d3a"/>
  <circle cx="164" cy="187" r="3" fill="#fff"/><circle cx="244" cy="187" r="3" fill="#fff"/>
  <!-- cheeks -->
  <ellipse cx="135" cy="235" rx="16" ry="9" fill="#ff8fa8" opacity=".45"/>
  <ellipse cx="265" cy="235" rx="16" ry="9" fill="#ff8fa8" opacity=".45"/>
  <!-- nose -->
  <path d="M200 210 Q195 228 204 232" stroke="#e0a283" stroke-width="3" fill="none" stroke-linecap="round"/>
  <!-- mouth -->
  <ellipse id="mouth" cx="200" cy="262" rx="24" ry="2" fill="#b8324f"/>
  <ellipse id="mouthInner" cx="200" cy="266" rx="14" ry="0" fill="#ff7d99"/>
  <!-- headset mic -->
  <path d="M104 222 Q120 280 168 270" stroke="#333" stroke-width="4" fill="none" stroke-linecap="round"/>
  <circle cx="170" cy="270" r="6" fill="#333"/>
</svg>`;
  }
}
window.SvgAvatar = SvgAvatar;
