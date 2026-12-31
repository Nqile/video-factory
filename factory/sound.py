"""Give a finished video sound: soft clicks, typing, drags and camera moves, over quiet music.

Every sound is made here from sine waves and noise. So there are no sound files, no extra packages and no licenses to check.
The film says when each thing happens (Film.timeline), and this puts a sound at that moment. The picture is never touched.
"""
import pathlib
import subprocess
import wave

import numpy as np

RATE = 48000
LEVEL = {'click': .24, 'key': .085, 'enter': .15, 'lift': .17, 'drop': .26, 'cheer': .10, 'move': .045}     # loudest point of each sound; 1 is the maximum
MUSIC = -32.0        # how loud the music is, in LUFS. At -20 it drowned out the clicks and typing, so it sits well under them
CEILING = .84        # nothing goes above this (-1.5 dB), so it never distorts
CHORDS = [(48, 55, 59, 62, 64), (45, 55, 59, 60, 64), (41, 57, 60, 64, 67), (43, 55, 59, 62, 64)]           # C, A minor, F, G, close together


def clock(seconds):
    return np.arange(int(seconds * RATE)) / RATE


def hz(note):
    return 440 * 2 ** ((note - 69) / 12)


def noise(rng, n, low, high):
    """Hiss that only has the pitches between low and high."""
    size = max(n, 8192)
    f = np.maximum(np.fft.rfftfreq(size, 1 / RATE), 1)
    x = np.fft.irfft(np.fft.rfft(rng.standard_normal(size)) / (1 + (low / f) ** 4) / (1 + (f / high) ** 4), size)[:n]
    return x / np.abs(x).max()


def slide(t, a, b, fast):
    """A tone that starts at pitch a and settles at pitch b."""
    return np.sin(2 * np.pi * (b * t + (a - b) * (1 - np.exp(-t * fast)) / fast))


def soften(x, t, start=.0006):
    """No sound starts from full volume, or it would crackle."""
    return x * np.minimum(1, t / start)


def peak(x, level):
    return x * (level / np.abs(x).max())


# ---- the sounds ----
def press(rng):
    t = clock(.06)
    return soften(.5 * noise(rng, len(t), 1800, 6000) * np.exp(-t * 700) + .6 * slide(t, 420, 260, 200) * np.exp(-t * 110), t)


def let_go(rng):
    t = clock(.045)
    return soften(.5 * noise(rng, len(t), 2600, 7500) * np.exp(-t * 900) + .35 * slide(t, 620, 420, 220) * np.exp(-t * 170), t)


def click(rng):
    out = np.zeros(int(.16 * RATE))
    for at, part in ((0, press(rng)), (.078, .55 * let_go(rng))):
        i = int(at * RATE)
        out[i:i + len(part)] += part
    return out


def key(rng, big=False):
    t, pitch = clock(.09 if big else .055), 165 if big else rng.uniform(215, 300)
    return soften(.5 * noise(rng, len(t), 1300, 4200) * np.exp(-t * (300 if big else 430)) + .5 * slide(t, pitch * 1.5, pitch, 260) * np.exp(-t * (75 if big else 135)), t)


def lift(rng):
    t, p = clock(.17), press(rng)
    out = .35 * slide(t, 300, 520, 14) * np.sin(np.pi * np.minimum(1, t / .17)) ** 2      # a small rise as it comes off the page
    out[:len(p)] += p
    return out


def drop(rng):
    t = clock(.2)
    return soften(.8 * slide(t, 260, 150, 45) * np.exp(-t * 32) + .3 * noise(rng, len(t), 350, 2400) * np.exp(-t * 130), t, .0015)


def cheer(rng):
    """Two soft notes going up: something worked."""
    out = np.zeros(int(1.3 * RATE))
    for at, note, much in ((0, 79, .8), (.1, 84, 1)):
        t, f = clock(1.15), hz(note)
        tone = sum(a * np.sin(2 * np.pi * f * k * t) * np.exp(-t * (4.5 + 3 * k)) for k, a in ((1, 1), (2, .28), (3, .08)))
        i = int(at * RATE)
        out[i:i + len(t)] += much * soften(tone, t, .006)
    return out


