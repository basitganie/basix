# session.py - remember what you had open (files, split windows, cursor and scroll positions) per project folder.
#
#   basix                 start with no file name: the session saved for the current folder is restored
#   basix file.py         start with a file: nothing is restored (the session is still saved when you quit)
#   :session save         save now            :session load   restore now (also loads the folder's session into a running editor)
#   :session clear        forget this folder's session
#   :sessions             pick from every saved session (switches to that folder)
#
# Tune in ~/.basixrc:
#   basix.session = {'auto_save': True,      # save when you quit
#                    'auto_restore': True,   # restore at start when no file was given
#                    'max_files': 30}
# Only files that exist on disk are remembered; unsaved text is never stored.
import basix
import hashlib
import json
import os
import time

_ss_DIR = os.path.join(os.path.expanduser('~'), '.basix', 'sessions')


def _ss_cfg():
    d = {'auto_save': True, 'auto_restore': True, 'max_files': 30}
    d.update(getattr(basix, 'session', None) or {})
    return d


def _ss_path(cwd=None):
    cwd = os.path.abspath(cwd or os.getcwd())
    return os.path.join(_ss_DIR, hashlib.sha1(cwd.encode('utf-8')).hexdigest()[:12] + '.json')


def _ss_prune(node, keep):
    """drop windows whose file is gone or unnamed; collapse splits that lose a side"""
    if node[0] == 'w':
        return node if node[1] and os.path.isfile(node[1]) else None
    kind, ratio, a, b = node
    a, b = _ss_prune(a, keep), _ss_prune(b, keep)
    if a and b:
        return (kind, ratio, a, b)
    return a or b


def _ss_leaves(node, out):
    if node[0] == 'w':
        out.append(node)
    else:
        _ss_leaves(node[2], out)
        _ss_leaves(node[3], out)
    return out


def _ss_save(args=''):
    try:
        bufs = [os.path.abspath(f) for f, _d in basix.buffer_list() if f and os.path.isfile(f)]
        if not bufs:
            return False
        tree = _ss_prune(basix.layout(), None)
        cur = basix.get_filename()
        data = {'cwd': os.getcwd(), 'saved': time.time(), 'buffers': bufs[:int(_ss_cfg()['max_files'])],
                'current': os.path.abspath(cur) if cur else '', 'layout': tree}
        os.makedirs(_ss_DIR, exist_ok=True)
        with open(_ss_path(), 'w', encoding='utf-8') as f:
            json.dump(data, f)
        if args == 'save':
            basix.set_status('session saved (%d files)' % len(data['buffers']))
        return True
    except Exception as e:
        basix.set_status('session save failed: %s' % e)
        return False


def _ss_open_leaf(leaf):
    _, fn, cx, cy, ro, co, _foc = leaf
    if not (fn and os.path.isfile(fn)):
        return
    basix.open_buffer(fn)
    n = basix.get_numrows()
    basix.set_cursor(min(cy, max(n - 1, 0)), cx)
    basix.set_scroll(ro, co)


def _ss_build(node):
    if node[0] == 'w':
        _ss_open_leaf(node)
        return
    kind, ratio, a, b = node
    basix.split(vertical=(kind == 'v'), ratio=ratio)
    idx = basix.window_index()
    _ss_build(a)
    basix.focus_window(idx + len(_ss_leaves(a, [])))
    _ss_build(b)


def _ss_restore(path=None):
    try:
        with open(path or _ss_path(), encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError):
        return False
    files = [p for p in data.get('buffers', []) if os.path.isfile(p)]
    if not files:
        return False
    try:
        basix.only_window()
        for p in files:                          # open every buffer first so the tab order is the saved one
            basix.open_buffer(p)
        tree = data.get('layout')
        tree = _ss_prune(tree, None) if tree else None
        if tree and tree[0] != 'w':
            basix.open_buffer(files[0])
            _ss_build(tree)
            order = _ss_leaves(tree, [])
            for i, leaf in enumerate(order):
                if leaf[6]:
                    basix.focus_window(i + 1)
                    break
        elif tree:
            _ss_open_leaf(tree)
        elif data.get('current'):
            basix.open_buffer(data['current'])
        return True
    except Exception as e:
        basix.set_status('session restore failed: %s' % e)
        return False


def _ss_fresh():
    """True when the editor was started without a file (a single empty, unnamed, untouched buffer)"""
    bl = basix.buffer_list()
    return len(bl) == 1 and not bl[0][0] and not bl[0][1] and basix.get_numrows() == 1 and not basix.get_line(0)


def _ss_start():
    c = _ss_cfg()
    if c['auto_restore'] and _ss_fresh() and _ss_restore():
        basix.set_status('session restored')


def _ss_quit():
    if _ss_cfg()['auto_save']:
        _ss_save()


def _ss_all():
    out = []
    try:
        names = os.listdir(_ss_DIR)
    except OSError:
        return out
    for n in names:
        p = os.path.join(_ss_DIR, n)
        try:
            with open(p, encoding='utf-8') as f:
                d = json.load(f)
            out.append((d.get('saved', 0), d.get('cwd', ''), len(d.get('buffers', [])), p))
        except (OSError, ValueError):
            continue
    return sorted(out, reverse=True)


def _ss_pick():
    items = []
    for saved, cwd, n, p in _ss_all():
        items.append(('%s   (%d files, %s)' % (cwd, n, time.strftime('%Y-%m-%d %H:%M', time.localtime(saved))), (cwd, p)))
    if not items:
        basix.set_status('no saved sessions yet')
        return

    def go(v):
        cwd, p = v
        if os.path.isdir(cwd):
            os.chdir(cwd)
        _ss_restore(p)
    basix.pick(items, go, title='sessions')


def _ss_cmd(args=''):
    a = (args or '').strip()
    if a in ('', 'save'):
        if not _ss_save('save'):
            basix.set_status('nothing to save (no named files open)')
    elif a == 'load':
        if not _ss_restore():
            basix.set_status('no session saved for ' + os.getcwd())
    elif a == 'clear':
        try:
            os.remove(_ss_path())
            basix.set_status('session cleared')
        except OSError:
            basix.set_status('no session to clear')
    else:
        basix.set_status('usage: :session save | load | clear      :sessions')


basix.command('session', _ss_cmd)
basix.command('sessions', lambda a='': _ss_pick())
basix.on('start', _ss_start)
basix.on('quit', _ss_quit)
