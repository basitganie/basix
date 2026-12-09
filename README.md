# Basix 3.0 (SDL2)

Build: `make` (Python auto-enabled when `python3-config` works) or `make basix-nopy`.
Manual: `gcc basix\_sdl.c -o basix $(sdl2-config --cflags) $(python3-config --includes) -lSDL2\_ttf -lSDL2 -lm $(python3-config --embed --ldflags)`
Font: any monospace TTF; override with `BASIX\_FONT=/path/font.ttf`.
The status bar shows `py` when Python is active.

## Choosing the config file

`basix --rc myconfig.py file.c`  (or `BASIX\_RC=myconfig.py basix`, or `basix --no-rc`).
The default is `\~/.basixrc`. A named file is never created for you, and it is a Python script run one statement at a time:
a line that fails (wrong option name, old terminal-Basix API...) is reported in the output panel (`:out`) and skipped, the rest still runs.
`set\_option` with an unknown name only warns; `wrap` and `mouse` (old terminal options) are accepted and ignored.

## Python

* `\~/.basixrc` is run at startup, then every `\~/.basix/plugins/\*.py` (a broken plugin only reports an error, `:out` shows the traceback).
* First run creates `\~/.basix/plugins/example.py` and `runner.py`. (If the folder already exists, copy them in yourself or delete the folder once.)
* `:reload` re-reads rc + plugins, `:plugins` lists them, `print()` goes to the output panel (F6).

```python
import basix
basix.command('hi', lambda a: basix.set\_status('hi ' + a))     # :hi there
basix.map('F9', fn)   basix.map('C-t', fn, 'i')   basix.map('U', fn, 'v')   # modes n / i / v
basix.on('save', lambda fn: print('saved', fn))                # open save start quit
basix.feed('ggVG<Esc>')   basix.ex('w')                        # script the editor
def statusline(): return 'my text'                             # status-bar segment
```

Other calls: get\_line set\_line insert\_line delete\_line get\_numrows get\_cursor set\_cursor get\_text
get\_word get\_selection replace\_selection insert\_text save shell run set\_option get\_option
open\_buffer next\_buffer buffer\_count clipboard\_get clipboard\_set get\_mode version.
`feed` tokens: `<Esc> <CR> <BS> <Tab> <Del> <Up> <Down> <Left> <Right> <F1>..<F12> <C-x>`.

Bundled `runner.py`: `:run \[args]` / F9 builds+runs the current file (py, c, cpp, sh, js, go, rs, vel); `:make`; `:git <args>`.

## Completion and LSP

* Popup completion works everywhere: words from all open buffers, language keywords, and anything you add with `basix.completer(fn)`.
Ctrl+Space / Ctrl+N force it; Tab or Ctrl+Y accept; Esc closes. Option `autocomplete` (0/1).
* `plugins/lsp.py` is a Language Server client (seeded on first run; to update an existing copy, copy the new `lsp.py` over it).
It starts a server on demand if it is on PATH: `clangd` (C/C++), `pylsp` / `pyright-langserver` / `jedi-language-server` (Python),
`rust-analyzer`, `gopls`, `typescript-language-server --stdio`.

  * diagnostics: squiggles, gutter bar, message under the cursor, `E1 W3` counts in the status bar
  * completion after `.`, `->`, `::` and after 3 characters (slow servers answer asynchronously; the popup opens when the answer arrives)
  * `K` hover (output panel), `F12` or `:def` go to definition, `:lsp` status, `:lsprestart`
  * configure in `\~/.basixrc`: `basix.lsp\_servers = {'c': \['clangd', '--background-index'], 'python': \[\['pyright-langserver', '--stdio']]}`
* New plugin API: `basix.on('tick', fn)` (about 10x/second), `basix.get\_rev()`, `basix.set\_diagnostics(file, \[(line, col, end\_line, end\_col, severity, msg)])`,
`basix.get\_diagnostics()`, `basix.complete()`, `basix.screenshot('x.bmp')`.

## Android (aarch64)

Python turns on automatically for `\_\_ANDROID\_\_ \&\& \_\_aarch64\_\_` (use `-DBASIX\_NO\_PYTHON` to disable).
Put `libpython3.x.so` in `jniLibs/arm64-v8a`, and the stdlib as an asset `python3XX.zip`
(copied to app storage on first run). Config lives in the app's internal storage.

## Code animation

Describe an animation in Python, play it in the window, export it as video or PNGs. Needs the Python build.

```python
# demo\_anim.py   (A = basix.anim is predefined)
s = A.Scene('demo.c', size=(960, 540), fps=30, font\_size=24)
s.title('Hello C', 1)
s.type(cps=60)                                   # typewriter, syntax coloured
s.highlight(lines=(5, 7), color='yellow')
s.callout('loop runs 5 times', line=5, col=5)
s.focus(lines=(5, 7)); s.camera(line=6, zoom=1.4, dur=0.6)
s.run('gcc demo.c -o demo \&\& ./demo')            # real output typed into a terminal panel
```

* In the editor: `:anim` (current .py file is the script, or `:anim script.py`), `:animplay`, `:animexport out.mp4`.
Player keys: Space, Left/Right (Shift = 5 s), Home/End, click the bar, Esc.
* Headless: `basix --anim demo\_anim.py --export out.mp4` (also `.webm`, `.gif`, or a folder name for `frame\_00000.png`…).
MP4/WebM/GIF need `ffmpeg` (set `BASIX\_FFMPEG` for a custom path); PNG export needs nothing.
* Actions: `type show hide highlight focus unfocus camera callout clear output clear\_output run title wait`, and
`with s.together():` to start several at once. Every action starts when the previous one ends.
* Speed: text runs are cached as textures (`:set showfps` shows FPS, `BASIX\_NOCACHE=1` disables for comparison).
* `s.camera(home=True, dur=1)` glides back to the default view (screen centre, zoom 1.0). Use `col=` with `camera(line=..., col=20, zoom=1.5)` to centre on the middle of a line rather than its start.
* A longer example: `demo\_binary/demo\_animation.py` (explains binary search; run `:anim` on it, or `basix --anim demo\_binary/demo\_animation.py --export demo.mp4`).

### Shapes, objects and data-structure visualisers (3.9.0)

A Manim-style stage sits on top of the code: anti-aliased shapes and text that you create, move, scale, rotate and
recolour with the same timeline (`with s.together():` works too). Positions are pixels, `x, y` = centre.

```python
box = s.rect(260, 220, 200, 90, fill='blue', fill\_opacity=.25, radius=14, show=False)
dot = s.circle(640, 220, 40, stroke='yellow', show=False)
arr = s.arrow(360, 220, 580, 220, show=False)
txt = s.label('hello', 260, 220, size=28, show=False)      # `s.text` is the code text, so labels are s.label
box.create(); dot.pop(); arr.create(); txt.create()          # appear: create / fade\_in / pop / show
box.shift(0, 150); box.recolor(fill='green'); txt.set\_text('moved'); dot.pulse(); dot.flash('white')
s.group(box, txt).shift(300, 0)                              # groups move / fade / scale / rotate together
```

* Shapes: `rect rounded circle ellipse dot line arrow polygon polyline label group`.
* Object actions: `create uncreate fade\_in fade\_out fade pop show remove shift move\_to scale\_to rotate rotate\_to resize aim recolor set\_text pulse flash`.
* Options on every shape: `space='world'` (follows the camera) / `'screen'` (pinned) / `'code'` (units are code cells); `z<0` draws behind the code.
* Easings: `linear smooth out in inout bounce elastic back` (e.g. `o.move\_to(600, 400, 1, 'bounce')`).
* **Array visualiser**: `a = s.array(values, x, y, cell=52); a.appear(); a.pointer('lo', 0, 'cyan', side='below'); a.mark(i, 'yellow'); a.swap(i, j); a.set(i, v); a.dim(lo, hi); a.range(lo, hi)`; pointers have `.move\_to(index)`.
* Examples: `demo\_shapes.py` (tour of the shapes) and `demo\_binary/demo\_arrays.py` (binary search: code on the left, array + pointers on the right).
* Needs SDL 2.0.18+ for smooth edges (older SDL falls back to plain filled shapes).

### Auto-trace (3.9.0)

`s.trace()` runs the code of the scene and animates the run, no hand-written steps:

```python
s = A.Scene('binary\_search.py', font\_size=22, margin=(48, 70))
s.type(cps=80)
s.trace(step=0.55)                  # or s.trace(call='fact(4)') for a file that only defines functions
```

