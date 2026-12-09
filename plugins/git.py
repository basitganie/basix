# git.py - git in the editor: gutter marks, blame, hunks, status, log, commit.
#
# Gutter (live, compared with HEAD): green bar = added line, orange bar = changed line, red dash = deleted lines.
#   :blame           who changed the current line (hash, author, date, subject)
#   :hunks           pick a changed hunk of this file and jump to it       :hn  :hp   next / previous hunk
#   :hstage          stage the hunk under the cursor (save the file first)   :hrevert   throw the hunk away (undoable)
#   :gstatus         pick a changed file to open                           :gdiff   diff of this file in :out
#   :glog            pick a commit (shows its stat in :out)                :gcommit message   commit what is staged
#   :gadd            stage the current file                                :gblame on|off   inline blame in the status line
# Tune: basix.git = {'signs': True, 'delay': 0.3, 'max_lines': 20000}
import basix
import difflib
import os
import re
import subprocess
import time

_gt_S = getattr(basix, '_gt_state', None)
if _gt_S is None:
    _gt_S = {'base': {}, 'seen': {}, 'hunks': {}, 'blame': False}
    basix._gt_state = _gt_S


def _gt_cfg():
    d = {'signs': True, 'delay': 0.3, 'max_lines': 20000}
    d.update(getattr(basix, 'git', None) or {})
    return d


def _gt_run(args, cwd, timeout=8, inp=None):
    try:
        r = subprocess.run(['git'] + args, cwd=cwd, capture_output=True, timeout=timeout, input=inp)
        return r.returncode, r.stdout.decode('utf-8', 'replace'), r.stderr.decode('utf-8', 'replace')
    except Exception as e:
        return 1, '', str(e)


def _gt_ctx(fn=None):
    """(abs file, repo-relative path, repo root) or None"""
    fn = fn or basix.get_filename()
    if not fn:
        return None
    ap = os.path.abspath(fn)
    d = os.path.dirname(ap)
    if not os.path.isdir(d):
        return None
    rc, out, _ = _gt_run(['rev-parse', '--show-toplevel'], d, 3)
    if rc != 0:
        return None
    root = out.strip()
    try:
        rel = os.path.relpath(os.path.realpath(ap), os.path.realpath(root)).replace(os.sep, '/')
    except ValueError:
        return None
    return ap, rel, root


def _gt_base(ctx, force=False):
    ap, rel, root = ctx
    if not force and ap in _gt_S['base']:
        return _gt_S['base'][ap]
    rc, out, _ = _gt_run(['show', 'HEAD:' + rel], root, 8)
    base = out.split('\n') if rc == 0 else None          # None = untracked / new file
    if base is not None and base and base[-1] == '':
        base.pop()
    _gt_S['base'][ap] = base
    return base


def _gt_hunks(base, lines):
    """-> [(kind, new_start0, new_end0, old_lines)]  kind: 'add' | 'chg' | 'del'  (new_end exclusive)"""
    if base is None:
        return [('add', 0, len(lines), [])] if lines != [''] else []
    out = []
    sm = difflib.SequenceMatcher(None, base, lines, autojunk=False)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == 'equal':
            continue
        out.append(({'insert': 'add', 'replace': 'chg', 'delete': 'del'}[tag], j1, j2, base[i1:i2]))
    return out


def _gt_signs(hunks, nrows):
    sg = []
    for kind, a, b, old in hunks:
        if kind == 'add':
            sg += [(i, 1) for i in range(a, b)]
        elif kind == 'chg':
            n_old = len(old)
            for i in range(a, b):
                sg.append((i, 2 if i - a < n_old else 1))
            if n_old > b - a:
                sg.append((b - 1, 4))
        else:
            if a < nrows:
                sg.append((a, 3))
            elif nrows:
                sg.append((nrows - 1, 4))
    return sg


def _gt_refresh(force=False):
    if not _gt_cfg()['signs']:
        return
    ctx = _gt_ctx()
    if not ctx:
        return
    text = basix.get_text()
    lines = text.split('\n')
    if lines and lines[-1] == '' and len(lines) > 1:
        lines.pop()
    if len(lines) > _gt_cfg()['max_lines']:
        return
    base = _gt_base(ctx, force)
    h = _gt_hunks(base, lines)
    _gt_S['hunks'][ctx[0]] = h
    basix.set_signs(_gt_signs(h, len(lines)))


def _gt_tick():
    fn = basix.get_filename() or ''
    if not fn:
        return
    ap = os.path.abspath(fn)
    rev = basix.get_rev()
    st = _gt_S['seen'].setdefault(ap, {'rev': -1, 'seen': -2, 't': 0.0})
    now = time.time()
    if rev != st['seen']:
        st['seen'], st['t'] = rev, now
        if st['rev'] != -1:
            return
    if rev == st['rev'] or now - st['t'] < (_gt_cfg()['delay'] if st['rev'] != -1 else 0.0):
        return
    st['rev'] = rev
    _gt_refresh()