def move(rng, span, side):
    """Air as the camera travels: louder and brighter in the middle, and it leans the way the camera goes."""
    t = clock(span)
    p = t / span
    middle, swell = 420 * 2 ** (1.7 * np.sin(np.pi * p)), np.sin(np.pi * p) ** 2
    out = np.zeros((len(t), 2))
    for ear in (0, 1):
        for band in (250, 500, 1000, 2000):
            out[:, ear] += noise(rng, len(t), band * .7, band * 1.4) * np.exp(-(np.log2(band / middle) ** 2) / 1.1)
    lean = side * .35 * (2 * p - 1)
    return out * swell[:, None] * np.stack([1 - lean, 1 + lean], 1)


def room(rng, x, seconds, wet):
    """A little echo, as if it happened in a room."""
    t = clock(seconds)
    tail = np.stack([noise(rng, len(t), 200, 4500) for _ in (0, 1)], 1) * np.exp(-t * 6.9 / seconds)[:, None]
    tail /= np.sqrt((tail ** 2).sum(0))
    n = len(x) + len(tail)
    size = 2 ** int(np.ceil(np.log2(n)))
    return x + wet * np.fft.irfft(np.fft.rfft(x, size, 0) * np.fft.rfft(tail, size, 0), size, 0)[:len(x)]


# ---- putting them together ----
def put(track, sound, at, gain=1.0):
    i = int(round(at * RATE))
    if i < 0:
        sound, i = sound[-i:], 0
    part = sound[:max(0, len(track) - i)]
    track[i:i + len(part)] += gain * (part if part.ndim == 2 else part[:, None])


def effects(line, rng):
    track = np.zeros((int(round(line['length'] * RATE)), 2))
    air = np.zeros_like(track)
    for e in line['events']:
        kind, at = e['kind'], e['t']
        if kind == 'typing':               # a sound for every second letter: the letters appear faster than anyone types
            step = 2 * e['span'] / max(2, e['letters'])
            for k in range(int(e['letters'] / 2)):
                put(track, peak(key(rng), LEVEL['key'] * rng.uniform(.55, 1)), at + k * step + rng.uniform(-.012, .012))
            put(track, peak(key(rng, True), LEVEL['enter']), e['done'])
        elif kind == 'move':
            size = min(1.0, .35 + .65 * e['size'])
            put(air, peak(move(rng, e['span'], e['side']), LEVEL['move'] * size), at)
        else:
            put(track, peak({'click': click, 'lift': lift, 'drop': drop, 'cheer': cheer}[kind](rng), LEVEL[kind]), at)
    return room(rng, track, .22, .10) + air


def music(length, rng):
    """Slow, soft chords with a few plucked notes. It ends on the home chord, right as the video does."""
    bars = max(1, round(length / 3.3))
    bar = length / bars
    n = int(round(length * RATE))
    pad, notes = np.zeros((n, 2)), np.zeros((n, 2))
    for i in range(bars):
        chord = CHORDS[(i - bars + 1) % 4]
        t = clock(bar + 1.6)
        shape = np.minimum(1, t / .9) * np.minimum(1, (t[-1] - t) / 1.5)
        for j, note in enumerate(chord):
            tone = lambda f, turn: sum(np.sin(2 * np.pi * f * k * t + j + turn * k) / k ** 2.1 for k in (1, 2, 3, 4))
            both = tone(hz(note), 0)
            for ear, off in ((0, .9985), (1, 1.0015)):      # each ear also gets a quieter copy, a hair out of tune, which sounds wide and warm
                put(pad[:, ear:ear + 1], (.75 * both + .3 * tone(hz(note) * off, ear)) * shape, i * bar, .5 if j else .8)
        for beat, j in ((0, 2), (1.5, 4), (2.5, 3)) if i < bars - 1 else ((0, 2),):
            t, f = clock(1.6), hz(chord[j] + 12)
            pluck = np.sin(2 * np.pi * f * t + .9 * np.exp(-t * 9) * np.sin(2 * np.pi * f * t)) * np.exp(-t * 3.6)
            for echo in range(3):
                left = .5 + (.22 if (echo + int(beat * 2)) % 2 else -.22)
                put(notes, soften(pluck, t, .005)[:, None] * [left, 1 - left], i * bar + (beat + echo * .75) * bar / 4, .5 * .42 ** echo)
    out = room(rng, pad * .10 + notes * .34, 1.7, .32)
    t = clock(length + 1)[:n]
    return out * (np.minimum(1, t / .8) * np.minimum(1, np.maximum(0, length - t) / 1.8) ** 1.4)[:, None]


