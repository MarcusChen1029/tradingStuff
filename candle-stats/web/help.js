/* Words with an explanation: every span.term[data-term] becomes a button that opens one short explanation
   (TERMS in ui.js). One box for the whole page, appended to <body>. Nothing else lives here. When this file is
   missing or throws, the terms stay plain words and #termhint stays hidden. */
(() => {
  if (typeof TERMS == 'undefined') return;
  const tip = document.createElement('div');
  tip.id = 'tip';
  tip.className = 'tip';
  tip.setAttribute('role', 'note');
  tip.setAttribute('aria-live', 'polite');
  tip.hidden = true;
  tip.innerHTML = '<b id="tipw"></b><p id="tipt"></p><p class="tipfoot"><a class="more" href="#words" id="tipall">全部名詞</a><button type="button" class="btn" id="tipx">關閉</button></p>';
  document.body.append(tip);
  const word = tip.querySelector('#tipw'), text = tip.querySelector('#tipt');
  const sheet = matchMedia('(max-width:760px)');
  let anchor = null, timer = 0;

  // a span.term whose key is known becomes a button; the words inside stay as they are
  function upgrade(root) {
    (root || document).querySelectorAll('span.term[data-term]').forEach(s => {
      if (!TERMS[s.dataset.term]) return;
      const b = document.createElement('button');
      b.type = 'button';
      b.className = 'term';
      b.dataset.term = s.dataset.term;
      b.setAttribute('aria-expanded', 'false');
      b.innerHTML = s.innerHTML;
      s.replaceWith(b);
    });
  }
  // under the term, left edges together, kept 8 px inside the page; above it when there is no room below.
  // On a phone the box is a sheet at the bottom of the screen (CSS only)
  function place() {
    tip.style.left = tip.style.top = '';
    if (!anchor) return;
    if (sheet.matches) {
      // the sheet covers the bottom of the screen: scroll the word up so it stays visible above it
      const over = anchor.getBoundingClientRect().bottom + 8 - tip.getBoundingClientRect().top;
      if (over > 0) scrollBy(0, over);
      return;
    }
    const r = anchor.getBoundingClientRect(), w = tip.offsetWidth, h = tip.offsetHeight;
    const page = document.documentElement.clientWidth;
    const left = Math.max(8, Math.min(r.left, page - w - 8));
    const below = r.bottom + 6 + h <= innerHeight || r.top - 6 - h < 0;
    tip.style.left = left + scrollX + 'px';
    tip.style.top = (below ? r.bottom + 6 : r.top - 6 - h) + scrollY + 'px';
  }
  function close(back) {
    if (!anchor) return;
    const a = anchor;
    anchor = null;
    clearInterval(timer);
    tip.hidden = true;
    a.setAttribute('aria-expanded', 'false');
    a.removeAttribute('aria-describedby');
    if (back && a.isConnected) a.focus();
  }
  function open(key, el) {
    const t = TERMS[key];
    if (!t || !el) return;
    if (anchor && anchor != el) close(false);
    anchor = el;
    word.textContent = t[0];
    text.textContent = t[1];
    tip.hidden = false;
    el.setAttribute('aria-expanded', 'true');
    el.setAttribute('aria-describedby', 'tip');
    place();
    clearInterval(timer);
    // the term can be redrawn away under the box: then the box goes too
    timer = setInterval(() => {
      if (anchor && !anchor.isConnected) close(false);
    }, 1000);
  }

  document.addEventListener('click', e => {
    const t = e.target.closest('button.term[data-term]');
    if (t) {
      if (anchor == t) close(false);
      else open(t.dataset.term, t);
      return;
    }
    if (!anchor) return;
    if (tip.contains(e.target)) {
      if (e.target.closest('#tipx')) close(true);
      else if (e.target.closest('#tipall')) close(false);
      return;
    }
    close(false);
  });
  document.addEventListener('keydown', e => {
    if (e.key == 'Escape' && anchor) close(true);
  });
  addEventListener('hashchange', () => close(false));

  upgrade(document);
  window.KHELP = { open, close: () => close(false), upgrade };
  const hint = document.getElementById('termhint');
  if (hint) hint.hidden = false;
})();
