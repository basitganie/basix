# ~/.basix/plugins/lsp.py - Language Server Protocol client for Basix
#
#   diagnostics   squiggles under errors/warnings, a gutter bar and the message in the status line
#   completion    popup after '.', '->', '::' and after 3 typed characters (words + server results)
#   K             hover: type/docs for the symbol under the cursor (shown in the output panel)
#   F12 / :def    go to definition
#   :lsp          show running servers      :lsprestart   restart all servers
#
# Servers are started on demand, if they are installed and on PATH:
#   C/C++ clangd | Python pylsp, pyright-langserver, jedi-language-server | Rust rust-analyzer
#   Go gopls | JS/TS typescript-language-server --stdio
# Any other language: basix.lsp_extensions = {'.zig': 'zig'}; basix.lsp_servers = {'zig': ['zls']}
# Override or add in ~/.basixrc:
#   basix.lsp_servers = {'c': ['clangd', '--background-index'], 'python': [['pyright-langserver', '--stdio']]}
#   (use None / [] to disable a language)
import basix, os, re, json, time, shutil, queue, threading, subprocess, traceback
from urllib.parse import urlparse
from urllib.request import url2pathname
from pathlib import Path

if not hasattr(basix, 'get_rev') or not hasattr(basix, 'set_diagnostics'):
    raise RuntimeError('lsp.py needs a newer Basix build (missing basix.get_rev / set_diagnostics)')

_LSP = getattr(basix, '_lsp_state', None)
if _LSP is None:                       # survives :reload so running servers are not orphaned
    _LSP = {'servers': {}, 'failed': set(), 'names': {}, 'edit': {}, 'cache': None}
    basix._lsp_state = _LSP

_LSP_DEFAULTS = {
    'c': [['clangd']], 'cpp': [['clangd']],
    'python': [['pylsp'], ['pyright-langserver', '--stdio'], ['jedi-language-server']],
    'rust': [['rust-analyzer']], 'go': [['gopls']],
    'javascript': [['typescript-language-server', '--stdio']],
    'typescript': [['typescript-language-server', '--stdio']],
    'java': [['jdtls']], 'kotlin': [['kotlin-language-server']], 'csharp': [['csharp-ls']],
    'dart': [['dart', 'language-server', '--protocol=lsp']], 'swift': [['sourcekit-lsp']],
    'php': [['intelephense', '--stdio']], 'ruby': [['solargraph', 'stdio']], 'lua': [['lua-language-server']],
    'html': [['vscode-html-language-server', '--stdio']], 'css': [['vscode-css-language-server', '--stdio']],
    'json': [['vscode-json-language-server', '--stdio']], 'yaml': [['yaml-language-server', '--stdio']],
}
_LSP_EXT = {
    '.c': 'c', '.h': 'c', '.cpp': 'cpp', '.cc': 'cpp', '.cxx': 'cpp', '.hpp': 'cpp',
    '.py': 'python', '.pyw': 'python', '.rs': 'rust', '.go': 'go',
    '.js': 'javascript', '.mjs': 'javascript', '.jsx': 'javascriptreact',
    '.ts': 'typescript', '.tsx': 'typescriptreact',
    '.java': 'java', '.kt': 'kotlin', '.kts': 'kotlin', '.cs': 'csharp', '.dart': 'dart', '.swift': 'swift',
    '.php': 'php', '.rb': 'ruby', '.lua': 'lua', '.html': 'html', '.htm': 'html', '.css': 'css',
    '.json': 'json', '.yaml': 'yaml', '.yml': 'yaml',
}
_LSP_MARKERS = ('.git', 'compile_commands.json', 'pyproject.toml', 'setup.py', 'Cargo.toml', 'go.mod', 'package.json')


def _lsp_uri(path):
    return Path(path).as_uri()


def _lsp_path(uri):
    return url2pathname(urlparse(uri).path)


def _lsp_u16(text, bcol):
    """byte offset in a line -> UTF-16 code units (what LSP uses)"""
    return len(text.encode('utf-8')[:bcol].decode('utf-8', 'ignore').encode('utf-16-le')) // 2


