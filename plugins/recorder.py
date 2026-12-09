# recorder.py - record your editing session and turn it into a code animation.
#
#   :record            start recording the current file (edits are sampled ~10x/second)
#   :recstop [speed]   stop; writes  <file>.rec.py  (a readable animation script) and plays it
#   :recplay           play the last recording again          :anim <file>.rec.py   works too
#   :animexport out.mp4   export what is playing (needs ffmpeg), or  basix --anim x.rec.py --export out.mp4
#
# The script is plain basix.anim Python, so you can edit it afterwards: add callouts, highlights, camera moves,
# change the pace, cut steps.  Between steps it contains  "# --- step N ---"  markers to make that easy.
#
# Tune in ~/.basixrc:
#   basix.recorder = {'speed': 1.0,        # playback speed (2.0 = twice as fast)
#                     'idle': 1.0,         # longest pause kept between bursts of typing (seconds)
#                     'gap': 0.6,          # pause that separates two bursts
#                     'size': (1280, 720), 'fps': 30, 'font_size': 28, 'theme': 0,
#                     'autoplay': True}
import basix
import difflib
import os
import time
import traceback

_S = getattr(basix, '_rec_state', None)
if _S is None:                                   # survives :reload
    _S = {'on': False, 'snaps': [], 'rev': -1, 'file': '', 't0': 0.0, 'last': None}
    basix._rec_state = _S


def _cfg():
    d = {'speed': 1.0, 'idle': 1.0, 'gap': 0.6, 'max_burst': 12.0, 'size': (1280, 720), 'fps': 30,
         'font_size': 28, 'theme': 0, 'autoplay': True, 'min_cps': 8, 'max_cps': 90}
    d.update(getattr(basix, 'recorder', None) or {})
    return d


def _tick():
    if not _S['on'] or (basix.get_filename() or '') != _S['file']:
        return
    rev = basix.get_rev()
    if rev == _S['rev']:
        return
    _S['rev'] = rev
    text = basix.get_text()
    if text != _S['snaps'][-1][1]:
        _S['snaps'].append((time.time() - _S['t0'], text))
        basix.set_status('REC  %d edits   (:recstop to finish)' % (len(_S['snaps']) - 1))


def _bursts(snaps, gap, max_burst):
    """group snapshots that follow each other closely -> [(t_first, t_last, before_text, after_text)]"""
    out, before, cur = [], snaps[0][1], None
    for t, text in snaps[1:]:
        if cur and t - cur[1] <= gap and t - cur[0] <= max_burst:
            cur[1], cur[3] = t, text
        else:
            if cur:
                out.append(tuple(cur))
                before = cur[3]
            cur = [t, t, before, text]
    if cur:
        out.append(tuple(cur))
    return out


def _ops(a_text, b_text):
    """line-level edit operations turning a_text into b_text, in the order they must be applied"""
    A, B = a_text.split('\n'), b_text.split('\n')
    ops = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, A, B, autojunk=False).get_opcodes():
        if tag == 'equal':
            continue
        if tag == 'delete':
            ops.append(('delete', j1 + 1, j1 + (i2 - i1)))
        elif tag == 'insert':
            ops.append(('insert', j1, '\n'.join(B[j1:j2])))
        else:
            n = min(i2 - i1, j2 - j1)
            for k in range(n):
                old, new, ln = A[i1 + k], B[j1 + k], j1 + k + 1
                if new.startswith(old) and len(new) > len(old):
                    ops.append(('extend', ln, new[len(old):]))
                elif old != new:
                    ops.append(('replace', ln, new))
            if i2 - i1 > n:
                ops.append(('delete', j1 + n + 1, j1 + (i2 - i1)))
            elif j2 - j1 > n:
                ops.append(('insert', j1 + n, '\n'.join(B[j1 + n:j2])))
    return ops


def _lit(text):
    if "'''" not in text and '\\' not in text and not text.endswith("'"):
        return "'''" + text + "'''"
    return repr(text)


