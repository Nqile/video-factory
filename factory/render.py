"""Turn page photos + a plan into a 1080p walkthrough: smooth camera, cursor, captions, clicks."""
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
MOVE = 1.0         # seconds for the camera to travel between scenes


def ease(p):
    p = min(1.0, max(0.0, p))
    return p * p * p * (p * (6 * p - 15) + 10)


def auto_seconds(sc):
    s = MOVE + 0.9 + 0.052 * len(sc.get('caption', ''))
    if sc.get('click'):
        s = max(s, MOVE + (3.0 if sc['click'].get('then') == 'remove' else 2.0))
    if sc.get('pan_to'):
        s += 1.2
    return round(min(7.0, max(3.0, s)), 2)


def fit(box, page_w, page_h, zoom=1.0):
    """Camera view (cx, cy, width) that frames a box, in page pixels."""
    pad = 36
    w = max(box['w'] + 2 * pad, (min(box['h'], page_w) + 2 * pad) * W / (H * SAFE) if box['h'] < 620 else 0, 520)
    w = min(page_w, w / zoom)
    h = w * H / W
    cx = box['x'] + box['w'] / 2 if box['w'] + 2 * pad <= w + 1 else box['x'] - pad + w / 2
    cy = box['y'] + box['h'] / 2 + h * (1 - SAFE) / 2 if box['h'] + 2 * pad <= h * SAFE else box['y'] - pad + h / 2
    return min(max(cx, w / 2), page_w - w / 2), min(max(cy, h / 2), max(h / 2, page_h - h / 2)), w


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
    d = ImageDraw.Draw(im)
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