def _lsp_bytecol(text, c16):
    u = b = 0
    for ch in text:
        if u >= c16:
            break
        u += 2 if ord(ch) > 0xFFFF else 1
        b += len(ch.encode('utf-8'))
    return b


class _LspServer:
    def __init__(self, key, cmd, root):
        self.key, self.cmd, self.root = key, cmd, root
        self.q = queue.Queue()
        self.cbs = {}
        self.nid = 0
        self.ready = False
        self.dead = False
        self.docs = {}
        kw = {}
        if os.name == 'nt':
            kw['creationflags'] = 0x08000000      # no console window
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, cwd=root, **kw)
        threading.Thread(target=self._read, daemon=True).start()
        uri = _lsp_uri(root)
        self.request('initialize', {
            'processId': os.getpid(), 'rootUri': uri, 'rootPath': root,
            'workspaceFolders': [{'uri': uri, 'name': os.path.basename(root) or 'root'}],
            'clientInfo': {'name': 'basix'},
            'capabilities': {
                'textDocument': {
                    'synchronization': {'didSave': False},
                    'publishDiagnostics': {'relatedInformation': False},
                    'completion': {'completionItem': {'snippetSupport': False}},
                    'hover': {'contentFormat': ['plaintext', 'markdown']},
                    'definition': {'linkSupport': False}},
                'workspace': {'configuration': True}}}, self._inited)

    # ---- transport (reader thread only fills the queue; everything else runs on the editor thread)
    def _read(self):
        out = self.proc.stdout
        try:
            while True:
                n = None
                while True:
                    line = out.readline()
                    if not line:
                        raise EOFError
                    line = line.strip()
                    if not line:
                        break
                    k, _, v = line.decode('ascii', 'ignore').partition(':')
                    if k.lower() == 'content-length':
                        n = int(v)
                if n is None:
                    continue
                body = out.read(n)
                if len(body) < n:
                    raise EOFError
                self.q.put(json.loads(body.decode('utf-8')))
        except Exception:
            pass
        self.q.put(None)

    def _send(self, msg):
        if self.dead:
            return
        msg['jsonrpc'] = '2.0'
        data = json.dumps(msg, separators=(',', ':')).encode('utf-8')
        try:
            self.proc.stdin.write(b'Content-Length: %d\r\n\r\n' % len(data) + data)
            self.proc.stdin.flush()
        except Exception:
            self.dead = True

    def request(self, method, params, cb=None):
        self.nid += 1
        msg = {'id': self.nid, 'method': method}
        if params is not None:
            msg['params'] = params
        if cb:
            self.cbs[self.nid] = cb
        self._send(msg)
        return self.nid

    def notify(self, method, params):
        msg = {'method': method}
        if params is not None:
            msg['params'] = params
        self._send(msg)

    def call(self, method, params, timeout=0.5):
        box = []
        self.request(method, params, lambda r, e: box.append(r))
        end = time.time() + timeout
        while not box and not self.dead and time.time() < end:
            self.pump()
            time.sleep(0.004)
        return box[0] if box else None

    def pump(self):
        while True:
            try:
                msg = self.q.get_nowait()
            except queue.Empty:
                return
            if msg is None:
                self.dead = True
                _lsp_on_dead(self)
                return
            try:
                self._handle(msg)
            except Exception:
                traceback.print_exc()

    def _handle(self, msg):
        m = msg.get('method')
        if m:
            if 'id' in msg:                                   # request from the server
                res = None
                if m == 'workspace/configuration':
                    res = [None] * len(msg.get('params', {}).get('items', []))
                self._send({'id': msg['id'], 'result': res})
            elif m == 'textDocument/publishDiagnostics':
                _lsp_diagnostics(msg.get('params', {}))
            elif m == 'window/showMessage':
                basix.set_status('LSP: ' + str(msg.get('params', {}).get('message', ''))[:150])
        elif 'id' in msg:
            cb = self.cbs.pop(msg['id'], None)
            if cb:
                cb(msg.get('result'), msg.get('error'))

    def _inited(self, result, error):
        if error:
            self.dead = True
            basix.set_status('LSP: %s failed to initialize' % self.cmd[0])
            return
        self.ready = True
        self.notify('initialized', {})
        basix.set_status('LSP: %s ready' % os.path.basename(self.cmd[0]))

    def stop(self):
        try:
            self.request('shutdown', None)
            self.notify('exit', None)
            end = time.time() + 0.4
            while self.proc.poll() is None and time.time() < end:
                time.sleep(0.02)
            if self.proc.poll() is None:
                self.proc.terminate()
        except Exception:
            pass
        self.dead = True


