# htmlcss.py - HTML + CSS autocomplete for Basix  (syntax colours for .html/.htm/.css are built in)
#
# Seeded into ~/.basix/plugins on first run.  Works in .html/.htm/.xhtml files, .css files, and inside
# <style> blocks and style="..." attributes of HTML.  What it completes:
#
#   HTML  <di        tag names (also inserts the closing tag, cursor between)      </   close the open tag
#         <a hr      attribute names for that tag (+ global, event, aria-/data- hints)
#         type="     attribute values (input types, rel, target, class/id names found in the file ...)
#         &am        character entities
#   CSS   dis        property names  ->  "display: ;"  (cursor before the ;)
#         display: f value keywords for that property, colours, units after numbers (10p -> 10px)
#         a:ho       pseudo-classes / ::pseudo-elements        @me   at-rules
#         var(--     custom properties found in the file
#   <script> blocks: common JS / DOM words
#
# Tune in ~/.basixrc:   basix.htmlcss = {'enabled': True, 'max_scan': 400000}
import re
import basix

_CFG = getattr(basix, 'htmlcss', None) or {}

HTML_TAGS = ('a abbr address area article aside audio b base blockquote body br button canvas caption cite code col '
             'colgroup data datalist dd del details dfn dialog div dl dt em embed fieldset figcaption figure footer form '
             'h1 h2 h3 h4 h5 h6 head header hgroup hr html i iframe img input ins kbd label legend li link main map mark '
             'menu meta meter nav noscript object ol optgroup option output p param picture pre progress q rp rt ruby s '
             'samp script search section select slot small source span strong style sub summary sup svg table tbody td '
             'template textarea tfoot th thead time title tr track u ul var video wbr').split()
_COMMON = set('div span p a img ul ol li h1 h2 h3 button input form label section header footer nav main table'.split())
VOID = set('area base br col embed hr img input link meta param source track wbr'.split())
GLOBAL_ATTRS = ('id class style title lang dir hidden tabindex accesskey draggable contenteditable spellcheck '
                'translate role slot part inert autofocus enterkeyhint inputmode nonce popover').split()
BOOL_ATTRS = set('hidden disabled checked selected required readonly multiple autofocus autoplay controls loop muted '
                 'async defer novalidate open reversed ismap nomodule inert default'.split())
EVENTS = ('onclick ondblclick onchange oninput onsubmit onload onerror onfocus onblur onkeydown onkeyup onkeypress '
          'onmouseover onmouseout onmousedown onmouseup onmousemove onscroll onresize ontouchstart ontouchend '
          'ondrag ondrop oncontextmenu').split()