def _gt_after_save(arg=None):
    ctx = _gt_ctx()
    if ctx:
        _gt_S['base'].pop(ctx[0], None)
        _gt_S['seen'].pop(ctx[0], None)


def _gt_cur_hunks():
    ctx = _gt_ctx()
    if not ctx:
        basix.set_status('not a git file')
        return None, None
    _gt_refresh()
    return ctx, _gt_S['hunks'].get(ctx[0], [])


def _gt_blame(args=''):
    ctx = _gt_ctx()
    if not ctx:
        basix.set_status('not in a git repository')
        return
    n = basix.get_cursor()[0] + 1
    rc, out, err = _gt_run(['blame', '-L', '%d,%d' % (n, n), '--porcelain', '--', ctx[1]], ctx[2], 6)
    if rc != 0:
        basix.set_status('blame: ' + (err.strip().split('\n')[-1] if err.strip() else 'failed'))
        return
    h = out.split('\n')[0].split()[0]
    f = {}
    for ln in out.split('\n')[1:]:
        if ' ' in ln:
            k, v = ln.split(' ', 1)
            f[k] = v
    if set(h) == {'0'}:
        basix.set_status('line %d: not committed yet' % n)
        return
    when = time.strftime('%Y-%m-%d', time.localtime(int(f.get('author-time', '0'))))
    basix.set_status('%s  %s  %s  %s' % (h[:8], f.get('author', '?'), when, f.get('summary', '')))


def _gt_hunk_label(h, lines_cache):
    kind, a, b, old = h
    return '%s  line %d  (+%d -%d)' % ({'add': 'added  ', 'chg': 'changed', 'del': 'deleted'}[kind], a + 1, b - a, len(old))


def _gt_hunks_cmd(args=''):
    ctx, hs = _gt_cur_hunks()
    if ctx is None:
        return
    if not hs:
        basix.set_status('no changes in this file')
        return
    items = [(_gt_hunk_label(h, None) + '   ' + (basix.get_line(min(h[1], basix.get_numrows() - 1)).strip()[:60]), h[1]) for h in hs]
    basix.pick(items, lambda l: basix.set_cursor(l, 0), title='hunks', filter=False)


def _gt_jump(d):
    ctx, hs = _gt_cur_hunks()
    if ctx is None or not hs:
        if ctx is not None:
            basix.set_status('no changes in this file')
        return
    cur = basix.get_cursor()[0]
    starts = sorted({h[1] for h in hs})
    if d > 0:
        nxt = [s for s in starts if s > cur]
        t = nxt[0] if nxt else starts[0]
    else:
        prv = [s for s in starts if s < cur]
        t = prv[-1] if prv else starts[-1]
    basix.set_cursor(min(t, basix.get_numrows() - 1), 0)


def _gt_find_hunk():
    ctx, hs = _gt_cur_hunks()
    if ctx is None:
        return None, None
    cur = basix.get_cursor()[0]
    for h in hs:
        kind, a, b, old = h
        if a <= cur < max(b, a + 1):
            return ctx, h
    basix.set_status('no hunk under the cursor')
    return ctx, None


def _gt_revert(args=''):
    ctx, h = _gt_find_hunk()
    if not h:
        return
    kind, a, b, old = h
    for _ in range(b - a):                         # remove the new lines, then put the old ones back
        basix.delete_line(a)
    if basix.get_numrows() == 0:
        basix.insert_line(0, '')
    for i, ln in enumerate(old):
        basix.insert_line(a + i, ln)
    if basix.get_numrows() > 1 and not old and a == 0 and kind == 'add' and basix.get_line(basix.get_numrows() - 1) == '':
        pass
    basix.set_cursor(min(a, basix.get_numrows() - 1), 0)
    _gt_refresh()
    basix.set_status('hunk reverted (u to undo)')


def _gt_stage(args=''):
    ctx, h = _gt_find_hunk()
    if not h:
        return
    ap, rel, root = ctx
    for b_, dirty in basix.buffer_list():
        if b_ and os.path.abspath(b_) == ap and dirty:
            basix.set_status('save the file first (:w), then :hstage')
            return
    kind, a, b, old = h
    rc, out, err = _gt_run(['diff', '-U0', '--no-color', '--', rel], root, 8)
    if rc not in (0, 1) or not out:
        basix.set_status('nothing to stage (already staged?)')
        return
    head, _, body = out.partition('\n@@')
    pieces = re.split(r'(?m)^(?=@@ )', '@@' + body)
    cur = basix.get_cursor()[0] + 1
    chosen = None
    for p in pieces:
        m = re.match(r'@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@', p)
        if not m:
            continue
        s0, ln = int(m.group(1)), int(m.group(2) if m.group(2) is not None else 1)
        if s0 <= cur < s0 + max(ln, 1) or (ln == 0 and s0 in (cur - 1, cur)):
            chosen = p
            break
    if not chosen:
        basix.set_status('hunk differs from the index: use :gdiff')
        return
    patch = head + '\n' + chosen
    rc, _o, err = _gt_run(['apply', '--cached', '--recount', '--unidiff-zero', '-'], root, 8, patch.encode('utf-8'))
    basix.set_status('hunk staged' if rc == 0 else 'stage failed: ' + err.strip().split('\n')[-1])


