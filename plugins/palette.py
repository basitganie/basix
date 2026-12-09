# palette.py - command palette: one fuzzy list of every command, key binding and option.
#
#   Ctrl+Shift+P  or  :palette [text]     open it (type to filter; Enter runs / fills in the command line)
#
# Entries:  [cmd] a ":" command (runs at once, or opens the command line with the name filled in if it takes arguments)
#           [key] a key binding (Enter runs it when it is safe to, otherwise just tells you the key)
#           [opt] an option (on/off options toggle, numbers open  :set name=  for you to finish)
# What you ran last comes first, so the list gets to know you.  Your own commands from ~/.basixrc / plugins show up too:
# put a one-line docstring on the function you pass to basix.command() and it becomes the description.
import basix
import json
import os

_pl_HIST = os.path.join(os.path.expanduser('~'), '.basix', 'palette.json')

# name -> (usage shown, description).  A usage with a space after the name means "takes arguments".
_pl_CMDS = {
    'w': ('w [file]', 'save'), 'wq': ('wq', 'save and close'), 'x': ('x', 'save and close'), 'wa': ('wa', 'save all files'),
    'q': ('q', 'close this window / buffer / quit'), 'q!': ('q!', 'quit without saving'), 'qa': ('qa', 'quit if nothing is unsaved'),
    'qa!': ('qa!', 'quit everything without saving'),
    'e': ('e <file>', 'open a file'), 'enew': ('enew', 'new empty buffer'), 'bn': ('bn', 'next buffer'), 'bp': ('bp', 'previous buffer'),
    'bd': ('bd', 'close this buffer'), 'bd!': ('bd!', 'close this buffer, discard changes'), 'ls': ('ls', 'list buffers'),
    'sp': ('sp [file]', 'split window horizontally'), 'vs': ('vs [file]', 'split window vertically'),
    'close': ('close', 'close this window'), 'only': ('only', 'close all other windows'),
    'tree': ('tree [dir]', 'file tree sidebar (Ctrl+E)'), 'mcall': ('mcall', 'multi-cursor: select every match of the word'),
    'set': ('set <option>=<n>', 'change an option'), 'theme': ('theme <0-2>', 'colour theme'), 'zoom': ('zoom [-]', 'bigger / smaller text'),
    'ln': ('ln', 'toggle line numbers'), 'nohl': ('nohl', 'clear search highlight'), 'sort': ('sort', 'sort the selected lines'),
    'trim': ('trim', 'strip trailing whitespace'), 'py': ('py <code>', 'run a Python expression'), 'source': ('source <file>', 'run a Python file'),
    'out': ('out', 'show / hide the output panel (F6)'), 'terminal': ('terminal [cmd|new|kill]', 'integrated terminal panel (Ctrl+`): show / hide, run cmd, restart, kill'), 'clear': ('clear', 'clear the output panel'), 'pwd': ('pwd', 'print the working folder'),
    'cd': ('cd <dir>', 'change the working folder'), 'term': ('term [cmd]', 'same as :terminal'), 'help': ('help', 'short help'),
    'reload': ('reload', 'reload .basixrc and plugins'), 'plugins': ('plugins', 'list plugins'),
    'anim': ('anim <script.py>', 'play a code animation'), 'animplay': ('animplay', 'replay the animation'),
    'animexport': ('animexport <out.mp4>', 'export the animation to video / PNG frames'),
    'files': ('files [text]', 'fuzzy-open a project file (Ctrl+P)'), 'bufs': ('bufs', 'switch buffer (Ctrl+B)'),
    'recent': ('recent', 'recently opened files'), 'lines': ('lines [text]', 'jump to a line of this file (Ctrl+L)'),
    'grep': ('grep [text]', 'search the project (Ctrl+G)'),
    'greplace': ('greplace /a/b/[pwri]', 'replace in this file; p = whole project, w = whole word, r = regex, i = ignore case'),
    'session': ('session save|load|clear', 'save / restore open files and windows'), 'sessions': ('sessions', 'pick a saved project session'),
    'record': ('record', 'start recording your edits as an animation'), 'recstop': ('recstop [speed]', 'stop recording and play it back'),
    'recplay': ('recplay', 'play the last recording'),
    'ts': ('ts [on|off|install]', 'tree-sitter highlighting status / switch'),
    'blame': ('blame', 'who changed this line'), 'gblame': ('gblame [on|off]', 'inline blame in the status line'),
    'hunks': ('hunks', 'list changed hunks of this file'), 'hn': ('hn', 'next changed hunk'), 'hp': ('hp', 'previous changed hunk'),
    'hstage': ('hstage', 'git: stage the hunk under the cursor'), 'hrevert': ('hrevert', 'git: undo the hunk under the cursor'),
    'gstatus': ('gstatus', 'git: changed files'), 'gdiff': ('gdiff', 'git: diff of this file'), 'glog': ('glog', 'git: recent commits'),
    'gadd': ('gadd', 'git: stage this file'), 'gcommit': ('gcommit <message>', 'git: commit staged changes'),
    'palette': ('palette', 'this palette'),
    'snip': ('snip [name]', 'insert a snippet (picker lists the ones for this file type; Tab expands a typed trigger)'),
    'snipedit': ('snipedit', 'edit your own snippets (~/.basix/snippets.json)'),
    'rename': ('rename [new]', 'LSP: rename symbol everywhere (F2)'), 'refs': ('refs', 'LSP: find references'), 'symbols': ('symbols', 'LSP: symbols of this file'),
    'problems': ('problems', 'LSP: all errors and warnings'), 'dn': ('dn', 'next diagnostic'), 'dp': ('dp', 'previous diagnostic'),
    'format': ('format', 'LSP: format the file'), 'fmtsave': ('fmtsave on|off', 'format on save'), 'actions': ('actions', 'LSP: code actions / quick fixes'),
    'pm': ('pm [list|enable|disable|new]', 'plugin manager'),
}
_pl_KEYS = [
    ('Ctrl+P', 'fuzzy-open a project file', '<C-p>'), ('Ctrl+G', 'search the project', '<C-g>'), ('Ctrl+B', 'switch buffer', '<C-b>'),
    ('Ctrl+L', 'jump to a line of this file', '<C-l>'), ('Ctrl+E', 'file tree sidebar (focus / back)', '<C-e>'),
    ('Ctrl+Shift+P', 'command palette', None), ('Ctrl+S', 'save', '<C-s>'), ('Ctrl+Q', 'quit', None), ('Ctrl+F  or  /', 'search', '<C-f>'),
    ('Ctrl+Z / Ctrl+Y', 'undo / redo', None), ('Ctrl+O', 'open a file (:e prompt)', '<C-o>'), ('Ctrl+V', 'paste', None),
    ('Ctrl+D', 'multi-cursor: select word / add next match', '<C-d>'), ('Alt+Up / Alt+Down', 'multi-cursor: add a cursor above / below', None),
    ('Ctrl+W then s v w h j k l c o = + - < >', 'window commands (split, move, close, resize)', '<C-w>'),
    ('Ctrl+Tab / Ctrl+PageDown', 'next buffer', None), ('Ctrl+`', 'terminal panel: show / focus / hide', '<C-`>'), ('F6', 'show / hide the output panel', None), ('F9', 'run the file', '<F9>'),
    ('F11', 'fullscreen', None), ('Ctrl +  /  Ctrl -', 'zoom text', None), ('Ctrl+Space', 'completion popup (insert mode)', None),
    ('K', 'LSP hover (normal mode)', 'K'), ('F12', 'LSP go to definition', '<F12>'), ('n / N / *', 'next / previous match / search word', None),
    ('v / V', 'visual mode (character / line)', None), ('zc / zo / za', 'fold: close / open / toggle the block at the cursor', None), ('zM / zR', 'fold: close all / open all', None),
    ('Tab', 'expand the snippet trigger before the cursor, then jump to the next stop (Shift+Tab back)', '<Tab>'), ('. / u / Ctrl+R', 'repeat / undo / redo', None), ('q<letter> / @<letter>', 'record / play a macro', None),
    (':  /  prompt: Left Right Home End Del', 'edit the command line (Ctrl+Left/Right word, Ctrl+A/E start/end, Ctrl+W word back, Ctrl+U/K clear before/after)', None),
    ('drag a window border', 'resize (snaps; hold Alt to resize freely); double-click maximises', None),
    ('drag a window title', 'move a window: middle = swap, quarters = dock', None),
]
_pl_OPTS = {
    'line_numbers': 'line numbers (0 off, 1 on, 2 relative)', 'auto_indent': 'keep indentation on new lines', 'auto_pairs': 'auto-close brackets and quotes',
    'highlight_curline': 'highlight the current line', 'tab_to_spaces': 'insert spaces for Tab', 'tab_stop': 'tab width', 'theme': 'colour theme 0-2',
    'colorscheme': 'colour theme 0-2', 'ignorecase': 'ignore case when searching', 'incsearch': 'search while typing', 'show_whitespace': 'show spaces as dots',
    'font_size': 'text size in pt', 'toolbar': 'on-screen key toolbar (touch)', 'autosave': 'save automatically', 'bracket_match': 'highlight matching bracket',
    'autocomplete': 'completion popup while typing', 'showfps': 'frames per second in the status bar',
}