TAG_ATTRS = {
    'a': 'href target rel download hreflang type referrerpolicy ping',
    'img': 'src alt width height srcset sizes loading decoding crossorigin usemap ismap referrerpolicy',
    'input': 'type name value placeholder required disabled readonly checked min max step pattern maxlength minlength '
             'size multiple accept autocomplete list form for src alt width height',
    'button': 'type name value disabled form formaction formmethod autofocus',
    'form': 'action method enctype target autocomplete novalidate name',
    'label': 'for form',
    'select': 'name multiple size required disabled form autocomplete',
    'option': 'value selected disabled label',
    'textarea': 'name rows cols placeholder required disabled readonly maxlength wrap form autocomplete',
    'link': 'rel href type media sizes crossorigin as integrity hreflang',
    'meta': 'name content charset http-equiv property',
    'script': 'src type async defer crossorigin integrity nomodule referrerpolicy',
    'style': 'media type',
    'iframe': 'src srcdoc width height name sandbox allow allowfullscreen loading referrerpolicy',
    'video': 'src controls autoplay loop muted poster preload width height playsinline',
    'audio': 'src controls autoplay loop muted preload',
    'source': 'src srcset type media sizes',
    'td': 'colspan rowspan headers', 'th': 'colspan rowspan headers scope abbr',
    'ol': 'start reversed type', 'li': 'value', 'canvas': 'width height',
    'table': 'border cellpadding cellspacing', 'html': 'lang manifest', 'details': 'open', 'dialog': 'open',
    'svg': 'viewBox width height xmlns fill stroke', 'progress': 'value max', 'meter': 'value min max low high optimum',
    'time': 'datetime', 'track': 'src kind srclang label default', 'base': 'href target',
}
ATTR_VALUES = {
    'input.type': 'text password email number tel url search date time datetime-local month week color range file '
                  'checkbox radio submit reset button hidden image'.split(),
    'button.type': ['button', 'submit', 'reset'], 'script.type': ['module', 'text/javascript', 'importmap'],
    'form.method': ['get', 'post', 'dialog'], 'a.target': ['_blank', '_self', '_parent', '_top'],
    'target': ['_blank', '_self', '_parent', '_top'],
    'rel': 'stylesheet icon preload prefetch preconnect canonical alternate noopener noreferrer nofollow author '
           'manifest'.split(),
    'meta.name': 'viewport description keywords author robots theme-color'.split(),
    'meta.content': ['width=device-width, initial-scale=1', 'IE=edge'],
    'link.as': 'style script font image fetch'.split(), 'loading': ['lazy', 'eager'],
    'dir': ['ltr', 'rtl', 'auto'], 'lang': ['en', 'es', 'fr', 'de', 'hi', 'ar', 'ja', 'zh'],
    'autocomplete': ['on', 'off', 'email', 'username', 'current-password', 'new-password', 'name'],
    'preload': ['none', 'metadata', 'auto'], 'wrap': ['soft', 'hard'], 'scope': ['row', 'col', 'rowgroup', 'colgroup'],
    'role': 'button navigation main banner contentinfo dialog alert list listitem tab tablist tabpanel'.split(),
    'contenteditable': ['true', 'false'], 'draggable': ['true', 'false'], 'charset': ['utf-8'],
}
ENTITIES = ('amp lt gt quot apos nbsp copy reg trade hellip mdash ndash laquo raquo euro pound yen cent '
            'times divide deg plusmn middot bull larr rarr uarr darr hearts check').split()

CSS_PROPS = (
    'align-content align-items align-self all animation animation-delay animation-direction animation-duration '
    'animation-fill-mode animation-iteration-count animation-name animation-play-state animation-timing-function '
    'appearance aspect-ratio backdrop-filter backface-visibility background background-attachment background-blend-mode '
    'background-clip background-color background-image background-origin background-position background-repeat '
    'background-size border border-bottom border-bottom-color border-bottom-left-radius border-bottom-right-radius '
    'border-bottom-style border-bottom-width border-collapse border-color border-image border-left border-left-color '
    'border-left-style border-left-width border-radius border-right border-right-color border-right-style '
    'border-right-width border-spacing border-style border-top border-top-color border-top-left-radius '
    'border-top-right-radius border-top-style border-top-width border-width bottom box-shadow box-sizing break-after '
    'break-before break-inside caption-side caret-color clear clip-path color column-count column-gap column-rule '
    'column-width columns content counter-increment counter-reset cursor direction display empty-cells filter flex '
    'flex-basis flex-direction flex-flow flex-grow flex-shrink flex-wrap float font font-family font-feature-settings '
    'font-kerning font-size font-size-adjust font-stretch font-style font-variant font-weight gap grid '
    'grid-area grid-auto-columns grid-auto-flow grid-auto-rows grid-column grid-column-end grid-column-gap '
    'grid-column-start grid-gap grid-row grid-row-end grid-row-gap grid-row-start grid-template grid-template-areas '
    'grid-template-columns grid-template-rows height hyphens image-rendering inset isolation justify-content '
    'justify-items justify-self left letter-spacing line-height list-style list-style-image list-style-position '
    'list-style-type margin margin-bottom margin-left margin-right margin-top mask max-height max-width min-height '
    'min-width mix-blend-mode object-fit object-position opacity order orphans outline outline-color outline-offset '
    'outline-style outline-width overflow overflow-wrap overflow-x overflow-y padding padding-bottom padding-left '
    'padding-right padding-top page-break-after page-break-before page-break-inside perspective perspective-origin '
    'place-content place-items place-self pointer-events position quotes resize right rotate row-gap scale '
    'scroll-behavior scroll-snap-align scroll-snap-type tab-size table-layout text-align text-align-last '
    'text-decoration text-decoration-color text-decoration-line text-decoration-style text-indent text-overflow '
    'text-shadow text-transform top touch-action transform transform-origin transform-style transition '
    'transition-delay transition-duration transition-property transition-timing-function translate unicode-bidi '
    'user-select vertical-align visibility white-space widows width will-change word-break word-spacing word-wrap '
    'writing-mode z-index').split()
