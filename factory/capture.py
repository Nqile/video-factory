"""Open the page, act out the shot list on it, photograph it at high resolution, and work out where everything is."""
import datetime as dt
import json
import math
import os
import pathlib
from zoneinfo import ZoneInfo

import cv2
import numpy as np
from playwright.sync_api import sync_playwright

import render

HERE = pathlib.Path(__file__).parent
SCALE = 3          # photo pixels per page pixel, so zoomed-in text stays sharp
MAX_HEIGHT = 16000 # page pixels
HIDE = ['.notion-topbar', '.notion-floating-table-of-contents', '.notion-presence-container',
        '[id*=cookie i][class*=banner i]', '#onetrust-banner-sdk', '[aria-label*="cookie" i][role=dialog]']


# Notion watches its own text and puts it back when it's changed. Keep track of those watchers so they can be switched off.
WATCHERS = '''(() => { const W = window.MutationObserver, all = window.__vfWatchers = [];
    window.MutationObserver = class extends W { constructor(f) { super(f); all.push(this); } }; })()'''


BOT_CHECK = '''() => document.body.innerText.length < 1500 && (/^(just a moment|attention required)/i.test(document.title)
    || !!document.querySelector('#challenge-form, #challenge-running, iframe[src*="challenges.cloudflare.com"]'))'''


class ShotListError(Exception):
    """The page can't be filmed, or the shot list asks for something that isn't on it."""


def _tall_viewport(page, width):
    """Grow the window until the whole page fits, so nothing has to be scrolled."""
    page.evaluate("""async () => { for (let y = 0; y < document.documentElement.scrollHeight; y += 700) {
        scrollTo(0, y); await new Promise(r => setTimeout(r, 120)); } scrollTo(0, 0); }""")
    height = 900
    for _ in range(4):
        # content bottom = deepest scroll container, however the site scrolls
        need = page.evaluate("""() => Math.max(document.documentElement.scrollHeight,
            ...[...document.querySelectorAll('*')].filter(e => e.scrollHeight > e.clientHeight + 40 && e.clientHeight > innerHeight * .5
              && /auto|scroll/.test(getComputedStyle(e).overflowY)).map(e => e.scrollHeight + e.getBoundingClientRect().top))""")
        need = min(MAX_HEIGHT, math.ceil(need))
        if need <= height:
            break
        height = need
        page.set_viewport_size({'width': width, 'height': height})
        page.wait_for_timeout(2500)
    return height


def _photo(page, width, height, top=0):
    tiles, step = [], 1500
    for y in range(top, height, step):
        h = min(step, height - y)
        raw = page.screenshot(clip={'x': 0, 'y': y, 'width': width, 'height': h}, animations='disabled')
        tiles.append(cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR))
    return np.vstack(tiles)


def _find(page, target, where):
    b = page.evaluate('t => __vf.resolve(t)', target)
    if not b:
        raise ShotListError(f'{where}: could not find {json.dumps(target, ensure_ascii=False)} on the page')
    return b


