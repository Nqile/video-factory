// Helpers injected into the captured page: find things by the words a person would use.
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
  function section(name) {
    const hs = headings(), h = pick(hs, name);
    if (!h) return null;
    const hb = box(h), next = hs.slice(hs.indexOf(h) + 1).find(e => level(e) <= level(h) && box(e).y > hb.y + 4);
    const end = next ? box(next).y : document.documentElement.scrollHeight;
    const inside = leaves().map(box).filter(b => b.y >= hb.y - 4 && b.y + b.h <= end + 2 && b.x >= 0 && b.x < innerWidth && b.x + b.w > hb.x - 40)
      .map(b => ({ ...b, w: Math.min(b.w, innerWidth - b.x) }));
    const rg = document.createRange(); rg.selectNodeContents(h); const tb = box(rg);   // just the words, not the full-width block
    return { el: h, heading: tb.w > 2 ? tb : hb, box: union([hb, ...inside]) };
  }
  function findEl(t) {
    if (t.selector) return document.querySelector(t.selector);
    let pool = t.tab ? [...document.querySelectorAll('[role=tab]')].filter(visible) : leaves();   // a view tab, like "Calendar" or "Archive"
    if (t.in) { const s = section(t.in); if (!s) return null; pool = pool.filter(e => { const b = box(e); return b.y >= s.box.y - 2 && b.y + b.h <= s.box.y + s.box.h + 2; }); }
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
  function resolve(t) {
    if (!t) return null;
    if (Array.isArray(t)) { const bs = t.map(resolve); return bs.some(b => !b) ? null : union(bs); }
    if (t.box) { const [x, y, w, h] = t.box; return { x, y, w, h }; }
    if (t.top) return { x: 0, y: 0, w: innerWidth, h: innerWidth * 9 / 16 };
    if (t.section) { const s = section(t.section); return s && (t.heading ? s.heading : s.box); }
    let e = findEl(t); if (!e) return null;
    if (t.row) e = rowOf(e);
    if (t.checkbox) { const r = rowOf(e); e = r.querySelector('input[type=checkbox],[role=checkbox]') || e;
      let b = box(e); while (b.w < 8 && e.parentElement) { e = e.parentElement; b = box(e); } }
    return box(e);
  }
  function tick(t) {   // draw a ticked checkbox over the real one (nothing is sent to the site)
    let b = resolve({ ...t, checkbox: true }); if (!b) return false;
    const s = Math.min(18, Math.max(14, Math.min(b.w, b.h)));
    const d = document.createElement('div');
    d.style.cssText = `position:absolute;z-index:99999;left:${b.x + b.w / 2 - s / 2}px;top:${b.y + b.h / 2 - s / 2}px;width:${s}px;height:${s}px;background:#2383e2;border-radius:3px;display:flex;align-items:center;justify-content:center`;
    d.innerHTML = `<svg viewBox="0 0 14 14" width="${s * .78}" height="${s * .78}"><path d="M2.5 7.4 5.6 10.4 11.6 3.8" fill="none" stroke="#fff" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
    d.className = 'vf-tick'; document.body.appendChild(d); return true;
  }
  function removeRow(t) { const e = findEl(t); if (!e) return false; rowOf(e).style.display = 'none'; document.querySelectorAll('.vf-tick').forEach(n => n.remove()); return true; }
  function outline() {
    const lv = leaves(), out = [];
    for (const h of headings()) {
      const s = section(h.innerText); if (!s || s.el !== h) continue;
      const seen = new Set(), text = [];
      for (const e of lv) { const b = box(e), tx = (e.innerText || '').replace(/\s+/g, ' ').trim();
        if (tx && b.y >= s.box.y && b.y + b.h <= s.box.y + s.box.h + 2 && !seen.has(tx)) { seen.add(tx); text.push(tx.slice(0, 90)); } }
      const r = o => [o.x, o.y, o.w, o.h].map(Math.round);
      out.push({ heading: h.innerText.replace(/\s+/g, ' ').trim(), level: level(h), box: r(s.box), text: text.slice(1, 45) });
    }
    return out;
  }
  function repair() {   // Notion's public pages try to load an emoji view icon as a picture and show a gap: put the emoji back
    let n = 0;
    for (const e of document.querySelectorAll('[style*="mask"]')) {
      const m = (e.getAttribute('style').match(/mask:\s*url\((?:&quot;|["'])?([^"')&]+)/) || [])[1];
      if (!m || !/^\p{Extended_Pictographic}/u.test(m)) continue;
      e.style.cssText += ';mask:none;-webkit-mask:none;background:none;font-size:14px;line-height:16px;text-align:center;overflow:visible'; e.textContent = m; n++;
    }
    return n;
  }
  window.__vf = { resolve, tick, removeRow, outline, repair };
  repair();
})();
