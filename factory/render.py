"""Turn page photos + a plan into a 1080p walkthrough: smooth camera, cursor, captions, clicks, typing and dragging.

Everything is laid out on one clock before any frame is drawn: where the camera goes, which photo is showing,
where the cursor is, and which caption is up. A frame is then just "what does each of those say at second t?".
"""
import math
import multiprocessing
import os
import pathlib
import subprocess

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H, FPS = 1920, 1080, 30
FONT = str(pathlib.Path(__file__).parent / 'fonts' / 'Inter-SemiBold.otf')
SAFE = 0.86        # captions live below this line, so the camera keeps the subject above it
MOVE = 1.0         # seconds for the camera to travel between neighboring scenes (longer trips take a little more)
POINT = 0.7        # seconds for the cursor to reach something
LETTER = 0.058     # seconds per typed letter
BLUE = (35, 131, 226)


def ease(p):
    p = min(1.0, max(0.0, p))
    return p * p * p * (p * (6 * p - 15) + 10)


def reading(text):
    """Seconds a caption needs to be up."""
    return 0.9 + 0.052 * len(text or '')


def fit(box, page_w, page_h, zoom=1.0, top=False, pad=36):
    """Camera view (cx, cy, width) that frames a box, in page pixels. top=True puts the box (a heading) at the top of the picture."""
    w = max(box['w'] + 2 * pad, (min(box['h'], page_w) + 2 * pad) * W / (H * SAFE) if box['h'] < 620 else 0, 520)
    w = min(page_w, w / zoom)
    h = w * H / W
    cx = box['x'] + box['w'] / 2 if box['w'] + 2 * pad <= w + 1 and not top else box['x'] - pad + w / 2
    cy = box['y'] + box['h'] / 2 + h * (1 - SAFE) / 2 if box['h'] + 2 * pad <= h * SAFE and not top else box['y'] - pad + h / 2
    return min(max(cx, w / 2), page_w - w / 2), min(max(cy, h / 2), max(h / 2, page_h - h / 2)), w


def aimed_at(row, page_w, page_h):
    """The camera view for a scene, or for a step that points the camera somewhere new."""
    f = row.get('focus')
    top = row.get('anchor') == 'top' or isinstance(f, list) and any(isinstance(x, dict) and x.get('heading') for x in f)
    return fit(row['focus_box'], page_w, page_h, row.get('zoom', 1.0), top, row.get('pad', 36))


def pan(view, box, page_w, page_h):
    """Slide a view to another box without zooming. It only moves sideways if the box isn't already in the picture that way."""
    x, y, _ = fit(box, page_w, page_h)
    w = view[2]
    inside = box['x'] >= view[0] - w / 2 and box['x'] + box['w'] <= view[0] + w / 2
    return view[0] if inside else min(max(x, w / 2), page_w - w / 2), y, w


def travel(a, b, p, page_w):
    """The camera part of the way from one view to another: it backs off a little on long trips."""
    p = ease(p)
    far = math.hypot(b[0] - a[0], b[1] - a[1]) / max(a[2], b[2])
    w = math.exp(math.log(a[2]) * (1 - p) + math.log(b[2]) * p) * (1 + min(.55, .4 * max(0, far - .35)) * math.sin(math.pi * p))
    return a[0] + (b[0] - a[0]) * p, a[1] + (b[1] - a[1]) * p, min(page_w, w)


def reach(a, b, page_w):
    """Top and bottom of everything the camera sees on that trip, so only that much has to be photographed."""
    v = [travel(a, b, k / 20, page_w) for k in range(21)]
    return min(y - w * H / W / 2 for _, y, w in v), max(y + w * H / W / 2 for _, y, w in v)


def trip(a, b):
    """Seconds for a trip. No trip at all if the view barely changes."""
    far, grow = math.hypot(b[0] - a[0], b[1] - a[1]) / max(a[2], b[2]), abs(math.log(b[2] / a[2]))
    return 0.0 if far < .02 and grow < .03 else min(1.5, MOVE * (.88 + .16 * max(0, far - .5)))