def _pl_load():
    try:
        with open(_pl_HIST, encoding='utf-8') as f:
            d = json.load(f)
            return d if isinstance(d, list) else []
    except Exception:
        return []


def _pl_note(key):
    h = [k for k in _pl_load() if k != key][:59]
    h.insert(0, key)
    try:
        os.makedirs(os.path.dirname(_pl_HIST), exist_ok=True)
        with open(_pl_HIST, 'w', encoding='utf-8') as f:
            json.dump(h, f)
    except OSError:
        pass


def _pl_entries():
    ents = []                                           # (label, key, action)
    seen = set()
    for name, doc in basix.user_commands():
        if name in seen:
            continue
        seen.add(name)
        usage, desc = _pl_CMDS.get(name, (name, (doc or '').strip().split('\n')[0] or 'plugin command'))
        ents.append(('[cmd]  :%-26s %s' % (usage, desc), 'cmd:' + name, ('cmd', name, usage)))
    for name, (usage, desc) in _pl_CMDS.items():
        if name in seen:
            continue
        seen.add(name)
        ents.append(('[cmd]  :%-26s %s' % (usage, desc), 'cmd:' + name, ('cmd', name, usage)))
    for keys, desc, feed in _pl_KEYS:
        ents.append(('[key]  %-26s %s' % (keys, desc), 'key:' + keys, ('key', keys, feed)))
    cur = dict(basix.options())
    for name, val in sorted(cur.items()):
        ents.append(('[opt]  %-26s %s' % ('%s = %s' % (name, val), _pl_OPTS.get(name, '')), 'opt:' + name, ('opt', name, val)))
    for mode, key in basix.maps():
        if not any(e[1] == 'map:' + mode + key for e in ents):
            ents.append(('[key]  %-26s %s' % (key + ' (' + {'n': 'normal', 'i': 'insert', 'v': 'visual'}[mode] + ')', 'mapped by a plugin / .basixrc'), 'map:' + mode + key, ('map', key, None)))
    hist = _pl_load()
    rank = {k: i for i, k in enumerate(hist)}
    ents.sort(key=lambda e: rank.get(e[1], 10 ** 6))    # stable: unused entries keep their order
    return ents


def _pl_run(act):
    kind = act[0]
    if kind == 'cmd':
        _n, name, usage = act[1], act[1], act[2]
        if ' ' in usage:                                # takes arguments: let the user finish the line
            basix.prompt(':', name + ' ')
        else:
            basix.ex(name)
    elif kind == 'key':
        if act[2]:
            basix.feed(act[2])
        else:
            basix.set_status('key: ' + act[1])
    elif kind == 'opt':
        name, val = act[1], act[2]
        if val in (0, 1) and name not in ('line_numbers', 'theme', 'colorscheme'):
            basix.set_option(name, 1 - val)
            basix.set_status('%s = %d' % (name, 1 - val))
        else:
            basix.prompt(':', 'set %s=' % name)
    else:
        basix.set_status('key: ' + act[1])


def _pl_open(args=''):
    ents = _pl_entries()
    by_label = {e[0]: e for e in ents}

    def go(v):
        e = by_label.get(v)
        if not e:
            return
        _pl_note(e[1])
        _pl_run(e[2])
    basix.pick([(e[0], e[0]) for e in ents], go, title='palette', initial=(args or '').strip())


basix.command('palette', _pl_open)
