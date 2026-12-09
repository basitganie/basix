# snippets.py - tab-triggered snippets with tab stops, defaults and mirrors.
#
#   type a trigger (e.g. "def", "for", "main") in insert mode and press Tab
#   Tab / Shift+Tab   jump to the next / previous tab stop  ($1, $2 ... then $0, the final cursor position)
#   :snip             pick a snippet for this file type and insert it         :snip <trigger>   insert by name
#   :snipedit         open your snippet file (~/.basix/snippets.json) for editing
#
# Snippet syntax:  $1 ${2:default text} $0     the same number twice = a mirror (it follows what you type at the first one)
#                  \t = one indent level, newlines keep the current line's indentation.
#                  $FILE (file name without extension)   $DATE (YYYY-MM-DD)
# A tab stop with default text: on arrival the default is removed so you can just type; if you jump on without typing,
# the default is put back.
#
# Add your own in ~/.basix/snippets.json:
#     {"python": {"pt": {"body": "print(${1:x})$0", "desc": "print"}},  "all": {"todo": "TODO($1): $0"}}
# or in ~/.basixrc:   basix.snippets = {'c': {'pf': 'printf("$1\\n");$0'}}
# Languages: python c cpp javascript typescript rust go java sh html lua ruby, and "all" (every file).
import basix
import json
import os
import re
import time

_sn_USER = os.path.join(os.path.expanduser('~'), '.basix', 'snippets.json')
_sn_EXT = {'.py': 'python', '.pyw': 'python', '.c': 'c', '.h': 'c', '.cpp': 'cpp', '.cc': 'cpp', '.cxx': 'cpp', '.hpp': 'cpp',
           '.js': 'javascript', '.mjs': 'javascript', '.jsx': 'javascript', '.ts': 'typescript', '.tsx': 'typescript',
           '.rs': 'rust', '.go': 'go', '.java': 'java', '.sh': 'sh', '.bash': 'sh', '.html': 'html', '.htm': 'html',
           '.lua': 'lua', '.rb': 'ruby'}
_sn_FALLBACK = {'cpp': ['c'], 'typescript': ['javascript'], 'java': [], 'html': []}