* The line being executed lights up (purple on a call, green on a return).
* Every call gets a **frame card** on the right (arguments, locals; changed values flash yellow, `-> value` on return), plus a `globals` card. Recursion stacks the cards.
* The first list of up to 16 numbers becomes an **array**; integer variables named `lo hi low high left right l r i j k mid m p pivot start end idx index cur pos` become pointers on it, and changes to the list's items flash.
* `print` output is typed in the terminal panel at the end.
* Options: `max\_steps=160` (stops with a note), `max\_seconds=80` (speeds up long runs), `region=(x0, y0, x1, y1)`, `arrays=False`, `show\_globals=False`, `show\_output=False`.
* The file really is executed (stdin is empty, `timeout=8` s). Examples: `demo\_binary/demo\_trace.py`, `demo\_trace\_fact.py`.

### Layout, line numbers, auto-follow, notes, captions (3.10.0)

* `Scene(..., line\_numbers=True)` adds a gutter with line numbers (they follow inserts, deletes and moves).
* **Auto-follow**: while code is being typed the view scrolls so the line being typed stays visible (long files no longer type "off screen"). A following `s.camera(...)` takes over; `Scene(follow=False)` turns it off.
* **Manim-style placement** (works on shapes, groups and arrays; `dur=0` places instantly, `dur>0` slides):
`box.next\_to(other, DOWN, buff=24)`, `box.to\_edge(UP)`, `box.to\_corner(UR)`, `box.align\_to(other, LEFT)`, `box.center()`,
`box.move\_to(other)`; `s.group(a, b, c).arrange(RIGHT, buff=30)` and `.arrange\_grid(cols=3)`.
Directions `UP DOWN LEFT RIGHT UL UR DL DR ORIGIN` are predefined in animation scripts (and `A.UP`, ...); `s.frame` is the screen as a target (`x.next\_to(s.frame, UP)`); `s.W`, `s.H` are the size. `obj.bbox()` gives (left, top, right, bottom); text width is an estimate.
* `s.note('text', line=4)` puts an arrow + comment beside a line of code (follows the code when it scrolls / the camera moves); `hold=2` removes it by itself.
* `s.caption('text', hold=2.5)` (alias `s.say`) shows a subtitle bar at the bottom; `wait=False` carries on meanwhile.
* Example: `demo\_layout.py`.
* Command line (`:`, `/`): Left/Right move the cursor, Home/End, Del, Ctrl+Left/Right (word), Ctrl+A/E, Ctrl+B/F, Ctrl+W (delete word), Ctrl+U / Ctrl+K (delete to start / end). In `/` search the arrows still jump between matches; use Ctrl+Left/Right there.

### Math graphs: 2D and 3D (3.11.0)

```python
s = A.Scene(text=' ', name='graph.txt')
ax = s.axes(x\_range=(-7, 7, 1), y\_range=(-2.5, 2.5, 1), width=1100, height=460, x\_label='x', y\_label='y', grid=True)
ax.create()
f = ax.plot('sin(x)', color='yellow'); f.create(1.6)           # a string in x (^ or \*\*), or any Python function
d = f.dot(-7); d.fade\_in(); f.travel(d, -7, 3, dur=2.5)        # a dot rides along the curve
ax.tangent(f, 1.0).create(); ax.area(f, 0, 3.14).fade\_in()     # tangent line, shaded area
f.morph\_to('sin(2\*x)', dur=1.5)                               # the curve turns into another one
ax.riemann(f, 0, 3, n=10).create(0.8, lag=0.6)                # Riemann rectangles
ax.parametric('cos(t)', 'sin(t)', (0, 6.28)); ax.vector\_field(lambda x, y: (-y, x))
```

* Axes: `plot parametric dot label line vline hline tangent area riemann vector\_field c2p p2c`, plus all the layout calls (`ax.to\_edge(LEFT)`, `ax.shift(...)` moves everything drawn on it). Curves are clipped at the edges of the axes and split at asymptotes (`tan(x)`, `1/x`).
* **3D**: `a = s.axes3d(x\_range=(-3, 3), y\_range=(-3, 3), z\_range=(-1.2, 1.2), size=240)`; `a.surface('sin(sqrt(x\*\*2+y\*\*2))')` (wireframe), `a.curve(fx, fy, fz, (t0, t1))`, `a.point(x, y, z)`, `a.label3('P', x, y, z)`; camera: `a.rotate(180, dur=4)` (degrees of azimuth, optional `elev=`), `a.rotate\_to(azim=-55, elev=60)`. Everything drawn turns with the camera. The view is orthographic. `a.surface(f)` is a **shaded surface** by default: lit faces, depth-sorted again at every camera angle (so it rotates correctly), coloured by height (`colors=('blue', 'yellow')`, `wire=False` hides the mesh lines, `n=34` faces per side). `shaded=False` gives the old see-through wireframe (`grid`, `res`, `color`, `color2`).
* Examples: `demo\_graph.py`, `demo\_graph3d.py`.
* Fix in this version: the last point of polygons / polylines was dropped by the renderer (polygons looked skewed).

### Data-structure visualisers and the call tree (3.12.0)

```python
st = s.stack(220, 600, capacity=5);  st.appear();  st.push(4);  st.peek();  st.pop()
q  = s.queue(760, 120);              q.appear();   q.enqueue('a');  q.dequeue()
ll = s.linked\_list(\[3, 7, 9], 760, 300);  ll.appear();  ll.pointer('cur', 0).move\_to(ll.node\_x(2));  ll.insert(1, 5);  ll.remove(0)
t  = s.bst(region=(470, 400, 1250, 640));  \[t.insert(v) for v in (8, 3, 10, 1, 6)]   # insert shows the search path
t.find(6);  t.traverse('inorder')                  # also 'preorder', 'postorder'
g  = s.graph(list('ABCDEFG'), \[('A', 'B'), ('A', 'C'), ...], center=(640, 380), radius=220)   # or {'A': (x, y), ...} + directed=True, weights=True
g.appear();  g.bfs('A');  g.unmark();  g.dfs('A')
tr = s.tree(region=(...));  n = tr.add('root');  c = tr.add('child', parent=n);  tr.mark(c, 'green');  tr.badge(c, '-> 5')
```

* Every visualiser also takes the layout calls (`next\_to`, `to\_edge`, `shift` ...). Trees re-balance and shrink to fit their region as nodes are added.
* **Call tree**: `s.trace(mode='tree')` draws one node per call (`fib(3)`), highlights the running one, and puts each return value under its node. Best for recursion.
* Examples: `demo\_structures.py`, `demo\_graph\_bfs.py`, `demo\_trace\_tree.py`.

### Full control over the code (recolour, edit, diagnostics)

All of this happens inside the animation; the file on disk is never changed. Line numbers always mean
the lines *as they are at that moment* (after an `insert`, the numbers below shift).

|Call|Effect|
|-|-|
|`paint('mid', 'cyan', lines=None, regex=False)`|recolour every match of a word/regex|
|`color(lines, cols=(a,b), color=...)` / `uncolor(...)`|recolour a range / restore syntax colours|
|`insert(after, text, how='type'\|'fade')`|new line(s); the lines below slide down|
|`replace(line, text, how='type'\|'fade')`|old text fades, new text typed / cross-faded|
|`edit(line, 'old', 'new')`|change a piece of one line|
|`delete(lines)`|fade out, gap closes|
|`move(lines, to)`|slide a block to just after line `to` (0 = top)|
|`squiggle(lines, cols, severity, message, hold)`|wavy underline (1 error, 2 warn, 3 info, 4 hint)|
|`show\_diagnostics(each=2.5)`|replay the scene's diagnostics one by one|

Diagnostics: `Scene(...)` takes the diagnostics of the open editor buffer for the same file (LSP, or
`basix.set\_diagnostics(path, \[...])` in your script) unless you pass `diagnostics=\[...]`
(`(line0, col, severity, message)` or `(line0, col, end\_line0, end\_col, severity, message)`).
`basix.get\_diagnostics(\[filename])` and `basix.set\_diagnostics(...)` now match files by real path,
so relative and absolute names both work.

Example: `demo\_edit/demo\_code\_edit.py`.

## HTML + CSS (syntax colours and autocomplete)

* **Colours (built in):** `.html .htm .xhtml .vue .svelte .xml .svg` and `.css`. The HTML lexer knows tags, attributes,
quoted/unquoted values, `\&entities;`, comments, `<!doctype>`, and highlights `<style>` blocks as CSS and
`<script>` blocks as JavaScript. The CSS lexer knows selectors, `.class`/`#id`, pseudo-classes/elements, `@rules`
(nested `@media`/`@keyframes` too), properties, values, units, hex colours, `var(--x)`, `!important`, comments.
* **Autocomplete (plugin `htmlcss.py`, seeded into `\~/.basix/plugins` on first run; copy it there yourself if your plugin folder already existed):**
`<` tag names (inserts the closing tag, cursor between), `</` closes the open tag, attribute names per tag,
attribute values (`type="`, `rel="`, class/id names from the file), `\&` entities; in CSS (files, `<style>`, `style="..."`):
property names, values per property, colours, units after numbers (`10p` -> `10px`), `:hover` / `::before`, `@media`, `var(--...)`.
Short prefixes work in these files (popup after 1 character); Ctrl+Space forces it.
* Candidates may contain `\\x01` to say where the cursor goes after accepting (plugin API, any language).
* Config in `.basixrc`: `basix.htmlcss = {'enabled': True, 'max\_scan': 400000}`.

