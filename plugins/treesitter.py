# treesitter.py - accurate syntax colours from real parse trees (tree-sitter) instead of the keyword scanner.
#
# Needs the pip packages for the Python Basix embeds (the same interpreter version it was built with):
#     python3 -m pip install tree-sitter tree-sitter-python tree-sitter-javascript tree-sitter-c ...
# Grammar packages known to this plugin: python javascript typescript tsx c cpp rust go java json html css bash ruby
# php c-sharp lua toml yaml.   Anything not installed simply keeps the built-in colours.
#
#   :ts            show status (python, tree-sitter, which grammars are available, on/off)
#   :ts on|off     enable / disable for this session       :ts install   print the pip command for the missing grammars
#
# Tune in ~/.basixrc:
#   basix.treesitter = {'enabled': True, 'delay': 0.12,          # re-parse this long after the last edit (seconds)
#                       'max_bytes': 2_000_000,                  # larger files keep the built-in colours
#                       'langs': None}                           # e.g. ['python', 'c'] to restrict
#   basix.ts_extensions = {'.mjs': 'javascript', '.h': 'c'}      # extra file extension -> grammar name
import basix
import importlib
import os
import time

_ts_HL = {'comment': 1, 'string': 5, 'number': 6, 'constant.numeric': 6, 'keyword': 3, 'type': 8, 'function': 7,
          'constant': 9, 'attribute': 4, 'module': 8, 'label': 4, 'tag': 3, 'property': 0, 'escape': 4,
          'variable.builtin': 4, 'constant.builtin': 4, 'function.builtin': 4, 'type.builtin': 4,
          'string.escape': 4, 'string.special': 4, 'embedded': 0, 'operator': 0, 'punctuation': 0}
# grammar name -> (module, language function)
_ts_MODS = {'python': ('tree_sitter_python', 'language'), 'javascript': ('tree_sitter_javascript', 'language'),
            'typescript': ('tree_sitter_typescript', 'language_typescript'), 'tsx': ('tree_sitter_typescript', 'language_tsx'),
            'c': ('tree_sitter_c', 'language'), 'cpp': ('tree_sitter_cpp', 'language'), 'rust': ('tree_sitter_rust', 'language'),
            'go': ('tree_sitter_go', 'language'), 'java': ('tree_sitter_java', 'language'), 'json': ('tree_sitter_json', 'language'),
            'html': ('tree_sitter_html', 'language'), 'css': ('tree_sitter_css', 'language'), 'bash': ('tree_sitter_bash', 'language'),
            'ruby': ('tree_sitter_ruby', 'language'), 'php': ('tree_sitter_php', 'language_php'),
            'c-sharp': ('tree_sitter_c_sharp', 'language'), 'lua': ('tree_sitter_lua', 'language'),
            'toml': ('tree_sitter_toml', 'language'), 'yaml': ('tree_sitter_yaml', 'language')}
_ts_PIP = {'typescript': 'tree-sitter-typescript', 'tsx': 'tree-sitter-typescript', 'c-sharp': 'tree-sitter-c-sharp'}
_ts_EXT = {'.py': 'python', '.pyw': 'python', '.js': 'javascript', '.mjs': 'javascript', '.cjs': 'javascript',
           '.jsx': 'javascript', '.ts': 'typescript', '.tsx': 'tsx', '.c': 'c', '.h': 'c', '.cpp': 'cpp', '.cc': 'cpp',
           '.cxx': 'cpp', '.hpp': 'cpp', '.hh': 'cpp', '.rs': 'rust', '.go': 'go', '.java': 'java', '.json': 'json',
           '.html': 'html', '.htm': 'html', '.css': 'css', '.sh': 'bash', '.bash': 'bash', '.rb': 'ruby', '.php': 'php',
           '.cs': 'cs', '.lua': 'lua', '.toml': 'toml', '.yml': 'yaml', '.yaml': 'yaml'}
_ts_EXT['.cs'] = 'c-sharp'

_ts_S = getattr(basix, '_ts_state', None)
if _ts_S is None:                                   # survives :reload
    _ts_S = {'on': True, 'langs': {}, 'bufs': {}, 'err': '', 'lib': None}
    basix._ts_state = _ts_S


def _ts_cfg():
    d = {'enabled': True, 'delay': 0.12, 'max_bytes': 2000000, 'langs': None}
    d.update(getattr(basix, 'treesitter', None) or {})
    return d


def _ts_lib():
    if _ts_S['lib'] is None:
        try:
            _ts_S['lib'] = importlib.import_module('tree_sitter')
        except Exception as e:
            _ts_S['lib'] = False
            _ts_S['err'] = 'py-tree-sitter not installed (%s)' % e
    return _ts_S['lib']


