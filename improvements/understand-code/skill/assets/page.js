(() => {
  document.documentElement.classList.add('js');
  const all = (q, from = document) => [...from.querySelectorAll(q)];
  const one = (q) => document.querySelector(q);
  const root = document.documentElement;

  // The walk fills the window and shows one step. The address keeps the step, so a reload comes back to it.
  const frames = all('.frame'), tabs = all('.case'), back = one('#back'), next = one('#next'), again = all('.again button');
  let at = 0, place = 0, from = null;
  const walking = () => root.classList.contains('walking');

  function show(n) {
    if (n < 0 || n >= frames.length) return;
    const lost = frames[at].contains(document.activeElement);
    at = n;
    frames.forEach((f, i) => f.classList.toggle('on', i === n));
    tabs.forEach((t, i) => {
      const on = String(i + 1) === frames[n].dataset.case;
      t.classList.toggle('on', on);
      t.setAttribute('aria-pressed', String(on));
    });
    if (n === 0 && document.activeElement === back) next.focus({preventScroll: true});
    back.disabled = n === 0;
    const last = n === frames.length - 1;
    const turn = !last && frames[n + 1].dataset.case !== frames[n].dataset.case;
    [next, again[n]].forEach((b) => b.textContent = last ? 'Done, back to the page' : turn ? `Now see case ${frames[n + 1].dataset.case}` : 'Next step');
    if (!walking()) return;
    history.replaceState(null, '', '#' + frames[n].id);
    scrollTo(0, 0);
    if (lost) frames[n].querySelector('h3').focus({preventScroll: true});
  }
  function open(n, opener) {
    if (!walking()) { place = scrollY; from = opener || null; }
    root.classList.add('walking');
    show(n);
    frames[at].querySelector('h3').focus({preventScroll: true});
  }
  function close() {
    if (!walking()) return;
    root.classList.remove('walking');
    history.replaceState(null, '', location.pathname + location.search);
    if (from) { scrollTo(0, place); from.focus({preventScroll: true}); } else { one('#how').scrollIntoView(); one('#open-walk').focus({preventScroll: true}); }
    mark();
  }
  const go = () => at < frames.length - 1 ? show(at + 1) : close();
  const step = (hash) => frames.findIndex((f) => '#' + f.id === hash);

  one('#open-walk').onclick = (e) => open(at, e.currentTarget);
  one('#close-walk').onclick = close;
  back.onclick = () => show(at - 1);
  [next, ...again].forEach((b) => b.onclick = go);
  tabs.forEach((t) => t.onclick = () => show(step('#' + t.dataset.go)));
  document.addEventListener('keydown', (e) => {
    if (!walking() || one('dialog[open]') || e.altKey || e.ctrlKey || e.metaKey) return;
    if (e.key === 'ArrowRight' && at < frames.length - 1) show(at + 1);
    if (e.key === 'ArrowLeft') show(at - 1);
    if (e.key === 'Escape') close();
  });
  // Links: a step opens the walk there. Any other link inside the walk goes back to the page first.
  document.addEventListener('click', (e) => {
    const a = e.target.closest('a[href^="#"]');
    if (!a) return;
    const n = step(a.getAttribute('href'));
    if (n >= 0) { e.preventDefault(); open(n, a); } else if (walking()) { from = null; root.classList.remove('walking'); }
  });
  addEventListener('hashchange', () => { const n = step(location.hash); if (n >= 0) open(n); else if (walking()) root.classList.remove('walking'); });

  // Links to code open the real lines in a pop-up.
  const look = (el) => { const d = document.getElementById(el.dataset.open); if (!d) return; d.showModal(); d.scrollTop = 0; const line = d.querySelector('.mark'); if (line) line.scrollIntoView({block: 'nearest'}); };
  all('[data-open]').forEach((el) => {
    el.addEventListener('click', () => look(el));
    if (el.namespaceURI.includes('svg')) el.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); look(el); } });
  });
  all('dialog').forEach((d) => d.addEventListener('click', (e) => { if (e.target === d) d.close(); }));

  all('[data-copy]').forEach((b) => b.onclick = async () => {
    try { await navigator.clipboard.writeText(b.dataset.copy); b.textContent = 'Copied'; } catch { getSelection().selectAllChildren(b.previousElementSibling); b.textContent = 'Selected, press Ctrl+C'; }
  });

  // Show where the reader is.
  const links = all('nav a'), parts = links.map((a) => one(a.getAttribute('href')));
  const bar = one('nav');
  let was = -1;
  function mark() {
    if (walking()) return;
    let n = 0;
    parts.forEach((p, i) => { if (p.getBoundingClientRect().top < innerHeight * 0.35) n = i; });
    if (innerHeight + scrollY >= root.scrollHeight - 4) n = parts.length - 1;
    links.forEach((a, i) => { a.classList.toggle('here', i === n); i === n ? a.setAttribute('aria-current', 'true') : a.removeAttribute('aria-current'); });
    if (n !== was) bar.scrollTo({left: links[n].offsetLeft - (bar.clientWidth - links[n].offsetWidth) / 2});
    was = n;
  }
  addEventListener('scroll', mark, {passive: true});
  addEventListener('resize', () => { was = -1; mark(); });
  addEventListener('beforeprint', () => all('details').forEach((d) => d.open = true));

  const start = step(location.hash);
  show(Math.max(0, start));
  if (start >= 0) open(start);
  mark();
})();