COLORS = ('black white red green blue yellow orange purple pink gray grey silver brown cyan magenta lime navy teal '
          'maroon olive aqua gold indigo violet coral crimson salmon tomato transparent currentColor').split()
CSS_VALUES = {
    'display': 'none block inline inline-block flex inline-flex grid inline-grid table contents flow-root list-item'.split(),
    'position': 'static relative absolute fixed sticky'.split(),
    'overflow': 'visible hidden scroll auto clip'.split(), 'overflow-x': 'visible hidden scroll auto clip'.split(),
    'overflow-y': 'visible hidden scroll auto clip'.split(),
    'flex-direction': 'row row-reverse column column-reverse'.split(),
    'flex-wrap': 'nowrap wrap wrap-reverse'.split(),
    'justify-content': 'flex-start flex-end center space-between space-around space-evenly start end stretch'.split(),
    'align-items': 'flex-start flex-end center baseline stretch start end'.split(),
    'align-content': 'flex-start flex-end center space-between space-around stretch'.split(),
    'align-self': 'auto flex-start flex-end center baseline stretch'.split(),
    'text-align': 'left right center justify start end'.split(),
    'text-transform': 'none uppercase lowercase capitalize'.split(),
    'text-decoration': 'none underline overline line-through'.split(),
    'font-weight': 'normal bold bolder lighter 100 200 300 400 500 600 700 800 900'.split(),
    'font-style': ['normal', 'italic', 'oblique'],
    'font-family': ['sans-serif', 'serif', 'monospace', 'system-ui', 'Arial', 'Helvetica', 'Georgia', "'Courier New'"],
    'cursor': 'auto default pointer text move not-allowed grab grabbing wait help crosshair zoom-in zoom-out'.split(),
    'visibility': ['visible', 'hidden', 'collapse'], 'box-sizing': ['border-box', 'content-box'],
    'white-space': 'normal nowrap pre pre-wrap pre-line break-spaces'.split(),
    'float': ['none', 'left', 'right'], 'clear': ['none', 'left', 'right', 'both'],
    'object-fit': 'fill contain cover none scale-down'.split(),
    'background-repeat': 'repeat no-repeat repeat-x repeat-y space round'.split(),
    'background-size': ['auto', 'cover', 'contain'],
    'border-style': 'none solid dashed dotted double groove ridge inset outset'.split(),
    'list-style-type': 'none disc circle square decimal lower-alpha upper-alpha lower-roman upper-roman'.split(),
    'pointer-events': ['auto', 'none'], 'user-select': ['auto', 'none', 'text', 'all'],
    'word-break': ['normal', 'break-all', 'keep-all', 'break-word'],
    'transition-timing-function': 'ease ease-in ease-out ease-in-out linear'.split(),
    'animation-timing-function': 'ease ease-in ease-out ease-in-out linear'.split(),
    'animation-fill-mode': ['none', 'forwards', 'backwards', 'both'],
    'animation-direction': ['normal', 'reverse', 'alternate', 'alternate-reverse'],
    'animation-iteration-count': ['infinite', '1', '2', '3'],
    'resize': ['none', 'both', 'horizontal', 'vertical'], 'table-layout': ['auto', 'fixed'],
    'vertical-align': 'baseline top middle bottom text-top text-bottom sub super'.split(),
    'scroll-behavior': ['auto', 'smooth'], 'mix-blend-mode': 'normal multiply screen overlay darken lighten'.split(),
    'grid-template-columns': ['repeat(', 'minmax(', '1fr', 'auto', 'repeat(auto-fit, minmax(', 'repeat(3, 1fr)'],
    'transform': 'translate( translateX( translateY( rotate( scale( skew( none'.split(),
}
COLOR_PROPS = set('color background-color border-color outline-color text-decoration-color caret-color fill stroke '
                  'border-top-color border-bottom-color border-left-color border-right-color'.split())
