/* Isaac Sim link: send each duck's beak to Isaac Sim 20 times a second, and hold the page's audio
   back by the stream's delay so the sound lines up with the ducks you see in the stream. */
(() => {
  'use strict';
  let delayMs = 250;
  try { delayMs = +(localStorage.getItem('isaac-delay') || 250); } catch (e) {}
  const delays = [];
  /* everything that reaches the speakers goes through one delay; offline renders are left alone */
  const connect = AudioNode.prototype.connect;
  AudioNode.prototype.connect = function (dest, ...rest) {
    if (dest instanceof AudioDestinationNode && !(dest.context instanceof OfflineAudioContext)) {
      let d = delays.find(x => x.context === dest.context);
      if (!d) { d = dest.context.createDelay(2); d.delayTime.value = delayMs / 1000; connect.call(d, dest); delays.push(d); }
      return connect.call(this, d, ...rest);
    }
    return connect.call(this, dest, ...rest);
  };

  const box = document.createElement('div');
  box.innerHTML = `<style>
    #isaac{position:fixed;right:12px;bottom:12px;z-index:50;background:#081d22;color:#f2f7f8;border:2px solid #1f4f59;border-radius:16px;padding:10px 14px;font:14px Rubik,system-ui,sans-serif;width:min(300px,calc(100vw - 24px));box-shadow:0 8px 24px rgba(0,0,0,.35)}
    #isaac b{display:flex;align-items:center;gap:8px;font-weight:600}
    #isaac i{width:10px;height:10px;border-radius:50%;background:#c22f2f;display:inline-block}
    #isaac i.ok{background:#4cc38a}
    #isaac label{display:grid;grid-template-columns:auto 1fr 4em;gap:8px;align-items:center;margin-top:6px;color:#a9c4c9;font-size:13px}
    #isaac output{text-align:right;color:#f2f7f8;font-variant-numeric:tabular-nums}
    #isaac input{height:32px}
    #isaac small{display:block;color:#a9c4c9;font-size:12px;margin-top:2px}
    #isaac .row{display:flex;flex-wrap:wrap;gap:6px;margin-top:8px}
    #isaac .row button{min-height:36px;padding:0 10px;border-radius:10px;border:2px solid #1f4f59;background:transparent;color:#f2f7f8;font:13px Rubik,system-ui,sans-serif;cursor:pointer}
    #isaac .row button[aria-pressed=true]{background:#d4a514;border-color:#d4a514;color:#1a2a2e;font-weight:600}
    #isaac .full{width:100%;margin-top:8px;min-height:44px;border-radius:12px;border:0;background:#c22f2f;color:#fff;font:600 14px Rubik,system-ui,sans-serif;cursor:pointer}
    #isaac .full[aria-pressed=true]{background:#4cc38a;color:#0b2a22}</style>
    <div id="isaac"><b><i id="idot"></i><span id="itext">Looking for Isaac Sim…</span></b>
      <label>Stream delay<input id="idelay" type="range" min="0" max="900" step="10" aria-label="Stream delay"><output id="idelo"></output></label>
      <small>Slide until the sound matches the ducks' beaks in the stream.</small>
      <small style="margin-top:8px">Camera</small><div class="row" id="icams"></div>
      <small style="margin-top:8px" id="itimel">Time</small><div class="row" id="itime" role="group" aria-labelledby="itimel"></div>
      <button class="full" id="ifull" aria-pressed="false">Full-screen show: off</button>
      <small>Hides Isaac's panels so the stream is only the scene. Then press F11 in the stream tab.</small>
      <button class="full" id="icarol" style="background:#1f7a4d">The Microduck Carol</button>
      <small id="icarols">The music video: Pip, Quill and Bolt dance to the song. Builds the take in Isaac, then Render video.</small>
      <button class="full" id="itake" style="background:#2b6cb0">Send take to Isaac</button>
      <small id="itakes">Songs, MIDI and voice: sing once, then send. Beatbox and dubstep: just send. Isaac replays it on its own timeline and renders the video with the sound.</small>
      <small style="margin-top:8px">Look</small><div class="row" id="irq"></div>
      <small style="margin-top:6px">Size</small><div class="row" id="irs"></div>
      <small style="margin-top:6px">Part of the song (seconds or m:ss; empty: all)</small>
      <div class="row"><input id="ifrom" placeholder="From" inputmode="decimal" aria-label="Render from" style="width:5.5em;border-radius:10px;border:2px solid #1f4f59;background:transparent;color:#f2f7f8;padding:0 8px">
        <input id="ito" placeholder="To" inputmode="decimal" aria-label="Render to" style="width:5.5em;border-radius:10px;border:2px solid #1f4f59;background:transparent;color:#f2f7f8;padding:0 8px">
        <button id="iall">Whole song</button></div>
      <button class="full" id="irender" style="background:#6b46c1">Render video in Isaac</button>
      <small id="irenders">Renders: <a href="/renders" target="_blank" style="color:#9cd">watch and download</a></small></div>`;
  const embedded = window.top !== window;      // inside the one-tab show page, beside the live Isaac view
  if (embedded) {
    const st = document.createElement('style');
    st.textContent = '#isaac{position:static;width:auto;margin:10px 12px 0;box-shadow:none}';
    box.appendChild(st);
    document.body.prepend(box);
  } else {
    document.body.appendChild(box);
  }
  const dot = document.getElementById('idot'), txt = document.getElementById('itext'), sl = document.getElementById('idelay'), out = document.getElementById('idelo');
  sl.value = delayMs; out.textContent = delayMs + ' ms';
  if (embedded) {
    const tip = document.getElementById('ifull').nextElementSibling;
    if (tip) tip.textContent = "Hides Isaac's panels. Show mode (top right) does this and goes full screen.";
  }
  sl.addEventListener('input', () => {
    delayMs = +sl.value; out.textContent = delayMs + ' ms';
    delays.forEach(d => d.delayTime.setTargetAtTime(delayMs / 1000, d.context.currentTime, 0.05));
    try { localStorage.setItem('isaac-delay', delayMs); } catch (e) {}
  });

  /* the show: a camera shot, whether Isaac hides its panels, and the time of day; sent with every frame */
  const CAMS = [['front', 'Front'], ['close', 'Close-up'], ['wide', 'Wide'], ['low', 'Low'], ['side', 'Side'], ['solo', 'Soloist'], ['auto', 'Auto']];
  const TIMES = [['day', 'Day'], ['dusk', 'Dusk'], ['night', 'Night']];
  let show = { cam: 'front', full: false, time: 'day' };
  try { Object.assign(show, JSON.parse(localStorage.getItem('isaac-show') || '{}')); } catch (e) {}
  if (!TIMES.some(([v]) => v === show.time)) show.time = 'day';
  const cams = document.getElementById('icams'), times = document.getElementById('itime'), full = document.getElementById('ifull');
  const drawShow = () => {
    cams.innerHTML = CAMS.map(([v, l]) => `<button aria-pressed="${show.cam === v}" data-v="${v}">${l}</button>`).join('');
    times.innerHTML = TIMES.map(([v, l]) => `<button type="button" aria-pressed="${show.time === v}" data-v="${v}">${l}</button>`).join('');
    full.setAttribute('aria-pressed', show.full); full.textContent = 'Full-screen show: ' + (show.full ? 'on' : 'off');
    try { localStorage.setItem('isaac-show', JSON.stringify(show)); } catch (e) {}
  };
  cams.addEventListener('click', e => { const b = e.target.closest('button'); if (b) { show.cam = b.dataset.v; drawShow(); } });
  times.addEventListener('click', e => { const b = e.target.closest('button'); if (b) { show.time = b.dataset.v; drawShow(); } });
  full.addEventListener('click', () => { show.full = !show.full; drawShow(); });
  drawShow();
  window.__show = () => ({ cam: show.cam, full: show.full, time: show.time });

  /* a take: the synthesized song as a WAV plus the beak and head moves on a fixed clock */
  const takeBtn = document.getElementById('itake'), takeSt = document.getElementById('itakes');
  takeBtn.addEventListener('click', async () => {
    if (!window.__take) { takeSt.textContent = 'This studio page is too old; refresh it.'; return; }
    takeBtn.disabled = true; takeSt.textContent = 'Rendering the sound…';
    let tk;
    try { tk = await window.__take(); } catch (e) { tk = { error: 'Could not make the take: ' + e.message }; }
    if (tk.error) { takeSt.textContent = tk.error; takeBtn.disabled = false; return; }
    takeSt.textContent = 'Sending…';
    try {
      const id = Date.now().toString(36);
      let r = await fetch('/api/take/wav?id=' + id, { method: 'POST', headers: { 'Content-Type': 'audio/wav' }, body: tk.wav });
      if (!r.ok) throw new Error('audio ' + r.status);
      r = await fetch('/api/take/json?id=' + id, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(tk.meta) });
      if (!r.ok) throw new Error('moves ' + r.status);
      const m = tk.meta, sec = Math.round(m.dur);
      takeSt.textContent = `Sent: ${m.title}, ${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, '0')}, ${m.ducks.length} ducks. In Isaac: Scene panel, Take.`;
    } catch (e) { takeSt.textContent = 'Could not send the take: ' + e.message; }
    takeBtn.disabled = false;
  });

  /* the Microduck Carol: Isaac builds the take itself (song, quacks, every duck's moves) */
  const carolBtn = document.getElementById('icarol'), carolSt = document.getElementById('icarols');
  carolBtn.addEventListener('click', async () => {
    carolBtn.disabled = true; carolSt.textContent = 'Building the Carol in Isaac…';
    try {
      const r = await fetch('/api/carol', { method: 'POST' });
      const s = await r.json().catch(() => ({}));
      if (!r.ok || s.error) throw new Error(s.error || ('error ' + r.status));
      const sec = Math.round(s.dur || 0);
      carolSt.textContent = `Ready: ${s.title}, ${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, '0')}, ${s.quacks} quacks. Now Render video in Isaac.`;
    } catch (e) { carolSt.textContent = 'Carol not built: ' + e.message; }
    carolBtn.disabled = false;
  });

  /* render settings: the look (preview, real-time, path traced, path traced with motion blur) and the size */
  const LOOKS = [['draft', 'Draft (fast)'], ['preview', 'Preview 8 s'], ['rt', 'Real-time'], ['path', 'Path traced'], ['blur', 'Path traced + blur']];
  const SIZES = [['1080p30', '1080p 30'], ['1080p60', '1080p 60'], ['4k30', '4K 30']];
  let rs = { look: 'rt', size: '1080p30', from: '', to: '' };
  try { Object.assign(rs, JSON.parse(localStorage.getItem('isaac-render') || '{}')); } catch (e) {}
  const rq = document.getElementById('irq'), rsz = document.getElementById('irs'), rbtn = document.getElementById('irender'), rst = document.getElementById('irenders');
  const drawRs = () => {
    rq.innerHTML = LOOKS.map(([v, l]) => `<button aria-pressed="${rs.look === v}" data-v="${v}">${l}</button>`).join('');
    rsz.innerHTML = SIZES.map(([v, l]) => `<button aria-pressed="${rs.size === v}" data-v="${v}">${l}</button>`).join('');
    try { localStorage.setItem('isaac-render', JSON.stringify(rs)); } catch (e) {}
  };
  rq.addEventListener('click', e => { const b = e.target.closest('button'); if (b) { rs.look = b.dataset.v; drawRs(); } });
  rsz.addEventListener('click', e => { const b = e.target.closest('button'); if (b) { rs.size = b.dataset.v; drawRs(); } });
  const rfrom = document.getElementById('ifrom'), rto = document.getElementById('ito');
  const secs = v => { v = String(v || '').trim(); if (!v) return 0; const p = v.split(':').map(Number);
    const n = p.length > 1 ? p[0] * 60 + p[1] : p[0]; return isFinite(n) && n > 0 ? n : 0; };
  rfrom.value = rs.from || ''; rto.value = rs.to || '';
  const keepRange = () => { rs.from = rfrom.value; rs.to = rto.value; drawRs(); };
  rfrom.addEventListener('change', keepRange); rto.addEventListener('change', keepRange);
  document.getElementById('iall').addEventListener('click', () => { rfrom.value = rto.value = ''; keepRange(); });
  drawRs();
  rbtn.addEventListener('click', async () => {
    const a = secs(rfrom.value), b = secs(rto.value);
    const part = (a ? `&start=${a}` : '') + (b > a ? `&end=${b}` : '');
    try { await fetch(`/api/take/render?look=${rs.look}&size=${rs.size}${part}`, { method: 'POST' }); rst.textContent = 'Asked Isaac to render…'; }
    catch (e) { rst.textContent = 'Isaac not answering'; }
  });
  const showRender = s => {
    if (!s || s.render === undefined) return;
    const link = ' <a href="/renders" target="_blank" style="color:#9cd">watch and download</a>';
    rst.innerHTML = (s.update ? `<b style="color:#d4a514">Update ${String(s.update).replace(/</g, '&lt;')} waiting: in Isaac, Scene panel, Install.</b><br>` : '') +
      (s.take ? 'Take: ' + s.take.replace(/</g, '&lt;') + '<br>' : '') + (s.render ? s.render.replace(/</g, '&lt;').replace(/\n/g, '<br>') + '<br>' : '') + 'Renders:' + link;
    rbtn.disabled = !!s.rendering; rbtn.textContent = s.rendering ? 'Rendering…' : 'Render video in Isaac';
  };

  let busy = false;
  setInterval(async () => {
    if (busy || !window.__duckState) return;
    busy = true;
    try {
      const r = await fetch('/api/frame', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(window.__duckState()) });
      const s = await r.json();
      showRender(s);
      dot.className = 'ok';
      txt.textContent = s.ready ? `Isaac Sim: ${s.ducks} duck${s.ducks === 1 ? '' : 's'} on stage` : 'Isaac Sim: import the Microduck first';
    } catch (e) {
      dot.className = ''; txt.textContent = 'Isaac Sim not answering';
    }
    busy = false;
  }, 50);
})();
