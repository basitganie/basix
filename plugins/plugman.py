# plugman.py - plugin manager.
#
#   :pm                    pick a plugin: edit it, enable / disable it, restore the bundled version, delete it
#   :pm list               print every plugin with its state in the output panel
#   :pm enable|disable <name>      (changes apply after :reload)
#   :pm new <name>         create a new plugin from a template and open it
#
# Disabling renames  name.py  to  name.py.off  (the loader only reads *.py), so nothing is lost.
# Bundled plugins that you never edited are updated automatically when Basix is upgraded; ones you edited are left alone.
import basix
import glob
import hashlib
import os

_pm_DIR = os.path.join(os.path.expanduser('~'), '.basix', 'plugins')
_pm_EMB = {'example.py': '_EXAMPLE', 'runner.py': '_RUNNER', 'lsp.py': None, 'htmlcss.py': '_HTMLCSS', 'languages.py': '_LANGS',
           'recorder.py': '_RECORDER', 'finder.py': '_FINDER', 'session.py': '_SESSION', 'treesitter.py': '_TS', 'git.py': '_GIT',
           'palette.py': '_PALETTE', 'plugman.py': '_PLUGMAN', 'snippets.py': '_SNIPPETS'}
_pm_TEMPLATE = '''# %s - a Basix plugin.  Loaded at startup (and by :reload) from ~/.basix/plugins.
# Prefix top-level names (_%s_...) - all plugins share one namespace.
import basix


def hello(args=''):
    """say hello (this docstring shows up in the command palette)"""
    basix.set_status('hello from %s ' + args)


basix.command('%s', hello)          # :%s [args]
'''


def _pm_sha(t):
    return hashlib.sha1(t.encode('utf-8')).hexdigest()


def _pm_hashes():
    h = {}
    try:
        for ln in open(os.path.join(_pm_DIR, '.hashes')).read().split('\n'):
            if ' ' in ln:
                k, v = ln.split(' ', 1)
                h[k] = v
    except OSError:
        pass
    return h


def _pm_bundled(name):
    """embedded source text of a bundled plugin, or None"""
    return getattr(basix, '_bundled', {}).get(name)


def _pm_scan():
    rows = {}
    for f in glob.glob(os.path.join(_pm_DIR, '*.py')):
        rows[os.path.basename(f)] = True
    for f in glob.glob(os.path.join(_pm_DIR, '*.py.off')):
        rows[os.path.basename(f)[:-4]] = False
    for n in _pm_EMB:                         # bundled but deleted
        rows.setdefault(n, None)
    out = []
    hs = _pm_hashes()
    for n in sorted(rows):
        st = rows[n]
        p = os.path.join(_pm_DIR, n + ('' if st else '.off'))
        bundled = n in _pm_EMB
        mod = ''
        if st is not None and bundled:
            try:
                cur = open(p, encoding='utf-8', errors='replace').read()
                mod = '' if hs.get(n) == _pm_sha(cur) else 'edited'
            except OSError:
                pass
        out.append((n, st, bundled, mod, p))
    return out


def _pm_label(r):
    n, st, bundled, mod, _p = r
    state = {True: 'on ', False: 'off', None: 'gone'}[st]
    tag = ('bundled' if bundled else 'yours') + ((', ' + mod) if mod else '')
    return '[%-4s] %-18s %s' % (state, n, tag)


def _pm_set(name, on):
    a, b = os.path.join(_pm_DIR, name), os.path.join(_pm_DIR, name + '.off')
    try:
        if on and os.path.exists(b):
            os.replace(b, a)
        elif not on and os.path.exists(a):
            os.replace(a, b)
        else:
            basix.set_status('%s: nothing to change' % name)
            return
    except OSError as e:
        basix.set_status('plugin manager: %s' % e)
        return
    basix.set_status('%s %s - run :reload to apply' % (name, 'enabled' if on else 'disabled'))


def _pm_restore(name):
    src = _pm_bundled(name)
    if not src:
        basix.set_status('no bundled copy of %s' % name)
        return
    p = os.path.join(_pm_DIR, name)
    if os.path.exists(p):
        with open(p + '.old', 'w', encoding='utf-8') as f:
            f.write(open(p, encoding='utf-8', errors='replace').read())
    with open(p, 'w', encoding='utf-8') as f:
        f.write(src)
    if os.path.exists(p + '.off'):
        os.remove(p + '.off')
    hs = _pm_hashes()
    hs[name] = _pm_sha(src)
    with open(os.path.join(_pm_DIR, '.hashes'), 'w') as f:
        f.write('\n'.join(k + ' ' + v for k, v in sorted(hs.items())))
    basix.set_status('%s restored to the bundled version (old one: %s.old) - :reload to apply' % (name, name))


def _pm_delete(name):
    for suffix in ('', '.off'):
        p = os.path.join(_pm_DIR, name + suffix)
        if os.path.exists(p):
            os.replace(p, p + '.deleted')
    basix.set_status('%s moved to %s.deleted - :reload to apply' % (name, name))


def _pm_actions(r):
    n, st, bundled, mod, p = r
    acts = []
    if st is not None:
        acts.append(('disable' if st else 'enable', lambda: _pm_set(n, not st)))
        acts.append(('edit', lambda: basix.open_buffer(p)))
    if bundled and (mod or st is None or st is False):
        acts.append(('restore the bundled version', lambda: _pm_restore(n)))
    if st is not None and not bundled:
        acts.append(('delete (kept as .deleted)', lambda: _pm_delete(n)))
    acts.append(('reload all plugins now', lambda: basix.ex('reload')))
    return acts


def _pm_pick():
    rows = _pm_scan()
    by = {_pm_label(r): r for r in rows}

    def chosen(lbl):
        r = by.get(lbl)
        if not r:
            return
        acts = _pm_actions(r)
        d = dict(acts)
        basix.pick([(a, a) for a, _f in acts], lambda a: d[a](), title=r[0])
    basix.pick([(l, l) for l in by], chosen, title='plugins')


def _pm_new(name):
    name = os.path.splitext(name.strip())[0]
    if not name.isidentifier():
        basix.set_status('usage: :pm new <name>  (letters, digits, _)')
        return
    p = os.path.join(_pm_DIR, name + '.py')
    if os.path.exists(p):
        basix.set_status('%s.py already exists' % name)
    else:
        with open(p, 'w', encoding='utf-8') as f:
            f.write(_pm_TEMPLATE % (name + '.py', name[:3], name, name, name))
    basix.open_buffer(p)


def _pm_cmd(args=''):
    a = (args or '').split(None, 1)
    if not a:
        _pm_pick()
    elif a[0] == 'list':
        basix.ex('out')
        for r in _pm_scan():
            print(_pm_label(r))
    elif a[0] in ('enable', 'disable') and len(a) > 1:
        n = a[1].strip()
        _pm_set(n if n.endswith('.py') else n + '.py', a[0] == 'enable')
    elif a[0] == 'new' and len(a) > 1:
        _pm_new(a[1])
    else:
        basix.set_status('usage: :pm | :pm list | :pm enable|disable <name> | :pm new <name>')


basix.command('pm', _pm_cmd)