_sn_BUILTIN = {
    'all': {
        'todo': ('TODO($1): $0', 'TODO comment'), 'date': ('$DATE', 'today'),
    },
    'python': {
        'def': ('def ${1:name}(${2:args}):\n\t${3:pass}$0', 'function'),
        'class': ('class ${1:Name}:\n\tdef __init__(self${2:, args}):\n\t\t${3:pass}$0', 'class'),
        'if': ('if ${1:condition}:\n\t$0', 'if'), 'elif': ('elif ${1:condition}:\n\t$0', 'elif'), 'else': ('else:\n\t$0', 'else'),
        'for': ('for ${1:item} in ${2:items}:\n\t$0', 'for loop'), 'while': ('while ${1:condition}:\n\t$0', 'while loop'),
        'try': ('try:\n\t${1:pass}\nexcept ${2:Exception} as ${3:e}:\n\t$0', 'try / except'),
        'with': ('with ${1:open(path)} as ${2:f}:\n\t$0', 'with'), 'main': ("def main():\n\t$0\n\n\nif __name__ == '__main__':\n\tmain()", 'main guard'),
        'ifmain': ("if __name__ == '__main__':\n\t$0", 'main guard'), 'lc': ('[${1:x} for ${2:x} in ${3:items}]$0', 'list comprehension'),
        'imp': ('import ${1:module}$0', 'import'), 'from': ('from ${1:module} import ${2:name}$0', 'from import'),
        'pr': ('print(${1:value})$0', 'print'), 'dc': ('@dataclass\nclass ${1:Name}:\n\t${2:field}: ${3:int}$0', 'dataclass'),
    },
    'c': {
        'main': ('int main(int argc, char **argv) {\n\t$0\n\treturn 0;\n}', 'main'),
        'inc': ('#include <${1:stdio.h}>$0', 'include <>'), 'incl': ('#include "${1:file.h}"$0', 'include ""'),
        'if': ('if (${1:condition}) {\n\t$0\n}', 'if'), 'else': ('else {\n\t$0\n}', 'else'),
        'for': ('for (int ${1:i} = 0; $1 < ${2:n}; $1++) {\n\t$0\n}', 'for loop'),
        'while': ('while (${1:condition}) {\n\t$0\n}', 'while'), 'do': ('do {\n\t$0\n} while (${1:condition});', 'do while'),
        'sw': ('switch (${1:value}) {\ncase ${2:x}:\n\t$0\n\tbreak;\ndefault:\n\tbreak;\n}', 'switch'),
        'fn': ('${1:void} ${2:name}(${3:void}) {\n\t$0\n}', 'function'),
        'st': ('typedef struct {\n\t$0\n} ${1:Name};', 'typedef struct'),
        'enum': ('typedef enum {\n\t$0\n} ${1:Name};', 'typedef enum'),
        'once': ('#ifndef ${1:FILE_H}\n#define $1\n\n$0\n\n#endif /* $1 */', 'include guard'),
        'pf': ('printf("${1:%d}\\n"${2:, x});$0', 'printf'),
    },
    'javascript': {
        'fn': ('function ${1:name}(${2:args}) {\n\t$0\n}', 'function'), 'af': ('const ${1:name} = (${2:args}) => {\n\t$0\n};', 'arrow function'),
        'if': ('if (${1:condition}) {\n\t$0\n}', 'if'), 'for': ('for (let ${1:i} = 0; $1 < ${2:n}; $1++) {\n\t$0\n}', 'for loop'),
        'forof': ('for (const ${1:item} of ${2:items}) {\n\t$0\n}', 'for of'), 'log': ('console.log(${1:value});$0', 'console.log'),
        'cls': ('class ${1:Name} {\n\tconstructor(${2:args}) {\n\t\t$0\n\t}\n}', 'class'),
        'try': ('try {\n\t$1\n} catch (${2:e}) {\n\t$0\n}', 'try / catch'), 'imp': ("import ${1:name} from '${2:module}';$0", 'import'),
        'aw': ('const ${1:result} = await ${2:promise};$0', 'await'),
    },
    'typescript': {
        'int': ('interface ${1:Name} {\n\t$0\n}', 'interface'), 'type': ('type ${1:Name} = $0;', 'type alias'),
    },
    'rust': {
        'fn': ('fn ${1:name}(${2:args}) ${3:-> ${4:()} }{\n\t$0\n}', 'function'), 'main': ('fn main() {\n\t$0\n}', 'main'),
        'st': ('struct ${1:Name} {\n\t$0\n}', 'struct'), 'impl': ('impl ${1:Name} {\n\t$0\n}', 'impl'),
        'match': ('match ${1:value} {\n\t${2:pattern} => $0,\n\t_ => {}\n}', 'match'), 'for': ('for ${1:item} in ${2:iter} {\n\t$0\n}', 'for'),
        'test': ('#[test]\nfn ${1:name}() {\n\t$0\n}', 'test'), 'pl': ('println!("${1:{}}"${2:, x});$0', 'println!'),
        'derive': ('#[derive(${1:Debug, Clone})]$0', 'derive'),
    },
    'go': {
        'main': ('package main\n\nfunc main() {\n\t$0\n}', 'main'), 'func': ('func ${1:name}(${2:args}) ${3:error} {\n\t$0\n}', 'function'),
        'for': ('for ${1:i} := 0; $1 < ${2:n}; $1++ {\n\t$0\n}', 'for'), 'forr': ('for ${1:_}, ${2:v} := range ${3:items} {\n\t$0\n}', 'for range'),
        'if': ('if ${1:condition} {\n\t$0\n}', 'if'), 'iferr': ('if err != nil {\n\t${1:return err}\n}$0', 'if err'),
        'st': ('type ${1:Name} struct {\n\t$0\n}', 'struct'), 'pl': ('fmt.Println(${1:value})$0', 'Println'),
    },
    'java': {
        'main': ('public static void main(String[] args) {\n\t$0\n}', 'main'), 'sout': ('System.out.println(${1:value});$0', 'println'),
        'class': ('public class ${1:Name} {\n\t$0\n}', 'class'), 'for': ('for (int ${1:i} = 0; $1 < ${2:n}; $1++) {\n\t$0\n}', 'for'),
        'if': ('if (${1:condition}) {\n\t$0\n}', 'if'), 'try': ('try {\n\t$1\n} catch (${2:Exception} e) {\n\t$0\n}', 'try / catch'),
    },
    'sh': {
        'sb': ('#!/usr/bin/env bash\nset -euo pipefail\n\n$0', 'shebang'), 'if': ('if ${1:[[ condition ]]}; then\n\t$0\nfi', 'if'),
        'for': ('for ${1:i} in ${2:items}; do\n\t$0\ndone', 'for'), 'fn': ('${1:name}() {\n\t$0\n}', 'function'),
        'case': ('case ${1:\\$var} in\n\t${2:pattern})\n\t\t$0\n\t\t;;\nesac', 'case'),
    },
    'html': {
        'html5': ('<!doctype html>\n<html lang="en">\n<head>\n\t<meta charset="utf-8">\n\t<meta name="viewport" content="width=device-width, initial-scale=1">\n\t<title>${1:Title}</title>\n</head>\n<body>\n\t$0\n</body>\n</html>', 'HTML5 page'),
        'div': ('<div class="${1:name}">\n\t$0\n</div>', 'div'), 'a': ('<a href="${1:#}">${2:text}</a>$0', 'link'),
        'ul': ('<ul>\n\t<li>${1:item}</li>$0\n</ul>', 'list'), 'img': ('<img src="${1:src}" alt="${2:}">$0', 'image'),
        'script': ('<script src="${1:file.js}"></script>$0', 'script'), 'link': ('<link rel="stylesheet" href="${1:style.css}">$0', 'stylesheet'),
    },
    'lua': {
        'fn': ('function ${1:name}(${2:args})\n\t$0\nend', 'function'), 'for': ('for ${1:i} = 1, ${2:n} do\n\t$0\nend', 'for'),
        'if': ('if ${1:condition} then\n\t$0\nend', 'if'),
    },
    'ruby': {
        'def': ('def ${1:name}${2:(args)}\n\t$0\nend', 'method'), 'class': ('class ${1:Name}\n\t$0\nend', 'class'),
        'each': ('${1:items}.each do |${2:x}|\n\t$0\nend', 'each'), 'if': ('if ${1:condition}\n\t$0\nend', 'if'),
    },
}