def _lsp_on_dead(server):
    for k, s in list(_LSP['servers'].items()):
        if s is server:
            _LSP['failed'].add(k)
            basix.set_status('LSP: %s exited (:lsprestart to retry)' % os.path.basename(server.cmd[0]))


def _lsp_lang(fn):
    ext = os.path.splitext(fn)[1].lower()
    mine = getattr(basix, 'lsp_extensions', None) or {}        # basix.lsp_extensions = {'.zig': 'zig'}
    return mine.get(ext) or _LSP_EXT.get(ext)


def _lsp_root(fn):
    start = cur = os.path.dirname(os.path.abspath(fn))
    while True:
        for m in _LSP_MARKERS:
            if os.path.exists(os.path.join(cur, m)):
                return cur
        parent = os.path.dirname(cur)
        if parent == cur:
            return start
        cur = parent


def _lsp_commands(key):
    cfg = getattr(basix, 'lsp_servers', None) or {}
    if key in cfg:
        c = cfg[key]
        if not c:
            return []
        return [list(c)] if isinstance(c[0], str) else [list(x) for x in c]
    return _LSP_DEFAULTS.get(key, [])


def _lsp_server(fn):
    """-> (server, languageId); starts the server on first use"""
    lang = _lsp_lang(fn)
    if not lang:
        return None, None
    key = lang.replace('react', '')
    root = _lsp_root(fn)
    k = (key, root)
    s = _LSP['servers'].get(k)
    if s and not s.dead:
        return s, lang
    if s or k in _LSP['failed']:
        return None, lang
    cands = _lsp_commands(key)
    for cmd in cands:
        exe = shutil.which(cmd[0])
        if not exe:
            continue
        try:
            _LSP['servers'][k] = _LspServer(key, [exe] + cmd[1:], root)
            return _LSP['servers'][k], lang
        except Exception:
            traceback.print_exc()
    _LSP['failed'].add(k)
    if cands:
        basix.set_status('LSP: no %s server found (install %s)' % (key, ' or '.join(c[0] for c in cands)))
    return None, lang


def _lsp_sync(fn, s, lang):
    """make sure the server has the current text of the current buffer; returns its uri"""
    path = os.path.abspath(fn)
    uri = _lsp_uri(path)
    rev = basix.get_rev()
    _LSP['names'][path] = fn
    _LSP['names'][os.path.realpath(path)] = fn
    d = s.docs.get(path)
    if d is None:
        s.docs[path] = {'v': 1, 'rev': rev}
        s.notify('textDocument/didOpen', {'textDocument': {
            'uri': uri, 'languageId': lang, 'version': 1, 'text': basix.get_text()}})
    elif d['rev'] != rev:
        d['v'] += 1
        d['rev'] = rev
        s.notify('textDocument/didChange', {'textDocument': {'uri': uri, 'version': d['v']},
                                            'contentChanges': [{'text': basix.get_text()}]})
    return uri


def _lsp_diagnostics(p):
    path = _lsp_path(p.get('uri', ''))
    fn = _LSP['names'].get(os.path.abspath(path)) or _LSP['names'].get(os.path.realpath(path))
    if fn is None:
        return
    out = []
    for d in p.get('diagnostics', []):
        r = d.get('range', {})
        a, b = r.get('start', {}), r.get('end', {})
        out.append((a.get('line', 0), a.get('character', 0), b.get('line', 0), b.get('character', 0),
                    d.get('severity', 1), str(d.get('message', ''))))
    basix.set_diagnostics(fn, out)