## Adding a language (no rebuild)

```python
# in \~/.basixrc or any plugin; :reload to re-run after changes
basix.syntax('zig', \['.zig'],
             keywords=\['const', 'pub', 'fn', 'var', 'while', 'if', 'else', 'return', 'try'],
             types=\['u32', 'i32', 'void', 'bool'],        # second keyword colour
             line\_comment='//', block\_comment=None,        # block\_comment=('/\*', '\*/')
             quotes='"\\'', ignore\_case=False)              # quotes='"\\'`' for backtick strings, ignore\_case=True for SQL
```

* Open buffers are re-coloured at once; the keywords also feed the autocomplete popup; calling it again with the same
name replaces the definition; user languages win over built-in ones.
* `plugins/languages.py` (seeded) already defines Java, Kotlin, C#, Dart, Swift, PHP, Ruby, Lua, SQL, YAML, TOML, INI, Makefile.
Edit it, or delete a line to drop a language.
* This is the keyword / comment / string scanner. Markup with nested languages (HTML, CSS) has its own lexer in C.
* LSP for any language: `basix.lsp\_extensions = {'.zig': 'zig'}; basix.lsp\_servers = {'zig': \['zls']}`.
Defaults now exist for Java (`jdtls`), Kotlin, C#, Dart (`dart language-server`), Swift, PHP, Ruby, Lua, HTML/CSS/JSON/YAML
servers; they are only started if installed. (Copy the new `lsp.py` over your plugin copy.)

## Record your editing session as an animation

```
:record             start recording the current file
  ... edit normally ...
:recstop \[speed]    stop; writes <file>.rec.py and plays it   (speed 2 = twice as fast)
:recplay            play the last recording again
:animexport out.mp4 export it (ffmpeg), or:  basix --anim file.rec.py --export out.mp4
```

* Plugin `recorder.py` (seeded). It samples the buffer \~10x/second, groups quick edits into bursts, diffs them into
`extend` (keep typing on a line), `insert`, `replace`, `delete` actions, keeps short pauses and cuts long ones.
* The result is a normal `basix.anim` script (with `# --- step N ---` markers): edit it, add `callout` / `highlight` /
`camera`, change the pace, then play or export. New Scene options: `Scene(text=..., name='x.py')`, and `s.extend(line, 'more text', cps)`.
* Tune in `.basixrc`: `basix.recorder = {'speed': 1.0, 'idle': 1.0, 'gap': 0.6, 'size': (1280, 720), 'fps': 30, 'font\_size': 28, 'autoplay': True}`.
* Limits: it records the text of one file (not the mouse, cursor or other buffers), and edits made within one sample
interval are merged, so very fast edits animate as one step.

## Fuzzy finder (files, buffers, project search)

```
Ctrl+P  :files \[q]   fuzzy-open a project file (recent files first; git-aware, else a directory walk)
Ctrl+G  :grep \[pat]  live project search (ripgrep if installed); Enter jumps to the match
Ctrl+B  :bufs        switch buffer          Ctrl+L  :lines   jump to a line of this file
        :recent      recently opened files
```

* In the picker: type to filter (spaces = AND, matches highlighted), Up/Down or Ctrl+N/P move, Enter opens, Esc closes,
Ctrl+U clears, PgUp/PgDn page, mouse click and wheel work.
* Ctrl+P used to mean "previous buffer" in normal mode; Ctrl+PageUp/PageDown still cycle buffers. Don't want the keys?
`basix.finder = {'keys': False}` in `.basixrc` (the `:` commands stay).
* The picker is a core API, so your own plugins can use it:
`basix.pick(items, callback, title='', live=None, initial='', filter=True)` - items are strings or `(label, value)`;
`callback(value)` runs on Enter; `live(query) -> items` re-fills the list as you type (set `filter=False` to show
the results unfiltered). Also `basix.pick\_close()`, `basix.pick\_active()`.
* Plugins share one Python namespace: prefix your top-level names (finder.py uses `\_fd\_`) so they can't clash.
* Tune: `basix.finder = {'ignore': \[...], 'max\_files': 20000, 'max\_hits': 300, 'root': None}`.

## Split windows

```
:sp \[file]  :vs \[file]   split horizontally / vertically (new window gets the focus; optional file opens in it)
:close  :q               close this window (the last window quits / closes the buffer as before)
:only                    close all other windows
Ctrl+W then:  s v        split           w W p   next / previous window      h j k l   move to the window left/down/up/right
              c q  o     close / only    = + - < >   equalise / resize        (arrow keys work after Ctrl+W too)
```

* Every window has its own cursor and scroll position, also when two windows show the same buffer (edits show in both).
The window header shows the file name; the focused one is highlighted. Click a window to focus it; the mouse wheel
scrolls the window under the pointer.
* Plugins: `basix.split(vertical=False, file=None)`, `basix.close\_window()`, `basix.only\_window()`,
`basix.window\_count()`, `basix.focus\_window(n)`.
* Limits: up to 8 windows; split sizes are not draggable with the mouse (use Ctrl+W + - < >); animations play full-screen.

## Search (`/`, `?`, Ctrl+F)

* Incremental: matches highlight as you type and the view jumps to the first one (the current match is brighter).
* **Arrow keys (or Ctrl+N / Ctrl+P) inside the prompt jump to the next / previous match** without leaving the prompt, like the
old terminal Basix. Backspace re-searches. `\[3/12]` shows where you are; `no match` turns orange.
* Enter keeps the position you are on; Esc puts the cursor, scroll position and previous search back.
* `n` / `N` repeat, `\*` searches the word under the cursor, Esc in normal mode clears the highlight. `:set ignorecase`.

## Sessions

```
basix              (no file) restores the files, split windows, cursor and scroll positions you had in this folder
basix file.py      opens just that file (the session is still saved when you quit)
:session save | load | clear      :sessions   pick any saved project session
```

* Plugin `session.py` (seeded). One session per working folder in `\~/.basix/sessions/`. Only files that exist on disk are
stored; unsaved text is not. Tune: `basix.session = {'auto\_save': True, 'auto\_restore': True, 'max\_files': 30}`.
* Plugin API added for it (usable in your own plugins): `basix.layout()`, `basix.buffer\_list()`, `basix.buffer\_index()`,
`basix.set\_scroll(row, col)`, `basix.window\_index()`, `basix.split(vertical, file, ratio)`.
* Opening a file into a single empty, untouched buffer now replaces it instead of leaving an extra `\[No Name]` tab, and
`:e` of a file that is already open (even via another path spelling) switches to it.

## Multiple cursors

```
Ctrl+D        select the word under the cursor (or the one-line selection); press again to add the next match
Ctrl+L        select every match               Alt+Up / Alt+Down   add a cursor on the line above / below
Ctrl+U        drop the newest cursor           Esc                 leave (the whole session is one undo step)
```

* While several cursors are active, typing, Backspace, Delete, Tab, Ctrl+V (one line), Left/Right/Up/Down/Home/End act on all of
them. Enter is not supported (leave with Esc first). `:mcall` is the same as Ctrl+L.
* Limits: selections are single-line, up to 512 cursors, auto-pairs and completion are off while multi-cursor is active.

## Replace (`:greplace`)

```
:greplace /old/new/        this file only (like Vim's :%s), literal and case-sensitive; one `u` undoes it
:greplace /old/new/w       whole words only   (print -> println leaves "println" alone)
:greplace /old/new/i       ignore case        :greplace #a(\\d+)#b\\1#r   regex (any delimiter, \\1 works)
:greplace /old/new/p       the WHOLE PROJECT (git root, else the current folder): preview, then confirm
:greplace undo             put back the last project-wide replace
```

Flags combine (`/print/println/wp`). Project mode lists every changed line under its file, with the folder it will touch and the
counts, on a `>> APPLY` line; nothing changes until you choose it (`>> CANCEL` or Esc backs out). Before writing, the exact
changes are saved, so `:greplace undo` restores them line by line (lines you edited since are left alone). Open clean buffers
are edited through the buffer and saved; buffers with unsaved changes are skipped and counted.

## Draggable split borders

Drag the line between two windows with the mouse (the pointer changes to a resize arrow when you are on it). `Ctrl+W + - < >`
still works from the keyboard.

## File tree sidebar

```
Ctrl+E  or  :tree \[dir]    open the tree and focus it;  Ctrl+E again moves focus back to the editor;  :tree closes it
in the tree:  j/k or Up/Down move   Enter / l / Right open file or expand folder   h / Left collapse or go to parent
              g / G top / bottom    r refresh    . show hidden files    q close    Esc back to the editor
mouse: click opens a file / toggles a folder, wheel scrolls, drag the right edge to resize
```

