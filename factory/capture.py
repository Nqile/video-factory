"""Open the page, act out the shot list on it, photograph it at high resolution, and work out where everything is."""
import datetime as dt
import json
import math
import os
import pathlib
import re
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


class ShotListError(Exception):
    """The shot list asks for something that isn't on the page."""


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
    def __init__(self, url, out, width=1280, as_of=None, timezone='Asia/Manila', hide=(), dark=False, replace=None):
        self.out, self.width, self.widths = pathlib.Path(out), width, None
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
        if replace:
            page.route('**/*', lambda route: self._reworded(route, replace))
        page.goto(url, wait_until='domcontentloaded', timeout=60000)
        try:
            page.wait_for_load_state('networkidle', timeout=20000)
        except Exception:
            pass  # some sites never go quiet
        page.wait_for_timeout(3000)
        page.add_style_tag(content=','.join([*HIDE, *hide]) + '{display:none!important} *{caret-color:transparent!important} ::-webkit-scrollbar{display:none}'
                           + ('.notion-app-inner *:not(code):not(pre *){font-family:Inter,"Noto Color Emoji",sans-serif!important}' if 'notion' in url.split('/')[2] else ''))
        self.height = _tall_viewport(page, width)
        page.evaluate((HERE / 'page.js').read_text())

    @staticmethod
    def _reworded(route, words):
        """Swap words in what the site sends to this browser. Changing them on the page doesn't last: Notion puts its own text back."""
        if route.request.resource_type not in ('document', 'xhr', 'fetch'):
            return route.continue_()
        try:
            r = route.fetch()
            text = r.text()
        except Exception:
            return route.continue_()
        for a, b in words.items():
            if a[0] == a[-1] == '/':          # a pattern, like /for \\w+ \\(Sample\\)/
                text = re.sub(a[1:-1], b, text)
                continue
            for f in (json.dumps, lambda x: json.dumps(x, ensure_ascii=False), lambda x: f'"{x}"'):
                text = text.replace(f(a)[1:-1], f(b)[1:-1])
        route.fulfill(response=r, body=text)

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
        self.page.evaluate('w => { __vf.repair(); if (w) __vf.widen(w); }', self.widths)

    def _stage(self, what, *args):
        """Change the picture of the page (never the page itself)."""
        r = self.page.evaluate('([f, a]) => __vf[f](...a)', [what, list(args)])
        if r is False:
            raise ShotListError(f'could not stage "{what}" with {json.dumps(args, ensure_ascii=False)}')
        self.page.wait_for_timeout(150)
        return r

    def prepare(self, shots):
        """Small touches before filming: wider columns, and the "+ New" line that public pages hide."""
        self.widths = shots.get('widths')
        if self.widths:
            self.page.evaluate('w => __vf.widen(w)', self.widths)
        for sc in shots['scenes']:
            for st in sc.get('do', []):
                if 'add' in st:
                    self._stage('newLine', st['in'], st.get('button', 'New task'))

    def shoot(self, shots):
        """Act out the scenes in order. Returns the plan the renderer needs, and the photos."""
        page, states, scenes, now = self.page, [], [], None
        self.prepare(shots)

        def begin():
            states.append({'lo': math.inf, 'hi': 0, 'ph': self.height})
            return len(states) - 1

        def want(lo, hi):                     # this much of the page will be on screen while it looks like this
            s = states[now]
            s['lo'], s['hi'] = min(s['lo'], lo), max(s['hi'], hi)

        def develop():                        # photograph it just before it changes
            s = states[now]
            lo, hi = max(0, math.floor(s['lo']) - 12), min(max(self.height, page.viewport_size['height']), math.ceil(s['hi']) + 12)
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
                to = {**{k: st[k] for k in ('focus', 'zoom', 'anchor', 'pad') if k in st}, 'focus_box': _find(page, st['focus'], where + ' focus'), 'ph': self.height}
                v = render.aimed_at(to, self.width, self.height)
                want(*render.reach(view, v, self.width))
                view = v
                return to
            return {}

        now, view = begin(), None
        for i, sc in enumerate(shots['scenes']):
            where = f'scene {i + 1}'
            row = {k: v for k, v in sc.items() if k not in ('do', 'click')}
            row.update(state=now, ph=self.height, focus_box=_find(page, sc['focus'], where + ' focus'), steps=[])
            for k in ('cursor', 'highlight', 'pan_to'):
                if sc.get(k):
                    row[k + '_box'] = _find(page, sc[k], f'{where} {k}')
            v = render.aimed_at(row, self.width, self.height)
            want(*render.reach(view or v, v, self.width))
            view = v
            if row.get('pan_to_box'):
                v = render.fit(row['pan_to_box'], self.width, self.height)
                v = min(max(v[0], view[2] / 2), self.width - view[2] / 2), v[1], view[2]
                want(*render.reach(view, v, self.width))
                view = v

            old = sc.get('click')             # how older shot lists wrote a click
            steps = [{'open': old['target']} if old.get('effect') == 'real' else {'tick': old['target'], 'then': old.get('then')}] if old else sc.get('do', [])
            for n, st in enumerate(steps):
                at = f'{where}, step {n + 1}'
                step = {k: st[k] for k in ('caption', 'seconds') if k in st}
                if 'open' in st:
                    step.update(kind='open', at_box=_find(page, st['open'], at))
                    change(lambda: self.press(st['open'], at))
                    step.update(after=now, **aim(st, at))
                elif 'tick' in st:
                    t = st['tick']
                    step.update(kind='tick', at_box=_find(page, {**t, 'checkbox': True}, at), row_box=_find(page, {**t, 'row': True}, at))
                    change(lambda: self._stage('tick', t))
                    step['after'] = now
                    if st.get('then') == 'remove':
                        change(lambda: self._stage('removeRow', t))
                        step['removed'] = now
                elif 'add' in st:
                    step.update(kind='add', at_box=_find(page, {'new_line': True, 'in': st['in']}, at))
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
                    step.update(kind='drag', item_box=_find(page, {**t, 'item': True}, at), before=now, round=6 if 'day' in to else 10)
                    if 'day' in to:
                        step['zone_box'] = _find(page, {'day': to['day'], 'in': t['in']}, at)
                    change(lambda: page.evaluate('t => { __vf.fade(t, .35); }', t))
                    step.update(lifted=now, **aim(st, at))       # the camera can follow the item to where it's going
                    change(lambda: self._stage('moveItem', t, to['day'], st.get('changes', {})) if 'day' in to else self._stage('moveCard', t, to['column']))
                    step.update(dropped=now, land_box=_find(page, {**t, 'item': True, **({'on': to['day']} if 'day' in to else {})}, at + ' (where it lands)'))
                    if 'day' not in to:
                        b = step['land_box']
                        step.update(line=True, zone_box={'x': b['x'], 'y': b['y'] - 5, 'w': b['w'], 'h': 4})
                elif 'mark' in st:
                    step.update(kind='mark', at_box=_find(page, st['mark'], at), **aim(st, at))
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