def _lsp_tick():
    for s in list(_LSP['servers'].values()):
        s.pump()
    fn = basix.get_filename()
    if not fn:
        return
    s, lang = _lsp_server(fn)
    if not s or not s.ready:
        return
    path = os.path.abspath(fn)
    d = s.docs.get(path)
    if d is None:
        _lsp_sync(fn, s, lang)
        return
    rev = basix.get_rev()
    if d['rev'] != rev:                                  # debounce: send once typing pauses
        now = time.time()
        last = _LSP['edit'].get(path)
        if not last or last[0] != rev:
            _LSP['edit'][path] = (rev, now)
        elif now - last[1] > 0.35:
            _lsp_sync(fn, s, lang)


def _lsp_pos():
    row, cx = basix.get_cursor()
    return {'line': row, 'character': _lsp_u16(basix.get_line(row), cx)}


def _lsp_word(item):
    txt = (item.get('textEdit') or {}).get('newText') or item.get('insertText') or item.get('label', '')
    if item.get('insertTextFormat') == 2 or '$' in txt:      # snippet -> use the plain name
        txt = item.get('filterText') or item.get('label', '')
    m = re.search(r'[A-Za-z_]\w*', txt)
    return m.group(0) if m else None


def _lsp_parse(res):
    items = res.get('items', []) if isinstance(res, dict) else res
    incomplete = bool(res.get('isIncomplete')) if isinstance(res, dict) else False
    items = sorted(items or [], key=lambda i: i.get('sortText') or i.get('label', ''))
    words, seen = [], set()
    for it in items:
        w = _lsp_word(it)
        if w and w not in seen:
            seen.add(w)
            words.append(w)
        if len(words) >= 400:
            break
    return words, incomplete


def _lsp_word_start(row, cx):
    b = basix.get_line(row).encode('utf-8')[:cx]
    return cx - len(re.search(rb'[A-Za-z0-9_\x80-\xff]*$', b).group(0))


def _lsp_complete(prefix):
    """called by the popup on every keystroke; answers from cache, else asks the server and,
    if the answer is slow, re-opens the popup when it arrives"""
    fn = basix.get_filename()
    if not fn:
        return []
    s, lang = _lsp_server(fn)
    if not s or not s.ready:
        return []
    row, cx = basix.get_cursor()
    path = os.path.abspath(fn)
    key = (path, row, cx - len(prefix.encode('utf-8')))
    c = _LSP['cache']
    if c and c[0] == key and not c[3] and prefix.lower().startswith(c[1]):
        words = c[2]                                      # complete list for this word start: filter locally
    else:
        uri = _lsp_sync(fn, s, lang)
        box, late = [], [False]

        def done(res, err):
            if res is None:
                return
            words, inc = _lsp_parse(res)
            if words:
                _LSP['cache'] = (key, prefix.lower(), words, inc)
            box.append(words)
            if late[0] and words and basix.get_mode() == 'insert':
                r2, c2 = basix.get_cursor()
                if (os.path.abspath(basix.get_filename() or ''), r2, _lsp_word_start(r2, c2)) == key:
                    basix.complete()                       # still at the same spot: show the popup now

        s.request('textDocument/completion', {'textDocument': {'uri': uri}, 'position': _lsp_pos(),
                                              'context': {'triggerKind': 1}}, done)
        end = time.time() + 0.15
        while not box and not s.dead and time.time() < end:
            s.pump()
            time.sleep(0.004)
        if not box:
            late[0] = True
            return []
        words = box[0]
    pl = prefix.lower()
    return [w for w in words if not pl or w.lower().startswith(pl)][:50]


