// Work tiles: play a silent loop on hover (desktop) or when scrolled into view (touch).
(function () {
  var boxes = document.querySelectorAll('.media.has-loop');
  if (!boxes.length) return;
  if (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  function play(box) {
    var v = box.querySelector('video'); if (!v) return;
    if (v.preload !== 'auto') { v.preload = 'auto'; }
    var p = v.play(); box.classList.add('is-playing');
    if (p && p.catch) p.catch(function () { box.classList.remove('is-playing'); });
  }
  function stop(box) {
    var v = box.querySelector('video'); if (!v) return;
    v.pause(); box.classList.remove('is-playing');
  }
  var canHover = window.matchMedia && window.matchMedia('(hover: hover) and (pointer: fine)').matches;
  if (canHover) {
    boxes.forEach(function (box) {
      var tile = box.closest('.tile') || box;
      tile.addEventListener('mouseenter', function () { play(box); });
      tile.addEventListener('mouseleave', function () { stop(box); });
      tile.addEventListener('focus', function () { play(box); });
      tile.addEventListener('blur', function () { stop(box); });
    });
  } else if ('IntersectionObserver' in window) {
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (e) { if (e.intersectionRatio >= 0.6) play(e.target); else stop(e.target); });
    }, { threshold: [0, 0.6, 1] });
    boxes.forEach(function (box) { io.observe(box); });
  }
})();

// Chat with Jason (proxied through a Cloudflare Worker).
(function () {
  var cfg = window.CHAT_CONFIG;
  var btn = document.getElementById('chatBtn');
  if (!cfg || !btn) return;
  var panel = document.getElementById('chatPanel');
  var closeBtn = document.getElementById('chatClose');
  var list = document.getElementById('chatMessages');
  var form = document.getElementById('chatForm');
  var input = document.getElementById('chatInput');
  var send = document.getElementById('chatSend');
  var sugs = document.getElementById('chatSuggestions');
  var history = [];

  function setOpen(open) {
    panel.hidden = !open;
    btn.setAttribute('aria-expanded', open ? 'true' : 'false');
    if (open) input.focus(); else btn.focus();
  }
  btn.addEventListener('click', function () { setOpen(panel.hidden); });
  closeBtn.addEventListener('click', function () { setOpen(false); });
  panel.addEventListener('keydown', function (e) { if (e.key === 'Escape') setOpen(false); });

  function add(role, text) {
    var wrap = document.createElement('div');
    wrap.className = 'chat-msg ' + role;
    var b = document.createElement('div');
    b.className = 'chat-bubble';
    b.textContent = text;
    wrap.appendChild(b);
    list.appendChild(wrap);
    list.scrollTop = list.scrollHeight;
    return wrap;
  }
  function typing() {
    var wrap = document.createElement('div');
    wrap.className = 'chat-msg assistant';
    var t = document.createElement('div');
    t.className = 'chat-typing';
    t.setAttribute('aria-label', 'Typing');
    for (var i = 0; i < 3; i++) t.appendChild(document.createElement('span'));
    wrap.appendChild(t);
    list.appendChild(wrap);
    list.scrollTop = list.scrollHeight;
    return wrap;
  }

  async function ask(text) {
    text = (text || '').trim();
    if (!text) return;
    input.value = '';
    if (sugs) sugs.hidden = true;
    add('user', text);
    history.push({ role: 'user', content: text });
    var t = typing();
    send.disabled = true;
    try {
      var res = await fetch(cfg.endpoint, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ model: cfg.model, max_tokens: 1000, system: cfg.system, messages: history })
      });
      var data = await res.json();
      var reply = (data && data.content && data.content[0] && data.content[0].text) || 'Sorry, something went sideways. Try again.';
      t.remove();
      add('assistant', reply);
      history.push({ role: 'assistant', content: reply });
    } catch (err) {
      t.remove();
      add('assistant', 'Something broke on my end. Probably a sign you should just email me directly.');
    }
    send.disabled = false;
    input.focus();
  }

  form.addEventListener('submit', function (e) { e.preventDefault(); ask(input.value); });
  if (sugs) sugs.querySelectorAll('.chat-suggestion').forEach(function (s) {
    s.addEventListener('click', function () { ask(s.textContent); });
  });
})();

// Awards page: filter groups by show.
(function () {
  var chips = document.querySelectorAll('.chip[data-filter]');
  if (!chips.length) return;
  var groups = document.querySelectorAll('.award-group');
  chips.forEach(function (chip) {
    chip.addEventListener('click', function () {
      var f = chip.getAttribute('data-filter');
      chips.forEach(function (c) { c.setAttribute('aria-pressed', c === chip ? 'true' : 'false'); });
      groups.forEach(function (g) {
        g.hidden = !(f === 'all' || g.getAttribute('data-group') === f);
      });
    });
  });
})();

// More work: a preview image follows the cursor over each row (desktop only).
(function () {
  var rows = document.querySelector('.rows');
  if (!rows || !window.matchMedia || !window.matchMedia('(hover: hover) and (pointer: fine)').matches) return;
  var links = rows.querySelectorAll('a.row[data-preview]');
  if (!links.length) return;
  var still = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var box = document.createElement('div'); box.className = 'row-preview'; box.setAttribute('aria-hidden', 'true');
  var img = document.createElement('img'); img.alt = ''; img.decoding = 'async'; box.appendChild(img);
  img.addEventListener('load', function () { box.classList.add('ready'); });
  img.addEventListener('error', function () { box.classList.remove('ready'); });
  document.body.appendChild(box);
  var W = 340, H = 212, GAP = 28;
  var x = 0, y = 0, tx = 0, ty = 0, on = false, raf = 0, warmed = false;
  function target(cx, cy) {
    var left = cx + GAP;
    if (left + W > window.innerWidth - 16) left = cx - GAP - W;
    tx = left; ty = Math.max(16, Math.min(window.innerHeight - H - 16, cy - H / 2));
  }
  function tick() {
    var k = still ? 1 : 0.2;
    var dx = tx - x; x += dx * k; y += (ty - y) * k;
    var tilt = still ? 0 : Math.max(-6, Math.min(6, dx * 0.04));
    box.style.transform = 'translate3d(' + x.toFixed(1) + 'px,' + y.toFixed(1) + 'px,0) rotate(' + tilt.toFixed(2) + 'deg)';
    if (on || Math.abs(tx - x) > 0.4 || Math.abs(ty - y) > 0.4) raf = requestAnimationFrame(tick); else raf = 0;
  }
  function kick() { if (!raf) raf = requestAnimationFrame(tick); }
  function warm() {
    if (warmed) return; warmed = true;
    links.forEach(function (a) { var i = new Image(); i.src = a.dataset.preview; });
  }
  rows.addEventListener('mouseenter', warm);
  rows.addEventListener('mousemove', function (e) { target(e.clientX, e.clientY); kick(); });
  links.forEach(function (a) {
    a.addEventListener('mouseenter', function (e) {
      if (img.getAttribute('src') !== a.dataset.preview) { box.classList.remove('ready'); img.src = a.dataset.preview; }
      target(e.clientX, e.clientY);
      if (!on && !box.classList.contains('on')) { x = tx; y = ty; }
      on = true; box.classList.add('on'); kick();
    });
    a.addEventListener('mouseleave', function () { on = false; box.classList.remove('on'); });
    // Let the preview morph into the project page when clicked.
    a.addEventListener('click', function () { if (on && a.dataset.vt) box.style.viewTransitionName = 'p-' + a.dataset.vt; });
  });
  window.addEventListener('pageshow', function () { box.style.viewTransitionName = ''; on = false; box.classList.remove('on'); });
})();