GLOBAL_VALUES = ['inherit', 'initial', 'unset', 'revert']
FUNCS = ['var(', 'calc(', 'rgb(', 'rgba(', 'hsl(', 'hsla(', 'url(', 'min(', 'max(', 'clamp(', 'linear-gradient(',
         'radial-gradient(', 'attr(']
UNITS = ['px', 'em', 'rem', '%', 'vh', 'vw', 'vmin', 'vmax', 'ch', 'pt', 's', 'ms', 'deg', 'fr']
PSEUDO_CLASSES = ('hover focus active visited link checked disabled enabled first-child last-child only-child '
                  'nth-child( nth-of-type( not( is( where( has( empty root focus-within focus-visible '
                  'first-of-type last-of-type target placeholder-shown required optional valid invalid').split()
PSEUDO_ELEMENTS = 'before after first-line first-letter placeholder selection marker backdrop'.split()
AT_RULES = 'media import font-face keyframes supports layer container charset page property'.split()
JS_WORDS = ('document window console querySelector querySelectorAll getElementById getElementsByClassName '
            'addEventListener removeEventListener createElement appendChild classList innerHTML textContent '
            'setAttribute getAttribute localStorage sessionStorage fetch Promise setTimeout setInterval '
            'JSON.stringify JSON.parse Array Object Math function const let var return if else for while '
            'async await try catch throw new class import export').split()

_TAGRX = re.compile(r'<(/?)([A-Za-z][\w:.-]*)')
_ATTRX = re.compile(r'''\s*([^\s"'<>/=]+)''')


def _scan(src):
    """walk the HTML up to the cursor.  -> (kind, tag, attr, quote, stack, tag_text)
    kind: text | tag | value | style | script | comment | decl"""
    i, n, stack = 0, len(src), []
    while i < n:
        j = src.find('<', i)
        if j < 0:
            break
        if src.startswith('<!--', j):
            k = src.find('-->', j + 4)
            if k < 0:
                return ('comment', None, None, None, stack, '')
            i = k + 3
            continue
        m = _TAGRX.match(src, j)
        if not m:
            if src.startswith('<!', j) or src.startswith('<?', j):
                k = src.find('>', j)
                if k < 0:
                    return ('decl', None, None, None, stack, '')
                i = k + 1
            else:
                i = j + 1
            continue
        closing, name = m.group(1) == '/', m.group(2).lower()
        k = m.end()
        selfclose = False
        while True:
            while k < n and src[k] in ' \t\r\n':
                k += 1
            if k >= n:
                return ('tag', name, None, None, stack, src[j:])
            if src[k] == '>':
                k += 1
                break
            if src.startswith('/>', k):
                selfclose = True
                k += 2
                break
            am = _ATTRX.match(src, k)
            if not am:
                k += 1
                continue
            attr = am.group(1).lower()
            k = am.end()
            e = k
            while e < n and src[e] in ' \t\r\n':
                e += 1
            if e < n and src[e] == '=':
                e += 1
                while e < n and src[e] in ' \t\r\n':
                    e += 1
                if e >= n:
                    return ('value', name, attr, '', stack, src[j:])
                if src[e] in '"\'':
                    q = src[e]
                    end = src.find(q, e + 1)
                    if end < 0:
                        return ('value', name, attr, q, stack, src[j:] , src[e + 1:])
                    k = end + 1
                else:
                    e2 = e
                    while e2 < n and src[e2] not in ' \t\r\n>':
                        e2 += 1
                    if e2 >= n:
                        return ('value', name, attr, '', stack, src[j:], src[e:])
                    k = e2
            else:
                k = e if e < n and src[e] == '=' else k
        if closing:
            if name in stack:
                while stack and stack.pop() != name:
                    pass
            i = k
            continue
        if name in ('style', 'script') and not selfclose:
            end = re.compile(r'</' + name, re.I).search(src, k)
            if not end:
                return (name, None, None, None, stack, '', src[k:])
            i = end.start()
            continue
        if name not in VOID and not selfclose:
            stack.append(name)
        i = k
    return ('text', None, None, None, stack, '')