def _lsp_request_at(method):
    fn = basix.get_filename()
    if not fn:
        basix.set_status('LSP: file has no name')
        return None
    s, lang = _lsp_server(fn)
    if not s or not s.ready:
        basix.set_status('LSP: no server ready for this file (:lsp)')
        return None
    uri = _lsp_sync(fn, s, lang)
    return s.call(method, {'textDocument': {'uri': uri}, 'position': _lsp_pos()}, 2.0)


def _lsp_flat(x):
    if isinstance(x, str):
        return x
    if isinstance(x, dict):
        return x.get('value', '')
    if isinstance(x, list):
        return '\n'.join(_lsp_flat(i) for i in x)
    return ''


def _lsp_hover(args=''):
    res = _lsp_request_at('textDocument/hover')
    text = _lsp_flat(res.get('contents')).strip() if res else ''
    if not text:
        basix.set_status('LSP: no hover information here')
        return
    basix.ex('clear')
    print(text)
    basix.set_status('hover: ' + text.splitlines()[0][:150])


def _lsp_definition(args=''):
    res = _lsp_request_at('textDocument/definition')
    if not res:
        basix.set_status('LSP: no definition found')
        return
    loc = res[0] if isinstance(res, list) else res
    uri = loc.get('uri') or loc.get('targetUri')
    rng = loc.get('range') or loc.get('targetSelectionRange') or loc.get('targetRange')
    if not uri or not rng:
        basix.set_status('LSP: no definition found')
        return
    path = _lsp_path(uri)
    line, c16 = rng['start']['line'], rng['start']['character']
    fn = basix.get_filename()
    if not fn or os.path.realpath(path) != os.path.realpath(fn):
        rel = os.path.relpath(path)
        basix.open_buffer(path if rel.startswith('..') else rel)
    text = basix.get_line(line) if line < basix.get_numrows() else ''
    basix.set_cursor(line, _lsp_bytecol(text, c16))


def _lsp_status(args=''):
    fn = basix.get_filename()
    lang = _lsp_lang(fn) if fn else None
    print('file: %s' % (fn or '[No Name] (save it with :w name so the extension is known)'))
    if fn and not lang:
        print('language: not supported by lsp.py (known: ' + ' '.join(sorted(_LSP_EXT)) + ')')
    elif lang:
        key = lang.replace('react', '')
        cmds = _lsp_commands(key)
        print('language: %s' % lang)
        for cmd in cmds:
            print('  server %-34s %s' % (' '.join(cmd), shutil.which(cmd[0]) or 'NOT FOUND on PATH'))
        if not cmds:
            print('  no server configured for %s (basix.lsp_servers = {%r: [...]})' % (key, key))
    ss = _LSP['servers']
    if not ss:
        print('no servers running (they start once a supported file is open and its server is installed)')
    for (key, root), s in ss.items():
        print('%-10s %-5s %s  [%s]  %d doc(s)' % (key, 'ready' if s.ready else ('dead' if s.dead else 'init'),
                                                  ' '.join(s.cmd), root, len(s.docs)))
    for key, root in sorted(_LSP['failed']):
        print('failed: %s in %s (install the server, then :lsprestart)' % (key, root))
    print('PATH=' + os.environ.get('PATH', ''))


def _lsp_restart(args=''):
    for s in list(_LSP['servers'].values()):
        s.stop()
    _LSP['servers'].clear()
    _LSP['failed'].clear()
    _LSP['cache'] = None
    _LSP['edit'].clear()
    for fn in set(_LSP['names'].values()):
        basix.set_diagnostics(fn, [])
    basix.set_status('LSP: restarting servers on next tick')


def _lsp_shutdown(*a):
    for s in list(_LSP['servers'].values()):
        s.stop()


basix.completer(_lsp_complete)
basix.on('tick', _lsp_tick)
basix.on('quit', _lsp_shutdown)
basix.map('K', lambda: _lsp_hover(), 'n')
basix.map('F12', lambda: _lsp_definition(), 'n')
basix.command('lsp', _lsp_status)
basix.command('lsprestart', _lsp_restart)
basix.command('hover', _lsp_hover)
basix.command('def', _lsp_definition)