* Starts at the current working folder and reveals the file you are editing; folders first, `.git`, `node\_modules` and
`\_\_pycache\_\_` are never shown. The open file is highlighted. Works together with splits (a file opens in the focused window).

## Tree-sitter highlighting

`treesitter.py` (seeded) colours code from real parse trees: functions, types, constants, decorators, f-strings and nested
constructs come out right where the keyword scanner guesses. It is optional: without the packages nothing changes.

```
python3 -m pip install tree-sitter tree-sitter-python tree-sitter-javascript tree-sitter-c tree-sitter-rust tree-sitter-go ...
:ts            status (which grammars are installed, on/off)      :ts off / :ts on      :ts install   print the pip command
```

* Use the pip of the same Python version Basix embeds (on Windows: the `pythonXY.dll` it loads). Grammars known: python,
javascript, typescript/tsx, c, cpp, rust, go, java, json, html, css, bash, ruby, php, c-sharp, lua, toml, yaml.
* It re-parses \~0.12 s after you stop typing; lines you just edited keep the built-in colours until then (no flicker).
Files over 2 MB keep the built-in colours. Tune: `basix.treesitter = {'delay': 0.12, 'max\_bytes': 2000000, 'langs': None}`,
extra extensions: `basix.ts\_extensions = {'.mjs': 'javascript'}`.
* Plugin API behind it, usable for your own highlighters: `basix.set\_spans(\[(line, start\_byte, end\_byte, cls)], filename=None)`
(later spans win; cls 1 comment, 3 keyword, 4 builtin, 5 string, 6 number, 7 function, 8 type, 9 constant) and `basix.clear\_spans()`.

## Git

`git.py` (seeded; needs `git` on PATH). The gutter compares the buffer with `HEAD` live as you type: **green bar** added,
**orange bar** changed, **red dash** deleted lines. Files outside a repository are left alone.

```
:blame            who last changed this line            :gblame on|off   show it in the status line as the cursor moves
:hunks            pick a changed hunk and jump          :hn / :hp        next / previous hunk
:hstage           stage the hunk under the cursor (save first)           :hrevert   undo the hunk (Ctrl+Z / u brings it back)
:gstatus          pick a changed file to open           :gdiff           this file's diff in :out
:glog             pick a commit, stat in :out           :gadd  :gcommit message
```

* Plugin API used: `basix.set\_signs(\[(line, kind)])` (1 added, 2 changed, 3 deleted above, 4 deleted below), usable for linters etc.
* Tune: `basix.git = {'signs': True, 'delay': 0.3, 'max\_lines': 20000}` (bigger files get no gutter marks).

### Split borders, more

* **Highlight:** the border under the pointer (or being dragged) turns accent-coloured and thicker.
* **Snap + size hint:** dragging snaps to 1/4, 1/3, 1/2, 2/3, 3/4 and shows `36 | 73 cols` (or rows) next to the pointer. Hold **Alt** to resize freely.
* **Double-click a border:** maximises the side with the focused window (to 85%); double-click again to restore. Double-click the sidebar edge to reset its width.
* **Move windows:** drag a window's header (its title bar) onto another window. Drop in the **middle** to swap them, or on the
**left / right / top / bottom quarter** to dock it there; the target area lights up while you drag.

## Command palette

`Ctrl+Shift+P` (or `:palette \[text]`) opens one fuzzy list of everything Basix can do:

* `\[cmd]` every `:` command with a one-line description. Commands that take arguments open the command line with the name filled in; the rest run immediately.
* `\[key]` key bindings (Enter runs the ones that are safe to trigger, otherwise it shows the key).
* `\[opt]` every option with its current value. On/off options toggle at once; numeric ones open `:set name=`.

Entries you used recently float to the top (`\~/.basix/palette.json`). Your own commands appear automatically; give the function passed to `basix.command()` a one-line docstring to have it shown as the description. New API for plugins: `basix.options()`, `basix.user\_commands()`, `basix.maps()`, `basix.prompt(kind, text)`.

## LSP: rename, references, problems, format

New with a running language server (clangd, pylsp, pyright, rust-analyzer, gopls, ...):

|Command|What it does|
|-|-|
|`:rename \[new]` / `F2`|rename the symbol under the cursor in every file (other files are left unsaved: `:wa`)|
|`:refs`|find references, in a picker|
|`:symbols`|symbols of this file, in a picker|
|`:problems`|every error / warning the server reported, in a picker|
|`:dn` / `:dp`|next / previous diagnostic in this file|
|`:format`|format the file with the server|
|`:actions`|code actions / quick fixes at the cursor|
|`:fmtsave on\|off`|format on save for this session; permanently: `basix.lsp\_format\_on\_save = True` in `\~/.basixrc`|

## Plugin manager

`:pm` lists every plugin (bundled or yours, on or off, edited or not) and lets you disable/enable, edit, restore the bundled version or delete it. `:pm list`, `:pm enable|disable name`, `:pm new name` (creates a plugin from a template and opens it). Disabling renames `name.py` to `name.py.off`; run `:reload` to apply.

## Integrated terminal