class Session:
    def __init__(self, url, out, width=1280, as_of=None, timezone='Asia/Manila', hide=(), dark=False):
        self.out, self.width, self.touches = pathlib.Path(out), width, {}
        self.out.mkdir(parents=True, exist_ok=True)
        self.pw = sync_playwright().start()
        # without this, letters are spaced unevenly on the server
        self.browser = self.pw.chromium.launch(channel=os.environ.get('VF_BROWSER'), args=['--font-render-hinting=none'])
        ctx = self.browser.new_context(viewport={'width': width, 'height': 900}, device_scale_factor=SCALE,
                                       timezone_id=timezone, locale='en-US', color_scheme='dark' if dark else 'light',
                                       reduced_motion='reduce')
        self.page = page = ctx.new_page()
        if as_of:
            when = dt.datetime.fromisoformat(as_of)
            page.clock.install(time=when if when.tzinfo else when.replace(tzinfo=ZoneInfo(timezone)))
        page.add_init_script(WATCHERS)
        page.goto(url, wait_until='domcontentloaded', timeout=60000)
        try:
            page.wait_for_load_state('networkidle', timeout=20000)
        except Exception:
            pass  # some sites never go quiet
        page.wait_for_timeout(3000)
        if page.evaluate(BOT_CHECK):          # leave these checks alone and say so
            raise ShotListError('the site showed a bot check instead of the page, so it was not filmed')
        page.add_style_tag(content=','.join([*HIDE, *hide]) + '{display:none!important} *{caret-color:transparent!important} ::-webkit-scrollbar{display:none}'
                           + ('.notion-app-inner *:not(code):not(pre *){font-family:Inter,"Noto Color Emoji",sans-serif!important}' if 'notion' in url.split('/')[2] else ''))
        self.height = _tall_viewport(page, width)
        page.evaluate((HERE / 'page.js').read_text())

    def outline(self, suffix='', offline=False):
        data = {'title': self.page.title(), 'width': self.width, 'height': self.height, 'sections': self.page.evaluate('__vf.outline()')}
        (self.out / f'outline{suffix}.json').write_text(json.dumps(data, ensure_ascii=False, indent=1))
        img = _photo(self.page, self.width, self.height)
        k = 900 / img.shape[1]
        cv2.imwrite(str(self.out / f'page{suffix}.jpg'), cv2.resize(img, None, fx=k, fy=k, interpolation=cv2.INTER_AREA), [cv2.IMWRITE_JPEG_QUALITY, 80])
        if offline:   # a copy that opens without the internet, so changes to the code can be tried on it
            cdp = self.page.context.new_cdp_session(self.page)
            (self.out / f'page{suffix}.mhtml').write_text(cdp.send('Page.captureSnapshot', {'format': 'mhtml'})['data'])
        return data

    def press(self, t, where):
        """Press something for real, like a view tab or a toggle (public pages allow it), then wait for the page to catch up."""
        b = _find(self.page, t, where)
        self.page.mouse.click(b['x'] + b['w'] / 2, b['y'] + b['h'] / 2)
        self.page.mouse.move(3, 3)
        self.page.wait_for_timeout(3500)
        self.height = _tall_viewport(self.page, self.width)
        self._touch_up()

    def _stage(self, what, *args):
        """Change the picture of the page (never the page itself)."""
        r = self.page.evaluate('([f, a]) => __vf[f](...a)', [what, list(args)])
        if r is False:
            raise ShotListError(f'could not stage "{what}" with {json.dumps(args, ensure_ascii=False)}')
        self.page.wait_for_timeout(150)
        return r

    def touch_up(self, shots):
        """Do this before anything is saved, so swapped words stay out of the report too."""
        self.touches = {k: shots[k] for k in ('widths', 'replace') if shots.get(k)}
        self._touch_up()

    def _touch_up(self):
        """Small touches for the camera: view icons put back, wider columns, words swapped. Then wait until nothing moves."""
        self.page.evaluate('t => { __vf.repair(); if (t.replace) __vf.reword(t.replace); if (t.widths) __vf.widen(t.widths); }', self.touches)
        last, same = None, 0
        for _ in range(40):
            now = self.page.evaluate('() => [document.body.innerText.length, document.querySelectorAll("*").length, ...[...document.querySelectorAll("h1,h2,h3,h4")].map(e => Math.round(e.getBoundingClientRect().top))].join()')
            same = same + 1 if now == last else 0
            if same >= 3:
                break
            last = now
            self.page.wait_for_timeout(500)

    def prepare(self, shots):
        """Draw the "+ New" line that public pages hide."""
        for sc in shots['scenes']:
            for st in sc.get('do', []):
                if 'add' in st:
                    self._stage('newLine', st['in'], st.get('button', 'New task'))

    def shoot(self, shots):
        """Act out the scenes in order. Returns the plan the renderer needs, and the photos."""
        page, states, scenes, now, seen = self.page, [], [], None, []
        self.prepare(shots)

        def begin():
            states.append({'lo': math.inf, 'hi': 0, 'ph': self.height})
            return len(states) - 1

        def want(lo, hi):                     # this much of the page will be on screen while it looks like this
            s = states[now]
            s['lo'], s['hi'] = min(s['lo'], lo), max(s['hi'], hi)

        def find(row, key, target, where):    # measure something on the page as it looks now
            row[key] = _find(page, target, where)
            seen.append((row[key], target, where))

        def develop():                        # photograph it just before it changes
            for _ in range(8):                # if anything moved since it was measured, measure again
                moved = 0
                for box, target, where in seen:
                    new = _find(page, target, where)
                    moved = max(moved, *(abs(new[k] - box[k]) for k in box))
                    box.update(new)
                if moved < 1:
                    break
                page.wait_for_timeout(600)
            seen.clear()
            s = states[now]
            lo, hi = max(0, math.floor(s['lo']) - 60), min(max(self.height, page.viewport_size['height']), math.ceil(s['hi']) + 60)
            s['img'], s['y0'] = _photo(page, self.width, hi, lo), lo

        def change(act):
            nonlocal now
            develop()
            r = act()
            now = begin()
            want(*render.reach(view, view, self.width))
            return r

        def aim(st, where):                   # a step can point the camera somewhere new
            nonlocal view
            if st.get('focus'):
                to = {**{k: st[k] for k in ('focus', 'zoom', 'anchor', 'pad') if k in st}, 'ph': self.height}
                find(to, 'focus_box', st['focus'], where + ' focus')
                v = render.aimed_at(to, self.width, self.height)
                want(*render.reach(view, v, self.width))
                view = v
                return to
            return {}

        now, view = begin(), None
        for i, sc in enumerate(shots['scenes']):
            where = f'scene {i + 1}'
            row = {k: v for k, v in sc.items() if k not in ('do', 'click')}
            row.update(state=now, ph=self.height, steps=[])
            for k in ('focus', 'cursor', 'highlight', 'pan_to'):
                if sc.get(k):
                    find(row, k + '_box', sc[k], f'{where} {k}')
            v = render.aimed_at(row, self.width, self.height)
            want(*render.reach(view or v, v, self.width))
            view = v
            if row.get('pan_to_box'):
                v = render.pan(view, row['pan_to_box'], self.width, self.height)
                want(*render.reach(view, v, self.width))
                view = v

            old = sc.get('click')             # how older shot lists wrote a click
            steps = [{'open': old['target']} if old.get('effect') == 'real' else {'tick': old['target'], 'then': old.get('then')}] if old else sc.get('do', [])
            for n, st in enumerate(steps):
                at = f'{where}, step {n + 1}'
                step = {k: st[k] for k in ('caption', 'seconds') if k in st}
                if 'open' in st:
                    step['kind'] = 'open'
                    find(step, 'at_box', st['open'], at)
                    change(lambda: self.press(st['open'], at))
                    step.update(after=now, **aim(st, at))
                elif 'tick' in st:
                    t = st['tick']
                    step['kind'] = 'tick'
                    find(step, 'at_box', {**t, 'checkbox': True}, at)
                    find(step, 'row_box', {**t, 'row': True}, at)
                    change(lambda: self._stage('tick', t))
                    step['after'] = now
                    if st.get('then') == 'remove':
                        change(lambda: self._stage('removeRow', t))
                        step['removed'] = now
                elif 'add' in st:
                    step['kind'] = 'add'
                    find(step, 'at_box', {'new_line': True, 'in': st['in']}, at)
                    r = change(lambda: self._stage('addRow', st['in'], st['add'], st.get('fills', {})))
                    step.update(added=now, xs=r['xs'], text_box=r['box'])
                    change(lambda: self._stage('typed'))
                    step['typed'] = now

                    def finish():
                        self._stage('entered')
                        if st.get('calendar'):    # the same task, on the calendar further up or down the page
                            self._stage('addItem', st['calendar']['in'], st['add'], st['calendar']['day'])
                    change(finish)
                    step['done'] = now
                elif 'drag' in st:
                    t, to = st['drag'], st['to']
                    step.update(kind='drag', before=now, round=6 if 'day' in to else 10)
                    find(step, 'item_box', {**t, 'item': True}, at)
                    if 'day' in to:
                        find(step, 'zone_box', {'day': to['day'], 'in': t['in']}, at)
                    change(lambda: page.evaluate('t => { __vf.fade(t, .35); }', t))
                    step.update(lifted=now, **aim(st, at))       # the camera can follow the item to where it's going
                    change(lambda: self._stage('moveItem', t, to['day'], st.get('changes', {})) if 'day' in to else self._stage('moveCard', t, to['column']))
                    step.update(dropped=now, changed=bool(st.get('changes')))
                    find(step, 'land_box', {**t, 'item': True, **({'on': to['day']} if 'day' in to else {})}, at + ' (where it lands)')
                    if 'day' not in to:
                        b = step['land_box']
                        step.update(line=True, zone_box={'x': b['x'], 'y': b['y'] - 5, 'w': b['w'], 'h': 4})
                elif 'mark' in st:
                    step['kind'] = 'mark'
                    find(step, 'at_box', st['mark'], at)
                    step.update(aim(st, at))
                elif 'wait' in st:
                    step.update(kind='wait', seconds=st['wait'])
                else:
                    raise ShotListError(f'{at}: use one of open, tick, add, drag, mark or wait')
                row['steps'].append(step)
            scenes.append(row)
        develop()
        return {'width': self.width, 'height': self.height, 'scale': SCALE, 'scenes': scenes}, states

    def close(self):
        self.browser.close()
        self.pw.stop()