def _compile(snaps, name, cfg):
    sp = float(cfg['speed']) or 1.0
    L = ['# Recorded by Basix on %s from %s.' % (time.strftime('%Y-%m-%d %H:%M'), name),
         '# Plain Python: edit it, add callouts / highlights / camera moves, then  :anim  or  :animexport out.mp4',
         '', 'INITIAL = ' + _lit(snaps[0][1]), '',
         's = A.Scene(text=INITIAL, name=%r, size=%r, fps=%d, font_size=%d, theme=%d, visible=True)' % (
             name, tuple(cfg['size']), cfg['fps'], cfg['font_size'], cfg['theme']),
         's.wait(0.8)']
    prev_end = None
    for n, (t0, t1, before, after) in enumerate(_bursts(snaps, cfg['gap'], cfg['max_burst']), 1):
        ops = _ops(before, after)
        if not ops:
            continue
        if prev_end is not None:
            idle = min(max(t0 - prev_end, 0.0), cfg['idle']) / sp
            if idle >= 0.15:
                L.append('s.wait(%.2f)' % idle)
        prev_end = t1
        chars = sum(len(o[2]) + (1 if o[0] == 'insert' else 0) for o in ops if o[0] in ('extend', 'insert'))
        span = max(t1 - t0, 0.5)
        cps = int(max(cfg['min_cps'], min(cfg['max_cps'], (chars / span) * sp))) if chars else 30
        L.append('')
        L.append('# --- step %d (%.1fs of real time, %d chars typed) ---' % (n, t1 - t0, chars))
        for kind, a, b in ops:
            if kind == 'extend':
                L.append('s.extend(%d, %r, cps=%d)' % (a, b, cps))
            elif kind == 'insert':
                L.append('s.insert(%d, %r, cps=%d, dur=0.25)' % (a, b, cps))
            elif kind == 'replace':
                L.append('s.replace(%d, %r, how=\'fade\', dur=0.3)' % (a, b))
            else:
                L.append('s.delete(%s, dur=0.3)' % (('(%d, %d)' % (a, b)) if b != a else str(a)))
    L += ['', 's.wait(1.5)', '']
    return '\n'.join(L)


def _start(args):
    if _S['on']:
        basix.set_status('already recording (:recstop to finish)')
        return
    _S.update(on=True, snaps=[(0.0, basix.get_text())], rev=basix.get_rev(), file=basix.get_filename() or '',
              t0=time.time())
    basix.set_status('REC  started - edit the file, then :recstop')


def _stop(args):
    if not _S['on']:
        basix.set_status('not recording (:record to start)')
        return
    _tick()
    _S['on'] = False
    snaps = _S['snaps']
    if len(snaps) < 2:
        basix.set_status('nothing recorded (no edits)')
        return
    cfg = _cfg()
    arg = (args or '').strip()
    if arg:
        try:
            cfg['speed'] = float(arg)
        except ValueError:
            pass
    fn = _S['file']
    name = os.path.basename(fn) if fn else 'untitled.txt'
    path = (os.path.splitext(fn)[0] if fn else os.path.abspath('untitled')) + '.rec.py'
    try:
        with open(path, 'w', encoding='utf-8') as f:
            f.write(_compile(snaps, name, cfg))
    except Exception:
        traceback.print_exc()
        basix.set_status('could not write the recording (details: :out)')
        return
    _S['last'] = path
    basix.set_status('recorded %d edits -> %s' % (len(snaps) - 1, os.path.basename(path)))
    if cfg['autoplay'] and '_anim_run' in globals():
        globals()['_anim_run'](path)


def _play(args):
    if _S['last'] and os.path.exists(_S['last']) and '_anim_run' in globals():
        globals()['_anim_run'](_S['last'])
    else:
        basix.set_status('no recording yet (:record, edit, :recstop)')


basix.command('record', _start)
basix.command('recstop', _stop)
basix.command('recplay', _play)
basix.on('tick', _tick)