`Ctrl+`` (or `:terminal`) opens a real shell in a panel at the bottom: your `$SHELL`on Linux/macOS,`%COMSPEC%`(cmd.exe) on Windows via ConPTY (Windows 10 1809+; set`BASIX\_SHELL=powershell.exe`or use`:terminal powershell`). It is a full xterm-style terminal, so colours, `vim`, `less`, `htop`, `git log` and friends work.

* `Ctrl+`` shows the panel and focuses it; pressed again while focused it hides the panel (the shell keeps running); pressed while hidden it brings the same shell back. Click in the editor to give the keys back to the editor, click in the panel to type in it.
* Everything you type goes to the shell, except `Ctrl+`` (hide), `Ctrl+Shift+P`(command palette),`Ctrl+Q`(quit) and`F11`.
* Copy: select with the mouse (copies on release; double-click selects a word) or `Ctrl+Shift+C`. Paste: `Ctrl+Shift+V` or `Shift+Insert` (also `Ctrl+V` on Windows). Bracketed paste is supported.
* Scrollback (5000 lines): mouse wheel, `Shift+PageUp` / `Shift+PageDown`. Full-screen programs get the wheel as arrow keys.
* Resize: drag the top edge of the panel; double-click the panel header to maximise / restore.
* `:terminal <command>` runs a command in the panel, `:terminal new` restarts the shell, `:terminal kill` closes it. After the shell exits, any key starts a new one.
* `F6` / `:out` still toggles the old output panel (build output, `:grep` results...); it replaces the terminal panel when you use it.
* Plugin API: `basix.term\_open(cmd='')`, `basix.term\_send(text)`, `basix.term\_text()`, `basix.term\_alive()`, `basix.term\_close()`.

## Snippets

Type a trigger in insert mode and press **Tab**: `def`, `for`, `class`, `main`, `if`, `try`... Snippets exist for Python, C/C++, JavaScript/TypeScript, Rust, Go, Java, shell, HTML, Lua and Ruby, plus `todo` and `date` everywhere. **Tab** / **Shift+Tab** then walk through the tab stops (`$1`, `$2` ... `$0` is where the cursor ends up). A stop with default text (`${1:name}`) is emptied when you arrive so you can just type; skip it and the default comes back. The same number twice is a mirror: type at the first one and the others follow when you press Tab.

* `:snip` lists the snippets for this file type (insert one with Enter), `:snip name` inserts by name, `:snipedit` opens your own file.
* Your own snippets: `\~/.basix/snippets.json`, e.g. `{"python": {"pt": {"body": "print(${1:x})$0", "desc": "print"}}, "all": {"sig": "-- $1\\n$0"}}`, or `basix.snippets = {...}` in `\~/.basixrc`. `$FILE` and `$DATE` are available in bodies.
* Snippet names also show up in the completion popup. A plugin can claim Tab with `basix.map('Tab', fn, 'i')`: return `False` from `fn` to let Tab insert a normal tab.

## Code folding

Indent-based folds (works for every language):

|Keys||
|-|-|
|`zc`|close the innermost block around the cursor|
|`zo`|open the closed fold on the cursor line|
|`za`|toggle|
|`zM` / `zR`|close all top-level blocks / open everything|

A closed fold shows `⋯ N lines` after its first line and a `▸` in the gutter. `j`/`k`, scrolling and mouse clicks skip hidden rows; `dd` on a closed fold deletes the whole block (undo restores it); searching or jumping into a folded region opens it automatically. Folds are per buffer and are not saved in sessions yet.

## Narration (text-to-speech)

```python
s.narrate("First we look at the middle element")      # speaks, shows a subtitle, waits until done
s.narrate("Meanwhile the code types", wait=False)      # keep animating while talking
s.narrate("silent subtitle only", caption=True)        # no speech engine -> subtitle with estimated time
A.set\_voice('espeak', voice='en-us', rate=160)         # or 'piper', 'say', 'sapi', or cmd='mytts {text} {out}'
```

* Engines tried automatically: `BASIX\_TTS` / `set\_voice(cmd=...)` (placeholders `{text}`, `{textfile}`, `{out}` = wav path),
espeak-ng / espeak, piper (`BASIX\_PIPER\_MODEL` or `voice=<model>`), macOS `say`, Windows SAPI (PowerShell).
* Speech is cached in `\~/.basix/tts/`, mixed into one 24 kHz WAV, played in the preview window and muxed into
mp4 (AAC) / webm (Opus) exports. GIF/AVI exports stay silent. `ffmpeg` is needed for export (and for odd WAV formats).
* Options: `speed=1.2`, `voice=...`, `caption=False`, `pad=0.25` (pause after the sentence).

## Presenter mode

```python
s.type(lines=(1, 3))
s.pause()                 # preview stops here until Space / Enter / Right / click
s.highlight(lines=2)
s.pause()
```

Pause points show as ticks on the progress bar. Seeking (Left, Home, clicking the bar) works as usual.
Exports ignore pauses and play straight through.

## Format presets and watermark

```python
s = A.Scene(preset='vertical', watermark='@yourname')   # 1080x1920 for Shorts / Reels / TikTok
s.add\_watermark('mysite.dev', pos='top-left', opacity=0.4)   # or add it later
```

Presets: `hd` (1280x720), `wide` (1920x1080), `4k`, `vertical` / `9:16` / `shorts` / `reels` / `tiktok` (1080x1920),
`square` / `1:1`, `portrait` / `4:5`. A preset sets size, font size and margin; passing `size=`, `font\_size=` or `margin=` still wins.
Watermark positions: `bottom-right` (default), `bottom-left`, `top-right`, `top-left`, `bottom`, `top`.

## Diff animation (old code morphs into new)

```python
s = A.Scene(text=old\_code, name='total.py', line\_numbers=True)
s.show()
s.diff(new\_code)            # or a file path: s.diff('total\_v2.py')
```

Removed lines flash red and fade out, added lines are typed in and flash green, lightly edited lines cross-fade in place.
Options: `step=0.5` (pause between changes), `how='auto'|'type'|'fade'`, `color=False` (no flashes), `cps`, `hold`.

From git: `s = A.Scene(text=A.git\_show('main.py', 'HEAD\~1'), name='main.py'); s.show(); s.git\_diff('main.py')`
animates the previous commit into your working copy.

## Data-flow arrows

```python
s.flow('total')                 # arrows from where `total` is assigned to every place it is used
s.flow()                        # every variable, one colour each
s.flow(\['t', 'i'], lines=(3, 6), first\_only=True)
g = s.flow('t', clear=False)    # keep the arrows; g.fade\_out() later
```

Python code only (it is parsed with `ast`: assignments, `+=`, loop variables, function arguments, comprehensions and
nested functions are understood; branches are treated in source order). Options: `dur` (seconds per arrow), `step`,
`hold`, `color` (one colour for all), `width`. It works on the code as it is on screen at that moment, so it also
follows inserts / diffs made earlier in the scene.

## Timeline scrubber and chapters

```python
s.chapter('Setup')          # mark the current time
...
s.chapter('Binary search')
print(s.chapters\_text())    # "0:00 Setup\\n0:12 Binary search"  - paste into a YouTube description
```

In the player: chapter ticks on the timeline (pause points from `s.pause()` are the smaller ticks), the current chapter
name next to the time, a hover tooltip with the time and chapter, drag the bar to scrub, click near a tick to snap to it,
`\[` / `]` (or PageUp / PageDown) jump to the previous / next chapter. `s.export('x.mp4')` also writes `x.chapters.txt`.

## Trace: automatic stacks and queues

`s.trace()` now notices a list or `collections.deque` that is used like a stack (`append` + `pop()`) or like a queue
(`append` + `pop(0)` / `popleft()`) and draws it as a real stack / queue next to the variable cards, animating every push and pop.
It works for any element type (strings, tuples, numbers...). Lists that are only appended to, sorted in place or indexed keep their
normal display (numeric lists still become the array with pointers). `s.trace(structures=False)` turns the detection off.
At most two structures are drawn; they sit side by side above the call cards. See `demo\_binary/demo\_trace\_structs.py`.

## Sorting visualizer

```python
s.sort\_viz('quick')                                  # bars + comparison / write counters, then a green sweep
s.sort\_viz('merge', values=\[9, 4, 7, 1, 8, 2, 6])    # your own numbers
s.sort\_race(\['bubble', 'insertion', 'quick', 'heap'], n=24)   # side by side, one operation per tick

def my\_sort(a):                                      # ANY in-place sort works - it is recorded, then replayed
    for i in range(1, len(a)):
        for j in range(i, 0, -1):
            if a\[j - 1] > a\[j]:
                a\[j - 1], a\[j] = a\[j], a\[j - 1]