_sn_S = getattr(basix, '_sn_state', None)
if _sn_S is None:
    _sn_S = {'sess': None}
    basix._sn_state = _sn_S


def _sn_lang():
    fn = basix.get_filename() or ''
    return _sn_EXT.get(os.path.splitext(fn)[1].lower())


def _sn_norm(v):
    if isinstance(v, str):
        return (v, '')
    if isinstance(v, dict):
        return (v.get('body', ''), v.get('desc', ''))
    if isinstance(v, (list, tuple)) and v:
        return (v[0], v[1] if len(v) > 1 else '')
    return ('', '')


def _sn_table(lang=None):
    """trigger -> (body, desc) for this file type (later sources override earlier ones)"""
    lang = lang or _sn_lang()
    langs = ['all'] + [x for x in _sn_FALLBACK.get(lang, []) if x] + ([lang] if lang else [])
    user = {}
    try:
        with open(_sn_USER, encoding='utf-8') as f:
            user = json.load(f)
    except (OSError, ValueError):
        pass
    rc = getattr(basix, 'snippets', None) or {}
    out = {}
    for src in (_sn_BUILTIN, user, rc):
        for lg in langs:
            for k, v in (src.get(lg) or {}).items():
                out[k] = _sn_norm(v)
    return out


# ------------------------------------------------------------------ parsing
def _sn_parse(body):
    """-> (text, fields): fields = list of (index, offset_in_text, default_text)"""
    out, fields, i, n = [], [], 0, len(body)
    pos = 0
    fn = os.path.splitext(os.path.basename(basix.get_filename() or ''))[0]
    while i < n:
        c = body[i]
        if c == '\\' and i + 1 < n and body[i + 1] in '$\\}':
            out.append(body[i + 1]); pos += 1; i += 2; continue
        if c == '$':
            m = re.match(r'\$(\d+)', body[i:])
            if m:
                fields.append((int(m.group(1)), pos, '')); i += len(m.group(0)); continue
            if body.startswith('${', i) and re.match(r'\$\{\d+[:}]', body[i:]):
                j = i + 2
                k = j
                while body[k].isdigit():
                    k += 1
                idx = int(body[j:k])
                if body[k] == '}':
                    fields.append((idx, pos, '')); i = k + 1; continue
                depth, e = 1, k + 1
                while e < n and depth:
                    if body[e] == '{':
                        depth += 1
                    elif body[e] == '}':
                        depth -= 1
                    e += 1
                inner = body[k + 1:e - 1]
                inner = re.sub(r'\$\{\d+:([^{}]*)\}', r'\1', inner)    # nested placeholder: keep its default text only
                fields.append((idx, pos, inner)); out.append(inner); pos += len(inner); i = e; continue
            if body.startswith('$FILE', i):
                out.append(fn); pos += len(fn); i += 5; continue
            if body.startswith('$DATE', i):
                d = time.strftime('%Y-%m-%d'); out.append(d); pos += len(d); i += 5; continue
        out.append(c); pos += 1; i += 1
    return ''.join(out), fields


