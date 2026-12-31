// Helpers injected into the captured page: find things by the words a person would use, and stage changes on the picture of it.
// Staging only touches this copy in the filming browser. Nothing is ever sent to the site.
(() => {
  const norm = s => (s || '').replace(/[\p{Extended_Pictographic}\uFE0F\u200D]/gu, '').replace(/[\u2018\u2019]/g, "'").replace(/\s+/g, ' ').trim().toLowerCase();
  const box = e => { const r = e.getBoundingClientRect(); return { x: r.left + scrollX, y: r.top + scrollY, w: r.width, h: r.height }; };
  const visible = e => { const r = e.getBoundingClientRect(); if (r.width < 2 || r.height < 2) return false;
    const s = getComputedStyle(e); return s.visibility !== 'hidden' && s.display !== 'none' && +s.opacity > 0.05; };
  const level = e => +(e.getAttribute('aria-level') || (e.tagName.match(/^H([1-6])$/) || [])[1] || 3);
  const headings = () => [...document.querySelectorAll('h1,h2,h3,h4,h5,h6,[role=heading]')].filter(e => visible(e) && norm(e.innerText));
  // elements that directly hold text, or images/inputs
  const leaves = () => [...document.body.querySelectorAll('*')].filter(e => visible(e) && (
    ['IMG', 'INPUT', 'VIDEO', 'CANVAS', 'BUTTON'].includes(e.tagName) || [...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim())));
  const union = bs => { const x = Math.min(...bs.map(b => b.x)), y = Math.min(...bs.map(b => b.y));
    return { x, y, w: Math.max(...bs.map(b => b.x + b.w)) - x, h: Math.max(...bs.map(b => b.y + b.h)) - y }; };
  function pick(list, text) {
    const t = norm(text);
    return list.find(e => norm(e.innerText) === t) || list.find(e => norm(e.innerText).startsWith(t)) || list.find(e => norm(e.innerText).includes(t));
  }

  // ---- find ----
  function section(name) {
    const hs = headings(), h = pick(hs, name);
    if (!h) return null;
    const hb = box(h), next = hs.slice(hs.indexOf(h) + 1).find(e => level(e) <= level(h) && box(e).y > hb.y + 4);
    const end = next ? box(next).y : document.documentElement.scrollHeight;
    const inside = leaves().map(box).filter(b => b.y >= hb.y - 4 && b.y + b.h <= end + 2 && b.x >= 0 && b.x < innerWidth && b.x + b.w > hb.x - 40)
      .map(b => ({ ...b, w: Math.min(b.w, innerWidth - b.x) }));
    const rg = document.createRange(); rg.selectNodeContents(h); const tb = box(rg);   // just the words, not the full-width block
    return { el: h, heading: tb.w > 2 ? tb : hb, box: union([hb, ...inside]), top: hb.y, end };
  }
  // elements of one kind inside a section, like its tables or its calendar
  const within = (name, sel) => { const s = section(name); return s ? [...document.querySelectorAll(sel)].filter(e => { const b = box(e); return visible(e) && b.y >= s.top - 4 && b.y < s.end; }) : []; };
  function findEl(t) {
    if (t.selector) return document.querySelector(t.selector);
    let pool = t.tab ? [...document.querySelectorAll('[role=tab]')].filter(visible) : leaves();   // a view tab, like "Calendar" or "Archive"
    if (t.in) { const s = section(t.in); if (!s) return null; pool = pool.filter(e => { const b = box(e); return b.y >= s.box.y - 2 && b.y + b.h <= s.box.y + s.box.h + 2; }); }
    if (t.on) { const d = dayCell(t.in, t.on); if (!d) return null; const c = box(d); pool = pool.filter(e => { const b = box(e); return b.x >= c.x - 1 && b.x + b.w <= c.x + c.w + 1 && b.y >= c.y - 1 && b.y + b.h <= c.y + c.h + 1; }); }
    return pick(pool.sort((a, b) => a.innerText?.length - b.innerText?.length), t.tab || t.text) || null;
  }
  // the table row / list item / card that holds an element
  function rowOf(e) {
    for (let n = e; n && n.parentElement; n = n.parentElement) {
      const b = box(n); if (b.w < 240 || b.h > 260) continue;
      const like = [...n.parentElement.children].filter(c => c !== n && Math.abs(box(c).w - b.w) < 4 && box(c).h > 12 && box(c).h < b.h * 4);
      if (like.length && ![...n.parentElement.children].some(c => c !== n && Math.abs(box(c).y - b.y) < 2)) return n;
    }
    return e;
  }
  const itemOf = e => e.closest('.notion-collection-item') || rowOf(e);   // the whole database item
  const faceOf = i => i.firstElementChild || i;                          // the part of a calendar item or card you can see
  // a day in a calendar, from a date like 2026-12-22
  function dayCell(name, date) {
    const cal = within(name, '.notion-calendar-view')[0]; if (!cal) return null;
    const [y, m, d] = date.split('-').map(Number), months = 'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split(' ');
    const labels = [...cal.querySelectorAll('.notion-calendar-view-day')], first = labels.findIndex(l => l.textContent.trim() === `${months[m - 1]} 1`);
    if (first >= 0) return (labels[first + d - 1] || {}).parentElement || null;
    const day = Date.UTC(y, m - 1, d) / 864e5;                           // a month whose 1st isn't on screen: count from one that is
    for (let k = 0; k < labels.length; k++) { const q = labels[k].textContent.trim().match(/^([A-Z][a-z]{2}) 1$/); if (!q) continue;
      const mm = months.indexOf(q[1]), yy = mm - (m - 1) > 6 ? y - 1 : mm - (m - 1) < -6 ? y + 1 : y, i = k + day - Date.UTC(yy, mm, 1) / 864e5;
      return (labels[i] || {}).parentElement || null; }
    return null;
  }
  const columnOf = (name, title) => {   // a board column: its heading and the group of cards under it
    const board = within(name, '.notion-board-view')[0]; if (!board) return null;
    const groups = [...board.querySelectorAll('.notion-board-group')], head = pick([...board.querySelectorAll('span.notranslate')].filter(e => !e.closest('.notion-board-group')), title);
    if (!head) return null; const x = box(head).x;
    return { head, group: groups.find(g => { const b = box(g); return x >= b.x && x < b.x + b.w; }) };
  };
  const tableCell = (t, col) => {       // one column's cell in the row that holds some text
    const e = findEl(t); if (!e) return null; const row = itemOf(e), table = row.closest('.notion-table-view'); if (!table) return null;
    const i = [...table.querySelectorAll('.notion-table-view-header-cell')].findIndex(h => norm(h.innerText) === norm(col));
    return i < 0 ? null : row.querySelectorAll('.notion-table-view-cell')[i] || null;
  };
  function resolve(t) {
    if (!t) return null;
    if (Array.isArray(t)) { const bs = t.map(resolve); return bs.some(b => !b) ? null : union(bs); }
    if (t.box) { const [x, y, w, h] = t.box; return { x, y, w, h }; }
    if (t.top) return { x: 0, y: 0, w: innerWidth, h: innerWidth * 9 / 16 };
    if (t.section) { const s = section(t.section); return s && (t.heading ? s.heading : s.box); }
    if (t.new_line) { const e = within(t.in, '.vf-new-line')[0]; return e && box(e.firstElementChild); }
    if (t.day) { const c = dayCell(t.in, t.day); return c && box(c); }
    if (t.board_column) { const c = columnOf(t.in, t.board_column); return c && c.group && union([box(c.head.closest('[style*="260px"]') || c.head), box(c.group)]); }
    if (t.column) { const c = tableCell(t, t.column); return c && box(c); }
    let e = findEl(t); if (!e) return null;
    if (t.item) return box(faceOf(itemOf(e)));
    if (t.row) e = rowOf(e);
    if (t.checkbox) { const r = rowOf(e); e = r.querySelector('input[type=checkbox],[role=checkbox]') || e;
      let b = box(e); while (b.w < 8 && e.parentElement) { e = e.parentElement; b = box(e); } }
    if (t.words) { const r = document.createRange(); r.selectNodeContents(e); return box(r); }   // just the words, when their line is much wider
    return box(e);
  }

  // ---- stage: tick, remove ----
  function tick(t) {   // draw a ticked checkbox over the real one
    let b = resolve({ ...t, checkbox: true }); if (!b) return false;
    const s = Math.min(18, Math.max(14, Math.min(b.w, b.h)));
    const d = document.createElement('div');
    d.style.cssText = `position:absolute;z-index:99999;left:${b.x + b.w / 2 - s / 2}px;top:${b.y + b.h / 2 - s / 2}px;width:${s}px;height:${s}px;background:#2383e2;border-radius:3px;display:flex;align-items:center;justify-content:center`;
    d.innerHTML = `<svg viewBox="0 0 14 14" width="${s * .78}" height="${s * .78}"><path d="M2.5 7.4 5.6 10.4 11.6 3.8" fill="none" stroke="#fff" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
    d.className = 'vf-tick'; document.body.appendChild(d); return true;
  }
  function removeRow(t) { const e = findEl(t); if (!e) return false; rowOf(e).style.display = 'none'; document.querySelectorAll('.vf-tick').forEach(n => n.remove()); return true; }

  // ---- stage: calendar ----
  const itemsIn = week => [...week.querySelectorAll('.notion-collection-item')].filter(i => i.style.display !== 'none');
  const colOf = i => Math.round(parseFloat((i.style.insetInlineStart || i.style.left || '0').replace(/[^\d.]/g, '')) / (100 / 7));
  function stack(week) {   // the same spacing Notion uses: 30px for the date, then items one under another
    let most = 0;
    for (let c = 0; c < 7; c++) { let y = 30;
      for (const i of itemsIn(week).filter(i => colOf(i) === c).sort((a, b) => parseFloat(a.style.top) - parseFloat(b.style.top))) { i.style.top = y + 'px'; y += parseFloat(i.style.height); }
      most = Math.max(most, y); }
    week.style.height = Math.max(124, most + 4) + 'px';
  }
  function put(item, name, date) {
    const cell = dayCell(name, date); if (!cell) return false;
    const week = cell.parentElement, c = [...week.children].indexOf(cell);
    item.style.insetInlineStart = `calc(${(c * 100 / 7).toFixed(4)}%)`; item.style.top = '9999px';
    const w = document.createElement('div'); w.appendChild(item); week.appendChild(w); stack(week); return true;
  }
  function moveItem(t, date, changes) {   // drag to another day: hide the original, show a copy on the new day
    const e = findEl(t); if (!e) return false;
    const item = e.closest('.notion-collection-item'), week = item.parentElement.closest('[style*="height"]'), copy = item.cloneNode(true);
    faceOf(copy).style.opacity = ''; change(copy, changes); item.style.display = 'none'; stack(week); return put(copy, t.in, date);
  }
  function change(el, changes) {   // what the new date changes on the item, copied from an item that already says it, so the look is exact
    for (const [from, to] of Object.entries(changes || {})) {
      const hit = pick([...el.querySelectorAll('*')].filter(e => norm(e.innerText || e.textContent)).sort((a, b) => a.textContent.length - b.textContent.length), from); if (!hit) continue;
      const like = [...document.querySelectorAll('.notion-collection-item *')].filter(e => e.tagName === hit.tagName && norm(e.textContent) === norm(to)).sort((a, b) => a.innerHTML.length - b.innerHTML.length)[0];
      let into = hit; while (like && into.parentElement !== el && into.parentElement && norm(into.parentElement.textContent) === norm(into.textContent) && into.innerHTML.indexOf('<img') < 0) into = into.parentElement;
      if (like && like.querySelector('img')) into.innerHTML = like.outerHTML; else hit.textContent = to;
    }
  }

  const fade = (t, o) => { const e = findEl(t); faceOf(itemOf(e)).style.opacity = o; };   // where it was, while it's being dragged

  // ---- stage: board ----
  function moveCard(t, title) {
    const e = findEl(t), to = columnOf(t.in, title); if (!e || !to || !to.group) return false;
    const item = e.closest('.notion-collection-item'), copy = item.cloneNode(true), tone = s => (s.match(/--ca?-(\w{3})Bac/) || [])[1];
    const a = tone(item.closest('.notion-board-group').getAttribute('style')), b = tone(to.group.getAttribute('style'));   // cards take their column's color
    if (a && b) faceOf(copy).setAttribute('style', faceOf(copy).getAttribute('style').replace(`--c-${a}Bac`, `--c-${b}Bac`));
    faceOf(copy).style.opacity = ''; item.style.display = 'none'; to.group.insertBefore(copy, to.group.children[1] || null); return true;
  }

  // ---- stage: a new task ----
  // Public pages hide the "+ New" line that people who can edit see, so it's drawn in the same place and style.
  const rowsOf = name => within(name, '.notion-table-view').slice(0, 1).flatMap(tb => [...tb.querySelectorAll('.notion-collection-item')].filter(visible));
  function newLine(name, label) {
    const last = rowsOf(name).pop(); if (!last) return false;
    const d = document.createElement('div'); d.className = 'vf-new-line';
    d.style.cssText = 'display:flex;align-items:center;height:36px;margin-inline-start:8px;padding-inline-start:8px;font-size:14px;color:var(--c-texTer,#9b9a97)';
    d.innerHTML = '<span style="display:inline-flex;align-items:center;gap:6px;height:36px"><svg viewBox="0 0 16 16" width="16" height="16"><path d="M8 3v10M3 8h10" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" fill="none"/></svg><span></span></span>';
    d.querySelector('span span').textContent = label; last.parentElement.appendChild(d); return true;
  }
  const blank = cell => cell.firstElementChild && (cell.firstElementChild.firstElementChild || cell.firstElementChild);
  function addRow(name, title, fills) {   // an empty copy of the last row, with only what the view fills in
    const last = rowsOf(name).pop(); if (!last) return false;
    const heads = [...last.closest('.notion-table-view').querySelectorAll('.notion-table-view-header-cell')].map(h => norm(h.innerText)), row = last.cloneNode(true);
    row.classList.add('vf-row'); row.dataset.title = title;
    [...row.querySelectorAll('.notion-table-view-cell')].forEach((c, i) => {
      const icon = c.querySelector('.notion-record-icon'), b = blank(c);
      if (icon && !row.querySelector('.vf-title')) { const s = [...c.querySelectorAll('span')].filter(s => norm(s.textContent)).pop(); s.textContent = '\u200b'; s.classList.add('vf-title'); c.classList.add('vf-title-cell'); return; }
      if (c.querySelector('input[type=checkbox]')) { const k = c.querySelector('input').parentElement; k.style.cssText = 'width:16px;height:16px;border-radius:3px;border:1px solid var(--ca-borStrTra,#c7c6c4)'; k.querySelectorAll('svg').forEach(s => s.remove()); return; }
      if (b) b.textContent = Object.entries(fills || {}).find(([k]) => norm(k) === heads[i])?.[1] || '';
    });
    last.parentElement.insertBefore(row, last.nextSibling);
    const cell = row.querySelector('.vf-title-cell'), r = box(cell), pop = document.createElement('div');   // the little editor Notion opens over the title
    pop.className = 'vf-editor';
    pop.style.cssText = `position:absolute;z-index:99999;left:${r.x}px;top:${r.y - 1}px;width:${r.w}px;min-height:${r.h + 1}px;padding:8px 9px;box-sizing:border-box;background:#fff;color:#37352f;border-radius:4px;font:500 14px/21px ${getComputedStyle(cell.querySelector('.vf-title')).fontFamily.replace(/"/g, "'")};white-space:nowrap;box-shadow:rgba(15,15,15,.05) 0 0 0 1px,rgba(15,15,15,.1) 0 3px 6px,rgba(15,15,15,.2) 0 9px 24px`;
    pop.innerHTML = '<span></span>'; pop.firstChild.textContent = title; document.body.appendChild(pop);
    const n = pop.firstChild.firstChild, xs = [];                    // where each letter ends, for the typing
    for (let i = 0; i < title.length; i++) { const g = document.createRange(); g.setStart(n, i); g.setEnd(n, i + 1); xs.push(g.getBoundingClientRect().right + scrollX); }
    const q = pop.firstChild.getBoundingClientRect(); pop.firstChild.style.visibility = 'hidden';
    return { xs, box: { x: q.left + scrollX, y: q.top + scrollY, w: q.width, h: q.height } };
  }
  const typed = () => { document.querySelector('.vf-editor span').style.visibility = 'visible'; };
  const entered = () => { document.querySelector('.vf-editor').remove(); const r = document.querySelector('.vf-row:not(.vf-done)'); r.classList.add('vf-done'); r.querySelector('.vf-title').textContent = r.dataset.title; };
  function addItem(name, title, date) {   // the same new task on the calendar: only its name, because nothing else is filled in yet
    const like = within(name, '.notion-calendar-view').flatMap(c => [...c.querySelectorAll('.notion-collection-item')]).filter(visible)[0]; if (!like) return false;
    const copy = like.cloneNode(true), face = faceOf(copy); [...face.children].slice(1).forEach(c => c.remove());
    [...face.children[0].querySelectorAll('*')].filter(e => !e.children.length).pop().textContent = title; return put(copy, name, date);
  }

  // ---- dress the page before filming ----
  function widen(widths) {   // give a table column more room, so dates and names aren't cut off
    let n = 0;
    for (const tb of document.querySelectorAll('.notion-table-view')) tb.querySelectorAll('.notion-table-view-header-cell').forEach((h, i) => {
      const w = Object.entries(widths).find(([k]) => norm(k) === norm(h.innerText))?.[1]; if (!w || h.offsetWidth >= w) return; n++;
      for (const c of [h, ...[...tb.querySelectorAll('.notion-table-view-row')].map(r => r.querySelectorAll('.notion-table-view-cell')[i])]) if (c) { c.style.width = w + 'px'; if (c !== h && c.firstElementChild) c.firstElementChild.style.width = w + 'px'; }
    });
    return n;
  }
  function reword(pairs) {   // for example, leave a company's name out of the video. /Between slashes/ is a pattern.
    (window.__vfWatchers || []).forEach(o => o.disconnect());
    const swap = s => Object.entries(pairs).reduce((t, [a, b]) => t.replaceAll(/^\/.+\/$/.test(a) ? new RegExp(a.slice(1, -1), 'g') : a, b), s);
    const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    while (w.nextNode()) { const was = w.currentNode.nodeValue, is = swap(was); if (is !== was) w.currentNode.nodeValue = is; }
    document.title = swap(document.title);
  }
  function repair() {   // Notion's public pages try to load an emoji view icon as a picture and show a gap: put the emoji back
    let n = 0;
    for (const e of document.querySelectorAll('[style*="mask"]')) {
      const m = (e.getAttribute('style').match(/mask:\s*url\((?:&quot;|["'])?([^"')&]+)/) || [])[1];
      if (!m || !/^\p{Extended_Pictographic}/u.test(m)) continue;
      e.style.cssText += ';mask:none!important;-webkit-mask:none!important;background:none!important;font-size:14px;line-height:16px;text-align:center;overflow:visible'; e.textContent = m; n++;
    }
    return n;
  }

  function outline() {
    const lv = leaves(), out = [];
    for (const h of headings()) {
      const s = section(h.innerText); if (!s || s.el !== h) continue;
      const seen = new Set(), text = [];
      for (const e of lv) { const b = box(e), tx = (e.innerText || '').replace(/\s+/g, ' ').trim();
        if (tx && b.y >= s.box.y && b.y + b.h <= s.box.y + s.box.h + 2 && !seen.has(tx)) { seen.add(tx); text.push(tx.slice(0, 90)); } }
      const r = o => [o.x, o.y, o.w, o.h].map(Math.round);
      const tabs = within(h.innerText, '[role=tab]').map(t => t.innerText.replace(/\s+/g, ' ').trim());
      out.push({ heading: h.innerText.replace(/\s+/g, ' ').trim(), level: level(h), box: r(s.box), ...(tabs.length > 1 ? { tabs } : {}), text: text.slice(1, 45) });
    }
    return out;
  }
  window.__vf = { resolve, tick, removeRow, fade, moveItem, moveCard, newLine, addRow, typed, entered, addItem, widen, reword, repair, outline };
  repair();
})();
