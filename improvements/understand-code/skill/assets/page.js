(() => {
  const all = (q, from = document) => [...from.querySelectorAll(q)];
  const one = (q, from = document) => from.querySelector(q);
  const root = document.documentElement;
  root.classList.add('js');

  // Steps and their code. With enough room, the code of the chosen step stands beside the steps and stays in view.
  // Without it, or without this script, every step has its code in a folded part below it.
  const wide = matchMedia('(min-width: 900px)');
  const cases = all('.case').map((el) => {
    const panel = document.createElement('div');
    panel.className = 'panel';
    panel.tabIndex = 0;
    panel.setAttribute('role', 'region');
    panel.innerHTML = '<p class="moves"><button type="button">Back</button> <button type="button">Next step</button></p>';
    const steps = all('.step', el).map((li) => ({li, fold: one('.look', li), frame: one('.frame', li)}));
    return {el, panel, steps, at: 0};
  });
  const every = cases.flatMap((c) => c.steps.map((s, i) => ({c, s, i})));
  const find = (node) => every.find(({s}) => s.li === node || s.li.contains(node) || s.frame.contains(node));
  let held = null, last = every[0], jump = 0;

  function choose({c, s, i}, hold = true) {
    c.at = i;
    c.steps.forEach((x, k) => {
      x.li.classList.toggle('on', k === i);
      k === i ? x.li.setAttribute('aria-current', 'step') : x.li.removeAttribute('aria-current');
      if (wide.matches) k === i ? x.frame.removeAttribute('hidden') : x.frame.setAttribute('hidden', 'until-found');
    });
    c.panel.setAttribute('aria-label', `Code of case ${s.li.id.split('-')[1]}, step ${s.li.value}`);
    if (hold) { last = {c, s, i}; held = scrollY; c.panel.scrollTop = 0; }
    const n = every.findIndex((x) => x.s === s), [back, next] = all('.moves button', c.panel);
    back.disabled = n === 0;
    next.disabled = n === every.length - 1;
    next.textContent = next.disabled ? 'Last step' : every[n + 1].c === c ? 'Next step' : 'Next case';
  }
  function move(by) {
    const n = every.findIndex((x) => x.s === last.s) + by;
    if (!every[n]) return;
    const inside = document.activeElement.closest('.panel');
    choose(every[n]);
    // From one case to the next the keyboard goes along, or the old button would start its own case again.
    if (inside && inside !== every[n].c.panel) every[n].c.panel.focus({preventScroll: true});
    const box = every[n].s.li.getBoundingClientRect(), top = parseFloat(getComputedStyle(root).scrollPaddingTop) || 0;
    if (box.top < top || box.bottom > innerHeight - 40 || by && every[n].c.panel.getBoundingClientRect().bottom > innerHeight) scrollBy(0, box.top - innerHeight * 0.25);
    held = scrollY;
  }
  function place() {
    cases.forEach((c) => {
      if (wide.matches) {
        const row = one('.beside', c.el);
        row.append(c.panel);
        row.style.minHeight = '';
        c.steps.forEach((s) => { s.frame.removeAttribute('hidden'); s.fold.open = false; c.panel.append(s.frame); });
        // As high as the longest step, so that nothing below moves when the step changes.
        const bar = one('.moves', c.panel).offsetHeight + 30;
        row.style.minHeight = `min(${Math.ceil(Math.max(...c.steps.map((s) => s.frame.offsetHeight)) + bar)}px, 100vh - var(--top) - 24px)`;
        choose({c, s: c.steps[c.at], i: c.at}, false);
      } else {
        c.steps.forEach((s) => { s.frame.removeAttribute('hidden'); s.fold.append(s.frame); });
        c.panel.remove();
        one('.beside', c.el).style.minHeight = '';
      }
    });
  }
  cases.forEach((c) => {
    const [back, next] = all('.moves button', c.panel);
    back.onclick = () => { last = {c, s: c.steps[c.at], i: c.at}; move(-1); };
    next.onclick = () => { last = {c, s: c.steps[c.at], i: c.at}; move(1); };
    c.steps.forEach((s, i) => {
      s.li.addEventListener('click', (e) => {
        const button = e.target.closest('summary');
        if (!wide.matches || e.target.closest('a, .ref') || (!button && String(getSelection()))) return;
        if (button) e.preventDefault();
        choose({c, s, i});
        if (button && e.detail === 0) c.panel.focus({preventScroll: true});  // by keyboard: go to the code
      });
      s.frame.addEventListener('beforematch', () => { choose({c, s, i}); jump = performance.now() + 600; });
    });
  });
  let shut = null;  // while printing: the parts that were closed before
  wide.addEventListener('change', () => { if (!shut) place(); });

  // While the reader scrolls, the code follows the step they are at. A chosen step stays until they scroll on.
  function follow() {
    // The browser itself jumps to a hit of the page search or to a link. That is not the reader scrolling on.
    if (performance.now() < jump) { held = scrollY; jump = Math.max(jump, performance.now() + 150); return; }
    if (!wide.matches || (held !== null && Math.abs(scrollY - held) < innerHeight * 0.35)) return;
    held = null;
    cases.forEach((c) => {
      const box = c.el.getBoundingClientRect();
      if (box.bottom < 0 || box.top > innerHeight) return;
      // The reading line starts near the top, so that step 1 is chosen first, and moves to a third of the window.
      const line = innerHeight * 0.12 + Math.min(innerHeight * 0.22, Math.max(0, -box.top) / 2);
      let i = c.steps.findIndex((s) => s.li.getBoundingClientRect().bottom > line);
      if (i < 0) i = c.steps.length - 1;
      const here = {c, s: c.steps[i], i};
      if (box.top <= innerHeight * 0.35 && box.bottom > innerHeight * 0.12) last = here;  // the arrow keys act on the case being read
      if (i !== c.at) { choose(here, false); c.panel.scrollTop = 0; }
    });
  }
  document.addEventListener('keydown', (e) => {
    if (!wide.matches || !every.length || one('dialog[open]') || e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
    const seen = last.c.el.getBoundingClientRect();
    if (seen.bottom < 0 || seen.top > innerHeight) return;
    if (e.key === 'ArrowRight') move(1);
    if (e.key === 'ArrowLeft') move(-1);
  });
  const arrive = () => {
    const to = location.hash && document.getElementById(location.hash.slice(1)), hit = to && find(to);
    if (to && to.closest('#code details:not([open])')) { unfold(to); to.scrollIntoView(); }  // if it was open, the browser is there already
    if (!hit) return;
    choose(hit);
    if (!wide.matches) hit.s.fold.open = true;
    jump = performance.now() + 600;
  };
  addEventListener('hashchange', arrive);

  // Links to code open the real lines in a pop-up.
  const look = (el) => { const d = document.getElementById(el.dataset.open); if (!d) return; d.showModal(); d.scrollTop = 0; const line = one('.mark', d); if (line) line.scrollIntoView({block: 'nearest'}); };

  // The files themselves are data in the page. One is drawn when the reader asks for it.
  const files = JSON.parse((one('#files') || {textContent: '[]'}).textContent), sheet = one('#file');
  function numbers(f) {  // of each row: the line number now, or before the change if the line is gone
    if (!f.no) { let was = 0, now = 0; f.no = [...f.sign].map((s) => { if (s !== '+') was++; if (s !== '-') now++; return s === '-' ? was : now; }); }
    return f.no;
  }
  function rows(f, from, to, notes = []) {
    const no = numbers(f), told = new Set(notes.flatMap(([a, b]) => Array.from({length: b - a + 1}, (_, i) => a + i)));
    let out = '';
    for (let i = from; i < to; i++) {
      const space = /^(?:<i class="\w">)?([ \t]*)/.exec(f.rows[i])[1], width = [...space].reduce((n, c) => n + (c === '\t' ? 4 : 1), 0), s = f.sign[i];
      out += notes.filter(([a]) => a === i).map(([, , text]) => `<div class="note"><span class="aid">Note: </span>${text}</div>`).join('')
        + `<div class="row${s === '+' ? ' added' : s === '-' ? ' gone' : ''}${told.has(i) ? ' told' : ''}" style="--in:${width}ch"><span class="no">${no[i]}</span><span class="sign">${s === '-' ? '\u2212' : s.trim()}</span><code>${f.rows[i] || ' '}</code></div>`;
    }
    return out;
  }
  function whole(el) {
    const f = files[el.dataset.file], at = +el.dataset.row, list = one('.rows', sheet);
    if (sheet.dataset.file !== el.dataset.file) {
      sheet.dataset.file = el.dataset.file;
      one('strong', sheet).textContent = f.path + (f.was ? `, was ${f.was}` : '');
      sheet.setAttribute('aria-label', `Whole file ${f.path}`);
      list.innerHTML = rows(f, 0, f.sign.length, f.notes);
    }
    const lines = all('.row', list);
    all('[data-go]', sheet).forEach((b) => b.hidden = !/[+-]/.test(f.sign));
    lines.forEach((x, i) => x.classList.toggle('aim', i === at));
    if (sheet.open) sheet.close();  // it may lie below the window that asked for it
    sheet.showModal();
    sheet.scrollTop = 0;
    if (at > 3) lines[at - 3].scrollIntoView({block: 'start'});
  }
  if (sheet) all('[data-go]', sheet).forEach((b) => b.onclick = () => {
    // The first line of each run of changed lines, seen from the top of the window.
    const by = +b.dataset.go, lines = all('.row', sheet), changed = (x) => x && /added|gone/.test(x.className), top = sheet.getBoundingClientRect().top + 130;
    const starts = lines.filter((x, i) => changed(x) && !changed(lines[i - 1])), far = (x) => x.getBoundingClientRect().top - top;
    const to = by > 0 ? starts.find((x) => far(x) > 4) : starts.filter((x) => far(x) < -4).pop();
    if (to) sheet.scrollBy(0, far(to));
  });
  // Above and below each piece of a change, more of its file can be unfolded.
  all('#code .excerpt').forEach((el) => {
    const button = one('.whole', el), f = button && files[button.dataset.file], list = one('.rows', el);
    if (!f) return;
    const edge = (up) => {
      const b = document.createElement('button'), left = () => up ? +el.dataset.from : f.sign.length - el.dataset.to;
      const say = () => { const n = Math.min(20, left()); b.textContent = `Show ${n} more line${n > 1 ? 's' : ''} ${up ? 'above' : 'below'}`; b.setAttribute('aria-label', `${b.textContent} in ${f.path}`); b.hidden = !n; };
      b.type = 'button';
      b.className = 'unfold';
      b.onclick = () => {
        const n = Math.min(20, left()), from = up ? el.dataset.from - n : +el.dataset.to;
        list.insertAdjacentHTML(up ? 'afterbegin' : 'beforeend', rows(f, from, from + n, f.notes));
        up ? el.dataset.from = from : el.dataset.to = from + n;
        say();
        if (b.hidden) button.focus({preventScroll: true});
      };
      say();
      up ? list.before(b) : list.after(b);
    };
    edge(true);
    edge(false);
  });
  all('.code').forEach((d) => d.addEventListener('toggle', () => { if (!d.open && d.getBoundingClientRect().top < 0) d.scrollIntoView(); }));

  const unfold = (el) => { for (let d = el && el.closest('details'); d; d = d.parentElement.closest('details')) d.open = true; };
  document.addEventListener('click', (e) => {
    const el = e.target.closest('[data-open], [data-file], a[href^="#"]');
    if (!el || el === sheet) return;
    if (el.dataset.open) look(el);
    else if (el.dataset.file) whole(el);
    else {
      all('dialog[open]').forEach((d) => d.close());
      unfold(document.getElementById(el.getAttribute('href').slice(1)));  // before the browser scrolls to it
    }
  });
  document.addEventListener('keydown', (e) => {
    const el = e.target.closest && e.target.closest('svg [data-open]');
    if (el && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); look(el); }
  });
  all('dialog').forEach((d) => d.addEventListener('click', (e) => { if (e.target === d) d.close(); }));

  all('[data-copy]').forEach((b) => b.onclick = async () => {
    try { await navigator.clipboard.writeText(b.dataset.copy); b.textContent = 'Copied'; } catch { getSelection().selectAllChildren(b.previousElementSibling); b.textContent = 'Selected, press Ctrl+C'; }
  });

  // The contents show where the reader is: the section, and the part of it.
  const bar = one('nav'), links = all('nav a').map((a) => ({a, to: one(a.getAttribute('href')), sub: a.classList.contains('sub')}));
  let was = null;
  function mark() {
    let main = links[0], sub = null;
    links.forEach((l) => { if (l.to.getBoundingClientRect().top < innerHeight * 0.35) l.sub ? sub = l : (main = l, sub = null); });
    if (innerHeight + scrollY >= root.scrollHeight - 4) { main = links.filter((l) => !l.sub).pop(); sub = null; }
    if (was && was[0] === main && was[1] === sub) return;
    was = [main, sub];
    links.forEach((l) => { l.a.classList.toggle('here', l === main || l === sub); l === (sub || main) ? l.a.setAttribute('aria-current', 'true') : l.a.removeAttribute('aria-current'); });
    const a = (sub && sub.a.offsetWidth ? sub : main).a;
    bar.scrollTo({left: a.offsetLeft - (bar.clientWidth - a.offsetWidth) / 2, top: a.offsetTop - (bar.clientHeight - a.offsetHeight) / 2});
  }
  addEventListener('scroll', () => { follow(); mark(); }, {passive: true});
  addEventListener('resize', () => { was = null; mark(); });
  addEventListener('beforeprint', () => {
    shut = all('details:not([open])').filter((d) => !d.closest('#code'));  // of the changes, print what the reader has open
    cases.forEach((c) => { c.steps.forEach((s) => { s.frame.removeAttribute('hidden'); s.fold.append(s.frame); }); c.panel.remove(); });
    shut.forEach((d) => d.open = true);
  });
  addEventListener('afterprint', () => { (shut || []).forEach((d) => d.open = false); shut = null; place(); });

  place();
  arrive();
  mark();
})();
