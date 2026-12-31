"""Make a walkthrough video.

  python factory/run.py shots/my-tool.json              film a shot list
  python factory/run.py --url https://... --name x      let Gemini write the shot list
  add --outline to only read the page, or --no-review to skip Gemini
"""
import argparse
import json
import pathlib
import re
import subprocess
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import capture
import gemini
import render
import sound


def slug(s):
    return re.sub(r'[^a-z0-9]+', '-', s.lower()).strip('-')[:50] or 'video'


def fix(plan, film, problems):
    """Apply the fixes a machine can make safely. Returns what was changed."""
    done = []
    for p in problems:
        i = p['scene'] - 1
        if not 0 <= i < len(plan['scenes']):
            continue
        sc, sec = plan['scenes'][i], film.scenes[i]['dur']
        if p['kind'] == 'text_too_small' and sc.get('zoom', 1) < 1.5:
            sc['zoom'] = round(sc.get('zoom', 1) * 1.22, 2)
            done.append(f'scene {i + 1}: zoomed in closer')
        elif p['kind'] == 'caption_too_fast' and sec < 8:
            sc['seconds'] = round(sec + 1, 2)
            done.append(f'scene {i + 1}: held 1 second longer')
        elif p['kind'] == 'scene_too_slow' and sec > 3.4 and not sc.get('steps'):
            sc['seconds'] = round(sec - .7, 2)
            done.append(f'scene {i + 1}: shortened')
        elif p['kind'] == 'caption_covers_subject' and sc.get('caption_at') != 'top':
            sc['caption_at'] = 'top'
            done.append(f'scene {i + 1}: moved the caption to the top')
    return done


def last_take(name, out, shots):
    """If the last take was made from this same shot list and only the sound is different, bring it back instead of filming again."""
    ref = f'origin/video/{name}'
    git = lambda *a: subprocess.run(['git', *a], capture_output=True)
    if git('fetch', '-q', '--depth=1', 'origin', f'+refs/heads/video/{name}:refs/remotes/{ref}').returncode:
        return None
    files = git('ls-tree', '--name-only', ref).stdout.decode().split()
    if not {'shots.json', 'timeline.json', f'{name}.mp4'} <= set(files):
        return None
    old = json.loads(git('show', f'{ref}:shots.json').stdout)
    if {**old, 'sound': 0} != {**shots, 'sound': 0} or old.get('sound', True) == shots.get('sound', True):
        return None
    for f in files:
        (out / f).write_bytes(git('show', f'{ref}:{f}').stdout)
    return json.loads((out / 'timeline.json').read_text())


def add_sound(video, line, want, say):
    if want is False:
        sound.remove(video)
        return say('No sound, as the shot list asks')
    sound.add(video, line, want)
    say(f"Added sound: {sound.count(line)}{', and quiet music' if isinstance(want, dict) and want.get('music') else ''}")


def watch(video, says, shots, turn, say):
    """Have Gemini watch the video. Returns the problems it found, or None if it couldn't."""
    want = shots.get('sound', True)
    try:
        r = gemini.review(video, says, shots.get('audience'), '' if want is False else 'music' if isinstance(want, dict) and want.get('music') else 'effects')
    except gemini.GeminiError as e:
        return say(f'Gemini review skipped: {e}')
    say(f"Gemini ({r['model']}) scored take {turn} {r['score']}/10: {r['summary']}")
    if r.get('sound') and want is not False:
        say(f"  - sound: {r['sound']}")
    for p in r['problems']:
        say(f"  - scene {p['scene']}, {p['kind']}: {p['note']}")
    return r['problems']