def loudness(x):
    """Loudness in LUFS: ears hear low notes less, so those count for less. (The standard online video uses, ITU BS.1770, without its gate.)"""
    f = np.fft.rfftfreq(len(x), 1 / RATE)
    s = 2j * np.pi * np.maximum(f, .1)
    lows, q = 2 * np.pi * 38.1, .5
    bright, up, k = 2 * np.pi * 1682, 10 ** (4 / 20), .7071
    weigh = np.abs(s ** 2 / (s ** 2 + s * lows / q + lows ** 2)) * np.abs((up * s ** 2 + np.sqrt(up) * s * bright / k + bright ** 2) / (s ** 2 + s * bright / k + bright ** 2))
    y = np.fft.irfft(np.fft.rfft(x, axis=0) * weigh[:, None], len(x), 0)
    return -.691 + 10 * np.log10((y ** 2).mean(0).sum() + 1e-12)


def music_level(want):
    """Music is on unless the shot list says {"music": false}. A number makes it quieter or louder."""
    much = want.get('music', True) if isinstance(want, dict) else want is not False
    return float(much)


def mix(line, want=None):
    """The whole soundtrack, as numbers between -1 and 1."""
    much, want = music_level(want), want if isinstance(want, dict) else {}
    out = effects(line, np.random.default_rng(7)) * float(want.get('effects', 1))
    if much:
        tune = music(line['length'], np.random.default_rng(11))
        out = out + tune * 10 ** ((MUSIC - loudness(tune)) / 20) * much
    return out * min(1, CEILING / max(1e-9, np.abs(out).max()))


def add(video, line, want=None):
    """Put the soundtrack on the video. The picture is copied as it is, so nothing gets blurrier."""
    video = pathlib.Path(video)
    track, tmp = video.with_suffix('.wav'), video.with_suffix('.sound.mp4')
    pcm = (mix(line, want) * 32767).round().astype('<i2')
    with wave.open(str(track), 'wb') as w:
        w.setnchannels(2), w.setsampwidth(2), w.setframerate(RATE)
        w.writeframes(pcm.tobytes())
    subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-i', str(video), '-i', str(track), '-map', '0:v', '-map', '1:a', '-c:v', 'copy',
                    '-c:a', 'aac', '-b:a', '160k', '-movflags', '+faststart', str(tmp)], check=True)
    tmp.replace(video)
    track.unlink()


def remove(video):
    video = pathlib.Path(video)
    tmp = video.with_suffix('.sound.mp4')
    subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-i', str(video), '-map', '0:v', '-c', 'copy', '-movflags', '+faststart', str(tmp)], check=True)
    tmp.replace(video)


def count(line):
    """What was added, in words, for the report."""
    names = {'click': 'click', 'typing': 'typed line', 'drop': 'drag', 'move': 'camera move'}
    n = {k: sum(e['kind'] == k for e in line['events']) for k in names}
    return ', '.join(f'{v} {names[k]}{"s" if v != 1 else ""}' for k, v in n.items() if v)