def _sn_unit():
    if basix.get_option('tab_to_spaces'):
        return ' ' * (basix.get_option('tab_stop') or 4)
    return '\t'


# ------------------------------------------------------------------ buffer helpers (columns are characters here)
def _sn_c2b(line, c):
    return len(line[:c].encode('utf-8'))


def _sn_b2c(line, b):
    return len(line.encode('utf-8')[:b].decode('utf-8', 'ignore'))


def _sn_cursor():
    r, b = basix.get_cursor()
    return r, _sn_b2c(basix.get_line(r), b)


def _sn_goto(r, c):
    basix.set_cursor(r, _sn_c2b(basix.get_line(r), c))


# ------------------------------------------------------------------ session
def _sn_expand(trigger, body, row, col, start_col):
    """replace line[start_col:col] (the trigger) with the expanded snippet and start a session"""
    line = basix.get_line(row)
    indent = re.match(r'[ \t]*', line).group(0)
    unit = _sn_unit()
    base_text, raw = _sn_parse(body)
    offs = sorted({o for _i, o, _d in raw})
    first_prefix = line[:start_col]
    pos_map = {}
    cur_r, cur_c = 0, len(first_prefix)
    oi = 0
    out_lines = ['']
    for k, ch in enumerate(base_text + '\0'):
        while oi < len(offs) and offs[oi] == k:
            pos_map[k] = (cur_r, cur_c); oi += 1
        if k == len(base_text):
            break
        if ch == '\n':
            out_lines.append(indent); cur_r += 1; cur_c = len(indent)
        elif ch == '\t':
            out_lines[-1] += unit; cur_c += len(unit)
        else:
            out_lines[-1] += ch; cur_c += 1
    tail = line[col:]
    lines = list(out_lines)
    lines[0] = first_prefix + lines[0]
    lines[-1] = lines[-1] + tail
    basix.set_line(row, lines[0])
    for i, l in enumerate(lines[1:], 1):
        basix.insert_line(row + i, l)
    fields = []
    for idx, off, dflt in raw:
        pr, pc = pos_map[off]
        fields.append({'idx': idx, 'row': row + pr, 'col': pc, 'len': len(dflt), 'dflt': dflt})
    if not fields:
        _sn_goto(row + len(lines) - 1, len(lines[-1]) - len(tail))
        return
    order = sorted({f['idx'] for f in fields if f['idx'] != 0}) + ([0] if any(f['idx'] == 0 for f in fields) else [])
    _sn_S['sess'] = {'fields': fields, 'order': order, 'cur': -1, 'tail': None, 'rows': basix.get_numrows(),
                     'end': (row + len(lines) - 1, len(lines[-1]) - len(tail)), 'file': basix.get_filename()}
    if 0 not in order:
        order.append(0)
        _sn_S['sess']['fields'].append({'idx': 0, 'row': row + len(lines) - 1, 'col': len(lines[-1]) - len(tail), 'len': 0, 'dflt': ''})
    _sn_next(1)


def _sn_shift(sess, row, col_from, delta, skip=None):
    for f in sess['fields']:
        if f is not skip and f['row'] == row and f['col'] >= col_from:
            f['col'] += delta


def _sn_leave(sess):
    """finish the current field: read what was typed, restore the default if nothing was, update mirrors"""
    cur = sess['cur']
    if cur < 0:
        return
    idx = sess['order'][cur]
    prim = sess.get('prim')
    if not prim:
        return
    r, tail_len = prim['row'], sess['tail']
    if basix.get_numrows() != sess['rows']:                        # lines were added/removed while typing: stop tracking
        d = basix.get_numrows() - sess['rows']
        er, ec = _sn_cursor()
        if d > 0 and er >= r:
            for f in sess['fields']:
                if f['row'] > r:
                    f['row'] += d
        sess['rows'] = basix.get_numrows()
        return
    line = basix.get_line(r)
    typed = line[prim['col']:len(line) - tail_len] if len(line) - tail_len >= prim['col'] else ''
    if not typed and prim['dflt'] and idx != 0:
        typed = prim['dflt']
        basix.set_line(r, line[:prim['col']] + typed + line[prim['col']:])
    delta = len(typed) - prim['len']
    old_len = prim['len']
    prim['len'] = len(typed)
    _sn_shift(sess, r, prim['col'] + old_len, delta, skip=prim)
    for f in sess['fields']:                                        # mirrors
        if f is prim or f['idx'] != idx or idx == 0:
            continue
        l = basix.get_line(f['row'])
        basix.set_line(f['row'], l[:f['col']] + typed + l[f['col'] + f['len']:])
        d2 = len(typed) - f['len']
        old = f['len']
        f['len'] = len(typed)
        _sn_shift(sess, f['row'], f['col'] + old, d2, skip=f)
    sess['rows'] = basix.get_numrows()


