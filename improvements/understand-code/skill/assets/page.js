(() => {
  document.documentElement.classList.add('js');
  const all = (q, from = document) => [...from.querySelectorAll(q)];
  const one = (q) => document.querySelector(q);

  // The walk: one step at a time, case 1 first, then case 2.
  const frames = all('.frame'), tabs = all('.case'), back = one('#back'), next = one('#next'), again = all('.again button'), walk = one('#walk');
  let at = 0;
  function show(n, move) {
    if (n < 0 || n >= frames.length) return;
    const lost = frames[at].contains(document.activeElement);
    at = n;
    frames.forEach((f, i) => f.classList.toggle('on', i === n));
    tabs.forEach((t, i) => t.classList.toggle('on', String(i + 1) === frames[n].dataset.case));
    tabs.forEach((t, i) => t.setAttribute('aria-pressed', String(i + 1) === frames[n].dataset.case));
    if (n === 0 && document.activeElement === back) next.focus({preventScroll: true});
    back.disabled = n === 0;
    const last = n === frames.length - 1;
    const turn = !last && frames[n + 1].dataset.case !== frames[n].dataset.case;
    [next, again[n]].forEach((b) => b.textContent = last ? 'Go on to: why it is built this way' : turn ? 'Now see case 2' : 'Next step');
    if (move) one('.stepper').scrollIntoView({block: 'start'});
    if (move && lost) frames[n].querySelector('h3').focus({preventScroll: true});
  }
  back.onclick = () => show(at - 1, true);
  const go = () => {
    if (at < frames.length - 1) return show(at + 1, true);
    one('#why').scrollIntoView();
    one('#why h2').focus({preventScroll: true});
  };
  [next, ...again].forEach((b) => b.onclick = go);
  tabs.forEach((t) => t.onclick = () => show(frames.findIndex((f) => f.id === t.dataset.go), true));
  document.addEventListener('keydown', (e) => {
    if (one('dialog[open]') || e.altKey || e.ctrlKey || e.metaKey) return;
    const box = walk.getBoundingClientRect();
    if (box.top > innerHeight * 0.6 || box.bottom < innerHeight * 0.4) return;
    if (e.key === 'ArrowRight' && at < frames.length - 1) show(at + 1, true);
    if (e.key === 'ArrowLeft') show(at - 1, true);
  });
  show(0);

  // Links to code open the real lines in a pop-up.
  const open = (el) => { const d = document.getElementById(el.dataset.open); if (!d) return; d.showModal(); d.scrollTop = 0; const line = d.querySelector('.mark'); if (line) line.scrollIntoView({block: 'nearest'}); };
  all('[data-open]').forEach((el) => {
    el.addEventListener('click', () => open(el));
    if (el.namespaceURI.includes('svg')) el.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); open(el); } });
  });
  all('dialog').forEach((d) => d.addEventListener('click', (e) => { if (e.target === d) d.close(); }));

  // Show where the reader is.
  const links = all('nav a'), parts = links.map((a) => one(a.getAttribute('href')));
  const bar = one('nav');
  let was = -1;
  const mark = () => {
    let n = 0;
    parts.forEach((p, i) => { if (p.getBoundingClientRect().top < innerHeight * 0.35) n = i; });
    if (innerHeight + scrollY >= document.documentElement.scrollHeight - 4) n = parts.length - 1;
    links.forEach((a, i) => { a.classList.toggle('here', i === n); i === n ? a.setAttribute('aria-current', 'true') : a.removeAttribute('aria-current'); });
    if (n !== was) bar.scrollTo({left: links[n].offsetLeft - (bar.clientWidth - links[n].offsetWidth) / 2});
    was = n;
  };
  addEventListener('scroll', mark, {passive: true});
  addEventListener('resize', () => { was = -1; mark(); });
  addEventListener('beforeprint', () => all('details').forEach((d) => d.open = true));
  mark();
})();