def caption_sprite(text):
    f = ImageFont.truetype(FONT, 42)
    words, lines = text.split(), ['']
    for wd in words:
        t = (lines[-1] + ' ' + wd).strip()
        if f.getlength(t) > 1400 and lines[-1]:
            lines.append(wd)
        else:
            lines[-1] = t
    tw, lh = max(f.getlength(l) for l in lines), 54
    w, h = int(tw + 68), int(lh * len(lines) + 34)
    im = Image.new('RGBA', (w + 60, h + 60))
    ImageDraw.Draw(im).rounded_rectangle([30, 36, 30 + w, 36 + h], 20, fill=(0, 0, 0, 95))
    im = im.filter(ImageFilter.GaussianBlur(11))
    top = Image.new('RGBA', im.size)
    d = ImageDraw.Draw(top)
    d.rounded_rectangle([30, 30, 30 + w, 30 + h], 20, fill=(17, 20, 33, 236))
    for i, l in enumerate(lines):
        d.text((30 + w / 2, 30 + 17 + lh * (i + .5)), l, font=f, fill='white', anchor='mm')
    return np.array(Image.alpha_composite(im, top))


def cursor_sprite(size=46):
    k = 8
    pts = [(0, 0), (0, 17), (4, 13.2), (6.7, 19.4), (9.4, 18.2), (6.8, 12.2), (12.3, 12.2)]
    s = size * k / 24
    im = Image.new('RGBA', (int(20 * s), int(26 * s)))
    P = [((x + 2.2) * s, (y + 2.2) * s) for x, y in pts]
    sh = im.copy()
    ImageDraw.Draw(sh).polygon([(x + s * .5, y + s * .9) for x, y in P], fill=(0, 0, 0, 120))
    im = sh.filter(ImageFilter.GaussianBlur(s * .7))
    d = ImageDraw.Draw(im)
    d.polygon(P, fill=(20, 20, 20, 255))
    d.line(P + P[:2], fill='white', width=int(s * 1.5), joint='curve')
    im = im.resize((im.width // k, im.height // k), Image.LANCZOS)
    return np.array(im), 2.2 * s / k


def blend(frame, spr, x, y, alpha=1.0):
    x, y = int(round(x)), int(round(y))
    h, w = spr.shape[:2]
    a0, b0, a1, b1 = max(x, 0), max(y, 0), min(x + w, W), min(y + h, H)
    if a1 <= a0 or b1 <= b0 or alpha <= 0:
        return
    s = spr[b0 - y:b1 - y, a0 - x:a1 - x]
    a = s[..., 3:].astype(np.float32) * (alpha / 255)
    roi = frame[b0:b1, a0:a1]
    roi[:] = (roi * (1 - a) + s[..., 2::-1] * a + .5).astype(np.uint8)


def middle(b):
    return b['x'] + b['w'] * .5, b['y'] + b['h'] * .55


class Film:
    def __init__(self, plan, states):
        self.plan, self.pw, self.states, self.scale = plan, plan['width'], states, plan['scale']
        self.cur, self.hot = cursor_sprite()
        self.moves, self.shows, self.points, self.clicks = [], [], [], []      # camera, photos, cursor, presses
        self.marks, self.says, self.drags, self.types = [], [], [], []         # outlines, captions, dragging, typing
        self.cheers = []                                                       # moments when something worked, for the sound
        self.scenes, self.stops = [], []                                       # for the review, and for still frames
        t = 0.0
        for i, sc in enumerate(plan['scenes']):
            t = self._scene(i, dict(sc), t)
        self.total = t
        for a, b in zip(self.moves, self.moves[1:]):
            a['until'] = b['t']
        self.moves[-1]['until'] = t
        for k, m in enumerate(self.moves):         # each trip starts from wherever the camera had drifted to
            m['from'] = self._rest(self.moves[k - 1], m['t']) if k else m['view']
        at = None
        for k, p in enumerate(self.points):        # each cursor move starts from where the cursor was on screen
            p['from'] = at = self._pointer(p['t'], k) if k else (W * .5, H * .62)
        # a half-size copy of a photo avoids shimmer when the camera is far out
        far = {s for n in range(int(t * FPS)) for s in self._showing(n / FPS) if W / self.camera(n / FPS)[2] <= self.scale * .52}
        self.half = {s: cv2.resize(states[s]['img'], None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA) for s in far}

    # ---- laying it out on the clock ----
    def _scene(self, i, sc, t0):
        ph = sc.get('ph', self.plan['height'])
        view = aimed_at(sc, self.pw, ph)
        go = trip(self.moves[-1]['view'], view) if self.moves else 0.0
        if go or not self.moves:
            self.moves.append({'t': t0, 'dur': go or .01, 'view': view, 'ph': ph})
        if not self.shows:
            self.shows.append({'t': 0.0, 'dur': 0, 'how': 'cut', 'to': sc['state']})
        steps, ready = sc.get('steps') or [], t0 + go
        if sc.get('highlight_box'):
            self.marks.append({'t0': ready, 't1': None, 'box': sc['highlight_box']})
        where = sc.get('caption_at')
        self._say(sc.get('caption'), t0 + (.25 if i == 0 else .45 if go else .1), where)
        b = sc.get('cursor_box')
        if b:                                                        # just under the words, so they stay readable
            self._go((b['x'] + min(b['w'] * .8, 190), b['y'] + b['h'] * .92), t0 + .25, go + .35)
        elif sc.get('highlight_box'):                                # just outside the outline
            b = sc['highlight_box']
            self._go((b['x'] + b['w'] * (.5 if b['w'] < view[2] * .5 else .9), b['y'] + b['h'] + 13), t0 + .25, go + .35)
        elif isinstance(sc.get('focus'), dict) and sc['focus'].get('top'):
            self._go((view[0] + view[2] * .455, view[1] - view[2] * .02), t0 + .25, go + .35)      # in the margin, off the text
        elif not steps and sc.get('cursor') is not False:            # rest beside whatever the scene is about
            b = sc['focus_box']
            self._go((b['x'] + min(b['w'] * .42, 330), b['y'] + min(b['h'] * .6, view[2] * .3)), t0 + .25, go + .35)
        if not steps:
            end = ready + reading(sc.get('caption'))
            if sc.get('pan_to_box'):
                v = pan(view, sc['pan_to_box'], self.pw, ph)
                self.moves.append({'t': ready + .7, 'dur': 1.5, 'view': v, 'ph': ph})
                end = max(end + 1.2, ready + 2.9)
            self.stops.append((i, ready + .7))
        else:
            t = ready + (.15 if go else .1)
            if sc.get('caption') and steps[0].get('caption'):        # time to read the first caption before the next one replaces it
                t = max(t, self.says[-1]['t0'] + reading(sc['caption']))
            for n, st in enumerate(steps):
                t = self._step(i, st, t, ph, where, steps[n + 1] if n + 1 < len(steps) else None)
            end = max(t + .35, 0 if any(s.get('caption') for s in steps) else ready + reading(sc.get('caption')))
        if i == 0:
            end = max(end, 2.6)
        t1 = t0 + float(sc['seconds']) if sc.get('seconds') and t0 + float(sc['seconds']) > (t if steps else 0) else end
        t1 = round(t1 * FPS) / FPS
        for m in [*self.marks, *self.says]:
            m['t1'] = t1 if m.get('t1') is None else m['t1']
        self.scenes.append({**sc, 't0': t0, 't1': t1, 'dur': t1 - t0})
        return t1

    def _say(self, text, t, where=None):
        if self.says and self.says[-1].get('t1') is None:
            self.says[-1]['t1'] = t
        if text:
            self.says.append({'t0': t, 't1': None, 'sprite': caption_sprite(text), 'at': where, 'text': text, 'scene': len(self.scenes) + 1})

    def _go(self, to, t, dur):
        self.points.append({'t': t, 'dur': dur, 'to': to})

    def _show(self, state, t, dur=.22, how='fade', **more):
        self.shows.append({'t': t, 'dur': dur, 'how': how, 'to': state, **more})

    def _aim(self, st, t, ph, dur=None):
        """A step can point the camera somewhere new."""
        if st.get('focus_box'):
            v = aimed_at(st, self.pw, st.get('ph', ph))
            go = dur or trip(self.moves[-1]['view'], v)
            if go:
                self.moves.append({'t': t, 'dur': go, 'view': v, 'ph': st.get('ph', ph)})
            return go
        return 0.0

    def _step(self, i, st, t, ph, where, nxt):
        kind, begin = st['kind'], t
        if st.get('caption'):
            self._say(st['caption'], t, where)
        need = reading(st['caption']) if st.get('caption') else 0
        if kind in ('open', 'tick', 'add'):
            t += .1 if st.get('caption') else 0
            self._go(middle(st['at_box']) if kind != 'add' else (st['at_box']['x'] + st['at_box']['w'] * .62, st['at_box']['y'] + st['at_box']['h'] * .56), t, POINT)
            t += POINT + .18
            self.clicks.append(t)
        if kind in ('open', 'tick', 'add', 'drag'):                  # an outline goes away once the page changes under it
            for m in self.marks:
                m['t1'] = t if m['t1'] is None else m['t1']
        if kind == 'open':
            self.stops.append((i, t - .08))
            self._show(st['after'], t + .06)
            t += .3
            t += self._aim(st, t, ph) + (.75 if nxt else 1.5)        # time to take in what just opened
            self.stops.append((i, t - .1))
        elif kind == 'tick':
            self.stops.append((i, t - .08))
            self._show(st['after'], t, .08)
            self.cheers.append(t + .1)
            if 'removed' in st:
                self._show(st['removed'], t + .75, .5, 'squeeze', box=st['row_box'])
                t += 1.25
            t += .8
            self.stops.append((i, t - .1))
        elif kind == 'add':
            self.stops.append((i, t - .08))
            self._show(st['added'], t + .04, .12)
            t += .55
            span = LETTER * len(st['xs'])
            self.types.append({'t0': t - .45, 'type': t, 'span': span, 't1': t + span + .3, 'xs': st['xs'], 'box': st['text_box']})
            self._show(st['typed'], t, span, 'type', xs=st['xs'], box=st['text_box'])
            self.stops.append((i, t + span * .6))
            self._go((st['text_box']['x'] + st['text_box']['w'] + 46, st['text_box']['y'] + 34), t + .15, .8)     # out of the way of the words
            t += span + .3
            self._show(st['done'], t, .12)
            self.cheers.append(t + .14)
            t += .55
            self.stops.append((i, t))
        elif kind == 'drag':
            a, b = st['item_box'], st['land_box']
            grip = min(a['w'] * .55, 90), min(a['h'] * .35, 26)
            t += .1 if st.get('caption') else 0
            self._go((a['x'] + grip[0], a['y'] + grip[1]), t, POINT)
            t += POINT + .22
            self.clicks.append(t)
            self.stops.append((i, t - .1))
            self._show(st['lifted'], t + .1, .14)
            way = max(1.05, min(1.6, .85 + math.hypot(b['x'] - a['x'], b['y'] - a['y']) / 900))
            self._aim(st, t + .22, ph, way)
            z = st['zone_box']            # let go inside the day it's going to, even if it lands lower down
            self._go((b['x'] + grip[0] + 9, b['y'] + grip[1] - 12 if st.get('line') else min(b['y'] + grip[1] - 12, z['y'] + z['h'] - 14)), t + .22, way)
            drop = t + .22 + way + .16
            self.drags.append({'t0': t + .1, 'move': t + .22, 'drop': drop, 'box': a, 'land': b, 'grip': grip, 'zone': st['zone_box'], 'line': st.get('line'),
                               'from': st['before'], 'round': st.get('round', 6)})
            self.stops.append((i, t + .22 + way * .55))
            self._show(st['dropped'], drop + .14, .14)
            if st.get('changed'):
                self.cheers.append(drop + .3)
            t = drop + 1.0
            self.stops.append((i, t - .1))
        elif kind == 'mark':
            self._go((st['at_box']['x'] + min(st['at_box']['w'] * .5, 200), st['at_box']['y'] + st['at_box']['h'] + 9), t, POINT)
            self.marks.append({'t0': t + .35, 't1': None, 'box': st['at_box']})
            t += max(1.6, self._aim(st, t, ph) + 1.2)
            self.stops.append((i, t - .1))
        elif kind == 'wait':
            t += st['seconds']
        t = max(t, begin + need if need else t)
        return t + (.12 if nxt else 0)

    def timeline(self):
        """When everything happens, for the sound. It's saved with the video, so the sound can be changed later without filming again."""
        grabs = {round(d['t0'] - .1, 3) for d in self.drags}
        ev = [{'t': c, 'kind': 'lift' if round(c, 3) in grabs else 'click'} for c in self.clicks]
        ev += [{'t': d['drop'], 'kind': 'drop'} for d in self.drags] + [{'t': c, 'kind': 'cheer'} for c in self.cheers]
        ev += [{'t': c['type'], 'kind': 'typing', 'span': c['span'], 'letters': len(c['xs']), 'done': c['t1']} for c in self.types]
        for m in self.moves[1:]:
            (x0, y0, w0), (x1, y1, w1) = m['from'], m['view']
            far = math.hypot(x1 - x0, y1 - y0) / max(w0, w1) + abs(math.log(w1 / w0))
            ev.append({'t': m['t'], 'kind': 'move', 'span': m['dur'], 'size': round(min(1, far / 1.5), 3), 'side': round(max(-1, min(1, (x1 - x0) / max(w0, w1))), 3)})
        return {'length': self.total, 'events': sorted(({k: round(v, 3) if isinstance(v, float) else v for k, v in e.items()} for e in ev), key=lambda e: e['t'])}

    # ---- camera ----
    @staticmethod
    def _rest(m, t):
        """Where the camera sits once it has arrived: a slow drift in."""
        x, y, w = m['view']
        return x, y, w * (1 - .022 * min(1, max(0, (t - m['t']) / max(.1, m.get('until', t + 1) - m['t']))))

    def camera(self, t):
        m = next(m for m in reversed(self.moves) if t >= m['t'] or m is self.moves[0])
        x, y, w = self._rest(m, t)
        if t < m['t'] + m['dur'] and m is not self.moves[0]:
            x, y, w = travel(m['from'], (x, y, w), (t - m['t']) / m['dur'], self.pw)
        h, ph = w * H / W, m['ph']
        return min(max(x, w / 2), self.pw - w / 2), min(max(y, h / 2), max(h / 2, ph - h / 2)), w

    @staticmethod
    def screen(p, cam):
        x, y, w = cam
        return (p[0] - x + w / 2) * W / w, (p[1] - y + w * H / W / 2) * W / w

    # ---- picture ----
    def view(self, state, cam, squeeze=None):
        x, y, w = cam
        k, st = W / w, self.states[state]
        img, s = (self.half[state], self.scale / 2) if state in self.half and k <= self.scale * .52 else (st['img'], self.scale)
        x0, y0 = x - w / 2, y - w * H / W / 2 - st['y0']
        if squeeze:                       # a ticked row fades and the rows below slide up
            box, p = {**squeeze[0], 'y': squeeze[0]['y'] - st['y0']}, squeeze[1]
            a, b = int(round(y0 * s)) - 4, int(math.ceil((y0 + w * H / W) * s)) + 4
            r0, rh = int(round(box['y'] * s)), int(round(box['h'] * s))
            gone = int(round(rh * p))
            rows = np.arange(a, b)
            src = np.where(rows < r0 + rh - gone, rows, rows + gone)
            crop = img[np.clip(src, 0, img.shape[0] - 1)]
            lo, hi = max(0, r0 - a), max(0, r0 + rh - gone - a)
            if hi > lo:
                bg = img[min(r0 + 6, img.shape[0] - 1), 6].astype(float)   # page background beside the row
                crop[lo:hi] = (crop[lo:hi] * (1 - p) + bg * p).astype(np.uint8)
            img, y0 = crop, y0 - a / s
        m = np.float32([[k / s, 0, -x0 * k], [0, k / s, -y0 * k]])
        return cv2.warpAffine(img, m, (W, H), flags=cv2.INTER_LINEAR if k / s < .98 else cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)

    def _now(self, t):
        """(photo that was up, change in progress or None)"""
        was = self.shows[0]['to']
        for e in self.shows[1:]:
            if t < e['t']:
                break
            if t < e['t'] + e['dur']:
                return was, e
            was = e['to']
        return was, None

    def _showing(self, t):
        was, e = self._now(t)
        return [was] + ([e['to']] if e else [])

    def picture(self, t, cam):
        was, e = self._now(t)
        if not e:
            return self.view(was, cam)
        p = (t - e['t']) / e['dur']
        if e['how'] == 'squeeze':
            return self.view(was, cam, (e['box'], ease(p)))
        a, b = self.view(was, cam), self.view(e['to'], cam)
        if e['how'] == 'type':
            n = min(len(e['xs']), int(p * len(e['xs'])) + 1)
            (l, u), (r, d) = self.screen((e['box']['x'] - 4, e['box']['y'] - 2), cam), self.screen((e['xs'][n - 1] + .5, e['box']['y'] + e['box']['h'] + 2), cam)
            l, u, r, d = (max(0, int(v)) for v in (l, u, r, d))
            a[u:d, l:r] = b[u:d, l:r]
            return a
        return cv2.addWeighted(a, 1 - ease(p), b, ease(p), 0)

    def frame(self, t):
        cam = self.camera(t)
        f = self.picture(t, cam)
        (x0, y0), (x1, y1) = (self.screen((cam[0], cam[1]), self.camera(max(0, t + d))) for d in (-.25 / FPS, .25 / FPS))
        fast = int(math.hypot(x1 - x0, y1 - y0))
        if fast > 3:                      # quick camera trips get motion blur, like real footage
            n = fast // 2 * 2 + 1
            line = np.zeros((n, n), np.float32)
            dx, dy = (x1 - x0) / fast * (n // 2), (y1 - y0) / fast * (n // 2)
            cv2.line(line, (round(n // 2 - dx), round(n // 2 - dy)), (round(n // 2 + dx), round(n // 2 + dy)), 1, 1, cv2.LINE_AA)
            f = cv2.filter2D(f, -1, line / line.sum(), borderType=cv2.BORDER_REPLICATE)
        for m in self.marks:
            a = ease((t - m['t0']) / .35) * ease((m['t1'] - t) / .3)
            if a > 0:
                b = m['box']
                (l, tp), (r, bt) = self.screen((b['x'] - 6, b['y'] - 6), cam), self.screen((b['x'] + b['w'] + 6, b['y'] + b['h'] + 6), cam)
                self._outline(f, l, tp, r, bt, a)
        for c in self.types:              # the text caret, blinking when nobody's typing
            if c['t0'] <= t < c['t1']:
                n = min(len(c['xs']), max(0, int((t - c['type']) / max(.01, c['span']) * len(c['xs'])) + 1)) if t >= c['type'] else 0
                x = c['xs'][n - 1] if n else c['box']['x']
                if 0 < n < len(c['xs']) or (t - c['t0']) % .9 < .55:
                    (l, u), (_, d) = self.screen((x + .8, c['box']['y'] + 1), cam), self.screen((x, c['box']['y'] + c['box']['h'] - 1), cam)
                    cv2.rectangle(f, (int(l), int(u)), (int(l + 2), int(d)), (47, 53, 55), -1)
        pt = self._pointer(t)
        for d in self.drags:
            self._dragging(f, d, t, cam, pt)
        self._cursor(f, t, pt)
        for c in self.says:
            a0, a1 = t - c['t0'], c['t1'] - t + .08
            if a0 > 0 and a1 > 0:
                s = c['sprite']
                y = 26 if c['at'] == 'top' else H - s.shape[0] - 26
                blend(f, s, (W - s.shape[1]) / 2, y + 14 * (1 - ease(a0 / .3)), ease(a0 / .3) * ease(a1 / .22))
        edge = min(1, ease(t / .25), ease((self.total - t) / .3))
        return f if edge >= 1 else cv2.addWeighted(f, edge, np.full_like(f, 255), 1 - edge, 0)

    @staticmethod
    def _outline(f, l, tp, r, bt, a):
        im = Image.new('RGBA', (int(r - l) + 12, int(bt - tp) + 12))
        ImageDraw.Draw(im).rounded_rectangle([4, 4, im.width - 5, im.height - 5], 14, outline=(*BLUE, 255), width=5)
        blend(f, np.array(im), l - 6, tp - 6, a)

    def _dragging(self, f, d, t, cam, pt):
        if not d['t0'] <= t < d['drop'] + .3:
            return
        k, lift = W / cam[2], ease((t - d['t0']) / .16) * (1 - ease((t - d['drop']) / .16))
        near = ease((t - d['move'] - (d['drop'] - d['move']) * .4) / .3) * (1 - ease((t - d['drop']) / .2))
        if near > 0:                      # where it will land
            z = d['zone']
            (l, u), (r, b) = self.screen((z['x'], z['y']), cam), self.screen((z['x'] + z['w'], z['y'] + z['h']), cam)
            im = Image.new('RGBA', (max(2, int(r - l)), max(2, int(b - u))))
            ImageDraw.Draw(im).rounded_rectangle([0, 0, im.width - 1, im.height - 1], 4 if d['line'] else 0, fill=(*BLUE, 210 if d['line'] else 34))
            blend(f, np.array(im), l, u, near)
        if 'art' not in d:                # cut the item out of the photo once, with rounded corners and a soft shadow
            s, st, b = self.scale, self.states[d['from']], d['box']
            y, x = int(round((b['y'] - st['y0']) * s)), int(round(b['x'] * s))
            cut = st['img'][y:y + int(b['h'] * s), x:x + int(b['w'] * s), ::-1]
            mask = Image.new('L', (cut.shape[1], cut.shape[0]))
            ImageDraw.Draw(mask).rounded_rectangle([1, 1, mask.width - 2, mask.height - 2], d['round'] * s, fill=255)
            d['art'] = np.dstack([cut, np.array(mask)])
        size = k * (1 + .025 * lift)
        art = cv2.resize(d['art'], None, fx=size / self.scale, fy=size / self.scale, interpolation=cv2.INTER_AREA)
        x, y = pt[0] - d['grip'][0] * size, pt[1] - d['grip'][1] * size
        if t > d['drop']:                 # let go: it settles into place
            q, home = ease((t - d['drop']) / .16), self.screen((d['land']['x'], d['land']['y']), cam)
            x, y = x + (home[0] - x) * q, y + (home[1] - y) * q
        m, r = 40, 13
        sh = np.zeros((art.shape[0] + 2 * m, art.shape[1] + 2 * m, 4), np.uint8)
        sh[m:-m, m:-m, 3] = art[..., 3] * .42
        sh = cv2.GaussianBlur(sh, (0, 0), r)
        gone = 1 - ease((t - d['drop'] - .16) / .14)
        blend(f, sh, x - m + 3, y - m + 12, lift)
        blend(f, art, x, y, ease((t - d['t0']) / .1) * gone)

    def _pointer(self, t, known=None):
        """Cursor position on screen. It moves across the screen, not the page, so it stays put while the page scrolls."""
        ps = self.points[:known] if known is not None else self.points
        p = next((p for p in reversed(ps) if t >= p['t']), None)
        if not p:
            return (W * .5, H * .62)
        there = p['t'] + p['dur']
        hold = next((m['t'] for m in self.moves if m['t'] >= there - .01), None)
        x1, y1 = self.screen(p['to'], self.camera(t if hold is None or t < hold else hold))
        q = ease((t - p['t']) / p['dur'])
        if q >= 1:
            return x1, y1
        x0, y0 = p['from']
        bow = math.sin(math.pi * q) * .06
        dx, dy = x1 - x0, y1 - y0
        return x0 + dx * q - dy * bow, y0 + dy * q + dx * bow

    def _cursor(self, f, t, pt):
        px, py = pt
        spr = self.cur
        for ct in self.clicks:
            q = (t - ct) / .45
            if 0 <= q < 1:                # click ripple
                R = 14 + 46 * ease(q)
                im = Image.new('RGBA', (130, 130))
                ImageDraw.Draw(im).ellipse([65 - R, 65 - R, 65 + R, 65 + R], fill=(*BLUE, 60), outline=(*BLUE, 230), width=4)
                blend(f, np.array(im), px - 65, py - 65, 1 - q)
        press = max([max(0, 1 - abs(t - ct) / .12) for ct in self.clicks] + [1.0 if d['t0'] < t < d['drop'] else 0 for d in self.drags] + [0])
        if press > 0:
            spr = cv2.resize(spr, None, fx=1 - .16 * press, fy=1 - .16 * press, interpolation=cv2.INTER_AREA)
        blend(f, spr, px - self.hot, py - self.hot)

    # ---- saving ----
    def write(self, path):
        n, k = int(round(self.total * FPS)), max(1, min(4, os.cpu_count() or 1))
        cuts = [n * j // k for j in range(k + 1)]
        parts = [f'{path}.{j}.mp4' for j in range(k)]
        cv2.setNumThreads(1)
        jobs = [multiprocessing.get_context('fork').Process(target=self._part, args=(parts[j], cuts[j], cuts[j + 1])) for j in range(k)]
        [j.start() for j in jobs]
        [j.join() for j in jobs]
        if any(j.exitcode for j in jobs):
            raise RuntimeError('rendering failed')
        lst = pathlib.Path(f'{path}.txt')
        lst.write_text(''.join(f"file '{pathlib.Path(x).name}'\n" for x in parts))
        subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-f', 'concat', '-safe', '0', '-i', str(lst), '-c', 'copy', '-movflags', '+faststart', str(path)], check=True)
        for x in [*parts, lst]:
            pathlib.Path(x).unlink()

    def _part(self, path, a, b):
        cmd = ['ffmpeg', '-y', '-loglevel', 'error', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}', '-r', str(FPS), '-i', '-',
               '-vf', 'scale=out_color_matrix=bt709:out_range=tv', '-c:v', 'libx264', '-preset', 'medium', '-crf', '20', '-pix_fmt', 'yuv420p',
               '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-movflags', '+faststart', str(path)]
        p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        for n in range(a, b):
            p.stdin.write(cv2.cvtColor(self.frame(n / FPS), cv2.COLOR_BGR2RGB).tobytes())
        p.stdin.close()
        if p.wait():
            raise RuntimeError('ffmpeg failed')

    def sheet(self, path):
        """Stills for a quick look: one per scene, and one at each moment something happens."""
        tiles = []
        for n, t in self.stops:
            im = cv2.resize(self.frame(min(t, self.total - .35)), (640, 360), interpolation=cv2.INTER_AREA)
            cv2.putText(im, f'{n + 1} @ {t:.1f}s', (8, 24), cv2.FONT_HERSHEY_SIMPLEX, .65, (0, 0, 230), 2)
            tiles.append(im)
        while len(tiles) % 3:
            tiles.append(np.full((360, 640, 3), 235, np.uint8))
        cv2.imwrite(str(path), np.vstack([np.hstack(tiles[k:k + 3]) for k in range(0, len(tiles), 3)]), [cv2.IMWRITE_JPEG_QUALITY, 85])