def _ts_load(name):
    """-> (Parser, Query) or None"""
    if name in _ts_S['langs']:
        return _ts_S['langs'][name]
    res = None
    lib = _ts_lib()
    if lib and name in _ts_MODS:
        try:
            modname, fn = _ts_MODS[name]
            mod = importlib.import_module(modname)
            lang = lib.Language(getattr(mod, fn)())
            qsrc = getattr(mod, 'HIGHLIGHTS_QUERY', None)
            if qsrc is None and name in ('typescript', 'tsx'):
                qsrc = getattr(importlib.import_module('tree_sitter_javascript'), 'HIGHLIGHTS_QUERY', None)
            if qsrc:
                if name in ('typescript', 'tsx'):                      # the TS query extends the JS one
                    try:
                        qsrc = getattr(importlib.import_module('tree_sitter_javascript'), 'HIGHLIGHTS_QUERY', '') + '\n' + qsrc
                    except Exception:
                        pass
                res = (lib.Parser(lang), lib.Query(lang, qsrc))
        except Exception as e:
            _ts_S['err'] = '%s: %s' % (name, e)
    _ts_S['langs'][name] = res
    return res


def _ts_lang_for(fn):
    ext = os.path.splitext(fn or '')[1].lower()
    name = (getattr(basix, 'ts_extensions', None) or {}).get(ext) or _ts_EXT.get(ext)
    allowed = _ts_cfg()['langs']
    if name and allowed is not None and name not in allowed:
        return None
    return name


def _ts_class(cap):
    while cap:
        if cap in _ts_HL:
            return _ts_HL[cap]
        if '.' not in cap:
            break
        cap = cap.rsplit('.', 1)[0]
    return 0


def _ts_spans(parser, query, text):
    data = text.encode('utf-8')
    tree = parser.parse(data)
    lib = _ts_lib()
    caps = []                                   # (pattern_index, start_byte, end_byte, cls, start_point, end_point)
    try:
        cur = lib.QueryCursor(query)
        for pidx, d in cur.matches(tree.root_node):
            for name, nodes in d.items():
                if name.startswith('_'):
                    continue
                c = _ts_class(name)
                if not c:
                    continue
                for n in (nodes if isinstance(nodes, list) else [nodes]):
                    caps.append((pidx, n.start_point, n.end_point, c))
    except AttributeError:                       # older py-tree-sitter (<0.25): query.matches(node)
        for pidx, d in query.matches(tree.root_node):
            for name, nodes in d.items():
                c = _ts_class(name)
                if not c or name.startswith('_'):
                    continue
                for n in (nodes if isinstance(nodes, list) else [nodes]):
                    caps.append((pidx, n.start_point, n.end_point, c))
    caps.sort(key=lambda t: t[0])               # later patterns win, like most editors
    lines = data.split(b'\n')
    out = []
    for _p, (sr, sc), (er, ec), c in caps:
        if sr == er:
            out.append((sr, sc, ec, c))
        else:
            out.append((sr, sc, len(lines[sr]) if sr < len(lines) else sc, c))
            for r in range(sr + 1, min(er, len(lines))):
                out.append((r, 0, len(lines[r]), c))
            if er < len(lines):
                out.append((er, 0, ec, c))
    return out


def _ts_tick():
    if not _ts_S['on'] or not _ts_cfg()['enabled']:
        return
    fn = basix.get_filename() or ''
    key = os.path.abspath(fn) if fn else ''
    if not key:
        return
    rev = basix.get_rev()
    st = _ts_S['bufs'].setdefault(key, {'rev': -1, 'seen': -1, 't': 0.0})
    now = time.time()
    if rev != st['seen']:
        st['seen'], st['t'] = rev, now
        return
    if rev == st['rev'] or now - st['t'] < _ts_cfg()['delay']:
        return
    name = _ts_lang_for(fn)
    pq = _ts_load(name) if name else None
    st['rev'] = rev
    if not pq:
        return
    text = basix.get_text()
    if len(text) > _ts_cfg()['max_bytes']:
        return
    try:
        basix.set_spans(_ts_spans(pq[0], pq[1], text))
    except Exception as e:
        _ts_S['err'] = '%s: %s' % (name, e)
        basix.set_status('tree-sitter error (disabled for this session): %s' % e)
        _ts_S['on'] = False


def _ts_cmd(args=''):
    a = (args or '').strip()
    if a == 'on':
        _ts_S['on'] = True
        for v in _ts_S['bufs'].values():
            v['rev'] = -1
        basix.set_status('tree-sitter on')
        return
    if a == 'off':
        _ts_S['on'] = False
        basix.clear_spans()
        basix.set_status('tree-sitter off (built-in colours)')
        return
    avail, missing = [], []
    if _ts_lib():
        for n in _ts_MODS:
            (avail if _ts_load(n) else missing).append(n)
    if a == 'install' or not _ts_lib():
        pk = ['tree-sitter'] + sorted({_ts_PIP.get(n, 'tree-sitter-' + n) for n in (missing or _ts_MODS)})
        print('python3 -m pip install ' + ' '.join(pk))
        basix.set_status('pip command printed in :out (use the same Python version Basix embeds)')
        return
    fn = basix.get_filename() or ''
    nm = _ts_lang_for(fn)
    basix.set_status('tree-sitter %s | here: %s%s | grammars: %s%s' % (
        'on' if _ts_S['on'] else 'off', nm or '-', '' if nm in avail else ' (not installed)' if nm else '',
        ' '.join(avail) or 'none', ('   %s' % _ts_S['err']) if _ts_S['err'] else ''))


basix.command('ts', _ts_cmd)
basix.on('tick', _ts_tick)