def _sn_next(step):
    sess = _sn_S['sess']
    if not sess:
        return False
    _sn_leave(sess)
    cur = sess['cur'] + step
    if cur < 0:
        cur = 0
    if cur >= len(sess['order']):
        _sn_S['sess'] = None
        er, ec = sess['end']
        return True
    sess['cur'] = cur
    idx = sess['order'][cur]
    fs = [f for f in sess['fields'] if f['idx'] == idx]
    prim = fs[0]
    sess['prim'] = prim
    line = basix.get_line(prim['row'])
    if prim['len'] and idx != 0:                                   # remove the default so typing replaces it
        line = line[:prim['col']] + line[prim['col'] + prim['len']:]
        basix.set_line(prim['row'], line)
        _sn_shift(sess, prim['row'], prim['col'] + prim['len'], -prim['len'], skip=prim)
        prim['len'] = 0
    sess['tail'] = len(line) - prim['col']
    sess['rows'] = basix.get_numrows()
    _sn_goto(prim['row'], prim['col'])
    if idx == 0:
        _sn_S['sess'] = None
    else:
        hint = prim['dflt']
        basix.set_status('snippet %d/%d%s   (Tab next, Shift+Tab back)' % (cur + 1, len([i for i in sess['order'] if i]), ('  - ' + hint) if hint else ''))
    return True


def _sn_alive():
    s = _sn_S['sess']
    if not s:
        return None
    if basix.get_mode() != 'insert' or basix.get_filename() != s['file']:
        _sn_S['sess'] = None
        return None
    return s


# ------------------------------------------------------------------ keys
def _sn_tab():
    row, col = _sn_cursor()
    line = basix.get_line(row)
    m = re.search(r'([A-Za-z_][\w]*)$', line[:col])
    if m:
        tbl = _sn_table()
        t = tbl.get(m.group(1))
        if t and t[0]:
            _sn_S['sess'] = None
            _sn_expand(m.group(1), t[0], row, col, m.start(1))
            return True
    if _sn_alive():
        return _sn_next(1)
    return False


def _sn_shift_tab():
    if _sn_alive():
        return _sn_next(-1)
    return False


def _sn_cmd(args=''):
    a = (args or '').strip()
    tbl = _sn_table()
    row, col = _sn_cursor()
    if a:
        t = tbl.get(a)
        if not t:
            basix.set_status('no snippet "%s" for this file type (:snip lists them)' % a)
            return
        _sn_S['sess'] = None
        _sn_expand(a, t[0], row, col, col)
        return
    items = [('%-10s %s' % (k, v[1] or v[0].split('\n')[0][:60]), k) for k, v in sorted(tbl.items())]
    if not items:
        basix.set_status('no snippets for this file type')
        return
    basix.pick(items, lambda k: _sn_cmd(k), title='snippets (%s)' % (_sn_lang() or 'any'))


def _sn_edit(args=''):
    if not os.path.exists(_sn_USER):
        os.makedirs(os.path.dirname(_sn_USER), exist_ok=True)
        with open(_sn_USER, 'w', encoding='utf-8') as f:
            json.dump({'all': {'sig': {'body': '-- ${1:name}\n$0', 'desc': 'example snippet'}}}, f, indent=2)
    basix.open_buffer(_sn_USER)


def _sn_complete(prefix):
    if len(prefix) < 2:
        return []
    return [k for k in _sn_table() if k.startswith(prefix) and k != prefix][:8]


basix.map('Tab', _sn_tab, 'i')
basix.map('S-Tab', _sn_shift_tab, 'i')
basix.command('snip', _sn_cmd)
basix.command('snipedit', _sn_edit)
basix.completer(_sn_complete)