def _starts(words, prefix, ci=True):
    p = prefix.lower() if ci else prefix
    out = []
    for w in words:
        if (w.lower() if ci else w).startswith(p) and w != prefix and w not in out:
            out.append(w)
    return out


def _doc_names(src):
    """class / id names and --custom-properties already used in the document"""
    classes, ids, vars_ = set(), set(), set()
    for m in re.finditer(r'class\s*=\s*["\']([^"\']*)["\']', src):
        classes.update(m.group(1).split())
    for m in re.finditer(r'id\s*=\s*["\']([^"\']*)["\']', src):
        ids.add(m.group(1).strip())
    for m in re.finditer(r'\.(-?[A-Za-z_][\w-]*)\s*[{,:.\s>+~#\[]', src):
        classes.add(m.group(1))
    for m in re.finditer(r'#(-?[A-Za-z_][\w-]*)\s*[{,:.\s>+~\[]', src):
        ids.add(m.group(1))
    for m in re.finditer(r'(--[\w-]+)', src):
        vars_.add(m.group(1))
    return sorted(classes), sorted(ids), sorted(vars_)


def _strip_css(text):
    text = re.sub(r'/\*.*?(\*/|$)', ' ', text, flags=re.S)
    return re.sub(r'"[^"\n]*"|\'[^\'\n]*\'', '""', text)


def _css_ctx(css):
    """CSS text before the cursor -> ('sel'|'prop'|'value', property_name, in_atprelude)"""
    css = _strip_css(css)
    stack, last = [], 0
    for idx, ch in enumerate(css):
        if ch == '{':
            head = css[last:idx].strip()
            stack.append('nest' if re.match(r'@(media|supports|layer|container|keyframes|-webkit-keyframes|scope)\b', head)
                         else 'rule')
            last = idx + 1
        elif ch == '}':
            if stack:
                stack.pop()
            last = idx + 1
        elif ch == ';':
            last = idx + 1
    seg = css[last:]
    if not stack or stack[-1] == 'nest':
        return ('sel', None, seg.lstrip().startswith('@'))
    if ':' in seg:
        return ('value', seg.split(':', 1)[0].strip().lower(), False)
    return ('prop', None, False)


def _css_complete(prefix, css_before, doc_src, inline=False):
    kind, prop, atp = _css_ctx(css_before if not inline else '{' + css_before)
    low = prefix.lower()
    if kind == 'prop':
        return [p + ': \x01;' for p in _starts(CSS_PROPS, prefix)]
    if kind == 'sel':
        before_tok = css_before[:len(css_before) - len(prefix)]
        if before_tok.endswith('@'):
            return _starts(AT_RULES, prefix)
        if before_tok.endswith('::'):
            return _starts(PSEUDO_ELEMENTS, prefix)
        if before_tok.endswith(':'):
            return _starts(PSEUDO_CLASSES, prefix)
        if before_tok.endswith('.'):
            return _starts(_doc_names(doc_src)[0], prefix, ci=False)
        if before_tok.endswith('#'):
            return _starts(_doc_names(doc_src)[1], prefix, ci=False)
        if atp:
            return []
        return _starts(HTML_TAGS, prefix) if prefix else []
    # value position
    out = []
    num = re.match(r'^(-?\d*\.?\d+)([a-zA-Z%]*)$', prefix)
    if num:
        return [num.group(1) + u for u in UNITS if u.startswith(num.group(2)) and u != num.group(2)]
    if prefix.startswith('--') or re.search(r'var\(\s*$', css_before[:len(css_before) - len(prefix)]):
        return _starts(_doc_names(doc_src)[2], prefix, ci=False)
    vals = list(CSS_VALUES.get(prop, []))
    if prop in COLOR_PROPS or 'color' in (prop or ''):
        vals += COLORS
    if prop in ('background', 'border', 'outline', 'box-shadow', 'text-shadow', 'text-decoration'):
        vals += COLORS + ['solid', 'dashed', 'dotted', 'none']
    vals += GLOBAL_VALUES + FUNCS
    return _starts(vals, prefix)