def main():
    a = argparse.ArgumentParser()
    a.add_argument('shots', nargs='?')
    a.add_argument('--url')
    a.add_argument('--name')
    a.add_argument('--about', default='')
    a.add_argument('--as-of', default='')
    a.add_argument('--outline', action='store_true')
    a.add_argument('--no-review', action='store_true')
    a = a.parse_args()
    shots = json.loads(pathlib.Path(a.shots).read_text()) if a.shots else {
        'url': a.url, 'name': a.name or a.url.split('/')[-1], 'audience': a.about, 'as_of': a.as_of or None, 'scenes': None}
    if not re.match(r'https?://|file://', shots['url'] or ''):
        sys.exit('The link must start with https://')
    out = pathlib.Path('out') / slug(shots['name'])
    out.mkdir(parents=True, exist_ok=True)
    log, t0 = [], time.time()

    def say(s):
        log.append(f'{s} ({time.time() - t0:.0f}s)' if not s.startswith('  ') else s)
        print(f'[{time.time() - t0:5.0f}s] {s}', flush=True)

    ok, want, video = False, shots.get('sound', True), out / f"{slug(shots['name'])}.mp4"
    try:
        line = last_take(slug(shots['name']), out, shots) if a.shots and not a.outline and not shots.get('outline_only') else None
        if line:
            say('Only the sound changed, so the picture is kept and nothing is filmed')
            add_sound(video, line, want, say)
            if not a.no_review:
                watch(video, line.get('captions', []), shots, 1, say)
            (out / 'shots.json').write_text(json.dumps(shots, ensure_ascii=False, indent=2))
            ok = True
            return say('Done')
        say(f"Opening {shots['url']}")
        s = capture.Session(shots['url'], out, shots.get('width', 1280), shots.get('as_of'), shots.get('timezone', 'Asia/Manila'), shots.get('hide', []), shots.get('dark', False))
        only = a.outline or shots.get('outline_only')
        s.touch_up(shots)
        outline = s.outline(offline=only)
        say(f"Read the page: \"{outline['title']}\", {len(outline['sections'])} sections, {s.height}px tall")
        if only:
            for n, t in enumerate(shots.get('look_at', []), 2):     # what's behind other view tabs
                s.press(t, 'look_at')
                s.outline(f'-{n}', offline=True)
                say(f'Looked behind {json.dumps(t, ensure_ascii=False)}')
            s.close()
            ok = True
            return
        if not shots['scenes']:
            shots['scenes'], model = gemini.write_shots(outline, out / 'page.jpg', shots.get('audience'))
            say(f'Shot list written by {model}: {len(shots["scenes"])} scenes')
            for sc in list(shots['scenes']):      # drop anything it named that isn't on the page
                for k in ('focus', 'highlight', 'click'):
                    if k in sc and not s.page.evaluate('t => __vf.resolve(t)', sc[k]['target'] if k == 'click' else sc[k]):
                        say(f'Skipped {k} in "{sc["caption"]}": not found on the page')
                        shots['scenes'].remove(sc) if k == 'focus' else sc.pop(k)
                        if k == 'focus':
                            break
        (out / 'shots.json').write_text(json.dumps(shots, ensure_ascii=False, indent=2))
        plan, states = s.shoot(shots)
        s.close()
        say(f'Photographed the page ({len(states)} versions of it)')

        for turn in (1, 2):
            film = render.Film(plan, states)
            film.write(video)
            say(f'Rendered take {turn}: {film.total:.1f} seconds, {video.stat().st_size / 1e6:.1f} MB')
            line = {**film.timeline(), 'captions': [{'scene': x['scene'], 'start': round(x['t0'], 1), 'end': round(x['t1'], 1), 'caption': x['text']} for x in film.says]}
            (out / 'timeline.json').write_text(json.dumps(line, ensure_ascii=False, indent=1))
            add_sound(video, line, want, say)
            problems = None if a.no_review else watch(video, line['captions'], shots, turn, say)
            changes = fix(plan, film, problems) if problems and turn == 1 and shots.get('auto_fix', True) else []
            if not changes:
                break
            say('Fixing: ' + '; '.join(changes))
        film.sheet(out / 'stills.jpg')
        ok = True
        say('Done')
    except (capture.ShotListError, gemini.GeminiError) as e:
        say(f'STOPPED: {e}')
    except Exception as e:
        say(f'STOPPED: {type(e).__name__}: {e}')
        raise
    finally:
        (out / 'report.md').write_text(f"# {shots['name']}: {'finished' if ok else 'did not finish'}\n\n" + '\n'.join(f'- {x.strip()}' for x in log) + '\n')
    if not ok:
        sys.exit(1)


if __name__ == '__main__':
    main()