class Film:
    def __init__(self, plan, states):
        self.plan, self.pw, self.ph = plan, plan['width'], plan['height']
        # full- and half-size copies: picking the nearer one avoids shimmer when zoomed out
        self.levels = [[(s, plan['scale']), (cv2.resize(s, None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA), plan['scale'] / 2)] for s in states]
        self.cur, self.hot = cursor_sprite()
        t = 0.0
        self.scenes = []
        for i, sc in enumerate(plan['scenes']):
            sc = dict(sc)
            sc['t0'], sc['dur'] = t, float(sc.get('seconds') or auto_seconds(sc))
            sc['t1'] = t = t + sc['dur']
            sc['move'] = 0.35 if i == 0 else MOVE
            sc['view'] = fit(sc['focus_box'], self.pw, self.ph, sc.get('zoom', 1.0))
            if sc.get('pan_to_box'):
                v = fit(sc['pan_to_box'], self.pw, self.ph)
                sc['view2'] = (min(max(v[0], sc['view'][2] / 2), self.pw - sc['view'][2] / 2), v[1], sc['view'][2])
            if sc.get('caption'):
                sc['sprite'] = caption_sprite(sc['caption'])
            b = sc.get('click_box') or sc.get('cursor_box')
            if b:
                sc['point'] = (b['x'] + b['w'] * .5, b['y'] + b['h'] * .55) if sc.get('click_box') else \
                    (b['x'] + min(b['w'] * .8, 190), b['y'] + b['h'] * .92)   # just under the words, so they stay readable
            elif sc.get('cursor') is not False:   # rest beside whatever the scene is about
                b = sc.get('highlight_box') or sc['focus_box']
                sc['point'] = (b['x'] + min(b['w'] * .42, 330), b['y'] + min(b['h'] * .6, sc['view'][2] * .3))
            sc['click_t'] = sc['t0'] + sc['move'] + 0.9 if sc.get('click_box') else None
            self.scenes.append(sc)
        self.total = t

    # ---- camera ----
    def rest(self, sc, t):
        """Where the camera sits inside a scene: a slow drift in, plus an optional pan."""
        p = (t - sc['t0']) / sc['dur']
        x, y, w = sc['view']
        if 'view2' in sc:
            q = ease((t - sc['t0'] - sc['move'] - .5) / max(.5, sc['dur'] - sc['move'] - 1.1))
            x, y = x + (sc['view2'][0] - x) * q, y + (sc['view2'][1] - y) * q
        return x, y, w * (1 - .025 * p)

    def camera(self, i, t):
        sc = self.scenes[i]
        x, y, w = self.rest(sc, t)
        if i and t < sc['t0'] + sc['move']:
            p = ease((t - sc['t0']) / sc['move'])
            x0, y0, w0 = self.rest(self.scenes[i - 1], self.scenes[i - 1]['t1'])
            far = math.hypot(x - x0, y - y0) / max(w, w0)
            ww = math.exp(math.log(w0) * (1 - p) + math.log(w) * p) * (1 + min(.55, .4 * max(0, far - .35)) * math.sin(math.pi * p))
            x, y, w = x0 + (x - x0) * p, y0 + (y - y0) * p, min(self.pw, ww)
        h = w * H / W
        return min(max(x, w / 2), self.pw - w / 2), min(max(y, h / 2), max(h / 2, self.ph - h / 2)), w

    # ---- picture ----
    def view(self, state, cam, squeeze=None):
        x, y, w = cam
        k = W / w
        img, s = next(((im, sc) for im, sc in reversed(self.levels[state]) if k / sc <= 1.0), self.levels[state][0])
        x0, y0 = x - w / 2, y - w * H / W / 2
        if squeeze:                       # a ticked row fades and the rows below slide up
            box, p = squeeze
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

    def frame(self, t):
        i = next((n for n, s in enumerate(self.scenes) if t < s['t1']), len(self.scenes) - 1)
        sc = self.scenes[i]
        cam = self.camera(i, t)
        ct = sc['click_t']
        if ct is None or t < ct:
            f = self.view(sc['state'], cam)
        elif 'removed' in sc:
            p = (t - ct - .75) / .5
            f = self.view(sc['after'], cam, (sc['row_box'], ease(p)) if p > 0 else None) if p < 1 else self.view(sc['removed'], cam)
        else:
            p = ease((t - ct) / (.3 if sc['click'].get('effect') == 'real' else .08))
            f = self.view(sc['after'], cam)
            if p < 1:
                f = cv2.addWeighted(self.view(sc['state'], cam), 1 - p, f, p, 0)
        x, y, w = cam
        to = lambda px, py: ((px - x + w / 2) * W / w, (py - y + w * H / W / 2) * W / w)
        if sc.get('highlight_box'):
            a = ease((t - sc['t0'] - sc['move']) / .35) * ease((sc['t1'] - t) / .3)
            if a > 0:
                b = sc['highlight_box']
                (l, tp), (r, bt) = to(b['x'] - 6, b['y'] - 6), to(b['x'] + b['w'] + 6, b['y'] + b['h'] + 6)
                self.outline(f, l, tp, r, bt, a)
        self.pointer(f, i, t, to)
        if 'sprite' in sc:
            a0, a1 = t - sc['t0'] - (.25 if i == 0 else .45), sc['t1'] - t - .05
            a = ease(a0 / .3) * ease(a1 / .25)
            s = sc['sprite']
            y0 = 26 if sc.get('caption_at') == 'top' else H - s.shape[0] - 26
            blend(f, s, (W - s.shape[1]) / 2, y0 + 14 * (1 - ease(a0 / .3)), a)
        edge = min(1, ease(t / .25), ease((self.total - t) / .3))
        return f if edge >= 1 else cv2.addWeighted(f, edge, np.full_like(f, 255), 1 - edge, 0)

    @staticmethod
    def outline(f, l, tp, r, bt, a):
        im = Image.new('RGBA', (int(r - l) + 12, int(bt - tp) + 12))
        ImageDraw.Draw(im).rounded_rectangle([4, 4, im.width - 5, im.height - 5], 14, outline=(35, 131, 226, 255), width=5)
        blend(f, np.array(im), l - 6, tp - 6, a)

    def pointer(self, f, i, t, to):
        sc = self.scenes[i]
        prev = next((s['point'] for s in reversed(self.scenes[:i]) if 'point' in s), None)
        if 'point' not in sc and prev is None:
            return
        tgt = sc.get('point', prev)
        if prev is None:
            prev = (sc['view'][0] + sc['view'][2] * .3, sc['view'][1] + sc['view'][2] * .3)
        start, span = sc['t0'] + .25, sc['move'] + .35
        p = ease((t - start) / span)
        bow = math.sin(math.pi * p) * .06
        dx, dy = tgt[0] - prev[0], tgt[1] - prev[1]
        px, py = to(prev[0] + dx * p - dy * bow, prev[1] + dy * p + dx * bow)
        ct, spr = sc['click_t'], self.cur
        if ct is not None:
            q = (t - ct) / .45
            if 0 <= q < 1:                # click ripple
                R = 14 + 46 * ease(q)
                im = Image.new('RGBA', (130, 130))
                ImageDraw.Draw(im).ellipse([65 - R, 65 - R, 65 + R, 65 + R], fill=(35, 131, 226, 60), outline=(35, 131, 226, 230), width=4)
                blend(f, np.array(im), px - 65, py - 65, 1 - q)
            press = 1 - .16 * max(0, 1 - abs(t - ct) / .12)
            if press < 1:
                spr = cv2.resize(spr, None, fx=press, fy=press, interpolation=cv2.INTER_AREA)
        blend(f, spr, px - self.hot, py - self.hot)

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
               '-vf', 'scale=out_color_matrix=bt709:out_range=tv', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '17', '-pix_fmt', 'yuv420p',
               '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-movflags', '+faststart', str(path)]
        p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        for n in range(a, b):
            p.stdin.write(cv2.cvtColor(self.frame(n / FPS), cv2.COLOR_BGR2RGB).tobytes())
        p.stdin.close()
        if p.wait():
            raise RuntimeError('ffmpeg failed')

    def sheet(self, path):
        """One still per scene (two for a click), for a quick look."""
        tiles = []
        for n, s in enumerate(self.scenes):
            for t in [s['t0'] + s['move'] + .7] + ([s['t1'] - .4] if s['click_t'] else []):
                im = cv2.resize(self.frame(t), (640, 360), interpolation=cv2.INTER_AREA)
                cv2.putText(im, f'{n + 1} @ {t:.1f}s', (8, 24), cv2.FONT_HERSHEY_SIMPLEX, .65, (0, 0, 230), 2)
                tiles.append(im)
        while len(tiles) % 3:
            tiles.append(np.full((360, 640, 3), 235, np.uint8))
        cv2.imwrite(str(path), np.vstack([np.hstack(tiles[k:k + 3]) for k in range(0, len(tiles), 3)]), [cv2.IMWRITE_JPEG_QUALITY, 85])