def _cursor_src():
    row, col = basix.get_cursor()
    text = basix.get_text()
    if len(text) > _CFG.get('max_scan', 400000):
        return None, None
    lines = text.split('\n')
    cur = lines[row] if row < len(lines) else ''
    before_line = cur.encode('utf-8')[:col].decode('utf-8', 'ignore')
    return '\n'.join(lines[:row] + [before_line]), text


def _html_complete(prefix, src, whole):
    src = src[:len(src) - len(prefix)]            # scan only what is *before* the word being typed
    info = _scan(src)
    kind, tag, attr, quote, stack, tagtext = info[:6]
    extra = info[6] if len(info) > 6 else ''
    pre = src
    if kind == 'text':
        if pre.endswith('</'):
            names = list(reversed(stack))
            return [n + '>' for n in names if n.startswith(prefix.lower())] or \
                   [t + '>' for t in _starts(HTML_TAGS, prefix)]
        if pre.endswith('<'):
            out = []
            for t in sorted(_starts(HTML_TAGS, prefix), key=lambda x: (x not in _COMMON, x)):
                out.append(t + '>' if t in VOID else t + '>\x01</' + t + '>')
            return out
        if pre.endswith('&'):
            return [e + ';' for e in _starts(ENTITIES, prefix, ci=False)]
        return []
    if kind == 'tag':
        have = set(m.group(1).lower() for m in re.finditer(r'\s([^\s"\'<>/=]+)\s*=', tagtext))
        attrs = (TAG_ATTRS.get(tag, '').split() + GLOBAL_ATTRS + EVENTS)
        out = []
        for a in _starts(attrs, prefix):
            if a in have and not a.startswith('on'):
                continue
            out.append(a if a in BOOL_ATTRS else a + '="\x01"')
        if prefix[:5] in ('data-', 'aria-'):
            out.append(prefix + '\x01')
        elif prefix and 'data-'.startswith(prefix.lower()):
            out.append('data-\x01')
        return out
    if kind == 'value':
        val = extra
        if attr == 'style':
            return _css_complete(prefix, val + prefix, whole, inline=True)
        if attr in ('class',):
            return _starts(_doc_names(whole)[0], prefix, ci=False)
        if attr in ('id', 'for', 'href', 'list'):
            ids = _doc_names(whole)[1]
            if attr == 'href':
                ids = ['#' + i for i in ids]
                return _starts(ids, prefix + '' if prefix.startswith('#') else prefix, ci=False)
            return _starts(ids, prefix, ci=False)
        vals = ATTR_VALUES.get('%s.%s' % (tag, attr)) or ATTR_VALUES.get(attr) or []
        return _starts(vals, prefix)
    if kind == 'style':
        return _css_complete(prefix, extra + prefix, whole)
    if kind == 'script':
        return _starts(JS_WORDS, prefix, ci=False) if len(prefix) >= 2 else []
    return []


def _complete(prefix):
    if _CFG.get('enabled', True) is False:
        return []
    fn = (basix.get_filename() or '').lower()
    try:
        if fn.endswith(('.html', '.htm', '.xhtml', '.vue', '.svelte')):
            src, whole = _cursor_src()
            return _html_complete(prefix, src, whole) if src is not None else []
        if fn.endswith('.css'):
            src, whole = _cursor_src()
            return _css_complete(prefix, src, whole) if src is not None else []
    except Exception:
        import traceback
        traceback.println_exc()
    return []


basix.completer(_complete)