def _gt_status(args=''):
    ctx = _gt_ctx() or (None, None, os.getcwd())
    root = ctx[2]
    rc, out, err = _gt_run(['status', '--porcelain', '-b'], root, 8)
    if rc != 0:
        basix.set_status('not a git repository')
        return
    items, branch = [], ''
    for ln in out.split('\n'):
        if ln.startswith('##'):
            branch = ln[3:].split('...')[0]
        elif len(ln) > 3:
            code, path = ln[:2], ln[3:].split(' -> ')[-1].strip('"')
            items.append(('%s  %s' % (code, path), os.path.join(root, path)))
    if not items:
        basix.set_status('clean (%s)' % branch)
        return
    basix.pick(items, lambda p: basix.open_buffer(p), title='git ' + branch)


def _gt_diff(args=''):
    ctx = _gt_ctx()
    if not ctx:
        basix.set_status('not in a git repository')
        return
    rc, out, err = _gt_run(['diff', '--no-color', 'HEAD', '--', ctx[1]], ctx[2], 8)
    print(out or '(no differences)')
    basix.set_status('diff printed to :out (F6 toggles the panel)')


def _gt_log(args=''):
    ctx = _gt_ctx() or (None, None, os.getcwd())
    rc, out, err = _gt_run(['log', '--pretty=format:%h|%an|%ad|%s', '--date=short', '-300'], ctx[2], 8)
    if rc != 0:
        basix.set_status('not a git repository')
        return
    items = []
    for ln in out.split('\n'):
        p = ln.split('|', 3)
        if len(p) == 4:
            items.append(('%s  %s  %-12.12s  %s' % (p[0], p[2], p[1], p[3]), p[0]))

    def show(h):
        rc2, o2, _e = _gt_run(['show', '--stat', '--no-color', h], ctx[2], 8)
        print(o2)
        basix.set_status('commit %s in :out' % h)
    basix.pick(items, show, title='log')


def _gt_commit(args=''):
    msg = (args or '').strip()
    if not msg:
        basix.set_status('usage: :gcommit message')
        return
    ctx = _gt_ctx() or (None, None, os.getcwd())
    rc, out, err = _gt_run(['commit', '-m', msg], ctx[2], 20)
    basix.set_status(('committed: ' + out.strip().split('\n')[0]) if rc == 0 else 'commit failed: ' + (err or out).strip().split('\n')[0])
    _gt_S['base'].clear()


def _gt_add(args=''):
    ctx = _gt_ctx()
    if not ctx:
        basix.set_status('not in a git repository')
        return
    rc, out, err = _gt_run(['add', '--', ctx[1]], ctx[2], 8)
    basix.set_status('staged ' + ctx[1] if rc == 0 else 'add failed: ' + err.strip())


def _gt_blame_toggle(args=''):
    a = (args or '').strip()
    _gt_S['blame'] = (a != 'off') if a else not _gt_S['blame']
    basix.set_status('inline blame ' + ('on' if _gt_S['blame'] else 'off'))


_gt_last = {'line': -1, 'fn': ''}


def _gt_inline():
    if not _gt_S['blame']:
        return
    c = basix.get_cursor()[0]
    fn = basix.get_filename() or ''
    if (c, fn) == (_gt_last['line'], _gt_last['fn']):
        return
    _gt_last['line'], _gt_last['fn'] = c, fn
    _gt_blame()


basix.command('blame', _gt_blame)
basix.command('hunks', _gt_hunks_cmd)
basix.command('hn', lambda a='': _gt_jump(1))
basix.command('hp', lambda a='': _gt_jump(-1))
basix.command('hstage', _gt_stage)
basix.command('hrevert', _gt_revert)
basix.command('gstatus', _gt_status)
basix.command('gdiff', _gt_diff)
basix.command('glog', _gt_log)
basix.command('gcommit', _gt_commit)
basix.command('gadd', _gt_add)
basix.command('gblame', _gt_blame_toggle)
basix.on('tick', _gt_tick)
basix.on('tick', _gt_inline)
basix.on('save', _gt_after_save)
basix.on('open', _gt_after_save)