s.sort\_viz(my\_sort, n=10, title='my own sort')
```

Built in: `bubble insertion selection merge quick heap shell cocktail gnome comb` (`A.SORTS`).
Your function receives a list that records every comparison and every element move, so insertion shifts, swaps, merge
writes and slice assignments (`a\[lo:hi] = ...`) all animate. Inside your function `a.mark(i, 'orange')` / `a.unmark()`
highlight an element (e.g. the pivot). Counting / radix sorts that write new numbers instead of moving elements are not supported
(you get a clear error). The function must leave the list sorted ascending.
Options: `values`, `n`, `seed`, `step` (seconds per operation; default fits `max\_seconds`), `labels`, `title`, `counters`, `color`,
`finish=False`, `hold`, `keep=True` (leave the bars on screen), `region=(x0, y0, x1, y1)`.
`sort\_race` also takes `cols`; it ends with the algorithm that needed the fewest steps.

## Trace: grids, dicts and sets

`s.trace()` also draws, next to the variable cards (and next to automatic stacks / queues):

* a **grid** for a list of lists of plain values up to 12 x 12 (DP tables, boards, mazes, matrices): changed cells flash;
* a **table** for a `dict` that changes during the run (memo tables, counters, graphs as adjacency values) and for a changing `set`:
new keys fade in, changed values flash, deleted keys fade out.

At most three such pictures are drawn (one grid, two dicts / sets, shared with stacks and queues); everything else stays on the
variable cards as text. `s.trace(structures=False)` turns all of it off. Example: `demo\_binary/demo\_trace\_views.py` (LCS table + word counts).

## Trace: bars for sorting

`s.trace()` looks at the list of numbers it draws as an array: if the list is only ever *rearranged* (same numbers, at least two changes,
at least six elements - i.e. a sort) it is drawn as **bars** and swaps slide the two bars past each other; otherwise it stays the
usual row of boxes with `lo / hi / mid / i / j` pointers (binary search, prefix sums ...). Force a look with
`s.trace(arrays='bars')` or `arrays='cells'`; `arrays=False` draws no array.
Bars are also available directly: `b = s.bar\_array(\[5, 2, 9, 1], x, baseline\_y, cell=40); b.appear(); b.swap(0, 2); b.set(1, 7)`.
Example: `demo\_binary/demo\_trace\_sort.py` (traced bubble sort). For sorts you don't want to trace line by line see `s.sort\_viz`.

**Layout note (3.23.1):** `s.trace()` keeps the code and the pictures apart automatically: when the longest line would run under the
panels it shrinks the scene's font size (down to 16 px) and moves the panels a little to the right. Pass `region=(x0, y0, x1, y1)`
to place the panels yourself (then nothing is resized).

## Regression run and showcase

`python3 tests/run\_demos.py \[path/to/basix] \[name-filter ...]` exports every `demo\*.py` headless (SDL dummy driver, half size, 6 fps via
`BASIX\_TEST=1`), prints frames and seconds per demo and exits non-zero if one crashes, times out or produces no frames. Run it after
any change to `anim.py` / `basix\_sdl.c`. `demo\_binary/demo\_showcase.py` combines chapters, narration, flow arrows, diff, trace and a
watermark in one 30-second animation.

## Vim extras (3.25.0)

* Text objects after `d`/`c`/`y` and in visual mode: `iw aw iW aW i" a" i' a' i` a` i( a( ib i\[ a\[ i{ a{ iB i< a< ip ap` (count selects outer level: `d2i(`).
* Find motions `f F t T` with `;` `,`, usable with operators (`dt)`, `cf,`); operators also take `j k G { }` and marks.
* `.` repeats the last change including inserted text (`3.` runs it 3 times). `u`, `@` and `.` are not themselves repeated.
* Marks `ma`..`mz` per buffer; `'a` line, ``a` exact position, `d'a` / `d`a`. Marks do not follow line insertions.
* `cw` now behaves like `ce` (no longer eats the following space).
* Still missing: tag objects (`it`), named registers, `Ctrl+A`, `gu`/`gU`, `dgg`.

## Mathematics (3.26.0)

Typeset formulas with a LaTeX-like source and animate equation steps.

&#x20;   f = s.math(r'\\frac{-b \\pm \\sqrt{b^2-4ac}}{2a}', x, y, size=46)   # centred; show=False to hide first
    f.write(1.5)                      # reveal left to right      (also fade\_in / create / pop)
    g = f.to(r'x = 4', 1.0)           # equal symbols glide to their new place, the rest fades; returns the new formula
    f\['x'].flash()  f.tint('x','yellow')  f.box\_around('x')   # work on every symbol equal to 'x'
    s.derive(\[r'(a+b)^2', r'= a^2+2ab+b^2'], notes=\['expand'], mode='stack')   # lines under each other, '=' aligned
    s.derive(\['2x+3=11', '2x=8', 'x=4'], notes=\['subtract 3', 'divide by 2'], mode='morph')  # one line that transforms


Supported source: `^ \_`, `\\frac \\sqrt\[n]{} \\binom`, `\\sum \\prod \\int \\lim` (with limits), `\\left( \\right)`
(drawn brackets that grow), matrices `\\begin{pmatrix|bmatrix|vmatrix|cases} a \& b \\\\ c \& d \\end{..}`,
`\\vec \\hat \\bar \\overline \\underline`, `\\text{..}`, `\\color{red}{..}`, greek letters, `\\le \\ge \\ne \\approx \\to \\infty \\partial \\nabla \\in \\cup \\cap \\cdot \\times \\pm`, `\\mathbb{R}`, `\\quad \\,`.  Needs a font with the math glyphs (DejaVu Sans Mono has them).

## Math basics (3.27.0)

&#x20;   nl = s.number\_line((-5, 5, 1), y=300, width=900); nl.create()
    nl.point(-2, 'yellow', label='-2'); nl.hop(-2, 3, label='+5'); nl.interval(1, 4, 'open', 'closed')
    fr = s.fraction(3, 4, kind='bar' | 'pie', y=300, w=520); fr.create(); fr.shade(2); fr.equiv(2)   # 3/4 -> 6/8
    s.area\_model(23, 14)            # multiplication as area, partial products, sum
    s.long\_division(7258, 6)        # digit by digit, with remainder
    s.pythagoras(3, 4)              # rearrangement proof: c^2 = a^2 + b^2

See demo\_binary/demo\_math\_basics.py.

## Clearing the stage (3.28.0)

`s.clear\_stage(dur=0.5, keep=\[...])` (alias `s.wipe`) fades out everything on the stage; screen-pinned things (watermark) stay.
`s.chapter('Name', clear=True)` does it at a chapter start. The explainers `area\_model`, `long\_division`, `pythagoras`,
`unit\_circle` and `derive` clear the stage first by default; pass `clear=False` to draw on top of what is there.

## Geometry (3.28.0)

&#x20;   g = s.geometry(unit=70, grid=False)              # math coordinates, y up
    A, B = g.point(-2, -1, 'A'), g.point(2, -1, 'B')
    g.seg(A, B)  g.line(A, B)  g.circle(A, through=B)  g.angle(B, A, C)  g.midpoint(A, B)
    g.perp\_bisector(A, B)                            # compass-and-straightedge construction
    t = g.triangle(A, B, C)                          # t.centroid() .circumcenter() .incenter() .orthocenter() .euler\_line(G, O, H)
    p = g.poly(\[(x, y), ...]); p.reflect(P, Q) .rotate(center, deg) .translate(dx, dy) .dilate(center, k)   # animated images
    s.unit\_circle(angles=(30, 45, 60, 90, 180))      # radius sweeps, sin/cos projections, exact values, sine wave

Construction lines fade away after each triangle centre (`clean=False` keeps them).

## Manim-style formula typesetting (3.29.0)

Formulas now use proportional glyph spacing and, when available, the Latin Modern Math font (the one LaTeX/Manim use) with italic variables. Install `latinmodern-math.otf` in `\~/.basix/fonts/` (or point `BASIX\_MATH\_FONT` at it). Without it Basix falls back to the monospace font with ink-based spacing.

## Algebra (3.30.0)

* `s.function\_explorer('a\*x^2 + b\*x + c', params={'a':1,'b':0,'c':0}, tex=r'y = {a}x^2 + {b}x + {c}')` → `.create()`, `.sweep('a', -2, dur=3)`, `.set(b=2, c=1)`, `.mark\_roots()`, `.mark\_vertex()`: the curve follows the parameters live.
* `s.solve\_linear('3x + 2 = x + 10')`: balance-scale solving, each move applied to both sides with a note and a final check.
* `s.solve\_graph('x^2 - 2', 'x')`: graphs both sides, drops the crossings to the x-axis.
* `s.system(\['2x + y = 5', 'x - y = 1'])`: two lines and their crossing (handles parallel / identical lines).
* `s.sequence('arith'|'geo'|'fib', first=, step=, n=)`: terms, rule arcs, nth-term and sum formulas.
Demo: `demo\_binary/demo\_math\_algebra.py`.

## Calculus (3.31.0)

* `s.derivative('x^2', x0=1)`: a secant swings into the tangent as h → 0 (slope shown), then the slope function f′(x) is traced on a second set of axes (`trace=False` to skip).
* `s.limit('(x^2-1)/(x-1)', a=1)`: points close in from both sides with a value table; a hole is drawn where f(a) is undefined.
* `s.integral('x^2', 0, 3, ns=(4, 8, 16, 40), kind='mid')`: Riemann sums refine toward the exact area.
* `s.area\_between('x^2', 'x + 2')`: shades the region between two curves (limits default to the crossings).
Demo: `demo\_binary/demo\_math\_calculus.py`.

## Smooth rendering (3.32.0)

Animations are now drawn supersampled (2x, then averaged down) so shape edges, curves and text are anti-aliased and glyph spacing is even, in the window and in exported frames/video. Code text is rasterised at 2x too. Set `BASIX\_SS=1` to turn it off (faster on very slow devices) or `BASIX\_SS=3`/`4` for even smoother output. Large text labels also sit at the right height now (they were drawn about a third of a line too low).

## Linear algebra (3.33.0)

* `s.vector\_add((3, 1), (1, 2))`: tip-to-tail addition with the parallelogram (u + v = v + u).
* `s.span((2, 1), (-1, 1))`: every combination a·u + b·v appears as a dot: the whole plane, or just a line when the vectors are parallel.
* `s.projection((3, 2), (4, 1))`: projection of u onto v with the dot-product arithmetic and the resulting vector.
* `s.transform(((2, 1), (1, 2)), eigen=True)`: a 2x2 matrix bends the grid; i-hat and j-hat land on the columns, the unit square becomes a parallelogram of area |det|, and the eigenvector lines (with their eigenvalues) are drawn at the end.
Demo: `demo\_binary/demo\_math\_linear.py`. Note: supersampled export is slower on software renderers (`BASIX\_SS=1` to speed up).

## Probability \& statistics (3.34.0)

* `s.law\_of\_large\_numbers(0.5, n=300)`: the running share of heads wanders, then settles at p.
* `s.bell\_curve(0, 1)`: the normal curve with the 68-95-99.7 rule; `s.bell\_curve(100, 15, rule=False, shade=(85, 130))` shades the probability of an interval.
* `s.binomial(10, 0.5, highlight=(4, 6))`: the pmf as growing bars, with μ, σ and P(lo ≤ X ≤ hi).
* `s.clt('uniform'|'dice'|'exp'|'coin', n=8, trials=240)`: averages of n draws pile up into a bell, with the theoretical curve on top.
* `s.bayes(prior=0.05, sens=0.9, fpr=0.1)`: Bayes' rule as an area diagram with natural frequencies.
* `s.describe(\[2, 3, 3, 4, 5, 9])`: dot plot, mean, median, quartile box, standard deviation.
Demo: `demo\_binary/demo\_math\_probability.py`.

## Advanced mathematics (3.35.0)

* `s.complex\_mul((2, 1), (0, 1))`: multiplying complex numbers is a rotation plus a scaling (polar forms shown).
* `s.euler(3.14159265)`: e^{iθ} walks the unit circle with its cos/sin shadows; at π it ends on e^{iπ} + 1 = 0.
* `s.roots\_of\_unity(5)`: the n-th roots of unity as the corners of a regular polygon.
* `s.fourier('square' | 'sawtooth' | 'triangle', terms=5)`: epicycles (one circle per harmonic) draw the wave.
* `s.slope\_field('x - y', solutions=\[(0, 1), (0, -2)])`: an ODE y' = f(x, y) as a slope field with RK4 solution curves.
* `s.vector\_field('-y', 'x')`: a 2D vector field with particles carried along it.
* `s.taylor('sin', degrees=(1, 3, 5, 9))`: Taylor polynomials hugging the function (`'sin' 'cos' 'exp' 'ln1p'`).
Demo: `demo\_binary/demo\_math\_advanced.py`.

## Arabic and Urdu (3.36.0)

Right-to-left scripts now display properly: letters join (initial / medial / final forms, lam-alef ligatures, the Urdu letters پ چ ٹ ڈ ڑ ژ ک گ ں ھ ہ ی ے), lines run right to left, and mixed text with English and numbers is ordered correctly (a built-in shaper and bidi algorithm, no extra libraries).

* **Animations:** `s.label`, `s.caption`, `s.narrate` captions, titles and `\\text{...}` inside `s.math` formulas all handle Arabic/Urdu automatically. Animated code shows Arabic/Urdu comments and strings shaped.
* **Editor:** Arabic/Urdu stretches in a line are drawn shaped and right-aligned within their columns. This is a display layer: editing, the cursor and selections keep working in logical (typing) order.
* **Font:** Basix looks for `BASIX\_RTL\_FONT`, then `\~/.basix/fonts/` (`FreeSerif.ttf`, `NotoNaskhArabic-Regular.ttf`, `NotoSansArabic-Regular.ttf`, `Amiri-Regular.ttf`, `DejaVuSans.ttf`), the program folder, then system fonts (Arial/Tahoma on Windows, Noto/DejaVu elsewhere). The bundled `FreeSerif.ttf` (GNU FreeFont, free licence) has every Urdu form: copy it to `\~/.basix/fonts/` (Windows: `%USERPROFILE%\\.basix\\fonts\\`). Without a suitable font you will see empty boxes.
* Nastaliq calligraphy is not drawn (it needs full OpenType shaping); the Naskh style is used.
Demo: `demo\_binary/demo\_rtl.py`.

## Variables from the animated code (3.37.0)

Top-level assignments in the code you animate become real variables in your animation script, so you can
write `code = "arr = \[3, 5, 2]"` then `s = A.scene(text=code)` and `s.array(arr, 300, 500)`.
Also available as `s.vars`. Only side-effect-free expressions (literals, arithmetic, `range/len/sum/...`, `math`)
are evaluated; `def`, `class`, imports and anything else are never run, and names your script already defines
are not overwritten. `A.scene(...)` is now an alias of `A.Scene(...)`.

## Narration word highlight (3.38.0)

`s.narrate("text")` now lights the subtitle up word by word while it is spoken: words already read are white, the
current word is yellow, upcoming words are dim. Long text wraps onto several lines. Word timing is estimated from word
length with short pauses after `,` and longer ones after `. ! ?`, spread over the spoken duration (it does not read the
audio itself, so it works the same with or without a speech engine). `s.narrate(text, highlight=False)` gives the old
plain subtitle; Arabic/Urdu text uses the plain subtitle.

## Tags (3.39.0)

Name groups of objects and act on them together.

```python
with s.tagging('intro'):          # everything created inside gets the tag, also by helpers like s.fourier
    a = s.circle(300, 300, 40)
    b = s.label('hello', 300, 400)
c = s.rect(700, 300, 100, 60).tag('keep')    # or tag one object / group afterwards: o.tag('x', 'y'), s.tag('x', a, b)

s.tagged('intro').recolor('red')   # Group of the tagged objects on the stage now (live=False: all of them)
s.clear\_tag('intro')               # fade out just that tag
s.clear\_stage(keep=\['keep'])       # keep= also takes tag names
s.untag('intro'); s.tags()         # remove a tag / {tag: count}
```

## Quit commands in splits (3.39.1)

`:q!` discards only the current buffer when several are open (and closes the window when the screen is split);
`:qa!` quits everything. `:wq` / `:x` with a split now close just that window instead of quitting Basix.

## Touch and VNC controls (3.40.0)

* **Double-click / double-tap** a word selects it (visual mode); with a real touch screen a **long press** does the same.
* **Ctrl + mouse wheel** zooms the font (8-44); on a touch screen a **two-finger pinch** does it.
* On Termux the key toolbar is on by default (also over TigerVNC, where touches arrive as mouse clicks);
`:set notoolbar` hides it.

## Numerical methods (3.41.0)

Each step is drawn on the graph with its numbers underneath:

```python
s.bisection('x^3 - 2', 1, 2, steps=8)            # halve a bracket \[a, b] with a sign change
s.newton('x^2 - 2', 2, steps=5)                  # slide down the tangent to the x-axis
s.gradient\_descent('x^2 + 2\*sin(2\*x)', 3, lr=0.1, steps=14)   # x <- x - lr \* f'(x)
s.euler\_ode('y', 0, 1, h=0.5, steps=6)           # y' = f(x, y): Euler steps vs the true curve (RK4), error shown
```

`f` can be a string in `x` (or `x`, `y` for the ODE) or a Python function. Optional: `x\_range`, `y\_range`, `hold`, `size`, `clear`.
Demo: `demo\_binary/demo\_math\_numeric.py`.

## Call tree of a function (`s.call\_tree`) (3.42.0)

Run a real (recursive) Python function and watch its call tree: a node turns orange when the call starts and green with
its return value when it comes back.

```python
def fib(n): return n if n < 2 else fib(n - 1) + fib(n - 2)
group, result = s.call\_tree(fib, 5)          # extra args / keywords are passed to the function
s.call\_tree(hanoi, 3, max\_nodes=60, speed=1.5, title='Towers of Hanoi')
```

The tree is laid out automatically (parents centred over their children); a counter shows calls and depth.
`max\_nodes` (default 90) stops runaway recursion, `@lru\_cache` wrappers are unwrapped. With more than two
arguments only the first is printed inside the node. Demo: `demo\_binary/demo\_call\_tree.py`.

## Complexity plots (3.43.0)

Time real code on growing inputs, draw the curves and name each growth rate (fitted against O(1), log n, n, n log n, n², n³, 2ⁿ).

```python
group, data = s.complexity({'bubble sort': bubble, 'sorted()': sorted, 'max()': max})
s.complexity(\[f, g], make=lambda n: (list(range(n)), n // 2), sizes=\[100, 200, 400, 800])
```

`make(n)` builds the input (a tuple becomes several arguments; default is a shuffled list of n ints). Without `sizes`, n doubles
from 64 until a call takes longer than `budget` seconds (default 1) or n reaches 2^18. The fastest of `repeat` runs (default 3) is used.
`data` is `{name: \[(n, seconds), ...]}`. The timing runs while the script is loaded, so the numbers are real, not simulated.
Demo: `demo\_binary/demo\_complexity.py`.

## Formula to code (3.44.0)

A sum or product written as maths, as the loop that computes it, and the loop running term by term (highlighted line,
variable panel, a growing row of terms with the running total):

```python
s.sum\_loop('i\*\*2', 1, 5)                       # sum of i^2 for i = 1..5 = 55
s.sum\_loop('2\*i - 1', 1, 6)                    # the first six odd numbers
s.sum\_loop('i', 1, 5, product=True)            # 5! = 120   (var='k' renames the loop variable)
```

Returns `(group, value)`. Demo: `demo\_binary/demo\_sum\_loop.py`.

## Windows installer (3.44.0)

`windows/make\_dist.sh` builds Basix with its own Python and stages `dist/Basix/` (exe, DLLs, Python standard library, fonts,
demos, docs) plus a portable zip; `windows/basix.iss` (Inno Setup) turns that into `Basix-<version>-setup.exe` with Start-menu
and optional desktop shortcuts, "Add to PATH" and an "Edit with Basix" right-click entry. Nothing needs to be installed first.

Easiest: push the project to GitHub and run the **Windows installer** workflow (`.github/workflows/windows.yml`, Actions tab ->
Run workflow, or push a tag like `v3.44.0`); the setup .exe and the portable zip are attached to the run. By hand: install MSYS2,
open the *MINGW64* shell, install the packages listed at the top of `make\_dist.sh`, run it, then
`iscc /DAppVersion=3.44.0 windows\\basix.iss` (Inno Setup 6).

A bundled interpreter is used automatically when `python/bundled.txt` is next to `basix.exe`; `DejaVuSansMono.ttf`,
`latinmodern-math.otf` and `FreeSerif.ttf` next to the exe are found without any setup.

## Smooth linear-algebra transform (3.44.1)

`s.transform(M)` no longer jitters: the grid, unit square and basis arrows now each move with one smooth tween (every point
travels in a straight line from its place to its image, so this is exact) instead of 36 short linear steps. The underlying
bug is also fixed for every animation that does `line.move\_to(...)` followed by `line.aim(...)`: the far end used to jump
at each step, now `aim` takes over cleanly. New: `Obj.set\_line(x1, y1, x2, y2, dur)` moves both ends of a line/arrow in one tween.

## Non-linear maps: `s.warp` (3.45.0)

`s.transform(M)` is linear, so grid lines stay straight. `s.warp(f)` applies any map of the plane and the grid lines **bend**
(every point glides in a straight line to its image, like Manim's `ApplyPointwiseFunction`); the unit square is drawn deformed.

```python
s.warp('x + 0.4\*sin(y), y + 0.4\*sin(x)')     # two expressions in x and y
s.warp('z^2/6')                               # a complex function of z = x + iy: exp(z/3), 1/z, sin(z), sqrt(z), z^3 - 2\*z ...
s.warp(lambda x, y: (x + y\*y/4, y))           # any Python function (x, y) -> (x', y')
s.warp(f, dur=4, unit=45, tex=r'\\text{my map}')
```

Points where the function is undefined (division by zero, log of 0) keep their neighbour's position, and far-away images are
clamped, so maps like `1/z` do not break the picture. Demo: `demo\_binary/demo\_math\_warp.py`.

## 3D linear algebra and maps (3.46.0)

```python
s.transform3d(M, dur=3.0, N=2, eigen=True, orbit=110)   # M is 3x3
s.span3d(vectors)                                       # 1, 2 or 3 vectors
s.warp3d('x + 0.5\*sin(y), y + 0.5\*sin(z), z + 0.5\*sin(x)', dur=3.0)
s.warp3d(lambda x, y, z: (x, y, z + 0.3\*(x\*x + y\*y)))
```

* `transform3d` shows a grid of planes and the unit cube bending into a parallelepiped, the basis arrows landing on the columns
of M, the determinant, and real eigenvector lines (`eigen=True`). The camera orbits slowly (`orbit` degrees).
* `span3d` draws the span: a line, a plane (with its normal) or a lattice filling space, with the translucent parallelepiped
of the vectors. Dependent vectors are detected (rank 1/2/3).
* `warp3d` applies any non-linear map (expression string or callable); undefined points keep their neighbour.

Demo: `demo\_binary/demo\_math\_3d.py`. Verified only with a stand-in rasterizer so far, not the real renderer.

## Homogeneous transformations: `s.homogeneous` (3.47.0)

```python
s.homogeneous(((1, 0, 2), (0, 1, 1), (0, 0, 1)))                        # raw 3x3 -> the plane
s.homogeneous(\[('rotate', 45), ('translate', 2, 1), ('scale', 1.5)])    # pipeline, one step at a time
s.homogeneous(\[('perspective', 0.15, 0.1)])                             # last row (0.15, 0.1, 1): points divided by w
s.homogeneous(M4)                                                       # raw 4x4 -> space
s.homogeneous(\[('rotate', 60, 'z'), ('translate', 1, 0, 1), ('perspective', 6)])
```

A point is lifted to `(x, y, 1)` (3D: `(x, y, z, 1)`), multiplied by the matrix and divided by the last coordinate `w`, so
translation and perspective become ordinary matrix products. A 3x3 matrix or 2D steps act on the plane (a yellow **F** and a
red origin dot make rotation and translation visible); a 4x4 matrix or 3D steps act on space (grid planes and unit cube).

Steps: `translate`, `rotate` (degrees; 3D adds the axis `'x'|'y'|'z'`), `scale` (one number or one per axis), `shear`
(2D: kx, ky; 3D: six factors), `perspective` (2D: px, py; 3D: d), or a raw matrix. The label shows the matrix of the current
step and, at the end, the product `M = M\_n . ... . M\_1`. Rotations are split into pieces of at most 60 degrees so they turn
instead of shrinking. Points sent to infinity (w = 0) keep their neighbour. If the steps alone are ambiguous (only
`('scale', 2)`), pass `dim=2` or `dim=3`. Demo: `demo\_binary/demo\_math\_homogeneous.py`.

## Explain a concept: `explain.py`

A stand-alone script (plain Python 3, no packages) that writes a Basix animation script for you. Keep it next to `anim.py`
so it can check the result with a dry run.

```
python explain.py "eigenvectors"                  # one of the 31 built-in explanations  -> eigenvectors\_anim.py
python explain.py --list                          # what is built in
python explain.py --outline notes.txt             # your own outline -> animation
python explain.py --code fib.py --call "fib(6)"   # explain a program: typed in, then traced line by line
python explain.py "how does a hash table work" --llm     # Claude writes a new script (ANTHROPIC\_API\_KEY set)
python explain.py "eigenvectors" --voice -o e.py  # spoken (s.narrate) instead of silent subtitles
python explain.py "eigenvectors" --export out.mp4 # also render the video (needs `basix` on PATH, ffmpeg for mp4)
```

Play the result with `basix --anim eigenvectors\_anim.py` or `:anim` in the editor.

* **Built-in**: the request is matched against keywords ("what are eigenvalues", "why does 1/z bend the grid"); each
explanation is a short film of subtitles plus the ready-made lessons (`transform`, `warp`, `fourier`, `taylor`,
`call\_tree`, `sort\_race`, `homogeneous`, ...). If nothing fits, it says so and suggests the closest ones.
* **Outline** (one item per line): `# Title`, `## Chapter`, a plain sentence becomes a subtitle, `$ tex` a formula,
`@ s.warp('z^2/6')` a raw anim.py line, `-- comment` is ignored.
* **`--llm`**: sends the concept plus a cheat-sheet of every `s.\*` call (built from `anim.py`'s own docstrings) to Claude,
then dry-runs the answer and sends any error back so it repairs itself (`--tries`, default 3). Uses only the standard
library; the model is `--model` or `EXPLAIN\_MODEL` (default `claude-sonnet-5-5`).
* The dry run executes the script against a stand-in for the window, so it catches wrong method names, bad arguments and
endless loops, not how things look.

## Explain anything: `s.explain` (3.48.0)

One call that looks at what you give it and plays a short film with subtitles, built from the lessons above.

```python
s = A.Scene(text='', size=(1280, 720), line\_numbers=False)
s.explain('eigenvectors')                 # a concept by name; s.concepts() lists the 31 built in
s.explain('x^3 - 3x')                     # a formula: graph, roots, slope, area, Newton (sin(x), cos(x), exp(x) add a Taylor series)
s.explain('x^2 - 5x + 6 = 0')             # an equation: quadratic formula step by step, or balance scale, or both sides graphed
s.explain('x + y = 5, x - y = 1')         # two equations: the lines and where they cross
s.explain(((2, 1), (1, 2)))               # 2x2 / 3x3 matrix: map, determinant, eigenvectors, inverse
s.explain(M, homogeneous=True)            # 4x4 (or 3x3 homogeneous) matrix;  as\_vectors=True: rows as two vectors
s.explain(fib, 5)                         # a function: recursive -> call tree; a sort -> bars + speed test; else its result and speed
s.explain(360)   /   s.explain(48, 18)    # a number: binary, prime factors, divisors  /  Euclid's gcd
s.explain(\[5, 2, 9, 1, 7])                # numbers: min, max, sorted, mean, median, spread
s.explain({'A': 'BC', 'B': 'AD', ...})    # a graph: breadth-first and depth-first search
s.explain(..., voice=True)                # speak instead of subtitles
```

* The formula film picks its own window (roots, peaks, holes such as 1/x at 0) and skips a chapter that does not apply,
printing a note, instead of failing.
* A function given to `explain` is called with test lists to see whether it sorts, so it should have no side effects.
* `explain.py` (the outside script) can still write a script for you, or ask Claude for concepts that are not built in.
* Demo: `demo\_binary/demo\_explain.py`.

## Light and glow: `s.glow` (3.49.0)

```python
s.glow(x, y, r, color='white', intensity=1.0, additive=True, z=0)
```

A soft ball of light: brightest in the middle, fading smoothly to nothing at radius `r` (a real radial gradient drawn by the
renderer). `additive=True` adds its light to whatever is behind it, so overlapping glows brighten like real light; `False`
blends normally. Stack a few of different size and colour for a sun, a star, bloom around a hot disk, or a halo.
`intensity` is the brightness at the centre (0 to 1). It tweens like any object (`fade\_in`, `move\_to`, `scale\_to`).

Also in 3.49.0: `s.say` / `s.caption` now wrap long text across several lines inside the frame (before, a long subtitle ran off the
edges).

Demo: `demo\_binary/explain\_blackhole.py`, a 6-minute lesson on black holes and the singularity: escape velocity and the
Schwarzschild radius, the curved-space funnel (3D), real photon orbits (`u'' = -u + 3u^2`, integrated in the script), a
ray-traced accretion disk with Doppler beaming, gravitational lensing of a star field, time dilation, light cones inside the
horizon (Eddington-Finkelstein), and the curvature divergence at r = 0. It builds about 1,900 objects, so give it a few seconds
to start; `VOICE = True` at the top speaks it.

