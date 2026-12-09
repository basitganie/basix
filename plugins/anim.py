"""basix.anim - describe a code animation in Python; Basix plays it and exports it.

    s = A.Scene('demo.c', size=(1280, 720), fps=30, theme=0)     # A = basix.anim (predefined in :anim scripts)
    s.title('Pointers in C', 2)
    s.type(cps=40)                              # type the whole file
    s.highlight(lines=(3, 5), color='yellow')   # glow a block (lines are 1-based, inclusive)
    s.callout('allocates 16 bytes', line=4)
    s.focus(lines=(3, 5)); s.camera(line=4, col=12, zoom=1.5, dur=1)
    s.run('gcc demo.c -o demo && ./demo')       # runs now, types the output in a terminal panel

Everything is a timeline: each call starts when the previous one ended. `with s.together():` starts
several actions at the same moment.

Full control over the code itself
    s.paint('mid', 'cyan')                      # recolour every match (text or regex=True) of a word
    s.color(lines=4, cols=(9, 11), color='red') # recolour a column range;   s.uncolor(...) restores it
    s.squiggle(lines=4, cols=(9, 11), severity=1, message='undefined name')   # editor-style error underline
    s.show_diagnostics()                        # replay the file's LSP/editor diagnostics one by one
    s.insert(after=3, text='x = 1')             # new line slides in, the rest moves down
    s.replace(4, 'y = 2')                       # old line fades, new line is typed in its place
    s.edit(4, 'x', 'y')                         # replace a substring inside a line
    s.delete(5)                                 # line fades, the rest closes the gap
    s.move(lines=(5, 6), to=1)                  # slide a block to a new position
Line numbers always mean the lines as they are *at that moment* of the animation.

Diagnostics: Scene(...) picks up the diagnostics of the open editor buffer for its file
(set by the LSP plugin or by basix.set_diagnostics(...)); pass diagnostics=[...] to give your own,
as (line0, col, severity, message) or (line0, col, end_line0, end_col, severity, message).

Shapes and objects (Manim style) - drawn anti-aliased on top of the code
    box = s.rect(300, 200, 160, 80, fill='blue', radius=12)    # x, y = centre, in pixels (origin top-left)
    c = s.circle(600, 200, 40, stroke='yellow'); a = s.arrow(460, 200, 560, 200)
    t = s.label('hello', 300, 200, size=28)                    # (text is the code property, so it is `label`)
    s.line / s.dot / s.ellipse / s.polygon / s.polyline / s.group(...)
    box.create(); c.pop(); a.create(); t.create()              # appear: create (draw), fade_in, pop
    box.shift(100, 0); box.scale_to(1.5); box.rotate(45); box.recolor(fill='red'); t.set_text('bye')
    box.pulse(); box.flash('yellow'); box.fade_out()           # every call takes time like the other actions
    s.array([3, 1, 4, 1, 5], 640, 300).pointer('lo', 0)        # data-structure visualisers (see s.array)
Options: space='world' (moves with the camera, default) | 'screen' (pinned) | 'code' (units are code cells);
z<0 draws behind the code, z>=0 above it.  Easings: linear smooth out in inout bounce elastic back.

Export with :animexport out.mp4 (needs ffmpeg) or :animexport frames/ (PNG sequence).
"""
import basix
import os
import re
import subprocess

COLORS = {'yellow': 0xFFD866, 'red': 0xFF6B6B, 'green': 0x7BE495, 'blue': 0x61AFEF, 'purple': 0xC678DD,
          'orange': 0xFFA94D, 'white': 0xFFFFFF, 'cyan': 0x56B6C2, 'pink': 0xFF79C6, 'gray': 0x8A93A6}
EASE = {'linear': 0, 'smooth': 1, 'out': 2, 'in': 3, 'inout': 4, 'bounce': 5, 'elastic': 6, 'back': 7}
_KIND = {'type': 0, 'show': 1, 'hide': 2, 'highlight': 3, 'focus': 4, 'unfocus': 5, 'camera': 6,
         'callout': 7, 'clear': 8, 'out': 9, 'outclear': 10, 'title': 11, 'color': 12, 'squiggle': 13,
         'slot': 14}

_script_dir = ['.']          # set by :anim so Scene('x.c') finds files next to the script
_last = [None]               # last Scene created (auto-played when the script ends)


def _color(c):
    if isinstance(c, int):
        return c
    if c in COLORS:
        return COLORS[c]
    return int(str(c).lstrip('#'), 16)


class _Together:
    def __init__(self, scene):
        self.s = scene

    def __enter__(self):
        self.prev = self.s._par
        self.s._par = self.s._t
        return self.s

    def __exit__(self, *exc):
        end = self.s._par
        if self.prev is None:
            self.s._t = end                      # outermost group: continue after its longest action
            self.s._par = None
        else:
            self.s._par = max(self.prev, end)    # nested group: the outer group keeps its start time
        return False


# ===================================================================================================
# Stage: shapes and objects
# ===================================================================================================
(_X, _Y, _W, _H, _ROT, _SCALE, _OPA, _FILL, _STROKE, _SW, _RAD, _X2, _Y2, _DRAW, _FILLA, _STROKEA, _SIZE, _AZ, _EL, _HI) = range(20)
_SK = {'rect': 0, 'ellipse': 1, 'line': 2, 'arrow': 3, 'text': 4, 'poly': 5, 'polyline': 6, 'mesh': 7}
_SPACE = {'screen': 0, 'world': 1, 'code': 2}
_INF = 1e18
_FG = 0xE6E6E6


def _cn(v, default=None):
    return default if v is None else _color(v)


def _ease_py(name, p):
    if not isinstance(name, str):
        name = {v: k for k, v in EASE.items()}.get(name, 'smooth')
    p = min(1.0, max(0.0, p))
    if name == 'linear':
        return p
    if name == 'out':
        return 1 - (1 - p) ** 3
    if name == 'in':
        return p ** 3
    if name == 'inout':
        return 4 * p ** 3 if p < 0.5 else 1 - (-2 * p + 2) ** 3 / 2
    return p * p * (3 - 2 * p)


def _ease_inv(name, v):
    lo, hi = 0.0, 1.0
    for _ in range(32):
        mid = (lo + hi) / 2
        if _ease_py(name, mid) < v:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


UP, DOWN, LEFT, RIGHT = (0, -1), (0, 1), (-1, 0), (1, 0)
UL, UR, DL, DR = (-1, -1), (1, -1), (-1, 1), (1, 1)
ORIGIN = (0, 0)
_DIRS = {'up': UP, 'down': DOWN, 'left': LEFT, 'right': RIGHT, 'ul': UL, 'ur': UR, 'dl': DL, 'dr': DR, 'center': ORIGIN}


def _dir(d):
    return _DIRS[d.lower()] if isinstance(d, str) else d


def _bbox_of(t):
    if hasattr(t, 'bbox'):
        return t.bbox()
    t = tuple(t)
    return (t[0], t[1], t[0], t[1]) if len(t) == 2 else t


class _Frame:
    """the screen as a layout target:  box.next_to(s.frame, UP)  /  s.frame.bbox()"""
    def __init__(self, scene):
        self.s = scene

    def bbox(self):
        return (0.0, 0.0, float(self.s.size[0]), float(self.s.size[1]))


class _Layout:
    """Manim-style placement, shared by shapes, groups and arrays.  dur=0 places instantly (default),
    dur>0 slides there.     box.next_to(other, DOWN, buff=20)    box.to_edge(UP)    box.to_corner(UR)
    box.align_to(other, LEFT)    box.move_to(other)    box.center()"""
    def _c(self):
        b = self.bbox()
        return (b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0, b[2] - b[0], b[3] - b[1]

    def _slide(self, dx, dy, dur, ease='smooth'):
        if abs(dx) < 1e-6 and abs(dy) < 1e-6 and not dur:
            return self
        return self.shift(dx, dy, dur, ease)

    def next_to(self, target, direction=RIGHT, buff=24, align=None, dur=0.0, ease='smooth'):
        tb = _bbox_of(target)
        d = _dir(direction)
        mcx, mcy, mw, mh = self._c()
        tcx, tcy = (tb[0] + tb[2]) / 2.0, (tb[1] + tb[3]) / 2.0
        tw, th = tb[2] - tb[0], tb[3] - tb[1]
        nx = tcx + d[0] * ((tw + mw) / 2.0 + buff) if d[0] else tcx
        ny = tcy + d[1] * ((th + mh) / 2.0 + buff) if d[1] else tcy
        if align in ('left', 'right') and not d[0]:
            nx = tb[0] + mw / 2.0 if align == 'left' else tb[2] - mw / 2.0
        if align in ('top', 'bottom') and not d[1]:
            ny = tb[1] + mh / 2.0 if align == 'top' else tb[3] - mh / 2.0
        return self._slide(nx - mcx, ny - mcy, dur, ease)

    def to_edge(self, direction=UP, buff=40, dur=0.0, ease='smooth'):
        W, H = self.s.size
        d = _dir(direction)
        b = self.bbox()
        dx = (buff - b[0]) if d[0] < 0 else (W - buff - b[2]) if d[0] > 0 else 0
        dy = (buff - b[1]) if d[1] < 0 else (H - buff - b[3]) if d[1] > 0 else 0
        return self._slide(dx, dy, dur, ease)

    def to_corner(self, corner=UR, buff=40, dur=0.0, ease='smooth'):
        return self.to_edge(_dir(corner), buff, dur, ease)

    def align_to(self, target, direction=LEFT, dur=0.0, ease='smooth'):
        tb, b, d = _bbox_of(target), self.bbox(), _dir(direction)
        dx = (tb[0] - b[0]) if d[0] < 0 else (tb[2] - b[2]) if d[0] > 0 else 0
        dy = (tb[1] - b[1]) if d[1] < 0 else (tb[3] - b[3]) if d[1] > 0 else 0
        return self._slide(dx, dy, dur, ease)

    def center(self, dur=0.0, ease='smooth'):
        W, H = self.s.size
        cx, cy, _, _ = self._c()
        return self._slide(W / 2.0 - cx, H / 2.0 - cy, dur, ease)

    def move_center_to(self, target, dur=0.0, ease='smooth'):
        tb = _bbox_of(target)
        cx, cy, _, _ = self._c()
        return self._slide((tb[0] + tb[2]) / 2.0 - cx, (tb[1] + tb[3]) / 2.0 - cy, dur, ease)


class Obj(_Layout):
    """one shape on the stage; created by Scene.rect / circle / line / ... ; every method schedules an animation"""
    def __init__(self, scene, kind, space='world', z=0, **p):
        self.s = scene
        self.kind, self.space, self.z = kind, _SPACE.get(space, space), z
        self.p0 = [0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 1.0, float(_FG), float(_FG), 2.0, 0.0, 0.0, 0.0, 1.0, 0.0, 1.0, 0.0, 0.0, 0.0, float(0xFFD166)]
        for k, v in p.items():
            self.p0[globals()['_' + k.upper()]] = float(v)
        self.cur = list(self.p0)
        self.tw = []
        self.pts = []
        self.kf = []
        self.mesh = None
        self._cur_pts = None
        self.texts = []
        self.align = 0
        self.t_on = None
        self.t_off = _INF
        self.parent = None
        self.tags = set(getattr(scene, '_tagctx', ()))      # names from an open `with s.tagging(...)` block
        scene.objs.append(self)

    def tag(self, *names):
        """o.tag('intro', 'bars') - label this object; act on all labelled objects later with s.tagged('intro')"""
        self.tags.update(names)
        return self

    # ---- readable state (value at the end of what has been scripted so far) ----
    x = property(lambda self: self.cur[_X])
    y = property(lambda self: self.cur[_Y])
    w = property(lambda self: self.cur[_W])
    h = property(lambda self: self.cur[_H])
    opacity = property(lambda self: self.cur[_OPA])
    scale = property(lambda self: self.cur[_SCALE])
    rotation = property(lambda self: self.cur[_ROT])

    @property
    def text(self):
        return self.texts[-1][1] if self.texts else ''

    def bbox(self):
        """(left, top, right, bottom) of the object as scripted so far (text width is an estimate)"""
        x, y, sc = self.cur[_X], self.cur[_Y], self.cur[_SCALE]
        k = self.kind
        if k in (_SK['line'], _SK['arrow']):
            return (min(x, self.cur[_X2]), min(y, self.cur[_Y2]), max(x, self.cur[_X2]), max(y, self.cur[_Y2]))
        if k == _SK['mesh']:
            L = self.cur[_W] * sc
            return (x - L, y - L, x + L, y + L)
        if k == _SK['text']:
            size = (self.cur[_SIZE] or self.s.font_size) * sc
            lines = (self.text or ' ').split('\n')
            w, h = max(len(l) for l in lines) * size * 0.602, len(lines) * size * 1.22
            x0 = x if self.align == 1 else x - w if self.align == 2 else x - w / 2
            return (x0, y - h / 2, x0 + w, y + h / 2)
        if k in (_SK['poly'], _SK['polyline']):
            pp = self._cur_pts if self._cur_pts is not None else self.pts
            xs, ys = pp[0::2] or [0], pp[1::2] or [0]
            return (x + min(xs) * sc, y + min(ys) * sc, x + max(xs) * sc, y + max(ys) * sc)
        w, h = self.cur[_W] * sc, self.cur[_H] * sc
        return (x - w / 2, y - h / 2, x + w / 2, y + h / 2)

    # ---- internals ----
    def _tw(self, prop, to, dur, ease='smooth', t0=None):
        t0 = self.s._t if t0 is None else t0
        to = float(to)
        self.tw.append((prop, float(t0), float(dur), EASE.get(ease, ease), self.cur[prop], to))
        self.cur[prop] = to

    def _col(self, prop, c, dur, ease='smooth', t0=None):
        c = _color(c)
        self._tw(prop, c, dur, ease, t0)

    def _span(self, dur):
        """advance the scene clock like Scene._add does"""
        sc = self.s
        t0 = sc._t
        if sc._par is not None:
            sc._par = max(sc._par, t0 + dur)
        else:
            sc._t = t0 + dur
        return t0

    def _on(self):
        if self.t_on is None:
            self.t_on = self.s._t
            return True
        return False

    # ---- appearing / disappearing ----
    def show(self):
        """appear at once"""
        self._on()
        return self

    def fade_in(self, dur=0.5, ease='smooth'):
        if self._on():
            self.p0[_OPA] = self.cur[_OPA] = 0.0
        self._tw(_OPA, 1.0, dur, ease)
        self._span(dur)
        return self

    def fade_out(self, dur=0.5, remove=True, ease='smooth'):
        self._on()
        t0 = self.s._t
        self._tw(_OPA, 0.0, dur, ease)
        if remove:
            self.t_off = t0 + dur
        self._span(dur)
        return self

    def fade(self, to=0.3, dur=0.4):
        self._on()
        self._tw(_OPA, to, dur)
        self._span(dur)
        return self

    def create(self, dur=0.8, ease='smooth'):
        """draw the outline (a line grows, text types), then the fill fades in"""
        fresh = self._on()
        if self.kind == _SK['text']:
            if fresh:
                self.p0[_DRAW] = self.cur[_DRAW] = 0.0
            else:
                self._tw(_DRAW, 0.0, 0.0)
            self._tw(_DRAW, 1.0, dur, 'linear')
            return self._finish(dur)
        fa = self.cur[_FILLA] if fresh else self.p0[_FILLA]
        if fresh:
            self.p0[_DRAW] = self.cur[_DRAW] = 0.0
            self.p0[_FILLA] = self.cur[_FILLA] = 0.0
        else:
            self._tw(_DRAW, 0.0, 0.0)
            self._tw(_FILLA, 0.0, 0.0)
        self._tw(_DRAW, 1.0, dur, ease)
        if fa > 0:
            self._tw(_FILLA, fa, dur * 0.5, 'smooth', t0=self.s._t + dur * 0.5)
        return self._finish(dur)

    def uncreate(self, dur=0.6, remove=True):
        t0 = self.s._t
        self._tw(_DRAW, 0.0, dur)
        if remove:
            self.t_off = t0 + dur
        return self._finish(dur)

    def pop(self, dur=0.5):
        """scale up from nothing with a little overshoot"""
        fresh = self._on()
        base = self.cur[_SCALE] if self.cur[_SCALE] > 0 else 1.0
        if fresh or self.cur[_SCALE] == 0:
            self.p0[_SCALE] = self.cur[_SCALE] = 0.0 if fresh else self.cur[_SCALE]
            if not fresh:
                self._tw(_SCALE, 0.0, 0.0)
            base = 1.0
        self._tw(_SCALE, base, dur, 'back')
        return self._finish(dur)

    def remove(self):
        self.t_off = self.s._t
        return self

    def _finish(self, dur):
        self._span(dur)
        return self

    # ---- moving / transforming ----
    def shift(self, dx=0, dy=0, dur=0.6, ease='smooth'):
        self._on()
        self._tw(_X, self.cur[_X] + dx, dur, ease)
        self._tw(_Y, self.cur[_Y] + dy, dur, ease)
        if self.kind in (_SK['line'], _SK['arrow']):
            self._tw(_X2, self.cur[_X2] + dx, dur, ease)
            self._tw(_Y2, self.cur[_Y2] + dy, dur, ease)
        return self._finish(dur)

    def move_to(self, x=None, y=None, dur=0.6, ease='smooth'):
        """move_to(x, y) puts the anchor there;  move_to(other_object) centres this on it"""
        if x is not None and not isinstance(x, (int, float)):
            return self.move_center_to(x, dur, ease)
        return self.shift(0 if x is None else x - self.cur[_X], 0 if y is None else y - self.cur[_Y], dur, ease)

    def scale_to(self, k, dur=0.5, ease='smooth'):
        self._on()
        self._tw(_SCALE, k, dur, ease)
        return self._finish(dur)

    def rotate(self, deg, dur=0.6, ease='smooth'):
        """rotate by deg degrees (clockwise on screen)"""
        self._on()
        self._tw(_ROT, self.cur[_ROT] + deg, dur, ease)
        return self._finish(dur)

    def rotate_to(self, deg, dur=0.6, ease='smooth'):
        return self.rotate(deg - self.cur[_ROT], dur, ease)

    def resize(self, w=None, h=None, dur=0.5, ease='smooth'):
        self._on()
        if w is not None:
            self._tw(_W, w, dur, ease)
        if h is not None:
            self._tw(_H, h, dur, ease)
        return self._finish(dur)

    def follow(self, points, dur=1.5, ease='smooth'):
        """travel along a path of (x, y) pixel points:  dot.follow([ax.c2p(x, f(x)) for x in xs], 3)"""
        self._on()
        pts = list(points)
        if len(pts) > 160:
            step = (len(pts) - 1) / 159.0
            pts = [pts[int(round(i * step))] for i in range(160)]
        n = len(pts) - 1
        if n < 1:
            return self
        t0 = self.s._t
        self._tw(_X, pts[0][0], 0.0, t0=t0)
        self._tw(_Y, pts[0][1], 0.0, t0=t0)
        ts = [t0 + dur * _ease_inv(ease, i / float(n)) for i in range(n + 1)]
        for i in range(n):
            d = ts[i + 1] - ts[i]
            self._tw(_X, pts[i + 1][0], d, 'linear', t0=ts[i])
            self._tw(_Y, pts[i + 1][1], d, 'linear', t0=ts[i])
        return self._finish(dur)

    def morph_pts(self, new, dur=1.0, ease='smooth'):
        """polyline: change its points (same count) smoothly"""
        self._on()
        old = self._cur_pts if self._cur_pts is not None else self.pts
        t0 = self.s._t
        if not self.kf:
            self.kf.append((t0, list(old)))
        elif self.kf[-1][0] < t0 - 1e-9:
            self.kf.append((t0, list(self.kf[-1][1])))
        n = max(6, int(dur * 24))
        for i in range(1, n + 1):
            e = _ease_py(ease, i / float(n))
            self.kf.append((t0 + dur * i / n, [a + (b - a) * e for a, b in zip(old, new)]))
        self._cur_pts = list(new)
        return self._finish(dur)

    def aim(self, x2, y2, dur=0.5, ease='smooth'):
        """re-point a line / arrow's far end"""
        self._on()
        # move_to()/shift() on a line also tweens its far end by the same offset. When aim() follows at the same moment
        # (the usual  line.move_to(a); line.aim(b)  pair) that tween would start the far end from the *shifted* position and
        # make it jump at every step: drop it, so the far end only travels from where it really is to its new place.
        t0 = self.s._t
        for prop in (_X2, _Y2):
            for k in range(len(self.tw) - 1, -1, -1):
                w = self.tw[k]
                if w[0] == prop and w[1] == t0:
                    self.cur[prop] = w[4]
                    del self.tw[k]
        self._tw(_X2, x2, dur, ease)
        self._tw(_Y2, y2, dur, ease)
        return self._finish(dur)

    def set_line(self, x1, y1, x2, y2, dur=0.5, ease='smooth'):
        """move both ends of a line / arrow to new places in one smooth tween:  ln.set_line(x1, y1, x2, y2, 1.0)"""
        self._on()
        self._tw(_X, x1, dur, ease)
        self._tw(_Y, y1, dur, ease)
        self._tw(_X2, x2, dur, ease)
        self._tw(_Y2, y2, dur, ease)
        return self._finish(dur)

    def recolor(self, fill=None, stroke=None, dur=0.4, fill_opacity=None, width=None):
        self._on()
        if fill is not None:
            self._col(_FILL, fill, dur)
            if self.cur[_FILLA] <= 0 and fill_opacity is None and self.kind != _SK['text']:
                self._tw(_FILLA, 1.0, dur)
        if stroke is not None:
            self._col(_STROKE, stroke, dur)
            if self.cur[_STROKEA] <= 0:
                self._tw(_STROKEA, 1.0, dur)
        if fill_opacity is not None:
            self._tw(_FILLA, fill_opacity, dur)
        if width is not None:
            self._tw(_SW, width, dur)
        return self._finish(dur)

    def set_text(self, text, how='fade', dur=0.4):
        """change the text: 'cut' (instant), 'fade' (dip), 'type' (retype)"""
        self._on()
        t0 = self.s._t
        text = str(text)
        if how == 'cut':
            self.texts.append((t0, text))
            return self
        if how == 'type':
            self._tw(_DRAW, 0.0, 0.0)
            self.texts.append((t0, text))
            self._tw(_DRAW, 1.0, max(dur, len(text) / 30.0), 'linear')
            return self._finish(max(dur, len(text) / 30.0))
        o = self.cur[_OPA]
        self._tw(_OPA, 0.0, dur / 2)
        self.texts.append((t0 + dur / 2, text))
        self._tw(_OPA, o, dur / 2, t0=t0 + dur / 2)
        return self._finish(dur)

    def pulse(self, k=1.25, dur=0.5):
        """grow and settle back"""
        self._on()
        base = self.cur[_SCALE]
        t0 = self.s._t
        self._tw(_SCALE, base * k, dur * 0.4, 'out', t0=t0)
        self._tw(_SCALE, base, dur * 0.6, 'smooth', t0=t0 + dur * 0.4)
        return self._finish(dur)

    def flash(self, color='yellow', dur=0.6):
        """outline (or text) flashes to a colour and back"""
        self._on()
        prop = _FILL if self.kind == _SK['text'] else _STROKE
        old = self.cur[prop]
        t0 = self.s._t
        self._tw(prop, _color(color), dur * 0.35, t0=t0)
        self._tw(prop, old, dur * 0.65, t0=t0 + dur * 0.35)
        return self._finish(dur)

    def _spec(self):
        t_on = _INF if self.t_on is None else self.t_on
        if self.texts:
            tx = [(float(t), str(v)) for t, v in self.texts]
        else:
            tx = []
        kf = [(float(t), [float(v) for v in p]) for t, p in self.kf] or None
        return (self.kind, self.space, int(self.z), float(t_on), float(self.t_off), int(self.align),
                [float(v) for v in self.p0], self.tw, [float(v) for v in self.pts], tx, kf, self.mesh)


class Group(_Layout):
    """several objects moved / faded together: s.group(a, b, c)"""
    def __init__(self, scene, items):
        self.s = scene
        self.items = list(items)

    def add(self, *objs):
        self.items += list(objs)
        return self

    def tag(self, *names):
        """g.tag('intro') - give every object in the group these tags (see Scene.tagged)"""
        for o in self._all():
            o.tags.update(names)
        return self

    def _all(self):
        out = []
        for o in self.items:
            out += o._all() if isinstance(o, Group) else [o]
        return out

    def _each(self, fn, dur):
        sc = self.s
        t0 = sc._t
        with sc.together():
            for o in self.items:
                fn(o)
        return self

    def bbox(self):
        bs = [o.bbox() for o in self.items]
        if not bs:
            return (0.0, 0.0, 0.0, 0.0)
        return (min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs), max(b[3] for b in bs))

    bounds = bbox

    @property
    def x(self):
        b = self.bbox()
        return (b[0] + b[2]) / 2

    @property
    def y(self):
        b = self.bbox()
        return (b[1] + b[3]) / 2

    def arrange(self, direction=RIGHT, buff=24, dur=0.0, ease='smooth', align='center'):
        """line the items up one after another (keeps the group's centre):  s.group(a, b, c).arrange(RIGHT)"""
        d = _dir(direction)
        horiz = d[0] != 0
        cx, cy, _, _ = self._c()
        bbs = [o.bbox() for o in self.items]
        sizes = [(b[2] - b[0]) if horiz else (b[3] - b[1]) for b in bbs]
        total = sum(sizes) + buff * (len(sizes) - 1)
        pos = -total / 2.0
        sgn = d[0] if horiz else d[1]
        pend = []
        for o, b, sz in zip(self.items, bbs, sizes):
            c = pos + sz / 2.0
            pos += sz + buff
            tx = cx + sgn * c if horiz else cx
            ty = cy if horiz else cy + sgn * c
            if horiz:
                if align == 'top':
                    ty = cy - (max(bb[3] - bb[1] for bb in bbs) / 2.0) + (b[3] - b[1]) / 2.0
                elif align == 'bottom':
                    ty = cy + (max(bb[3] - bb[1] for bb in bbs) / 2.0) - (b[3] - b[1]) / 2.0
            pend.append((o, tx - (b[0] + b[2]) / 2.0, ty - (b[1] + b[3]) / 2.0))
        with self.s.together():
            for o, dx, dy in pend:
                if abs(dx) > 1e-6 or abs(dy) > 1e-6 or dur:
                    o.shift(dx, dy, dur, ease)
        return self

    def arrange_grid(self, cols=3, buff=(28, 28), dur=0.0, ease='smooth'):
        """rows of `cols` items, centred on where the group is now"""
        bx, by = (buff, buff) if isinstance(buff, (int, float)) else buff
        cx, cy, _, _ = self._c()
        bbs = [o.bbox() for o in self.items]
        cw = max(b[2] - b[0] for b in bbs)
        ch = max(b[3] - b[1] for b in bbs)
        rows = (len(self.items) + cols - 1) // cols
        gw, gh = cols * cw + (cols - 1) * bx, rows * ch + (rows - 1) * by
        with self.s.together():
            for i, (o, b) in enumerate(zip(self.items, bbs)):
                r, c = divmod(i, cols)
                tx = cx - gw / 2.0 + c * (cw + bx) + cw / 2.0
                ty = cy - gh / 2.0 + r * (ch + by) + ch / 2.0
                dx, dy = tx - (b[0] + b[2]) / 2.0, ty - (b[1] + b[3]) / 2.0
                if abs(dx) > 1e-6 or abs(dy) > 1e-6 or dur:
                    o.shift(dx, dy, dur, ease)
        return self

    def show(self):
        for o in self.items:
            o.show()
        return self

    def remove(self):
        for o in self.items:
            o.remove()
        return self

    def fade_in(self, dur=0.5):
        return self._each(lambda o: o.fade_in(dur), dur)

    def fade_out(self, dur=0.5, remove=True):
        return self._each(lambda o: o.fade_out(dur, remove), dur)

    def fade(self, to=0.3, dur=0.4):
        return self._each(lambda o: o.fade(to, dur), dur)

    def create(self, dur=0.8, lag=0.0):
        """draw every member; lag > 0 spreads their start times over lag seconds"""
        if lag > 0 and len(self.items) > 1:
            _stagger(self.s, len(self.items), lag / len(self.items), lambda i: self.items[i].create(dur))
            return self
        return self._each(lambda o: o.create(dur), dur)

    def pop(self, dur=0.5):
        return self._each(lambda o: o.pop(dur), dur)

    def shift(self, dx=0, dy=0, dur=0.6, ease='smooth'):
        return self._each(lambda o: o.shift(dx, dy, dur, ease), dur)

    def move_to(self, x=None, y=None, dur=0.6, ease='smooth'):
        if x is not None and not isinstance(x, (int, float)):
            return self.move_center_to(x, dur, ease)
        return self.shift(0 if x is None else x - self.x, 0 if y is None else y - self.y, dur, ease)

    def recolor(self, fill=None, stroke=None, dur=0.4, **kw):
        return self._each(lambda o: o.recolor(fill, stroke, dur, **kw), dur)

    def pulse(self, k=1.2, dur=0.5):
        return self._each(lambda o: o.pulse(k, dur), dur)

    def flash(self, color='yellow', dur=0.6):
        return self._each(lambda o: o.flash(color, dur), dur)

    def _about(self, k, deg, dur, ease='smooth'):
        import math
        cx, cy = self.x, self.y
        ca, sa = math.cos(math.radians(deg)), math.sin(math.radians(deg))

        def tf(px, py):
            dx, dy = (px - cx) * k, (py - cy) * k
            return cx + dx * ca - dy * sa, cy + dx * sa + dy * ca

        def one(o):
            o._on()
            nx, ny = tf(o.cur[_X], o.cur[_Y])
            o._tw(_X, nx, dur, ease)
            o._tw(_Y, ny, dur, ease)
            if o.kind in (_SK['line'], _SK['arrow']):
                mx, my = tf(o.cur[_X2], o.cur[_Y2])
                o._tw(_X2, mx, dur, ease)
                o._tw(_Y2, my, dur, ease)
            else:
                if k != 1:
                    o._tw(_SCALE, o.cur[_SCALE] * k, dur, ease)
                if deg:
                    o._tw(_ROT, o.cur[_ROT] + deg, dur, ease)
        return self._each(one, dur)

    def scale_to(self, k, dur=0.5, ease='smooth'):
        """scale the whole group about its centre (relative to now: k=2 doubles it)"""
        return self._about(k, 0, dur, ease)

    def rotate(self, deg, dur=0.6, ease='smooth'):
        return self._about(1, deg, dur, ease)


class _StageMixin:
    """shape constructors of Scene"""
    def _mk(self, kind, space, z, show, **p):
        o = Obj(self, _SK[kind], space, z, **p)
        if show:
            o.show()
        return o

    def _style(self, o, fill, stroke, width, opacity, fill_opacity):
        o.p0[_OPA] = float(opacity)
        if fill is not None:
            o.p0[_FILL] = float(_color(fill))
            o.p0[_FILLA] = 1.0 if fill_opacity is None else float(fill_opacity)
        if stroke is None:
            o.p0[_STROKEA] = 0.0
        else:
            o.p0[_STROKE] = float(_color(stroke))
        o.p0[_SW] = float(width)
        o.cur = list(o.p0)
        return o

    def rect(self, x, y, w, h, fill=None, stroke='white', width=2, radius=0, opacity=1, fill_opacity=None,
             space='world', z=0, show=True):
        """rectangle centred at (x, y)"""
        o = self._mk('rect', space, z, False, x=x, y=y, w=w, h=h, rad=radius)
        self._style(o, fill, stroke, width, opacity, fill_opacity)
        return o.show() if show else o

    def rounded(self, x, y, w, h, radius=12, **kw):
        return self.rect(x, y, w, h, radius=radius, **kw)

    def ellipse(self, x, y, w, h, fill=None, stroke='white', width=2, opacity=1, fill_opacity=None,
                space='world', z=0, show=True):
        o = self._mk('ellipse', space, z, False, x=x, y=y, w=w, h=h)
        self._style(o, fill, stroke, width, opacity, fill_opacity)
        return o.show() if show else o

    def circle(self, x, y, r, **kw):
        return self.ellipse(x, y, 2 * r, 2 * r, **kw)

    def dot(self, x, y, r=7, fill='white', **kw):
        kw.setdefault('stroke', None)
        return self.circle(x, y, r, fill=fill, **kw)

    def glow(self, x, y, r, color='white', intensity=1.0, additive=True, space='world', z=0, show=True):
        """a soft ball of light: brightest in the middle, fading smoothly to nothing at radius r (a radial gradient).
        additive=True adds its light to what is behind it (stars, suns, bloom around a hot disk); False blends normally.
        s.glow(640, 360, 120, '#ffb347', 0.8)  - stack a few of different size and colour for a lit-up look."""
        o = self._mk('ellipse', space, z, False, x=x, y=y, w=2 * r, h=2 * r)
        self._style(o, color, None, 0, 1, intensity)
        o.align = 4 if additive else 3
        return o.show() if show else o

    def line(self, x1, y1, x2, y2, stroke='white', width=3, opacity=1, space='world', z=0, show=True):
        o = self._mk('line', space, z, False, x=x1, y=y1, x2=x2, y2=y2)
        self._style(o, None, stroke, width, opacity, None)
        return o.show() if show else o

    def arrow(self, x1, y1, x2, y2, stroke='white', width=3, head=14, opacity=1, space='world', z=0, show=True):
        o = self._mk('arrow', space, z, False, x=x1, y=y1, x2=x2, y2=y2, w=head)
        self._style(o, None, stroke, width, opacity, None)
        return o.show() if show else o

    def label(self, text, x, y, size=None, color='white', align='center', opacity=1, space='world', z=0, show=True):
        """a piece of text centred at (x, y)   (align='left' starts at x, 'right' ends at x).  \\n = new line"""
        o = self._mk('text', space, z, False, x=x, y=y, size=float(size or 0))
        o.p0[_FILL] = float(_color(color))
        o.p0[_FILLA] = 1.0
        o.p0[_STROKEA] = 0.0
        o.p0[_OPA] = float(opacity)
        o.cur = list(o.p0)
        o.align = {'center': 0, 'left': 1, 'right': 2}.get(align, 0)
        o.texts = [(-1.0, str(text))]
        return o.show() if show else o

    def _poly(self, kind, points, fill, stroke, width, opacity, fill_opacity, space, z, show):
        pts = [(float(a), float(b)) for a, b in points]
        cx = sum(p[0] for p in pts) / len(pts)
        cy = sum(p[1] for p in pts) / len(pts)
        o = self._mk(kind, space, z, False, x=cx, y=cy)
        o.pts = [v for p in pts for v in (p[0] - cx, p[1] - cy)]
        self._style(o, fill, stroke, width, opacity, fill_opacity)
        return o.show() if show else o

    def polygon(self, points, fill=None, stroke='white', width=2, opacity=1, fill_opacity=None, space='world', z=0, show=True):
        return self._poly('poly', points, fill, stroke, width, opacity, fill_opacity, space, z, show)

    def polyline(self, points, stroke='white', width=3, opacity=1, space='world', z=0, show=True):
        return self._poly('polyline', points, None, stroke, width, opacity, None, space, z, show)

    def group(self, *items):
        flat = []
        for it in items:
            flat += list(it) if isinstance(it, (list, tuple)) else [it]
        return Group(self, flat)

    def _obj_spec(self):
        order = sorted(range(len(self.objs)), key=lambda i: (self.objs[i].z >= 0, self.objs[i].z, i))
        return [self.objs[i]._spec() for i in order]


_SAFE_B = {k: getattr(__builtins__, k, None) if not isinstance(__builtins__, dict) else __builtins__.get(k)
           for k in ('range', 'len', 'list', 'dict', 'set', 'tuple', 'sum', 'min', 'max', 'abs', 'sorted', 'int',
                     'float', 'str', 'bool', 'round', 'enumerate', 'zip', 'reversed', 'pow', 'divmod')}
_injected = set()


def _code_vars(scene, text):
    """Top-level simple assignments of the animated code (var = 2, arr = [3, 5, 2]) become real Python variables:
    scene.vars holds them and they are also put into the calling script's globals, so  s.array(arr)  just works.
    Only side-effect-free expressions are evaluated (literals, arithmetic, range/len/sum..., math); def/class/imports
    and anything else are never executed, and names your script already defines are left alone."""
    import ast
    try:
        tree = ast.parse(text)
    except Exception:                                                  # noqa  (not Python)
        return {}
    env = {'__builtins__': _SAFE_B, 'math': _math}
    got = {}

    def put(tg, val):
        if isinstance(tg, ast.Name):
            got[tg.id] = val
            env[tg.id] = val
        elif isinstance(tg, (ast.Tuple, ast.List)):
            vals = list(val)
            if len(vals) != len(tg.elts):
                raise ValueError
            for t2, v2 in zip(tg.elts, vals):
                put(t2, v2)
        else:
            raise ValueError
    for node in tree.body:
        try:
            if isinstance(node, ast.Assign):
                val = eval(compile(ast.Expression(node.value), '<code>', 'eval'), env)
                for tg in node.targets:
                    put(tg, val)
            elif isinstance(node, ast.AnnAssign) and node.value is not None:
                put(node.target, eval(compile(ast.Expression(node.value), '<code>', 'eval'), env))
        except Exception:                                              # noqa  (skip what we cannot evaluate safely)
            continue
    try:
        g = globals()
        f = _sys._getframe(1)
        while f is not None and f.f_globals is g:
            f = f.f_back
        if f is not None:
            tgt = f.f_globals
            for k, v in got.items():
                if k not in tgt or k in _injected:
                    tgt[k] = v
                    _injected.add(k)
    except Exception:                                                  # noqa
        pass
    return got


class Scene(_StageMixin):
    def __init__(self, file=None, size=(1280, 720), fps=30, theme=0, font_size=28, tab=4,
                 margin=(64, 48), visible=False, tail=1.0, diagnostics=None, text=None, name=None,
                 line_numbers=False, follow=True):
        """file: source file to animate (default: the buffer open in Basix).
        visible=False: code starts hidden and appears through type()/show().
        theme: 0 dark, 1 light, 2 ocean.   tail: seconds the last frame is held.
        diagnostics: None/True = take them from the open editor buffer, False = none, or your own list.
        line_numbers=True shows a gutter with line numbers.   follow=True scrolls the view while code is typed so the
        line being typed stays visible (an explicit s.camera(...) afterwards takes over; follow=False turns it off)."""
        self.line_numbers, self.follow = bool(line_numbers), bool(follow)
        path = None
        if text is not None:                       # explicit text (used by recorded sessions)
            self.name = name or os.path.basename(file or '') or 'buffer.txt'
        elif file:
            path = file
            if not os.path.exists(path):
                alt = os.path.join(_script_dir[0], file)
                if os.path.exists(alt):
                    path = alt
            with open(path, encoding='utf-8', errors='replace') as f:
                text = f.read()
            self.name = os.path.basename(path)
        else:
            text = basix.get_text()
            self.name = os.path.basename(basix.get_filename() or 'buffer.txt')
            path = basix.get_filename()
        raw = text.split('\n')
        if raw and raw[-1] == '':
            raw.pop()
        raw = [l.rstrip('\r') for l in raw] or ['']
        self.tab = int(tab)
        self.raw = raw                                             # every line that will ever exist
        self.lines = [l.expandtabs(self.tab) for l in raw]         # (same, tabs expanded)
        self.base = len(raw)
        self.order = list(range(len(raw)))                         # logical line k -> index in self.raw
        self._slot = {i: float(i) for i in range(len(raw))}        # where each live line sits on screen
        self.size, self.fps, self.theme = (int(size[0]), int(size[1])), int(fps), int(theme)
        self.font_size, self.margin, self.visible, self.tail = int(font_size), margin, visible, float(tail)
        self.acts = []
        self.objs = []
        self.frame = _Frame(self)
        self.W, self.H = self.size
        self._t = 0.0
        self._par = None
        self._played = False
        self.diags = []
        if diagnostics is None or diagnostics is True:
            try:
                got = basix.get_diagnostics(path) if path else []
            except Exception:                                      # noqa
                got = []
            self.diags = list(got)
        elif diagnostics:
            self.diags = list(diagnostics)
        self.vars = _code_vars(self, text)
        _last[0] = self

    # ---- helpers -------------------------------------------------------------------------
    @property
    def text(self):
        return '\n'.join(self.raw)

    def _runs(self, lines):
        """logical 1-based line range -> list of (first, last) runs of consecutive raw-line indices"""
        n = len(self.order)
        if n == 0:
            return []
        if lines is None:
            a, b = 0, n - 1
        else:
            if isinstance(lines, int):
                lines = (lines, lines)
            a, b = max(1, min(lines)) - 1, min(n, max(lines)) - 1
            b = max(a, b)
        a, b = min(a, n - 1), min(b, n - 1)
        runs, k = [], a
        while k <= b:
            j = k
            while j < b and self.order[j + 1] == self.order[j] + 1:
                j += 1
            runs.append((self.order[k], self.order[j]))
            k = j + 1
        return runs

    def _u(self, line):
        """logical 1-based line -> raw-line index"""
        n = len(self.order)
        return self.order[max(0, min(n - 1, int(line) - 1))]

    def _add(self, kind, dur=0.0, l0=0, l1=0, c0=-1, c1=-1, a=0.0, b=0.0, c=0.0, rgb=0, ease='smooth', s=None):
        t0 = self._t
        if kind == 'type' and self.follow and not a:
            a = 1.0
        self.acts.append((_KIND[kind], float(t0), float(dur), int(l0), int(l1), int(c0), int(c1),
                          float(a), float(b), float(c), int(rgb), EASE.get(ease, ease), s))
        if self._par is not None:
            self._par = max(self._par, t0 + dur)
        else:
            self._t = t0 + dur
        return self

    def _each_run(self, kind, runs, dur, **kw):
        """same action on several runs, all starting together"""
        with self.together():
            for u0, u1 in runs:
                self._add(kind, dur, u0, u1, **kw)
        return self

    @property
    def duration(self):
        end = max([a[1] + a[2] for a in self.acts] + [self._t, self._par or 0.0])
        return end + self.tail

    def together(self):
        """with s.together(): ...   everything inside starts at the same time"""
        return _Together(self)

    # ---- timeline actions ----------------------------------------------------------------
    def wait(self, sec=1.0):
        self._t += sec if self._par is None else 0
        return self

    def type(self, lines=None, cps=30, ease='linear'):
        """typewriter effect over the given lines (1-based, inclusive; default: all)"""
        for u0, u1 in self._runs(lines):
            total = sum(len(self.lines[i]) + 1 for i in range(u0, u1 + 1))
            self._add('type', total / float(cps), u0, u1, ease=ease)
        return self

    def show(self, lines=None, dur=0.5):
        return self._each_run('show', self._runs(lines), dur)

    def hide(self, lines=None, dur=0.5):
        return self._each_run('hide', self._runs(lines), dur)

    def highlight(self, lines, cols=None, color='yellow', dur=0.4, hold=None):
        """glow a block; cols=(first, last) 1-based limits it to part of the line;
        hold=seconds before it fades out by itself (default: stays until clear())"""
        c0, c1 = (cols[0] - 1, cols[1]) if cols else (-1, -1)
        return self._each_run('highlight', self._runs(lines), dur, c0=c0, c1=c1,
                              a=-1 if hold is None else hold, rgb=_color(color))

    def focus(self, lines, dur=0.5):
        """dim everything except these lines"""
        runs = self._runs(lines)[:8]
        if not runs:
            return self
        spec = ','.join('%d-%d' % r for r in runs)
        return self._add('focus', dur, runs[0][0], runs[0][1], s=spec)

    def unfocus(self, dur=0.5):
        return self._add('unfocus', dur)

    def camera(self, line=None, col=1, zoom=None, dur=1.0, ease='smooth', home=False):
        """pan/zoom so that (line, col) is centered; zoom 1.0 = normal. Omit line to only zoom.
        home=True glides back to the default view (screen centre)."""
        if home:
            return self._add('camera', dur, a=-2, c=1.0 if zoom is None else zoom, ease=ease)
        return self._add('camera', dur, a=-1 if line is None else self._u(line), b=max(0, col - 1),
                         c=0 if zoom is None else zoom, ease=ease)

    def callout(self, text, line, col=1, dur=0.4, hold=None):
        """a small note box under the given line"""
        return self._add('callout', dur, l0=self._u(line), c0=max(0, col - 1), a=-1 if hold is None else hold, s=text)

    def clear(self, dur=0.3):
        """remove highlights, callouts, squiggles and focus (colour changes stay: use uncolor)"""
        return self._add('clear', dur)

    def output(self, text, cps=90):
        """type text into the terminal panel at the bottom"""
        if not text.endswith('\n'):
            text += '\n'
        return self._add('out', len(text) / float(cps), s=text, ease='linear')

    def clear_output(self):
        return self._add('outclear')

    def run(self, cmd, cps=120, timeout=30, cwd=None):
        """run a shell command now (while building the scene) and type its output in the terminal panel"""
        try:
            p = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout,
                               cwd=cwd or _script_dir[0] or None)
            out = (p.stdout or '') + (p.stderr or '')
        except Exception as e:                      # noqa
            out = 'error: %s\n' % e
        return self.output('$ ' + cmd + '\n' + out, cps)

    def title(self, text, dur=2.0):
        """full-screen title card over the code"""
        return self._add('title', dur, s=text)

    # ---- colours -------------------------------------------------------------------------
    def color(self, lines=None, cols=None, color='yellow', dur=0.4):
        """recolour text (fades over dur). cols=(first, last) 1-based, default the whole line."""
        c0, c1 = (cols[0] - 1, cols[1]) if cols else (-1, -1)
        return self._each_run('color', self._runs(lines), dur, c0=c0, c1=c1, rgb=_color(color))

    def uncolor(self, lines=None, cols=None, dur=0.4):
        """give text its normal syntax colour back"""
        c0, c1 = (cols[0] - 1, cols[1]) if cols else (-1, -1)
        return self._each_run('color', self._runs(lines), dur, c0=c0, c1=c1, rgb=-1)

    def paint(self, pattern, color='yellow', lines=None, dur=0.4, regex=False):
        """recolour every occurrence of a word / regex (in the given lines, default all)"""
        rx = re.compile(pattern if regex else re.escape(pattern))
        k0, k1 = 0, len(self.order) - 1
        if lines is not None:
            lo, hi = (lines, lines) if isinstance(lines, int) else (min(lines), max(lines))
            k0, k1 = max(1, lo) - 1, min(len(self.order), hi) - 1
        with self.together():
            for k in range(k0, k1 + 1):
                u = self.order[k]
                for m in rx.finditer(self.lines[u]):
                    if m.end() > m.start():
                        self._add('color', dur, u, u, m.start(), m.end(), rgb=_color(color))
        return self

    # ---- diagnostics ---------------------------------------------------------------------
    def squiggle(self, lines, cols=None, severity=1, message=None, dur=0.3, hold=None, callout=True):
        """editor-style wavy underline. severity 1 error (red), 2 warning (yellow), 3 info (blue), 4 hint.
        message: shown in a note box under the line (callout=False hides it)."""
        c0, c1 = (cols[0] - 1, cols[1]) if cols else (-1, -1)
        runs = self._runs(lines)
        with self.together():
            for u0, u1 in runs:
                self._add('squiggle', dur, u0, u1, c0=c0, c1=c1, a=-1 if hold is None else hold, c=severity)
        if message and callout and runs:
            ln = (lines if isinstance(lines, int) else max(lines)) if lines is not None else len(self.order)
            self.callout(message, line=ln, col=max(1, (cols[0] if cols else 1)), hold=hold)
        return self

    def _diag_cols(self, d):
        """-> (logical_line_1based, first_col_1based, last_col, severity, message) in characters"""
        if len(d) >= 6:
            l0, c0, l1, c1, sev, msg = d[:6]
            text = self.lines[l0] if 0 <= l0 < len(self.lines) else ''
            e = c1 if l1 == l0 and c1 > c0 else len(text)
            return l0, c0, max(e, c0 + 1), sev, msg
        l0, bc, sev, msg = d[:4]
        text = self.lines[l0] if 0 <= l0 < len(self.lines) else ''
        c0 = len(text.encode('utf-8')[:bc].decode('utf-8', 'ignore'))
        m = re.match(r'\w+', text[c0:])
        e = c0 + (len(m.group(0)) if m else 1)
        return l0, c0, e, sev, msg

    def show_diagnostics(self, each=2.5, messages=True, min_severity=4, dur=0.3):
        """play the scene's diagnostics one after the other: underline + message, then clear"""
        for d in self.diags:
            l0, c0, c1, sev, msg = self._diag_cols(d)
            if sev > min_severity or l0 not in self.order:
                continue
            ln = self.order.index(l0) + 1
            self.squiggle(ln, cols=(c0 + 1, c1), severity=sev, message=msg if messages else None, dur=dur, hold=each)
            self.wait(each + 0.5)
        return self

    # ---- editing the code itself -----------------------------------------------------------
    def _new_line(self, text, slot):
        """create a new (hidden) line, parked at logical position `slot`; returns its raw index"""
        text = text.rstrip('\r') or ' '
        self.raw.append(text)
        self.lines.append(text.expandtabs(self.tab))
        u = len(self.raw) - 1
        self._slot[u] = float(slot)
        self._add('slot', 0.0, u, u, a=float(slot))
        return u

    def _sync(self, dur=0.5, ease='smooth'):
        """slide every live line to the slot it should have now"""
        moves = []
        for k, u in enumerate(self.order):
            if abs(self._slot.get(u, k) - k) > 1e-6:
                moves.append((k, u))
        if not moves:
            return self
        groups, cur = [], [moves[0]]
        for k, u in moves[1:]:
            if k == cur[-1][0] + 1 and u == cur[-1][1] + 1:
                cur.append((k, u))
            else:
                groups.append(cur)
                cur = [(k, u)]
        groups.append(cur)
        with self.together():
            for g in groups:
                self._add('slot', dur, g[0][1], g[-1][1], a=float(g[0][0]), ease=ease)
        for k, u in moves:
            self._slot[u] = float(k)
        return self

    def insert(self, after, text, how='type', cps=30, dur=0.5):
        """insert line(s) after logical line `after` (0 = at the top). how='type' (typewriter) or 'fade'.
        The lines below slide down to make room."""
        new = text.split('\n') if isinstance(text, str) else list(text)
        p = max(0, min(len(self.order), int(after)))
        us = []
        for i, t in enumerate(new):
            us.append(self._new_line(t, p + i))
        self.order[p:p] = us
        self._sync(dur)
        if how == 'fade':
            with self.together():
                for u in us:
                    self._add('show', dur, u, u)
        else:
            for u in us:
                self._add('type', (len(self.lines[u]) + 1) / float(cps), u, u, ease='linear')
        return self

    def replace(self, line, text, how='type', cps=30, dur=0.5):
        """replace logical line `line` with new text: the old text fades, the new is typed (how='type')
        or cross-fades (how='fade') in the same place."""
        k = max(1, min(len(self.order), int(line))) - 1
        old = self.order[k]
        u = self._new_line(text, k)
        self.order[k] = u
        if how == 'fade':
            with self.together():
                self._add('hide', dur, old, old)
                self._add('show', dur, u, u)
        else:
            self._add('hide', dur, old, old)
            self._add('type', (len(self.lines[u]) + 1) / float(cps), u, u, ease='linear')
        return self

    def extend(self, line, suffix, cps=30):
        """keep typing at the end of logical line `line` (the old text stays, only `suffix` is typed)"""
        if not suffix:
            return self
        k = max(1, min(len(self.order), int(line))) - 1
        old = self.order[k]
        c0 = len(self.lines[old])
        u = self._new_line(self.raw[old] + suffix, k)
        self.order[k] = u
        self._add('hide', 0.0, old, old)
        self._add('type', (len(self.lines[u]) + 1 - c0) / float(cps), u, u, c0=c0, ease='linear')
        return self

    def edit(self, line, old, new, how='fade', cps=30, dur=0.5):
        """replace the text `old` by `new` inside logical line `line`"""
        k = max(1, min(len(self.order), int(line))) - 1
        cur = self.raw[self.order[k]]
        if old not in cur:
            raise ValueError('edit: %r not found in line %d (%r)' % (old, line, cur))
        return self.replace(line, cur.replace(old, new, 1), how=how, cps=cps, dur=dur)

    def delete(self, lines, dur=0.5):
        """remove logical lines: they fade out and the lines below close the gap"""
        runs = self._runs(lines)
        gone = set()
        for u0, u1 in runs:
            gone.update(range(u0, u1 + 1))
        self._each_run('hide', runs, dur)
        self.order = [u for u in self.order if u not in gone]
        return self._sync(dur)

    def move(self, lines, to, dur=0.8):
        """slide logical lines (a block) to just after logical line `to` (0 = top)"""
        if isinstance(lines, int):
            lines = (lines, lines)
        a, b = max(1, min(lines)) - 1, min(len(self.order), max(lines))
        block = self.order[a:b]
        rest = self.order[:a] + self.order[b:]
        to = int(to)
        pos = to if to <= a else to - len(block)
        pos = max(0, min(len(rest), pos))
        self.order = rest[:pos] + block + rest[pos:]
        return self._sync(dur)

    # ---- hand over to Basix --------------------------------------------------------------
    def _spec(self):
        return dict(w=self.size[0], h=self.size[1], fps=self.fps, theme=self.theme, font_size=self.font_size,
                    tab=self.tab, mx=int(self.margin[0]), my=int(self.margin[1]), hidden=not self.visible,
                    name=self.name, text=self.text, actions=self.acts, objs=self._obj_spec(), line_numbers=int(self.line_numbers), duration=self.duration, base=self.base)

    def play(self):
        basix._anim_load(self._spec())
        self._played = True
        basix._anim_play()

    def load(self):
        """load without playing (then :animexport / :animplay)"""
        basix._anim_load(self._spec())
        self._played = True

    def export(self, path):
        self.load()
        basix._anim_export(path)


# ===================================================================================================
# Visualisers built from stage objects
# ===================================================================================================
def _stagger(scene, n, step, fn):
    """run fn(i) for i in range(n), each starting `step` seconds after the previous one (all inside one block)"""
    t0, saved = scene._t, scene._par
    scene._par = t0
    for i in range(n):
        scene._t = t0 + i * step
        fn(i)
    end = scene._par
    scene._t = t0
    if saved is None:
        scene._t = end
        scene._par = None
    else:
        scene._par = max(saved, end)


class Pointer:
    """an arrow + name under / over an array cell:  p = arr.pointer('lo', 0);  p.move_to(3)"""
    def __init__(self, arr, name, idx, color, side, lane, length):
        self.arr, self.name, self.idx, self.side, self.color = arr, name, idx, side, color
        s, c = arr.s, arr.cell
        x = arr.cx(idx)
        gap = length + 26
        if side == 'above':
            tip = arr.y - c / 2 - 20
            tail = tip - length - lane * gap
            self.arrow = s.arrow(x, tail, x, tip, stroke=color, width=3, head=12, show=False, space=arr.space, z=2)
            self.text = s.label(name, x, tail - 14, size=max(14, c * 0.34), color=color, show=False, space=arr.space, z=2)
        else:
            tip = arr.y + c / 2 + 36
            tail = tip + length + lane * gap
            self.arrow = s.arrow(x, tail, x, tip, stroke=color, width=3, head=12, show=False, space=arr.space, z=2)
            self.text = s.label(name, x, tail + 14, size=max(14, c * 0.34), color=color, show=False, space=arr.space, z=2)
        self.group = Group(s, [self.arrow, self.text])

    def appear(self, dur=0.4):
        return self.group.fade_in(dur)

    def show(self):
        self.group.show()
        return self

    def move_to(self, idx, dur=0.6, ease='smooth'):
        dx = self.arr.cx(idx) - self.arr.cx(self.idx)
        self.idx = idx
        self.group.show()
        return self.group.shift(dx, 0, dur, ease)

    def set_text(self, text, how='fade', dur=0.3):
        return self.text.set_text(text, how, dur)

    def remove(self, dur=0.3):
        return self.group.fade_out(dur)

    def flash(self, color='white', dur=0.5):
        return self.group.flash(color, dur)


class Range:
    """a translucent bar over a span of cells (e.g. the active window of a binary search)"""
    def __init__(self, arr, lo, hi, color, label):
        self.arr, self.lo, self.hi = arr, lo, hi
        s, c = arr.s, arr.cell
        x0, x1 = arr.cx(lo) - c / 2, arr.cx(hi) + c / 2
        self.bar = s.rect((x0 + x1) / 2, arr.y - c / 2 - 8, x1 - x0, 8, fill=color, stroke=None, radius=4, fill_opacity=0.85,
                          show=False, space=arr.space, z=1)

    def appear(self, dur=0.4):
        return self.bar.fade_in(dur)

    def set(self, lo, hi, dur=0.6, ease='smooth'):
        a = self.arr
        x0, x1 = a.cx(lo) - a.cell / 2, a.cx(hi) + a.cell / 2
        self.lo, self.hi = lo, hi
        self.bar.show()
        with a.s.together():
            self.bar.move_to((x0 + x1) / 2, None, dur, ease)
            self.bar.resize(w=x1 - x0, dur=dur, ease=ease)
        return self

    def recolor(self, color, dur=0.4):
        return self.bar.recolor(fill=color, dur=dur)

    def remove(self, dur=0.3):
        return self.bar.fade_out(dur)


class Array(_Layout):
    """a row of boxes holding values:   a = s.array([2, 5, 8, 12], 760, 300, cell=64); a.appear()
        a.pointer('lo', 0)     arrow with a name that you can .move_to(index)
        a.mark(3, 'green')     colour a cell;     a.unmark(3)
        a.swap(0, 2)           the two boxes hop over each other
        a.set(1, 99)           change a value;     a.dim(2, 5)  fade everything outside lo..hi
        a.range(0, 9)          bar over a span of cells (.set(lo, hi) moves it)
    x, y = centre of the whole row."""
    def __init__(self, scene, values, x, y, cell=64, gap=6, color='blue', text_color='white', index=True,
                 space='world', z=0, show=False, size=None):
        self.s, self.x, self.y, self.cell, self.gap, self.space = scene, float(x), float(y), float(cell), float(gap), space
        self.color = color
        self.values = list(values)
        n = len(self.values)
        self.n = n
        fs = size or max(14, cell * 0.4)
        self.rects, self.vals, self.idxs = [], [], []
        for i, v in enumerate(self.values):
            cxi = self.cx(i)
            r = scene.rect(cxi, y, cell, cell, fill=color, fill_opacity=0.16, stroke=color, width=2.5, radius=max(6, cell * 0.12),
                           show=show, space=space, z=z)
            t = scene.label(str(v), cxi, y, size=fs, color=text_color, show=show, space=space, z=z + 1)
            self.rects.append(r)
            self.vals.append(t)
            if index:
                self.idxs.append(scene.label(str(i), cxi, y + cell / 2 + 14, size=max(12, cell * 0.26), color='gray', show=show,
                                             space=space, z=z))
        self.pointers = {}
        self._ranges = []

    def bbox(self):
        bs = [r.bbox() for r in self.rects]
        return (min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs), max(b[3] for b in bs))

    def _everything(self):
        out = [o for i in range(self.n) for o in self._parts(i)]
        for p in self.pointers.values():
            out += [p.arrow, p.text]
        for r in self._ranges:
            out.append(r.bar)
        return out

    def shift(self, dx=0, dy=0, dur=0.6, ease='smooth'):
        """move the whole row (with its pointers and range bars)"""
        self.x += dx
        self.y += dy
        return Group(self.s, self._everything()).shift(dx, dy, dur, ease)

    def move_to(self, x=None, y=None, dur=0.6, ease='smooth'):
        if x is not None and not isinstance(x, (int, float)):
            return self.move_center_to(x, dur, ease)
        return self.shift(0 if x is None else x - self.x, 0 if y is None else y - self.y, dur, ease)

    def cx(self, i):
        total = self.n * self.cell + (self.n - 1) * self.gap
        return self.x - total / 2 + self.cell / 2 + i * (self.cell + self.gap)

    def __len__(self):
        return self.n

    def __getitem__(self, i):
        return Group(self.s, [self.rects[i], self.vals[i]])

    def _parts(self, i):
        return [self.rects[i], self.vals[i]] + ([self.idxs[i]] if self.idxs else [])

    def appear(self, how='pop', dur=0.5, stagger=0.07):
        """show the whole row, box by box"""
        def one(i):
            for o in self._parts(i):
                if how == 'fade':
                    o.fade_in(dur)
                elif how == 'create':
                    o.create(dur)
                else:
                    if o.kind == _SK['rect']:
                        o.pop(dur)
                    else:
                        o.fade_in(dur)
        _stagger(self.s, self.n, stagger, one)
        return self

    def disappear(self, dur=0.5):
        return Group(self.s, [o for i in range(self.n) for o in self._parts(i)]).fade_out(dur)

    def pointer(self, name, idx, color='yellow', side='above', lane=0, length=34, appear=True, dur=0.4):
        p = Pointer(self, name, idx, color, side, lane, length)
        if appear:
            p.appear(dur)
        self.pointers[name] = p
        return p

    def range(self, lo, hi, color='green', label=None, appear=True, dur=0.4):
        r = Range(self, lo, hi, color, label)
        self._ranges.append(r)
        if appear:
            r.appear(dur)
        return r

    def mark(self, idx, color='yellow', dur=0.35, fill_opacity=0.4):
        ids = [idx] if isinstance(idx, int) else list(idx)
        with self.s.together():
            for i in ids:
                self.rects[i].recolor(fill=color, stroke=color, dur=dur, fill_opacity=fill_opacity)
        return self

    def unmark(self, idx=None, dur=0.35):
        ids = range(self.n) if idx is None else ([idx] if isinstance(idx, int) else list(idx))
        with self.s.together():
            for i in ids:
                self.rects[i].recolor(fill=self.color, stroke=self.color, dur=dur, fill_opacity=0.16)
        return self

    def pulse(self, idx, k=1.18, dur=0.5):
        return Group(self.s, [self.rects[idx], self.vals[idx]]).pulse(k, dur)

    def set(self, idx, value, how='fade', dur=0.4):
        self.values[idx] = value
        return self.vals[idx].set_text(str(value), how, dur)

    def dim(self, lo, hi, to=0.2, dur=0.5):
        """keep cells lo..hi (0-based, inclusive) bright and fade the rest"""
        with self.s.together():
            for i in range(self.n):
                for o in self._parts(i):
                    o.fade(1.0 if lo <= i <= hi else to, dur)
        return self

    def undim(self, dur=0.4):
        return self.dim(0, self.n - 1, 1.0, dur)

    def swap(self, i, j, dur=0.9, lift=None):
        """box i and box j hop over each other and trade places"""
        if i == j:
            return self
        lift = self.cell * 0.85 if lift is None else lift
        t0 = self.s._t
        da, db = dur * 0.25, dur * 0.5
        for a, b, sign in ((i, j, -1), (j, i, 1)):
            for o in (self.rects[a], self.vals[a]):
                o._on()
                o._tw(_Y, o.cur[_Y] + sign * lift, da, 'out', t0=t0)
                o._tw(_X, self.cx(b), db, 'smooth', t0=t0 + da)
                o._tw(_Y, self.y, da, 'smooth', t0=t0 + da + db)
        self.rects[i], self.rects[j] = self.rects[j], self.rects[i]
        self.vals[i], self.vals[j] = self.vals[j], self.vals[i]
        self.values[i], self.values[j] = self.values[j], self.values[i]
        sc = self.s
        if sc._par is not None:
            sc._par = max(sc._par, t0 + dur)
        else:
            sc._t = t0 + dur
        return self


class BarArray(Array):
    """the same as Array, drawn as bars (height = value); swap() slides the bars:  s.bar_array([5, 2, 9], x, baseline_y)"""
    def __init__(self, scene, values, x, y, cell=40, gap=4, hmax=120, color='blue', space='world', z=0, show=False, labels=None):
        vals = list(values)
        self.s, self.x, self.y, self.cell, self.gap, self.space = scene, float(x), float(y) - cell / 2, float(cell), float(gap), space
        self.color, self.values, self.n = color, vals, len(vals)
        self.hmax, self.base = float(hmax), float(y)
        self.maxv = max([abs(v) for v in vals] + [1])
        self.labels = (cell >= 20) if labels is None else labels
        self.pointers, self._ranges, self.idxs = {}, [], []
        self._rebuild(vals, show)
        for i in range(self.n):
            self.idxs.append(scene.label(str(i), self.cx(i), self.base + 14, size=max(11, self.cell * 0.28), color='gray', show=False, space=space, z=1))

    def _h(self, v):
        return max(6.0, self.hmax * abs(v) / float(self.maxv))

    def _rebuild(self, vals, show):
        sc = self.s
        self.rects, self.vals = [], []
        fs = max(11, min(20, self.cell * 0.4))
        for i, v in enumerate(vals):
            h = self._h(v)
            r = sc.rect(self.cx(i), self.base - h / 2, self.cell, h, fill=self.color, fill_opacity=0.35, stroke=self.color, width=2,
                        radius=max(2, self.cell * 0.12), show=False, space=self.space, z=1)
            t = sc.label(str(v) if self.labels else '', self.cx(i), self.base - h - 14, size=fs, color='white', show=False, space=self.space, z=2)
            self.rects.append(r); self.vals.append(t)

    def mark(self, idx, color='yellow', dur=0.35, fill_opacity=0.7):
        return Array.mark(self, idx, color, dur, fill_opacity)

    def unmark(self, idx=None, dur=0.35):
        ids = range(self.n) if idx is None else ([idx] if isinstance(idx, int) else list(idx))
        with self.s.together():
            for i in ids:
                self.rects[i].recolor(fill=self.color, stroke=self.color, dur=dur, fill_opacity=0.35)
        return self

    def pointer(self, name, idx, color='yellow', side='below', lane=0, length=34, appear=True, dur=0.4):
        return Array.pointer(self, name, idx, color, 'below', lane, length, appear, dur)

    def set(self, idx, value, how='fade', dur=0.4):
        self.values[idx] = value
        h = self._h(value)
        with self.s.together():
            self.rects[idx].resize(None, h, dur)
            self.rects[idx].move_to(None, self.base - h / 2, dur)
            self.vals[idx].move_to(None, self.base - h - 14, dur)
            if self.labels:
                self.vals[idx].set_text(str(value), 'cut')
        return self

    def swap(self, i, j, dur=0.6, lift=None):
        if i == j:
            return self
        with self.s.together():
            for a, b in ((i, j), (j, i)):
                for o in (self.rects[a], self.vals[a]):
                    o.move_to(self.cx(b), None, dur, 'smooth')
        self.rects[i], self.rects[j] = self.rects[j], self.rects[i]
        self.vals[i], self.vals[j] = self.vals[j], self.vals[i]
        self.values[i], self.values[j] = self.values[j], self.values[i]
        return self


def _bar_array(self, values, x, y, cell=40, **kw):
    """bars for a list of numbers; y is the baseline (see BarArray); created invisible: call .appear()"""
    return BarArray(self, values, x, y, cell, **kw)


_StageMixin.bar_array = _bar_array


def _array(self, values, x, y, cell=64, **kw):
    """a row of boxes (see Array); the row is created invisible: call .appear()"""
    return Array(self, values, x, y, cell, **kw)


_StageMixin.array = _array


# ===================================================================================================
# Auto-trace: run the scene's own code and animate it (line highlight, variables, call stack, arrays)
# ===================================================================================================
_TR_PTRS = {'lo', 'hi', 'low', 'high', 'left', 'right', 'l', 'r', 'i', 'j', 'k', 'mid', 'm', 'p', 'pivot', 'start', 'end',
            'idx', 'index', 'cur', 'pos'}
_TR_ABOVE = {'mid', 'm', 'i', 'k', 'p', 'pivot', 'cur', 'idx', 'index', 'pos'}
_TR_COLORS = ['cyan', 'pink', 'yellow', 'orange', 'purple', 'green']


def _tr_snap(v):
    if v is None or isinstance(v, bool):
        return ('s', repr(v))
    if isinstance(v, (int, float)):
        return ('n', v)
    if isinstance(v, str):
        return ('s', repr(v))
    if isinstance(v, (list, tuple)) and 0 < len(v) <= 16 and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in v):
        return ('l', list(v), id(v))
    import collections
    _sc = (int, float, str, bool, type(None))
    if isinstance(v, list) and 2 <= len(v) <= 12 and all(isinstance(r, list) and 1 <= len(r) <= 12 and len(r) == len(v[0]) and all(isinstance(x, _sc) for x in r) for r in v):
        try:
            return ('g', repr(v), id(v), [[_tr_short(x, 4) for x in r] for r in v])
        except Exception:                                       # noqa
            pass
    if isinstance(v, (dict, set)) and len(v) <= 12:
        try:
            if isinstance(v, dict):
                its = [(_tr_short(k, 8), _tr_short(x, 10)) for k, x in v.items()]
            else:
                its = sorted((_tr_short(k, 8), '') for k in v)
            return ('d', repr(v), id(v), 'dict' if isinstance(v, dict) else 'set', its)
        except Exception:                                       # noqa
            pass
    if isinstance(v, (list, collections.deque)) and len(v) <= 16:
        try:
            items = [_tr_short(x) for x in v]
            return ('c', repr(list(v)), id(v), 'deque' if isinstance(v, collections.deque) else 'list', items)
        except Exception:                                       # noqa
            pass
    try:
        return ('s', repr(v))
    except Exception:                                           # noqa
        return ('s', '?')


def _tr_short(x, n=7):
    t = repr(x)
    return t if len(t) <= n else t[:n - 1] + '…'


def _tr_items(sn):
    return list(sn[4]) if sn[0] == 'c' else [_tr_short(x) for x in sn[1]]


def _tr_structs(ev, limit=2):
    """find lists / deques that behave like a stack (push + pop at the end) or a queue (push at the end, pop at the front)
    -> list of dict(id, kind, name, cap)"""
    seq, names, dq = {}, {}, {}
    for e in ev:
        for nme, sn in e['vars'].items():
            if sn[0] not in ('l', 'c'):
                continue
            sid = sn[2]
            names.setdefault(sid, nme)
            dq[sid] = (sn[0] == 'c' and sn[3] == 'deque')
            it = _tr_items(sn)
            lst = seq.setdefault(sid, [])
            if not lst or lst[-1] != it:
                lst.append(it)
    out = []
    for sid, lst in seq.items():
        pb = ob = of = amb = other = 0
        for a, b in zip(lst, lst[1:]):
            if len(b) > len(a) and b[:len(a)] == a: pb += 1
            elif len(b) < len(a):
                back = a[:len(b)] == b
                front = a[len(a) - len(b):] == b
                if back and front: amb += 1                     # e.g. [3] -> []  : could be either end
                elif back: ob += 1
                elif front: of += 1
                else: other += 1
            else: other += 1
        if amb and not ob and not of:
            if dq[sid]: of += amb
            else: ob += amb
        if pb and ob and not of and other <= 1: kind = 'stack'
        elif pb and of and not ob and other <= 1: kind = 'queue'
        else: continue
        out.append(dict(id=sid, kind=kind, name=names[sid], cap=max(len(x) for x in lst)))
    return out[:limit]


def _tr_views(ev, limit=2):
    """grids (list of lists) and dicts / sets that deserve their own picture: -> dict(id, kind, name, dims / cap)"""
    out, seen, hist = [], set(), {}
    for e in ev:
        for nme, sn in e['vars'].items():
            if sn[0] not in ('g', 'd') or sn[2] in seen:
                continue
            h = hist.setdefault(sn[2], dict(kind='grid' if sn[0] == 'g' else 'dict', name=nme, first=sn, vals=[], cap=0))
            h['vals'].append(sn[3] if sn[0] == 'g' else sn[4])
            if sn[0] == 'd':
                h['cap'] = max(h['cap'], len(sn[4]))
    grids = [(i, h) for i, h in hist.items() if h['kind'] == 'grid']
    dicts = [(i, h) for i, h in hist.items() if h['kind'] == 'dict' and any(v != h['vals'][0] for v in h['vals'])]
    for i, h in (grids[:1] + dicts[:2]):
        d = dict(id=i, kind=h['kind'], name=h['name'], cap=max(h['cap'], 1))
        if h['kind'] == 'grid':
            d['dims'] = (len(h['first'][3]), len(h['first'][3][0]))
        out.append(d)
    return out[:limit]


class _TrGrid:
    def __init__(self, s, x, y, share, items, title):
        self.s = s
        R, C = len(items), len(items[0])
        self.cell = c = max(18.0, min(40.0, (share - 20) / C, 40.0))
        self.R, self.C = R, C
        left, top = x - C * c / 2, y + 30
        self.rects, self.txt = [], []
        self.title = s.label(title, x, y + 10, size=16, color='gray', show=False, z=3)
        for i in range(R):
            rr, tt = [], []
            for j in range(C):
                rr.append(s.rect(left + (j + .5) * c, top + (i + .5) * c, c - 3, c - 3, show=False, radius=4, z=3, width=2, **_fill_style('blue')))
                tt.append(s.label(items[i][j], left + (j + .5) * c, top + (i + .5) * c, size=max(11, c * 0.42), color='white', show=False, z=4))
            self.rects.append(rr); self.txt.append(tt)
        self.shadow = [list(r) for r in items]
        self.height = 30 + R * c + 14

    def appear(self, dur=0.4):
        with self.s.together():
            self.title.fade_in(dur)
            for rr, tt in zip(self.rects, self.txt):
                for o in rr + tt:
                    o.fade_in(dur)

    def update(self, items, d):
        if len(items) != self.R or len(items[0]) != self.C:
            return
        for i in range(self.R):
            for j in range(self.C):
                if items[i][j] != self.shadow[i][j]:
                    self.txt[i][j].set_text(items[i][j], 'cut')
                    self.rects[i][j].flash('yellow', d)
                    self.rects[i][j].recolor(fill='yellow', stroke='yellow', dur=d * 0.5, fill_opacity=0.4)
                    self.rects[i][j].recolor(fill='blue', stroke='blue', dur=d, fill_opacity=0.16)
        self.shadow = [list(r) for r in items]


class _TrDict:
    def __init__(self, s, x, y, share, cap, title, kind):
        self.s, self.kind, self.cap = s, kind, min(8, cap + 1)
        self.w, self.rh = share - 24, 26.0
        self.x0, self.y0 = x - self.w / 2, y + 30
        self.h = self.cap * self.rh + 12
        self.title = s.label(title + ('' if kind == 'dict' else ' (set)'), x, y + 10, size=16, color='gray', show=False, z=3)
        self.box = s.rect(x, self.y0 + self.h / 2, self.w, self.h, show=False, radius=8, z=2, width=2, **_fill_style('purple'))
        self.rows = []                                           # [key, klabel, vlabel]
        self.height = 30 + self.h + 14
        self.vc = max(4, int(self.w * 0.5 / 11))

    def appear(self, dur=0.4):
        with self.s.together():
            self.title.fade_in(dur); self.box.fade_in(dur)

    def _row_y(self, k):
        return self.y0 + 6 + (k + 0.5) * self.rh

    def _mk(self, k, key, val):
        y = self._row_y(k)
        kl = self.s.label(key, self.x0 + 10, y, size=16, color='gray', align='left', show=False, z=4)
        vl = self.s.label(val, self.x0 + self.w * 0.5, y, size=16, color='white', align='left', show=False, z=4)
        kl.fade_in(0.25)
        if self.kind == 'dict':
            vl.fade_in(0.25)
        return [key, kl, vl]

    def update(self, items, d):
        cur = {r[0]: r for r in self.rows}
        new_keys = [k for k, _ in items]
        for r in list(self.rows):
            if r[0] not in new_keys:
                r[1].fade_out(0.25); r[2].fade_out(0.25)
                self.rows.remove(r)
        for k, v in items:
            if k in cur and cur[k] in self.rows:
                r = cur[k]
                if r[2].texts and r[2].texts[-1][1] != v and self.kind == 'dict':
                    r[2].set_text(v, 'cut'); r[2].flash('yellow', d)
            elif len(self.rows) < self.cap:
                self.rows.append(self._mk(len(self.rows), k, v))
        for i, r in enumerate(self.rows):
            r[1].move_to(None, self._row_y(i), 0.25); r[2].move_to(None, self._row_y(i), 0.25)


def _tr_txt(sn, maxc):
    t = repr(sn[1]) if sn[0] in ('n', 'l') else sn[1]
    return t if len(t) <= maxc else t[:max(1, maxc - 1)] + '…'


def _tr_collect(src, max_steps, timeout):
    """execute src under sys.settrace -> (events, printed output, error text)"""
    import sys
    import io
    import time
    import types

    class _Stop(BaseException):
        pass
    ev, fids = [], {}
    out = io.StringIO()
    t_start = time.time()

    def snapvars(frame):
        d = {}
        for k, v in list(frame.f_locals.items()):
            if k.startswith('_') or isinstance(v, (types.FunctionType, types.ModuleType, type, types.BuiltinFunctionType)):
                continue
            d[k] = _tr_snap(v)
        return d

    def loc(frame, event, arg):
        fid = fids.get(id(frame))
        if fid is None:
            return None
        if len(ev) >= max_steps or time.time() - t_start > timeout:
            raise _Stop()
        if event == 'line':
            ev.append(dict(ev='line', line=frame.f_lineno, fid=fid, vars=snapvars(frame)))
        elif event == 'return':
            ev.append(dict(ev='return', line=frame.f_lineno, fid=fid, vars=snapvars(frame), ret=_tr_snap(arg)))
        return loc

    def glob(frame, event, arg):
        if frame.f_code.co_filename != '<trace>':
            return None
        co = frame.f_code.co_name
        if co.startswith('<') and co != '<module>':
            return None
        if event == 'call':
            if len(ev) >= max_steps or time.time() - t_start > timeout:
                raise _Stop()
            fid = len(fids)
            fids[id(frame)] = fid
            par = fids.get(id(frame.f_back)) if (frame.f_back is not None and frame.f_back.f_code.co_filename == '<trace>') else None
            ev.append(dict(ev='call', line=frame.f_lineno, fid=fid, func=co, parent=par, vars=snapvars(frame),
                           args=list(frame.f_code.co_varnames[:frame.f_code.co_argcount])))
            return loc
        return None

    err = ''
    old_out, old_in = sys.stdout, sys.stdin
    sys.stdout, sys.stdin = out, io.StringIO('')
    try:
        code = compile(src, '<trace>', 'exec')
        sys.settrace(glob)
        exec(code, {'__name__': '__main__', '__builtins__': __builtins__})
    except _Stop:
        err = '(trace stopped after %d steps)' % len(ev)
    except SystemExit:
        pass
    except Exception as e:                                      # noqa
        err = '%s: %s' % (type(e).__name__, e)
    finally:
        sys.settrace(None)
        sys.stdout, sys.stdin = old_out, old_in
    return ev, out.getvalue(), err


def _trace(self, call=None, max_steps=160, step=0.6, region=None, arrays=True, show_globals=True, show_output=True,
           max_seconds=80.0, timeout=8.0, mode='cards', structures=True):
    """run the code of this scene and animate the run: the executing line lights up, variables and call frames appear
    on the right, a list of numbers becomes an array with pointers (lo / hi / mid / i / j ...), print output is typed
    in the terminal panel at the end.  Type the code first (s.type()).
        s.trace()                        trace the whole file as it is
        s.trace(call='f(3)')             run this extra line after the file (when it only defines functions)
        step=0.6 seconds per executed line (automatically faster for long runs, see max_seconds)
        arrays=True: a list of numbers becomes an array with pointers (lo / hi / mid / i / j ...); a list that is only rearranged
        (a sort) becomes bars and swaps slide.  'bars' / 'cells' force one look, False draws no array.
        mode='tree' draws the calls as a call tree (nodes fib(3), return values under them) instead of frame cards:
        best for recursion.
        structures=True: grids (list of lists: DP tables, boards), dicts / sets that change and a list / deque that is used like a stack (append + pop) or a queue (append + pop(0) / popleft)
        is drawn as a real stack / queue next to the variables (False: plain variable cards)."""
    src = self.text + (('\n' + call) if call else '')
    ev, printed, err = _tr_collect(src, max_steps, timeout)
    if not ev:
        return self
    nlines = len(self.lines)
    W, H = self.size
    px0 = W * 0.52
    if region is None:                                          # keep the code clear of the pictures: shrink the font if a line is long
        maxcols = max([len(l) for l in self.lines] + [1])
        gut = (len(str(nlines)) + 2) if self.line_numbers else 0
        cwr = 0.602
        mx = self.margin[0]
        if mx + (gut + maxcols) * cwr * self.font_size > W * 0.52 - 8:
            fs = int((W * 0.56 - mx) / (cwr * (gut + maxcols)))
            fs = max(16, min(self.font_size, fs))
            self.font_size = fs
            px0 = W * 0.58
            if mx + (gut + maxcols) * cwr * fs > px0 - 8:       # still too wide at the smallest size: give the pictures what is left
                px0 = min(W * 0.66, mx + (gut + maxcols) * cwr * fs + 12)
    x0, y0, x1, y1 = region or (px0, 36, W - 24, H - 30)
    st = max(0.16, min(step, max_seconds / float(len(ev))))
    if mode == 'tree':
        return _trace_tree(self, ev, printed, err, (x0, y0, x1, y1), st, nlines, show_output)
    d_fast = min(0.45, st * 0.9)

    rows = {}                                                   # fid -> variable names, in order of appearance
    funcs = {}
    for e in ev:
        r = rows.setdefault(e['fid'], [])
        for nme in e['vars']:
            if nme not in r:
                r.append(nme)
        if e['ev'] == 'call':
            funcs[e['fid']] = e['func']
    structs = (_tr_structs(ev) if structures else [])
    if structures:
        structs += _tr_views(ev, 3 - len(structs))
    struct_ids = set(sd['id'] for sd in structs)
    arr_id, arr_vals = None, None                               # the first list of numbers becomes the array
    if arrays:
        for e in ev:
            for sn in e['vars'].values():
                if sn[0] == 'l' and sn[2] not in struct_ids:
                    arr_id, arr_vals = sn[2], list(sn[1])
                    break
            if arr_id is not None:
                break
    arr = None
    cards_y0 = y0
    cell = 0
    bars = False
    if arr_id is not None:
        hist = [list(sn[1]) for e in ev for sn in e['vars'].values() if sn[0] == 'l' and sn[2] == arr_id]
        changes = sum(1 for a, b in zip(hist, hist[1:]) if a != b)
        if arrays == 'bars':
            bars = True
        elif arrays == 'cells':
            bars = False
        else:                                                   # auto: a list that is only rearranged (a sort) becomes bars
            bars = (len(arr_vals) >= 6 and changes >= 2 and all(sorted(h) == sorted(hist[0]) for h in hist if len(h) == len(hist[0]))
                    and all(isinstance(x, (int, float)) and x >= 0 for x in hist[0]))
        rw = x1 - x0
        cell = max(26, min(54, (rw - 20) / (len(arr_vals) * 1.12)))
        if bars:
            cell = max(14, min(46, (rw - 20) / (len(arr_vals) * 1.12)))
            arr_y = y0 + 40 + 120                                # baseline of the bars
            cards_y0 = arr_y + 120
        else:
            arr_y = y0 + 92 + cell / 2
            cards_y0 = arr_y + cell / 2 + 120
    if structs:
        sy = (cards_y0 - 40) if arr_id is not None else y0 + 8
        share = (x1 - x0) / float(len(structs))
        sh = 0
        for i, sd in enumerate(structs):
            cap = max(3, min(8, sd['cap'] + 1))
            sd['cap'] = cap
            cxm = x0 + share * (i + 0.5)
            if sd['kind'] in ('grid', 'dict'):
                sd['geo'] = dict(x=cxm, y=sy, share=share)
                sh = max(sh, 30 + (sd['dims'][0] * max(18.0, min(40.0, (share - 20) / sd['dims'][1])) + 14 if sd['kind'] == 'grid' else min(8, sd['cap'] + 1) * 26 + 12 + 14))
            elif sd['kind'] == 'stack':
                hh = 30
                sd['geo'] = dict(x=cxm, y=sy + cap * (hh + 4) + 14 + 8, capacity=cap, w=min(150, share - 50), h=hh, gap=4, title=sd['name'])
                sh = max(sh, cap * (hh + 4) + 14 + 56)
            else:
                gap = 6
                w = max(34, min(70, (share - 40 - gap * (cap + 1)) / cap))
                sd['geo'] = dict(x=cxm, y=sy + 72, capacity=cap, w=w, h=44, gap=gap, title=sd['name'])
                sh = max(sh, 140)
            sd['obj'] = None
            sd['shadow'] = []
        cards_y0 = sy + sh + 14

    pal = ['blue', 'purple', 'green', 'orange', 'pink', 'cyan']
    cards, stack, last, ptrs, hidden = {}, [], {}, {}, set()
    arr_fids = set()

    def card_h(fid):
        return 44 + len(rows.get(fid, [])) * 30 + 10

    def mk_card(fid):
        y = cards_y0 + sum(card_h(f) for f in stack)
        h, w = card_h(fid), x1 - x0
        col = pal[fid % len(pal)]
        func = funcs.get(fid, '<module>')
        c = dict(fid=fid, y=y)
        c['rect'] = self.rect(x0 + w / 2, y + h / 2, w, h, fill=col, fill_opacity=0.10, stroke=col, width=2, radius=10, show=False, z=3)
        c['title'] = self.label('globals' if func == '<module>' else func + '()', x0 + 16, y + 22, size=22, color=col,
                                align='left', show=False, z=4)
        c['ret'] = self.label('', x1 - 16, y + 22, size=20, color='green', align='right', show=False, z=4)
        ncol = min(150, max([len(n) for n in rows.get(fid, ['x'])] + [1]) * 12 + 24)
        c['rows'] = {}
        c['maxc'] = max(8, int((w - 32 - ncol) / 12))
        for i, nme in enumerate(rows.get(fid, [])):
            yy = y + 56 + i * 30
            c['rows'][nme] = (self.label(nme, x0 + 16, yy, size=20, color='gray', align='left', show=False, z=4),
                              self.label('', x0 + 16 + ncol, yy, size=20, color='white', align='left', show=False, z=4))
        stack.append(fid)
        cards[fid] = c
        Group(self, [c['rect'], c['title']]).fade_in(0.3)
        return c

    def upd_vars(e):
        fid = e['fid']
        c = cards.get(fid)
        prev = last.setdefault(fid, {})
        for nme, sn in e['vars'].items():
            if prev.get(nme) == sn:
                continue
            first = nme not in prev
            prev[nme] = sn
            if c and nme in c['rows']:
                nl, vl = c['rows'][nme]
                if first:
                    nl.fade_in(0.25)
                vl.set_text(_tr_txt(sn, c['maxc']), 'cut')
                vl.flash('yellow', d_fast)
            if sn[0] == 'l' and arr is not None and sn[2] == arr_id:
                arr_fids.add(fid)
                if len(sn[1]) == len(arr_vals):
                    ch = [i for i, v in enumerate(sn[1]) if arr_vals[i] != v]
                    if len(ch) == 2 and arr_vals[ch[0]] == sn[1][ch[1]] and arr_vals[ch[1]] == sn[1][ch[0]]:
                        i, j = ch                                   # two elements traded places: slide / hop them
                        arr_vals[i], arr_vals[j] = arr_vals[j], arr_vals[i]
                        arr.swap(i, j, dur=min(0.9, max(0.3, st * 1.1)))
                        arr.rects[i].flash('yellow', d_fast); arr.rects[j].flash('yellow', d_fast)
                    else:
                        for i in ch:
                            arr_vals[i] = sn[1][i]
                            arr.set(i, sn[1][i], 'cut')
                            arr.rects[i].flash('yellow', d_fast)
        # pointers: int variables with index-like names in a frame that holds the array
        if arr is None or fid not in arr_fids:
            return
        for nme, sn in e['vars'].items():
            if nme not in _TR_PTRS or sn[0] != 'n' or not isinstance(sn[1], int):
                continue
            key, v = (fid, nme), sn[1]
            ok = 0 <= v < arr.n
            p = ptrs.get(key)
            if ok and p is None:
                side = 'above' if nme in _TR_ABOVE else 'below'
                lane = sum(1 for (f2, n2), q in ptrs.items() if f2 == fid and q.side == side and q.idx == v)
                ptrs[key] = arr.pointer(nme, v, _TR_COLORS[len(ptrs) % len(_TR_COLORS)], side=side, lane=lane, dur=d_fast)
            elif p is not None:
                if ok:
                    if key in hidden:
                        hidden.discard(key)
                        p.group.fade(1.0, d_fast)
                    if p.idx != v:
                        p.move_to(v, d_fast)
                elif key not in hidden:
                    hidden.add(key)
                    p.group.fade(0.0, d_fast)

    def struct_sync(e):
        for sd in structs:
            sn = next((v for v in e['vars'].values() if v[0] in ('l', 'c', 'g', 'd') and v[2] == sd['id']), None)
            if sn is None:
                continue
            if sd['kind'] in ('grid', 'dict'):
                new = sn[3] if sn[0] == 'g' else sn[4]
                if sd['obj'] is None:
                    g = sd['geo']
                    if sd['kind'] == 'grid':
                        sd['obj'] = _TrGrid(self, g['x'], g['y'], g['share'], new, sd['name'])
                    else:
                        sd['obj'] = _TrDict(self, g['x'], g['y'], g['share'], sd['cap'], sd['name'], sn[3])
                    sd['obj'].appear(0.4)
                if sd['kind'] == 'dict' and not sd['obj'].rows and not sd.get('init'):
                    sd['init'] = True
                sd['obj'].update(new, d_fast)
                continue
            new = _tr_items(sn)
            if sd['obj'] is None:
                g = sd['geo']
                sd['obj'] = (self.stack if sd['kind'] == 'stack' else self.queue)(g['x'], g['y'], **{k: v for k, v in g.items() if k not in ('x', 'y')})
                sd['obj'].appear(0.4)
                for it in new:
                    (sd['obj'].push if sd['kind'] == 'stack' else sd['obj'].enqueue)(it, dur=0.25)
                sd['shadow'] = list(new)
                continue
            old, ob = sd['shadow'], sd['obj']
            if new == old:
                continue
            push = ob.push if sd['kind'] == 'stack' else ob.enqueue
            if len(new) > len(old) and new[:len(old)] == old:
                for it in new[len(old):]:
                    push(it, dur=d_fast)
            elif len(new) < len(old) and old[:len(new)] == new and sd['kind'] == 'stack':
                for _ in range(len(old) - len(new)):
                    ob.pop(dur=d_fast)
            elif len(new) < len(old) and old[len(old) - len(new):] == new and sd['kind'] == 'queue':
                for _ in range(len(old) - len(new)):
                    ob.dequeue(dur=d_fast)
            else:                                               # something else happened: rebuild quickly
                while ob.items:
                    (ob.pop if sd['kind'] == 'stack' else ob.dequeue)(dur=0.12)
                for it in new:
                    push(it, dur=0.15)
            sd['shadow'] = list(new)

    started = False
    for e in ev:
        t0 = self._t
        fid = e['fid']
        with self.together():
            ln = min(max(e['line'], 1), nlines)
            colr = {'call': 'purple', 'return': 'green'}.get(e['ev'], 'cyan')
            self.highlight(lines=ln, color=colr, dur=0.12, hold=st * 0.6)
            if e['ev'] == 'call' and (e['func'] != '<module>' or show_globals) and (rows.get(fid) or e['func'] != '<module>'):
                if not started and arr_id is not None:
                    arr = (self.bar_array(arr_vals, (x0 + x1) / 2, arr_y, cell=cell, gap=3) if bars else self.array(arr_vals, (x0 + x1) / 2, arr_y, cell=cell, gap=3))
                    arr.appear(dur=0.4, stagger=0.03)
                started = True
                mk_card(fid)
            if arr is None and arr_id is not None and any(sn[0] == 'l' and sn[2] == arr_id for sn in e['vars'].values()):
                arr = (self.bar_array(arr_vals, (x0 + x1) / 2, arr_y, cell=cell, gap=3) if bars else self.array(arr_vals, (x0 + x1) / 2, arr_y, cell=cell, gap=3))
                arr.appear(dur=0.4, stagger=0.03)
            upd_vars(e)
            if structs:
                struct_sync(e)
            if e['ev'] == 'return' and fid in cards and funcs.get(fid) != '<module>':
                c = cards[fid]
                if e.get('ret') and e['ret'][1] != 'None':
                    c['ret'].set_text('→ ' + _tr_txt(e['ret'], 18), 'cut')
                    c['ret'].show()
        spent = self._t - t0
        if st > spent:
            self.wait(st - spent)
        if e['ev'] == 'return' and fid in cards and funcs.get(fid) != '<module>':
            c = cards.pop(fid)
            stack.remove(fid)
            with self.together():
                parts = [c['rect'], c['title'], c['ret']] + [o for pr in c['rows'].values() for o in pr]
                Group(self, parts).fade_out(0.3)
                for key in [k for k in ptrs if k[0] == fid]:
                    ptrs.pop(key).remove(0.3)
            arr_fids.discard(fid)
    self.wait(0.6)
    text = printed + (('\n' if printed and not printed.endswith('\n') else '') + err if err else '')
    if show_output and text.strip():
        self.output('$ run\n' + text.rstrip('\n') + '\n')
    return self


_StageMixin.trace = _trace


# ===================================================================================================
# Captions and code notes
# ===================================================================================================
def _caption(self, text, hold=None, dur=0.3, size=None, wait=True, y=None, color='white'):
    """a subtitle bar at the bottom of the screen: s.caption('lo and hi bound the search window', hold=2.5)
    wait=False lets the animation carry on while the caption is showing."""
    W, H = self.size
    size = size or self.font_size * 0.85
    maxc = max(12, int((W - 110) / (size * 0.602)))                 # characters that fit across the frame
    lines = []
    for para in str(text).split('\n'):                              # long text wraps into several lines
        cur = ''
        for wd in para.split():
            if cur and len(cur) + 1 + len(wd) > maxc:
                lines.append(cur)
                cur = wd
            else:
                cur = (cur + ' ' + wd) if cur else wd
        lines.append(cur)
    text = '\n'.join(lines)
    w = max(len(l) for l in lines) * size * 0.602 + 48
    h = len(lines) * size * 1.3 + 22
    y = (H - h / 2 - 28) if y is None else y
    hold = max(1.4, len(str(text)) * 0.05) if hold is None else hold
    bg = self.rect(W / 2, y, min(w, W - 40), h, fill=0x0B0D12, fill_opacity=0.78, stroke=None, radius=12, space='screen', z=20, show=False)
    tx = self.label(str(text), W / 2, y, size=size, color=color, space='screen', z=21, show=False)
    t0 = self._t
    for o in (bg, tx):
        o._on()
        o.p0[_OPA] = o.cur[_OPA] = 0.0
        o._tw(_OPA, 1.0, dur, t0=t0)
        o._tw(_OPA, 0.0, dur, t0=t0 + dur + hold)
        o.t_off = t0 + 2 * dur + hold
    if wait:
        self.wait(2 * dur + hold)
    return Group(self, [bg, tx])


def _note(self, text, line, col=None, color='yellow', size=None, dur=0.4, hold=None):
    """an arrow + comment beside a line of code (follows the code when it scrolls or the camera moves):
    n = s.note('mid is the middle', line=4);   n.fade_out()   (or hold=2 to remove it by itself)"""
    raw = self._u(line)
    row = self._slot.get(raw, float(raw)) + 0.5
    end = (len(self.lines[raw]) + 1) if col is None else col
    size = size or self.font_size * 0.8
    arr = self.arrow(end + 4, row, end + 0.5, row, stroke=color, width=2.5, head=11, space='code', z=5, show=False)
    lab = self.label(str(text), end + 4.6, row, size=size, color=color, align='left', space='code', z=5, show=False)
    g = Group(self, [arr, lab])
    g.fade_in(dur)
    if hold is not None:
        self.wait(hold)
        g.fade_out(dur)
    return g


_StageMixin.caption = _caption
_StageMixin.say = _caption
_StageMixin.note = _note


# ===================================================================================================
# Math graphs: 2D axes with function plots, and 3D axes with surfaces / curves (orthographic, rotatable)
# ===================================================================================================
import math as _math
_GN = {k: getattr(_math, k) for k in dir(_math) if not k.startswith('_')}
_GN.update(abs=abs, min=min, max=max, ln=_math.log, sign=lambda v: (v > 0) - (v < 0))


def _fn(f, names=('x',)):
    """a Python callable, or a string like 'sin(x)/x' or 'x^2 - 1'"""
    if callable(f):
        return f
    code = compile(str(f).replace('^', '**'), '<fn>', 'eval')

    def g(*a):
        env = dict(_GN)
        env.update(zip(names, a))
        return eval(code, {'__builtins__': {}}, env)
    return g


def _safe(f, *a):
    try:
        v = f(*a)
        v = float(v)
        return v if (v == v and abs(v) < 1e12) else None
    except Exception:                                           # noqa
        return None


def _fmt(v):
    return str(int(round(v))) if abs(v - round(v)) < 1e-9 else ('%.2g' % v)


def _clip_runs(pts, ymin, ymax):
    """split a data polyline [(x, y) | None] into runs inside [ymin, ymax], cutting exactly at the edges"""
    runs, cur, prev = [], [], None
    for p in pts:
        if p is None:
            if len(cur) > 1:
                runs.append(cur)
            cur, prev = [], None
            continue
        inside = ymin <= p[1] <= ymax
        if prev is None:
            if inside:
                cur = [p]
        else:
            pin = ymin <= prev[1] <= ymax
            if pin and inside:
                cur.append(p)
            elif pin and not inside:
                edge = ymax if p[1] > ymax else ymin
                f = (edge - prev[1]) / (p[1] - prev[1])
                cur.append((prev[0] + (p[0] - prev[0]) * f, edge))
                if len(cur) > 1:
                    runs.append(cur)
                cur = []
            elif (not pin) and inside:
                edge = ymax if prev[1] > ymax else ymin
                f = (edge - prev[1]) / (p[1] - prev[1])
                cur = [(prev[0] + (p[0] - prev[0]) * f, edge), p]
        prev = p
    if len(cur) > 1:
        runs.append(cur)
    return runs


class Plot(Group):
    """a curve on an Axes: p = ax.plot('sin(x)');  p.create(1.5);  p.morph_to('sin(2*x)');  p.at(1.0) -> y"""
    def __init__(self, ax, fn, x_range, color, width, samples, parametric=None):
        Group.__init__(self, ax.s, [])
        self.ax, self.fn, self.x_range, self.color, self.width, self.samples, self.parametric = ax, fn, x_range, color, width, samples, parametric
        self.runs_px = self._compute(fn)
        self._build(self.runs_px)

    def _data(self, fn):
        x0, x1 = self.x_range
        n = self.samples
        if self.parametric:
            fx, fy = self.parametric
            pts = []
            for i in range(n):
                t = x0 + (x1 - x0) * i / float(n - 1)
                a, b = _safe(fx, t), _safe(fy, t)
                pts.append(None if a is None or b is None else (a, b))
            return pts
        out = []
        for i in range(n):
            x = x0 + (x1 - x0) * i / float(n - 1)
            y = _safe(fn, x)
            out.append(None if y is None else (x, y))
        return out

    def _compute(self, fn):
        ax = self.ax
        runs = _clip_runs(self._data(fn), ax.ymin, ax.ymax)
        out = []
        for r in runs:
            r2 = [(x, y) for x, y in r if ax.xmin - 1e-9 <= x <= ax.xmax + 1e-9] if self.parametric else r
            if len(r2) > 1:
                out.append([ax.c2p(x, y) for x, y in r2])
        return out

    def _build(self, runs):
        s = self.s
        self.items = []
        for r in runs:
            o = s._mk('polyline', 'world', 2, False, x=0, y=0)
            o.pts = [v for p in r for v in p]
            s._style(o, None, self.color, self.width, 1, None)
            self.items.append(o)
            self.ax._reg(o)

    def at(self, x):
        """the function value at x (data units)"""
        return _safe(self.fn, x)

    def point(self, x):
        """pixel position of the curve at x"""
        y = self.at(x)
        return self.ax.c2p(x, 0 if y is None else y)

    def create(self, dur=1.5, ease='smooth'):
        """draw the curve from left to right"""
        tot = sum(len(o.pts) for o in self.items) or 1
        t0 = self.s._t
        acc = 0.0
        for o in self.items:
            share = dur * (len(o.pts) / float(tot))
            fresh = o._on()
            if fresh:
                o.p0[_DRAW] = o.cur[_DRAW] = 0.0
            else:
                o._tw(_DRAW, 0.0, 0.0, t0=t0)
            o._tw(_DRAW, 1.0, share, 'linear' if len(self.items) > 1 else ease, t0=t0 + acc)
            acc += share
        return self._finish(dur)

    def _finish(self, dur):
        sc = self.s
        t0 = sc._t
        if sc._par is not None:
            sc._par = max(sc._par, t0 + dur)
        else:
            sc._t = t0 + dur
        return self

    def morph_to(self, fn, dur=1.2, ease='smooth'):
        """turn this curve into another function (smoothly when the shapes line up, else a cross-fade)"""
        fn = _fn(fn)
        runs = self._compute(fn)
        same = len(runs) == len(self.items) and all(len(r) * 2 == len(o.pts) for r, o in zip(runs, self.items))
        self.fn = fn
        if same:
            with self.s.together():
                for r, o in zip(runs, self.items):
                    o.morph_pts([v for p in r for v in p], dur, ease)
            return self
        old = list(self.items)
        self._build(runs)
        new = list(self.items)
        with self.s.together():
            for o in old:
                o.fade_out(dur)
            for o in new:
                o.fade_in(dur)
        return self

    def recolor(self, color, dur=0.4):
        self.color = color
        with self.s.together():
            for o in self.items:
                o.recolor(stroke=color, dur=dur)
        return self

    def dot(self, x, color=None, r=7, show=False):
        """a dot on the curve at x"""
        px, py = self.point(x)
        return self.ax.s.dot(px, py, r=r, fill=color or self.color, show=show)

    def travel(self, dot, x0, x1, dur=3.0, ease='smooth', n=120):
        """slide a dot along the curve from x0 to x1"""
        pts = [self.point(x0 + (x1 - x0) * i / float(n)) for i in range(n + 1)]
        return dot.follow(pts, dur, ease)


class Axes(_Layout):
    """a coordinate system:  ax = s.axes(x_range=(-6, 6, 1), y_range=(-2, 2, 1), width=900, height=420)
        ax.create()                       draw the axes
        f = ax.plot('sin(x)')             f.create(1.5)            (a string with x, or a Python function)
        ax.parametric(fx, fy, (0, 6.28))  ax.area(f, 0, 3)         ax.riemann(f, 0, 3, n=8)
        ax.tangent(f, 1.0)                ax.dot(x, y)             ax.label('text', x, y)
        ax.vector_field(lambda x, y: (-y, x))
        ax.c2p(x, y) -> pixels            ax.p2c(px, py) -> data    ax.shift / next_to / to_edge ... move everything"""
    def __init__(self, scene, x_range=(-5, 5, 1), y_range=(-3, 3, 1), x=None, y=None, width=860, height=440,
                 color='gray', numbers=True, ticks=True, grid=False, x_label=None, y_label=None, label_size=None, space='world'):
        self.s = scene
        self.xmin, self.xmax = float(x_range[0]), float(x_range[1])
        self.xstep = float(x_range[2]) if len(x_range) > 2 else (self.xmax - self.xmin) / 10
        self.ymin, self.ymax = float(y_range[0]), float(y_range[1])
        self.ystep = float(y_range[2]) if len(y_range) > 2 else (self.ymax - self.ymin) / 6
        W, H = scene.size
        self.cx, self.cy = float(W / 2 if x is None else x), float(H / 2 if y is None else y)
        self.w, self.h = float(width), float(height)
        self.color = color
        self._all = []
        ls = label_size or max(12, scene.font_size * 0.55)
        # axes lines at 0 (or at the lower edge when 0 is outside)
        ax0 = min(max(0.0, self.xmin), self.xmax)
        ay0 = min(max(0.0, self.ymin), self.ymax)
        self.lines, self.texts, self.grid_objs = [], [], []
        L, T = self.c2p(self.xmin, 0)[0], self.c2p(0, self.ymax)[1]
        R, B = self.c2p(self.xmax, 0)[0], self.c2p(0, self.ymin)[1]
        if grid:
            v = _math.ceil(self.xmin / self.xstep) * self.xstep
            while v <= self.xmax + 1e-9:
                px = self.c2p(v, 0)[0]
                self.grid_objs.append(scene.line(px, T, px, B, stroke=color, width=1, opacity=0.18, show=False, z=-1))
                v += self.xstep
            v = _math.ceil(self.ymin / self.ystep) * self.ystep
            while v <= self.ymax + 1e-9:
                py = self.c2p(0, v)[1]
                self.grid_objs.append(scene.line(L, py, R, py, stroke=color, width=1, opacity=0.18, show=False, z=-1))
                v += self.ystep
        px0, py0 = self.c2p(ax0, ay0)
        self.xaxis = scene.arrow(L, py0, R + 10, py0, stroke=color, width=2.5, head=12, show=False, z=1)
        self.yaxis = scene.arrow(px0, B, px0, T - 10, stroke=color, width=2.5, head=12, show=False, z=1)
        self.lines += [self.xaxis, self.yaxis]
        if ticks or numbers:
            v = _math.ceil(self.xmin / self.xstep - 1e-9) * self.xstep
            while v <= self.xmax + 1e-9:
                if abs(v - ax0) > 1e-9 or True:
                    px = self.c2p(v, 0)[0]
                    if ticks:
                        self.lines.append(scene.line(px, py0 - 5, px, py0 + 5, stroke=color, width=2, show=False, z=1))
                    if numbers and abs(v) > 1e-9:
                        self.texts.append(scene.label(_fmt(v), px, py0 + 8 + ls * 0.8, size=ls, color=color, show=False, z=1))
                v += self.xstep
            v = _math.ceil(self.ymin / self.ystep - 1e-9) * self.ystep
            while v <= self.ymax + 1e-9:
                py = self.c2p(0, v)[1]
                if ticks:
                    self.lines.append(scene.line(px0 - 5, py, px0 + 5, py, stroke=color, width=2, show=False, z=1))
                if numbers and abs(v) > 1e-9:
                    self.texts.append(scene.label(_fmt(v), px0 - 10 - len(_fmt(v)) * ls * 0.3, py, size=ls, color=color, show=False, z=1, align='center'))
                v += self.ystep
        if x_label:
            self.texts.append(scene.label(x_label, R + 26, py0 - 4, size=ls * 1.25, color=color, show=False, z=1))
        if y_label:
            self.texts.append(scene.label(y_label, px0 + 4, T - 26, size=ls * 1.25, color=color, show=False, z=1))
        self._all = self.grid_objs + self.lines + self.texts

    # ---- coordinates ----
    def c2p(self, x, y=0.0):
        left, top = self.cx - self.w / 2, self.cy - self.h / 2
        return (left + (x - self.xmin) / (self.xmax - self.xmin) * self.w,
                top + (self.ymax - y) / (self.ymax - self.ymin) * self.h)

    def p2c(self, px, py):
        left, top = self.cx - self.w / 2, self.cy - self.h / 2
        return (self.xmin + (px - left) / self.w * (self.xmax - self.xmin),
                self.ymax - (py - top) / self.h * (self.ymax - self.ymin))

    def bbox(self):
        return (self.cx - self.w / 2, self.cy - self.h / 2, self.cx + self.w / 2, self.cy + self.h / 2)

    def _reg(self, o):
        self._all.append(o)
        return o

    def _everything(self):
        out = []
        for o in self._all:
            out += o._all() if isinstance(o, Group) else [o]
        return out

    def shift(self, dx=0, dy=0, dur=0.6, ease='smooth'):
        """move the axes with everything drawn on them"""
        self.cx += dx
        self.cy += dy
        return Group(self.s, self._everything()).shift(dx, dy, dur, ease)

    def move_to(self, x=None, y=None, dur=0.6, ease='smooth'):
        if x is not None and not isinstance(x, (int, float)):
            return self.move_center_to(x, dur, ease)
        return self.shift(0 if x is None else x - self.cx, 0 if y is None else y - self.cy, dur, ease)

    # ---- showing ----
    def create(self, dur=1.0):
        """draw the axes, then the ticks and numbers"""
        with self.s.together():
            for o in self.grid_objs:
                o.fade_in(dur)
            for o in self.lines[:2]:
                o.create(dur)
            for o in self.lines[2:]:
                o.fade_in(dur * 0.6)
            for o in self.texts:
                o.fade_in(dur * 0.6)
        return self

    def appear(self, dur=0.5):
        with self.s.together():
            for o in self._all:
                o.fade_in(dur)
        return self

    def disappear(self, dur=0.5):
        Group(self.s, self._everything()).fade_out(dur)
        return self

    # ---- things to draw ----
    def plot(self, f, x_range=None, color='yellow', width=3.5, samples=None):
        """y = f(x) over x_range (default: the whole axis)"""
        xr = x_range or (self.xmin, self.xmax)
        n = min(590, samples or max(120, int(self.w / 3)))
        p = Plot(self, _fn(f), (float(xr[0]), float(xr[1])), color, width, n)
        return p

    def parametric(self, fx, fy, t_range=(0, 6.2832), color='pink', width=3.5, samples=300):
        """x = fx(t), y = fy(t)"""
        fxx, fyy = _fn(fx, ('t',)), _fn(fy, ('t',))
        return Plot(self, None, (float(t_range[0]), float(t_range[1])), color, width, min(590, samples), parametric=(fxx, fyy))

    def dot(self, x, y, color='yellow', r=7, show=False):
        px, py = self.c2p(x, y)
        return self._reg(self.s.dot(px, py, r=r, fill=color, show=show, z=4))

    def point_label(self, text, x, y, color='white', size=None, dx=14, dy=-18, align='left'):
        px, py = self.c2p(x, y)
        return self._reg(self.s.label(text, px + dx, py + dy, size=size, color=color, align=align, show=False, z=4))

    label = point_label

    def line(self, x0, y0, x1, y1, color='white', width=2.5, arrow=False, show=False):
        a, b = self.c2p(x0, y0), self.c2p(x1, y1)
        f = self.s.arrow if arrow else self.s.line
        return self._reg(f(a[0], a[1], b[0], b[1], stroke=color, width=width, show=show, z=3))

    def vline(self, x, color='gray', width=1.8):
        return self.line(x, self.ymin, x, self.ymax, color, width)

    def hline(self, y, color='gray', width=1.8):
        return self.line(self.xmin, y, self.xmax, y, color, width)

    def tangent(self, plot, x, length=3.0, color='orange', width=3):
        """the tangent line of a Plot (or function) at x, `length` data units long"""
        f = plot.fn if isinstance(plot, Plot) else _fn(plot)
        h = 1e-5
        y = _safe(f, x)
        y1, y0 = _safe(f, x + h), _safe(f, x - h)
        if y is None or y1 is None or y0 is None:
            raise ValueError('function not defined at %r' % (x,))
        m = (y1 - y0) / (2 * h)
        d = length / 2.0
        return self.line(x - d, y - m * d, x + d, y + m * d, color, width)

    def area(self, plot, x0, x1, color='blue', opacity=0.3, baseline=0.0, n=80):
        """the region between the curve and the x-axis from x0 to x1"""
        f = plot.fn if isinstance(plot, Plot) else _fn(plot)
        yb = min(max(baseline, self.ymin), self.ymax)
        pts = [self.c2p(x0, yb)]
        for i in range(n + 1):
            x = x0 + (x1 - x0) * i / float(n)
            y = _safe(f, x)
            y = yb if y is None else min(max(y, self.ymin), self.ymax)
            pts.append(self.c2p(x, y))
        pts.append(self.c2p(x1, yb))
        o = self.s.polygon(pts, fill=color, fill_opacity=opacity, stroke=None, show=False, z=0)
        return self._reg(o)

    def riemann(self, plot, x0, x1, n=8, kind='left', color='green', opacity=0.35):
        """n rectangles under the curve ('left', 'right' or 'mid' heights): a Group, create it with .create() / .fade_in()"""
        f = plot.fn if isinstance(plot, Plot) else _fn(plot)
        dx = (x1 - x0) / float(n)
        rects = []
        for i in range(n):
            xa = x0 + i * dx
            xs = xa if kind == 'left' else xa + dx if kind == 'right' else xa + dx / 2
            y = _safe(f, xs) or 0.0
            y = min(max(y, self.ymin), self.ymax)
            a, b = self.c2p(xa, y), self.c2p(xa + dx, 0)
            r = self.s.rect((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, abs(b[0] - a[0]), max(1.0, abs(b[1] - a[1])), fill=color,
                            fill_opacity=opacity, stroke=color, width=1.5, show=False, z=0)
            rects.append(r)
        g = Group(self.s, rects)
        self._reg(g)
        return g

    def vector_field(self, f, step=1.0, scale=0.7, color='cyan', width=2):
        """arrows (u, v) = f(x, y) on a grid; arrow length is `scale` * step, direction only"""
        f = _fn(f, ('x', 'y'))
        arrows = []
        x = _math.ceil(self.xmin / step) * step
        while x <= self.xmax + 1e-9:
            y = _math.ceil(self.ymin / step) * step
            while y <= self.ymax + 1e-9:
                try:
                    u, v = f(x, y)
                except Exception:                               # noqa
                    u = v = 0
                m = _math.hypot(u, v)
                if m > 1e-9:
                    a = self.c2p(x - u / m * scale * step / 2, y - v / m * scale * step / 2)
                    b = self.c2p(x + u / m * scale * step / 2, y + v / m * scale * step / 2)
                    arrows.append(self.s.arrow(a[0], a[1], b[0], b[1], stroke=color, width=width, head=8, show=False, z=1))
                y += step
            x += step
        g = Group(self.s, arrows)
        self._reg(g)
        return g


def _axes(self, x_range=(-5, 5, 1), y_range=(-3, 3, 1), **kw):
    """2D axes for plotting functions (see Axes)"""
    return Axes(self, x_range, y_range, **kw)


_StageMixin.axes = _axes


# ---------------------------------------------------------------------------------------------------
class Surface3D(Group):
    """a wireframe surface z = f(x, y)"""


class Axes3D(_Layout):
    """3D axes (orthographic view you can rotate):
        a = s.axes3d(x_range=(-3, 3), y_range=(-3, 3), z_range=(-1.5, 1.5), size=260); a.create()
        sf = a.surface('sin(sqrt(x**2 + y**2))', color='cyan'); sf.create(2)
        a.curve(lambda t: cos(t), lambda t: sin(t), lambda t: t / 4, (0, 12.6))
        a.point(1, 1, 0.5); a.label3('P', 1, 1, 0.5)
        a.rotate(120, dur=4)            spin the camera by 120 degrees (azimuth);  a.rotate_to(azim=30, elev=50)"""
    def __init__(self, scene, x_range=(-3, 3), y_range=(-3, 3), z_range=(-1.5, 1.5), x=None, y=None, size=250,
                 azim=-55, elev=24, color='gray', floor=True, labels=('x', 'y', 'z'), zscale=0.8):
        self.s = scene
        self.rx, self.ry, self.rz = [tuple(map(float, r[:2])) for r in (x_range, y_range, z_range)]
        W, H = scene.size
        self.cx, self.cy = float(W / 2 if x is None else x), float(H / 2 if y is None else y)
        self.L = float(size)
        self.zscale = zscale
        self._dx = self._dy = 0.0                               # offset from shift(): kept in each object's anchor
        self.az, self.el = float(azim), float(elev)
        self.color = color
        self._lines, self._anchors, self._all = [], [], []
        self._meshes = []
        self.axis_objs = []
        if floor:
            n = 6
            for i in range(n + 1):
                v = -1 + 2.0 * i / n
                self.axis_objs.append(self._line3([(v, -1, -1), (v, 1, -1)], color, 1.2, 0.35))
                self.axis_objs.append(self._line3([(-1, v, -1), (1, v, -1)], color, 1.2, 0.35))
        ends = [((-1, -1, -1), (1, -1, -1)), ((-1, -1, -1), (-1, 1, -1)), ((-1, -1, -1), (-1, -1, 1))]
        for a, b in ends:
            self.axis_objs.append(self._line3([a, b], color, 2.6, 1))
        self.label_objs = []
        for text, p in zip(labels, ((1.18, -1, -1), (-1, 1.18, -1), (-1, -1, 1.22))):
            if text:
                self.label_objs.append(self._anchor(scene.label(text, 0, 0, size=max(14, scene.font_size * 0.7), color=color, show=False, z=3), p))
        self._all = self.axis_objs + self.label_objs

    # ---- projection ----
    def _proj(self, p, az=None, el=None):
        az = _math.radians(self.az if az is None else az)
        el = _math.radians(self.el if el is None else el)
        x, y, z = p[0] * self.L, p[1] * self.L, p[2] * self.L * self.zscale
        xr = x * _math.cos(az) - y * _math.sin(az)
        yr = x * _math.sin(az) + y * _math.cos(az)
        up = z * _math.cos(el) + yr * _math.sin(el)
        return (self.cx + xr, self.cy - up)

    def _norm(self, x, y, z):
        return (2 * (x - self.rx[0]) / (self.rx[1] - self.rx[0]) - 1,
                2 * (y - self.ry[0]) / (self.ry[1] - self.ry[0]) - 1,
                2 * (z - self.rz[0]) / (self.rz[1] - self.rz[0]) - 1)

    def _line3(self, pts3, color, width, opacity=1.0):
        o = self.s._mk('polyline', 'world', 2, False, x=0, y=0)
        o.pts = [v for p in pts3 for v in self._proj(p)]
        o.p0[_X] = o.cur[_X] = self._dx
        o.p0[_Y] = o.cur[_Y] = self._dy
        self.s._style(o, None, color, width, opacity, None)
        self._lines.append((o, list(pts3)))
        return o

    def _anchor(self, o, p3):
        px, py = self._proj(p3)
        o.p0[_X] = o.cur[_X] = px + self._dx
        o.p0[_Y] = o.cur[_Y] = py + self._dy
        self._anchors.append((o, p3))
        return o

    def bbox(self):
        return (self.cx + self._dx - self.L, self.cy + self._dy - self.L, self.cx + self._dx + self.L, self.cy + self._dy + self.L)

    def _everything(self):
        out = []
        for o in self._all:
            out += o._all() if isinstance(o, Group) else [o]
        return out

    def shift(self, dx=0, dy=0, dur=0.6, ease='smooth'):
        """move the whole scene (works with rotation too)"""
        self._dx += dx
        self._dy += dy
        return Group(self.s, self._everything()).shift(dx, dy, dur, ease)

    def create(self, dur=1.0):
        with self.s.together():
            for o in self.axis_objs:
                o.create(dur) if o.p0[_OPA] >= 0.99 else o.fade_in(dur)
            for o in self.label_objs:
                o.fade_in(dur * 0.7)
        return self

    # ---- things to draw ----
    def surface(self, f, x_range=None, y_range=None, grid=14, res=28, color='cyan', color2=None, width=1.8,
                shaded=True, colors=('blue', 'yellow'), wire=True, n=34):
        """z = f(x, y).  shaded=True (default): lit, depth-sorted faces coloured by height (colors=(low, high)), wire=False
        hides the mesh lines, n = faces per side.  shaded=False: a see-through wireframe (grid, res, color, color2)."""
        f = _fn(f, ('x', 'y'))
        xr, yr = x_range or self.rx, y_range or self.ry
        if shaded:
            verts, faces = [], []
            for i in range(n + 1):
                x = xr[0] + (xr[1] - xr[0]) * i / float(n)
                for j in range(n + 1):
                    y = yr[0] + (yr[1] - yr[0]) * j / float(n)
                    z = _safe(f, x, y)
                    z = 0.0 if z is None else min(max(z, self.rz[0]), self.rz[1])
                    verts += list(self._norm(x, y, z))
            for i in range(n):
                for j in range(n):
                    b = i * (n + 1) + j
                    faces += [b, b + n + 1, b + n + 2, b + 1]
            o = self.s._mk('mesh', 'world', 2, False, x=self.cx + self._dx, y=self.cy + self._dy, w=self.L, h=self.zscale,
                           az=self.az, el=self.el)
            o.mesh = (verts, faces)
            o.p0[_FILL] = float(_color(colors[0]))
            o.p0[_HI] = float(_color(colors[1]))
            o.p0[_STROKE] = float(_color('white'))
            o.p0[_STROKEA] = 0.22 if wire else 0.0
            o.p0[_SW] = 1.0
            o.p0[_FILLA] = 1.0
            o.cur = list(o.p0)
            self._meshes.append(o)
            g = Surface3D(self.s, [o])
            self._all.append(g)
            return g
        objs = []
        c2 = color2 or color
        for i in range(grid + 1):
            x = xr[0] + (xr[1] - xr[0]) * i / float(grid)
            pts = []
            for j in range(res + 1):
                y = yr[0] + (yr[1] - yr[0]) * j / float(res)
                z = _safe(f, x, y)
                z = 0.0 if z is None else min(max(z, self.rz[0]), self.rz[1])
                pts.append(self._norm(x, y, z))
            objs.append(self._line3(pts, color, width, 0.95))
        for j in range(grid + 1):
            y = yr[0] + (yr[1] - yr[0]) * j / float(grid)
            pts = []
            for i in range(res + 1):
                x = xr[0] + (xr[1] - xr[0]) * i / float(res)
                z = _safe(f, x, y)
                z = 0.0 if z is None else min(max(z, self.rz[0]), self.rz[1])
                pts.append(self._norm(x, y, z))
            objs.append(self._line3(pts, c2, width, 0.95))
        g = Surface3D(self.s, objs)
        self._all.append(g)
        return g

    def curve(self, fx, fy, fz, t_range=(0, 6.2832), color='yellow', width=3.5, samples=200):
        """a space curve (fx(t), fy(t), fz(t))"""
        fx, fy, fz = _fn(fx, ('t',)), _fn(fy, ('t',)), _fn(fz, ('t',))
        pts = []
        for i in range(samples):
            t = t_range[0] + (t_range[1] - t_range[0]) * i / float(samples - 1)
            a, b, c = _safe(fx, t), _safe(fy, t), _safe(fz, t)
            if None not in (a, b, c):
                pts.append(self._norm(a, b, c))
        o = self._line3(pts, color, width, 1.0)
        self._all.append(o)
        return o

    def point(self, x, y, z, color='yellow', r=7, show=False):
        o = self._anchor(self.s.dot(0, 0, r=r, fill=color, show=show, z=4), self._norm(x, y, z))
        self._all.append(o)
        return o

    def label3(self, text, x, y, z, color='white', size=None, show=False):
        o = self._anchor(self.s.label(text, 0, 0, size=size, color=color, show=show, z=4), self._norm(x, y, z))
        self._all.append(o)
        return o

    # ---- camera ----
    def rotate_to(self, azim=None, elev=None, dur=3.0, ease='smooth'):
        """turn the camera to azimuth / elevation (degrees); everything drawn so far turns with it"""
        a0, e0 = self.az, self.el
        a1 = a0 if azim is None else float(azim)
        e1 = e0 if elev is None else float(elev)
        sc = self.s
        t0 = sc._t
        n = max(4, int(dur * 20))
        angs = [(a0 + (a1 - a0) * _ease_py(ease, i / float(n)), e0 + (e1 - e0) * _ease_py(ease, i / float(n))) for i in range(n + 1)]
        for o, p3 in self._lines:
            o._on() if o.t_on is not None else None
            cur = o._cur_pts if o._cur_pts is not None else o.pts
            if not o.kf:
                o.kf.append((t0, list(cur)))
            elif o.kf[-1][0] < t0 - 1e-9:
                o.kf.append((t0, list(o.kf[-1][1])))
            for i in range(1, n + 1):
                o.kf.append((t0 + dur * i / n, [v for p in p3 for v in self._proj(p, *angs[i])]))
            o._cur_pts = list(o.kf[-1][1])
        for o, p3 in self._anchors:
            for i in range(1, n + 1):
                px, py = self._proj(p3, *angs[i])
                px += self._dx
                py += self._dy
                d = dur / n
                o._tw(_X, px, d, 'linear', t0=t0 + dur * (i - 1) / n)
                o._tw(_Y, py, d, 'linear', t0=t0 + dur * (i - 1) / n)
        for o in self._meshes:
            o._on()
            o._tw(_AZ, a1, dur, ease)
            o._tw(_EL, e1, dur, ease)
        self.az, self.el = a1, e1
        if sc._par is not None:
            sc._par = max(sc._par, t0 + dur)
        else:
            sc._t = t0 + dur
        return self

    def rotate(self, azim=90, elev=0, dur=3.0, ease='smooth'):
        """turn the camera by azim / elev degrees from where it is now"""
        return self.rotate_to(self.az + azim, self.el + elev, dur, ease)


def _axes3d(self, x_range=(-3, 3), y_range=(-3, 3), z_range=(-1.5, 1.5), **kw):
    """3D axes with surfaces and space curves (see Axes3D)"""
    return Axes3D(self, x_range, y_range, z_range, **kw)


_StageMixin.axes3d = _axes3d


# ===================================================================================================
# Data-structure visualisers: Stack, Queue, LinkedList, TreeViz / BST, Graph
# ===================================================================================================
def _aim_line(o, x1, y1, x2, y2, dur=0.5, ease='smooth'):
    """move a line / arrow object so it runs from (x1, y1) to (x2, y2)"""
    o._on()
    o._tw(_X, x1, dur, ease)
    o._tw(_Y, y1, dur, ease)
    o._tw(_X2, x2, dur, ease)
    o._tw(_Y2, y2, dur, ease)


def _trim(a, b, ra, rb):
    """shorten the segment a->b by ra at the start and rb at the end"""
    dx, dy = b[0] - a[0], b[1] - a[1]
    d = _math.hypot(dx, dy) or 1.0
    ux, uy = dx / d, dy / d
    if d < ra + rb + 2:
        return a, b
    return (a[0] + ux * ra, a[1] + uy * ra), (b[0] - ux * rb, b[1] - uy * rb)


def _text_w(text, size):
    return max(len(l) for l in (str(text) or ' ').split('\n')) * size * 0.602


class _NPtr:
    """a named arrow above / below a node:  p = lst.pointer('cur', 0); p.move_to_node(2)"""
    def __init__(self, scene, name, x, y, color='yellow', side='above', length=30, size=None):
        self.s, self.side, self.y, self.length = scene, side, y, length
        size = size or max(14, scene.font_size * 0.6)
        if side == 'above':
            self.arrow = scene.arrow(x, y - length, x, y, stroke=color, width=3, head=11, show=False, z=5)
            self.text = scene.label(name, x, y - length - 14, size=size, color=color, show=False, z=5)
        else:
            self.arrow = scene.arrow(x, y + length, x, y, stroke=color, width=3, head=11, show=False, z=5)
            self.text = scene.label(name, x, y + length + 14, size=size, color=color, show=False, z=5)
        self.group = Group(scene, [self.arrow, self.text])
        self.x = x

    def appear(self, dur=0.4):
        self.group.fade_in(dur)
        return self

    def move_to(self, x, y=None, dur=0.5):
        dx = x - self.x
        dy = 0 if y is None else y - self.y
        self.x = x
        if y is not None:
            self.y = y
        self.group.show()
        return self.group.shift(dx, dy, dur)

    def remove(self, dur=0.3):
        return self.group.fade_out(dur)


def _fill_style(color, strong=False):
    return dict(fill=color, fill_opacity=0.5 if strong else 0.16, stroke=color)


class Stack(_Layout):
    """a vertical stack:  st = s.stack(x, y_bottom, capacity=6);  st.push(7);  st.pop();  st.peek()"""
    def __init__(self, scene, x, y, capacity=6, w=150, h=46, gap=6, color='blue', title='stack'):
        self.s, self.x, self.y, self.cap, self.w, self.h, self.gap, self.color = scene, float(x), float(y), capacity, w, h, gap, color
        self.items = []                                         # (rect, label, value)
        cap_h = capacity * (h + gap) + 14
        self.cap_h = cap_h
        self.box = scene.polyline([(x - w / 2 - 14, y - cap_h), (x - w / 2 - 14, y), (x + w / 2 + 14, y), (x + w / 2 + 14, y - cap_h)],
                                  stroke='gray', width=3, show=False, z=1)
        self.title = scene.label(title, x, y + 24, size=max(14, scene.font_size * 0.6), color='gray', show=False, z=1)
        self.top_ptr = None

    def bbox(self):
        return (self.x - self.w / 2 - 14, self.y - self.cap_h, self.x + self.w / 2 + 14, self.y + 40)

    def appear(self, dur=0.5):
        with self.s.together():
            self.box.create(dur)
            self.title.fade_in(dur)
        return self

    def _slot_y(self, k):
        return self.y - 8 - (self.h + self.gap) * (k + 0.5)

    def push(self, value, color=None, dur=0.55):
        k = len(self.items)
        col = color or self.color
        ty = self._slot_y(k)
        r = self.s.rect(self.x, ty - 90, self.w, self.h, show=False, radius=9, z=3, width=2.5, **_fill_style(col))
        t = self.s.label(str(value), self.x, ty - 90, size=max(14, self.s.font_size * 0.7), color='white', show=False, z=4)
        self.items.append((r, t, value))
        with self.s.together():
            for o in (r, t):
                o.fade_in(dur * 0.6)
                o.move_to(None, ty, dur, 'out')
        return self

    def pop(self, dur=0.5):
        if not self.items:
            raise IndexError('pop from empty stack')
        r, t, v = self.items.pop()
        with self.s.together():
            for o in (r, t):
                o.shift(0, -70, dur, 'in')
                o.fade_out(dur)
        return v

    def peek(self, color='yellow', dur=0.5):
        if self.items:
            r, t, v = self.items[-1]
            r.flash(color, dur)
        return self

    def mark(self, i, color='yellow'):
        self.items[i][0].recolor(fill=color, stroke=color, dur=0.3, fill_opacity=0.5)
        return self


class Queue(_Layout):
    """a horizontal queue:  q = s.queue(x, y, capacity=6);  q.enqueue('a');  q.dequeue()"""
    def __init__(self, scene, x, y, capacity=6, w=84, h=56, gap=8, color='green', title='queue'):
        self.s, self.x, self.y, self.cap, self.w, self.h, self.gap, self.color = scene, float(x), float(y), capacity, w, h, gap, color
        self.items = []
        self.total = capacity * (w + gap) + gap
        self.top = scene.line(x - self.total / 2, y - h / 2 - 8, x + self.total / 2, y - h / 2 - 8, stroke='gray', width=3, show=False, z=1)
        self.bot = scene.line(x - self.total / 2, y + h / 2 + 8, x + self.total / 2, y + h / 2 + 8, stroke='gray', width=3, show=False, z=1)
        ls = max(14, scene.font_size * 0.55)
        self.front = scene.label('front', x - self.total / 2 + w / 2 + gap, y + h / 2 + 34, size=ls, color='gray', show=False, z=1)
        self.back = scene.label('back', x - self.total / 2 + w / 2 + gap, y - h / 2 - 34, size=ls, color='gray', show=False, z=1)
        self.title = scene.label(title, x - self.total / 2 - 10, y, size=ls, color='gray', align='right', show=False, z=1)

    def bbox(self):
        return (self.x - self.total / 2, self.y - self.h / 2 - 50, self.x + self.total / 2, self.y + self.h / 2 + 50)

    def appear(self, dur=0.5):
        with self.s.together():
            self.top.create(dur)
            self.bot.create(dur)
            for o in (self.front, self.back, self.title):
                o.fade_in(dur)
        return self

    def _slot_x(self, k):
        return self.x - self.total / 2 + self.gap + self.w / 2 + k * (self.w + self.gap)

    def enqueue(self, value, color=None, dur=0.55):
        k = len(self.items)
        col = color or self.color
        tx = self._slot_x(k)
        r = self.s.rect(tx + 90, self.y, self.w, self.h, show=False, radius=9, z=3, width=2.5, **_fill_style(col))
        t = self.s.label(str(value), tx + 90, self.y, size=max(14, self.s.font_size * 0.7), color='white', show=False, z=4)
        self.items.append((r, t, value))
        with self.s.together():
            for o in (r, t):
                o.fade_in(dur * 0.6)
                o.move_to(tx, None, dur, 'out')
            self.back.move_to(tx, None, dur)
        return self

    def dequeue(self, dur=0.55):
        if not self.items:
            raise IndexError('dequeue from empty queue')
        r, t, v = self.items.pop(0)
        with self.s.together():
            for o in (r, t):
                o.shift(-80, 0, dur, 'in')
                o.fade_out(dur)
            for i, (rr, tt, _) in enumerate(self.items):
                rr.move_to(self._slot_x(i), None, dur)
                tt.move_to(self._slot_x(i), None, dur)
            self.back.move_to(self._slot_x(max(0, len(self.items) - 1)), None, dur)
        return v


class LinkedList(_Layout):
    """a singly linked list:  ll = s.linked_list([3, 7, 9], x, y);  ll.appear();  ll.insert(1, 5);  ll.remove(0)
        ll.pointer('cur', 0).move_to_node(2)       ll.mark(1)     ll.flash(1)"""
    def __init__(self, scene, values, x, y, w=76, h=52, gap=50, color='blue', head=True):
        self.s, self.x, self.y, self.w, self.h, self.gap, self.color = scene, float(x), float(y), w, h, gap, color
        self.nodes = []                                         # dict(rect, label, arrow, value)
        n = len(values)
        self.ls = max(14, scene.font_size * 0.7)
        for i, v in enumerate(values):
            self.nodes.append(self._mk(v, self._sx(i, n), y))
        self.null = scene.label('None', self._sx(n, n + 1) - self.w / 2 + self.w * 0.1, y, size=self.ls * 0.8, color='gray', show=False, z=3)
        self.head = scene.label('head', self._sx(0, n), y - h / 2 - 34, size=self.ls * 0.8, color='gray', show=False, z=3) if head else None
        self._arrows_to(self._positions(len(self.nodes)), 0.0)

    def _positions(self, n):
        return [self._sx(i, n) for i in range(n)]

    def _sx(self, i, n):
        total = max(n, 1) * self.w + max(n, 1) * self.gap       # room for the trailing None
        return self.x - total / 2 + self.w / 2 + i * (self.w + self.gap)

    def _mk(self, v, x, y):
        s = self.s
        r = s.rect(x, y, self.w, self.h, show=False, radius=9, z=3, width=2.5, **_fill_style(self.color))
        t = s.label(str(v), x, y, size=self.ls, color='white', show=False, z=4)
        a = s.arrow(x + self.w / 2, y, x + self.w / 2 + self.gap - 6, y, stroke='white', width=2.5, head=10, show=False, z=3)
        return dict(rect=r, label=t, arrow=a, value=v)

    def bbox(self):
        n = len(self.nodes)
        return (self._sx(0, n) - self.w / 2, self.y - self.h / 2 - 40, self._sx(n, n + 1) + self.w / 2, self.y + self.h / 2 + 40)

    def _arrows_to(self, xs, dur, ease='smooth', y=None):
        y = self.y if y is None else y
        for i, nd in enumerate(self.nodes):
            x0 = xs[i] + self.w / 2
            x1 = (xs[i + 1] - self.w / 2 - 4) if i + 1 < len(xs) else (self._sx(len(xs), len(xs)) - self.w / 2 + 4)
            _aim_line(nd['arrow'], x0, y, x1, y, dur, ease)

    def appear(self, dur=0.5, stagger=0.12):
        def one(i):
            nd = self.nodes[i]
            nd['rect'].pop(dur)
            nd['label'].fade_in(dur)
            nd['arrow'].create(dur)
        _stagger(self.s, len(self.nodes), stagger, one)
        n = len(self.nodes)
        with self.s.together():
            self.null.fade_in(0.3)
            if self.head:
                self.head.fade_in(0.3)
        return self

    def _relayout(self, dur, skip=None):
        n = len(self.nodes)
        xs = self._positions(n)
        with self.s.together():
            for i, nd in enumerate(self.nodes):
                if nd is skip:
                    continue
                nd['rect'].move_to(xs[i], None, dur)
                nd['label'].move_to(xs[i], None, dur)
            self._arrows_to(xs, dur)
            self.null.move_to(self._sx(n, n) + self.w * 0.1, None, dur)
            if self.head:
                self.head.move_to(xs[0] if xs else self.x, None, dur)

    def insert(self, i, value, dur=0.7):
        """put a new node at position i (0 = new head)"""
        i = max(0, min(len(self.nodes), i))
        n = len(self.nodes) + 1
        xs = self._positions(n)
        nd = self._mk(value, xs[i], self.y - 84)
        self.nodes.insert(i, nd)
        with self.s.together():
            nd['rect'].fade_in(dur * 0.5)
            nd['label'].fade_in(dur * 0.5)
            nd['arrow'].fade_in(dur * 0.5)
        self._relayout(dur, skip=nd)
        with self.s.together():
            nd['rect'].move_to(None, self.y, dur * 0.7)
            nd['label'].move_to(None, self.y, dur * 0.7)
        _aim_line(nd['arrow'], xs[i] + self.w / 2, self.y, (xs[i + 1] - self.w / 2 - 4) if i + 1 < n else self._sx(n, n) - self.w / 2 + 4, self.y, 0.3)
        return self

    def append(self, value, dur=0.7):
        return self.insert(len(self.nodes), value, dur)

    def remove(self, i, dur=0.7):
        nd = self.nodes.pop(i)
        with self.s.together():
            nd['rect'].shift(0, -80, dur * 0.6)
            for o in (nd['rect'], nd['label'], nd['arrow']):
                o.fade_out(dur * 0.6)
            nd['label'].shift(0, -80, dur * 0.6)
        self._relayout(dur)
        return nd['value']

    def pointer(self, name, i=0, color='yellow', side='above', appear=True):
        nodes = self.nodes
        x = self._sx(i, len(nodes))
        y = self.y - self.h / 2 - 6 if side == 'above' else self.y + self.h / 2 + 6
        p = _NPtr(self.s, name, x, y, color, side)
        if appear:
            p.appear()
        return p

    def node_x(self, i):
        return self._sx(i, len(self.nodes))

    def mark(self, i, color='yellow'):
        self.nodes[i]['rect'].recolor(fill=color, stroke=color, dur=0.3, fill_opacity=0.5)
        return self

    def unmark(self, i):
        self.nodes[i]['rect'].recolor(fill=self.color, stroke=self.color, dur=0.3, fill_opacity=0.16)
        return self

    def flash(self, i, color='yellow'):
        self.nodes[i]['rect'].flash(color)
        return self


class _TN:
    """a tree node (see TreeViz)"""
    def __init__(self, label, parent):
        self.label, self.parent, self.kids = str(label), parent, []
        self.left = self.right = None
        self.shape = self.text = self.edge = self.badge = None
        self.x = self.y = 0.0
        self.w = self.h = 0.0
        self.value = label


class TreeViz(_Layout):
    """a tree that re-balances its layout as nodes are added:
        t = s.tree(region=(640, 40, 1250, 600));  r = t.add('root');  c = t.add('child', parent=r)
        t.mark(c, 'green');  t.badge(c, '-> 5');  t.flash(c)
    layout='tidy' (parents centred over children, default) or 'inorder' (binary trees, used by BST)."""
    def __init__(self, scene, region=None, shape='circle', color='blue', vgap=78, hgap=86, label_size=None, layout='tidy'):
        self.s = scene
        W, H = scene.size
        self.region = tuple(region or (W * 0.5, 40, W - 30, H - 60))
        self.shape, self.color, self.vgap, self.hgap, self.layout = shape, color, vgap, hgap, layout
        self.ls = label_size or max(13, scene.font_size * 0.6)
        self.roots, self.all = [], []

    def bbox(self):
        return self.region

    def _children(self, n):
        return [k for k in ((n.left, n.right) if self.layout == 'inorder' else n.kids) if k is not None]

    def add(self, label, parent=None, color=None, side=None, dur=0.5, value=None):
        s = self.s
        n = _TN(label, parent)
        n.value = label if value is None else value
        n.color = color or self.color
        tw = _text_w(n.label, self.ls)
        if self.shape == 'circle':
            n.w = n.h = max(2 * 22, tw + 18)
        else:
            n.w, n.h = max(54, tw + 22), 38
        if parent is None:
            self.roots.append(n)
        else:
            parent.kids.append(n)
            if self.layout == 'inorder':
                if side is None:
                    side = 'left' if parent.left is None and parent.right is not None else 'right' if parent.left is not None else 'left'
                if side == 'left':
                    parent.left = n
                else:
                    parent.right = n
        px, py = (parent.x, parent.y) if parent is not None else self._root_pos()
        n.x, n.y = px, py
        st = dict(fill=n.color, fill_opacity=0.18, stroke=n.color)
        if self.shape == 'circle':
            n.shape = s.ellipse(px, py, n.w, n.h, show=False, z=3, width=2.5, **st)
        else:
            n.shape = s.rect(px, py, n.w, n.h, radius=8, show=False, z=3, width=2.5, **st)
        n.text = s.label(n.label, px, py, size=self.ls, color='white', show=False, z=4)
        if parent is not None:
            n.edge = s.line(px, py, px, py, stroke='gray', width=2.5, show=False, z=1)
            n.edge.show()
        self.all.append(n)
        with s.together():
            n.shape.fade_in(dur)
            n.text.fade_in(dur)
            self.relayout(dur)
        return n

    def _root_pos(self):
        x0, y0, x1, y1 = self.region
        return ((x0 + x1) / 2, y0 + 30)

    def _layout(self):
        slot = [0]
        pos = {}

        def place(n, depth):
            kids = self._children(n)
            if self.layout == 'inorder':
                if n.left is not None:
                    place(n.left, depth + 1)
                pos[n] = [slot[0], depth]
                slot[0] += 1
                if n.right is not None:
                    place(n.right, depth + 1)
            elif not kids:
                pos[n] = [slot[0], depth]
                slot[0] += 1
            else:
                for k in kids:
                    place(k, depth + 1)
                pos[n] = [(pos[kids[0]][0] + pos[kids[-1]][0]) / 2.0, depth]
        for r in self.roots:
            place(r, 0)
        return pos, max(slot[0], 1), max([p[1] for p in pos.values()] + [0])

    def relayout(self, dur=0.5, ease='smooth'):
        if not self.roots:
            return self
        pos, nslots, maxd = self._layout()
        x0, y0, x1, y1 = self.region
        wmax = max(n.w for n in self.all)
        gap = min(self.hgap, (x1 - x0) / float(max(nslots, 1)))
        k = min(1.0, gap / (wmax + 12))
        vg = min(self.vgap, (y1 - y0 - 40) / float(max(maxd, 1))) if maxd else self.vgap
        total = (nslots - 1) * gap
        cx = (x0 + x1) / 2.0
        for n in self.all:
            if n not in pos:
                continue
            sx, d = pos[n]
            tx, ty = cx - total / 2.0 + sx * gap, y0 + 28 + d * vg
            n.x, n.y, n.k = tx, ty, k
        with self.s.together():
            for n in self.all:
                if n not in pos:
                    continue
                n.shape.move_to(n.x, n.y, dur, ease)
                n.text.move_to(n.x, n.y, dur, ease)
                n.shape.scale_to(k, dur, ease)
                n.text.scale_to(k, dur, ease)
                if n.badge is not None:
                    n.badge.move_to(n.x, n.y + n.h * k / 2 + 13 * k + 4, dur, ease)
                if n.edge is not None and n.parent is not None:
                    p = n.parent
                    a, b = _trim((p.x, p.y), (n.x, n.y), p.h * k / 2, n.h * k / 2)
                    _aim_line(n.edge, a[0], a[1], b[0], b[1], dur, ease)
        return self

    def mark(self, n, color='yellow', dur=0.3):
        n.shape.recolor(fill=color, stroke=color, dur=dur, fill_opacity=0.5)
        return self

    def unmark(self, n, dur=0.3):
        n.shape.recolor(fill=n.color, stroke=n.color, dur=dur, fill_opacity=0.18)
        return self

    def flash(self, n, color='yellow', dur=0.5):
        n.shape.flash(color, dur)
        return self

    def set_label(self, n, text, how='fade'):
        n.label = str(text)
        n.text.set_text(text, how)
        return self

    def badge(self, n, text, color='green', dur=0.3):
        """a small note under a node (e.g. a return value)"""
        k = getattr(n, 'k', 1.0)
        if n.badge is None:
            n.badge = self.s.label(str(text), n.x, n.y + n.h * k / 2 + 13 * k + 4, size=self.ls * 0.9, color=color, show=False, z=4)
            n.badge.scale_to(k, 0.0)
            n.badge.fade_in(dur)
        else:
            n.badge.set_text(str(text), 'cut')
            n.badge.recolor(fill=color, dur=dur)
        return self

    def edge_flash(self, n, color='yellow', dur=0.5):
        if n.edge is not None:
            n.edge.flash(color, dur)
        return self


class BST(TreeViz):
    """a binary search tree that inserts with a visible search:
        t = s.bst(region=(...));  for v in (8, 3, 10, 1, 6): t.insert(v)
        t.find(6);  t.traverse('inorder')   # visits nodes in order and prints the values"""
    def __init__(self, scene, region=None, **kw):
        kw.setdefault('layout', 'inorder')
        TreeViz.__init__(self, scene, region, **kw)
        self.root = None
        self.out = None

    def insert(self, v, step=0.45):
        if self.root is None:
            self.root = self.add(v, value=v)
            return self.root
        cur = self.root
        while True:
            self.flash(cur, 'yellow', step)
            self.s.wait(step * 0.5)
            side = 'left' if v < cur.value else 'right'
            nxt = cur.left if side == 'left' else cur.right
            if nxt is None:
                return self.add(v, parent=cur, side=side, value=v)
            cur = nxt

    def find(self, v, step=0.5, color='green'):
        cur = self.root
        while cur is not None:
            if cur.value == v:
                self.mark(cur, color)
                return cur
            self.flash(cur, 'yellow', step)
            self.s.wait(step * 0.5)
            cur = cur.left if v < cur.value else cur.right
        return None

    def traverse(self, order='inorder', color='orange', step=0.5, show_values=True):
        seq = []

        def walk(n):
            if n is None:
                return
            if order == 'preorder':
                seq.append(n)
            walk(n.left)
            if order == 'inorder':
                seq.append(n)
            walk(n.right)
            if order == 'postorder':
                seq.append(n)
        walk(self.root)
        x0, y0, x1, y1 = self.region
        if show_values and self.out is None:
            self.out = self.s.label('', (x0 + x1) / 2, y1 + 10, size=self.ls * 1.2, color=color, show=True, z=4)
        vals = []
        for n in seq:
            self.mark(n, color, step * 0.5)
            vals.append(str(n.value))
            if show_values:
                self.out.set_text(order + ': ' + ' '.join(vals), 'cut')
            self.s.wait(step)
        return [n.value for n in seq]


class Graph(_Layout):
    """a graph with traversal helpers:
        g = s.graph(['A', 'B', 'C', 'D'], [('A', 'B'), ('A', 'C'), ('B', 'D')], center=(900, 330), radius=170)   # nodes on a circle
        g = s.graph({'A': (800, 200), ...}, edges, directed=True, weights=True)                                # your own positions
        g.appear();  g.visit('A');  g.bfs('A');  g.dfs('A');  g.mark_edge('A', 'B');  g.badge('A', '0')"""
    def __init__(self, scene, nodes, edges, center=None, radius=170, directed=False, weights=False, color='blue', r=24):
        self.s, self.directed, self.color, self.r = scene, directed, color, r
        W, H = scene.size
        cx, cy = center or (W * 0.72, H * 0.45)
        if isinstance(nodes, dict):
            pos = {k: (float(v[0]), float(v[1])) for k, v in nodes.items()}
        else:
            nodes = list(nodes)
            pos = {n: (cx + radius * _math.cos(-_math.pi / 2 + 2 * _math.pi * i / len(nodes)),
                       cy + radius * _math.sin(-_math.pi / 2 + 2 * _math.pi * i / len(nodes))) for i, n in enumerate(nodes)}
        self.pos = pos
        self.adj = {n: [] for n in pos}
        ls = max(14, scene.font_size * 0.65)
        self.shapes, self.texts, self.edges, self.edge_labels, self.badges = {}, {}, {}, {}, {}
        for e in edges:
            a, b = e[0], e[1]
            w = e[2] if len(e) > 2 else None
            self.adj[a].append(b)
            if not directed:
                self.adj[b].append(a)
            p, q = _trim(pos[a], pos[b], r + 2, r + 4 if directed else r + 2)
            f = scene.arrow if directed else scene.line
            self.edges[(a, b)] = f(p[0], p[1], q[0], q[1], stroke='gray', width=2.5, show=False, z=1, **({'head': 11} if directed else {}))
            if w is not None and weights:
                mx, my = (pos[a][0] + pos[b][0]) / 2, (pos[a][1] + pos[b][1]) / 2
                self.edge_labels[(a, b)] = scene.label(str(w), mx, my - 12, size=ls * 0.85, color='gray', show=False, z=2)
        for n, (x, y) in pos.items():
            self.shapes[n] = scene.circle(x, y, r, fill=color, fill_opacity=0.18, stroke=color, width=2.5, show=False, z=3)
            self.texts[n] = scene.label(str(n), x, y, size=ls, color='white', show=False, z=4)
        self.ls = ls

    def bbox(self):
        xs = [p[0] for p in self.pos.values()]
        ys = [p[1] for p in self.pos.values()]
        return (min(xs) - self.r, min(ys) - self.r, max(xs) + self.r, max(ys) + self.r)

    def _everything(self):
        return (list(self.edges.values()) + list(self.edge_labels.values()) + list(self.shapes.values())
                + list(self.texts.values()) + list(self.badges.values()))

    def shift(self, dx=0, dy=0, dur=0.6, ease='smooth'):
        for n in self.pos:
            self.pos[n] = (self.pos[n][0] + dx, self.pos[n][1] + dy)
        return Group(self.s, self._everything()).shift(dx, dy, dur, ease)

    def appear(self, dur=0.6):
        with self.s.together():
            for e in self.edges.values():
                e.create(dur)
            for e in self.edge_labels.values():
                e.fade_in(dur)
            for n in self.shapes:
                self.shapes[n].pop(dur)
                self.texts[n].fade_in(dur)
        return self

    def mark(self, n, color='yellow', dur=0.3):
        self.shapes[n].recolor(fill=color, stroke=color, dur=dur, fill_opacity=0.5)
        return self

    def unmark(self, n=None, dur=0.3):
        """reset one node's colour, or (no argument) every node and edge"""
        with self.s.together():
            for k in ([n] if n is not None else list(self.shapes)):
                self.shapes[k].recolor(fill=self.color, stroke=self.color, dur=dur, fill_opacity=0.18)
            if n is None:
                for e in self.edges.values():
                    e.recolor(stroke='gray', dur=dur, width=2.5)
        return self

    def visit(self, n, color='yellow', dur=0.4):
        """flash a node, then leave it coloured"""
        with self.s.together():
            self.shapes[n].pulse(1.25, dur)
            self.shapes[n].recolor(fill=color, stroke=color, dur=dur, fill_opacity=0.5)
        return self

    def _edge(self, a, b):
        if (a, b) in self.edges:
            return self.edges[(a, b)]
        return self.edges.get((b, a))

    def mark_edge(self, a, b, color='yellow', dur=0.4):
        e = self._edge(a, b)
        if e is not None:
            e.recolor(stroke=color, dur=dur, width=4.5)
        return self

    def badge(self, n, text, color='green'):
        x, y = self.pos[n]
        if n in self.badges:
            self.badges[n].set_text(str(text), 'cut')
        else:
            self.badges[n] = self.s.label(str(text), x, y + self.r + 16, size=self.ls * 0.85, color=color, show=False, z=4)
            self.badges[n].fade_in(0.3)
        return self

    def bfs(self, start, color='cyan', step=0.55, edge_color='cyan'):
        """animate breadth-first search; returns the visiting order"""
        seen, order, q = {start}, [], [start]
        self.visit(start, color)
        while q:
            u = q.pop(0)
            order.append(u)
            for v in self.adj[u]:
                if v not in seen:
                    seen.add(v)
                    q.append(v)
                    self.mark_edge(u, v, edge_color)
                    self.visit(v, color)
                    self.s.wait(step * 0.4)
        return order

    def dfs(self, start, color='orange', step=0.55, edge_color='orange'):
        """animate depth-first search; returns the visiting order"""
        seen, order = set(), []

        def go(u, frm):
            seen.add(u)
            order.append(u)
            if frm is not None:
                self.mark_edge(frm, u, edge_color)
            self.visit(u, color)
            self.s.wait(step * 0.4)
            for v in self.adj[u]:
                if v not in seen:
                    go(v, u)
        go(start, None)
        return order


def _stack(self, x, y, **kw):
    """a vertical stack (see Stack); x, y = centre of the bottom"""
    return Stack(self, x, y, **kw)


def _queue(self, x, y, **kw):
    """a horizontal queue (see Queue)"""
    return Queue(self, x, y, **kw)


def _linked_list(self, values, x, y, **kw):
    """a singly linked list (see LinkedList)"""
    return LinkedList(self, values, x, y, **kw)


def _tree(self, region=None, **kw):
    """a tree you add nodes to (see TreeViz)"""
    return TreeViz(self, region, **kw)


def _bst(self, region=None, **kw):
    """a binary search tree with visible insert / find / traverse (see BST)"""
    return BST(self, region, **kw)


def _graph(self, nodes, edges, **kw):
    """a graph with bfs / dfs animation (see Graph)"""
    return Graph(self, nodes, edges, **kw)


_StageMixin.stack = _stack
_StageMixin.queue = _queue
_StageMixin.linked_list = _linked_list
_StageMixin.tree = _tree
_StageMixin.bst = _bst
_StageMixin.graph = _graph


def _trace_tree(self, ev, printed, err, region, st, nlines, show_output):
    """call-tree flavour of trace(): one node per call, return values flow back under the nodes"""
    tree = TreeViz(self, region, shape='box', layout='tidy', vgap=76, hgap=96)
    nodes = {}
    funcs = {}
    for e in ev:
        if e['ev'] == 'call':
            funcs[e['fid']] = e['func']
    mod = [f for f, n in funcs.items() if n == '<module>']
    d_fast = min(0.45, st * 0.9)
    for e in ev:
        t0 = self._t
        fid = e['fid']
        with self.together():
            ln = min(max(e['line'], 1), nlines)
            colr = {'call': 'purple', 'return': 'green'}.get(e['ev'], 'cyan')
            self.highlight(lines=ln, color=colr, dur=0.12, hold=st * 0.6)
            if e['ev'] == 'call' and e['func'] != '<module>':
                vals = ', '.join(_tr_txt(e['vars'][a], 8) for a in e.get('args', []) if a in e['vars'])
                par = nodes.get(e.get('parent'))
                nodes[fid] = tree.add('%s(%s)' % (e['func'], vals), parent=par, color='blue', dur=d_fast)
                tree.mark(nodes[fid], 'purple', d_fast)
            elif e['ev'] == 'line' and fid in nodes:
                tree.flash(nodes[fid], 'cyan', d_fast)
            elif e['ev'] == 'return' and fid in nodes:
                n = nodes[fid]
                tree.unmark(n)
                tree.mark(n, 'green', d_fast)
                if e.get('ret') and e['ret'][1] != 'None':
                    tree.badge(n, '\u2192 ' + _tr_txt(e['ret'], 12), 'green')
                if n.edge is not None:
                    tree.edge_flash(n, 'green', d_fast)
        spent = self._t - t0
        if st > spent:
            self.wait(st - spent)
    self.wait(0.6)
    text = printed + (('\n' if printed and not printed.endswith('\n') else '') + err if err else '')
    if show_output and text.strip():
        self.output('$ run\n' + text.rstrip('\n') + '\n')
    return self


# ===================================================================================================
# Narration: s.narrate("text") speaks while the scene runs (preview plays it, export muxes it into the mp4)
import hashlib as _hl, shutil as _sh, wave as _wave, array as _arr, sys as _sys, tempfile as _tf
_VOICE = dict(engine=None, voice=None, rate=170, cmd=None)
_SR = 24000


def set_voice(engine=None, voice=None, rate=None, cmd=None):
    """A.set_voice('espeak', voice='en-us', rate=160)   engines: espeak, flite, pico, piper, say, sapi, or cmd='mytts {text} {out}'
    cmd placeholders: {text} (quoted text), {textfile}, {out} (wav path). Env BASIX_TTS does the same."""
    if engine is not None: _VOICE['engine'] = engine
    if voice is not None: _VOICE['voice'] = voice
    if rate is not None: _VOICE['rate'] = rate
    if cmd is not None: _VOICE['cmd'] = cmd


def _tts_dir():
    d = os.path.join(os.path.expanduser('~'), '.basix', 'tts')
    os.makedirs(d, exist_ok=True)
    return d


def _ffmpeg():
    return os.environ.get('BASIX_FFMPEG') or _sh.which('ffmpeg')


def _read_wav(path):
    """-> list-like array('h') mono at _SR (pure python; ffmpeg converts exotic files first)"""
    p = path
    ff = _ffmpeg()
    tmp = None
    if ff:
        tmp = _tf.mktemp(suffix='.wav', dir=_tts_dir())
        r = subprocess.run([ff, '-y', '-loglevel', 'error', '-i', path, '-ac', '1', '-ar', str(_SR), '-sample_fmt', 's16', tmp], capture_output=True)
        if r.returncode == 0: p = tmp
    try:
        with _wave.open(p, 'rb') as w:
            n, ch, sw, fr = w.getnframes(), w.getnchannels(), w.getsampwidth(), w.getframerate()
            raw = w.readframes(n)
    finally:
        if tmp and os.path.exists(tmp): os.remove(tmp)
    if sw != 2: raise ValueError('need 16-bit wav')
    a = _arr.array('h'); a.frombytes(raw)
    if _sys.byteorder == 'big': a.byteswap()
    if ch > 1: a = _arr.array('h', [sum(a[i:i + ch]) // ch for i in range(0, len(a) - ch + 1, ch)])
    if fr != _SR and len(a):
        m = max(1, int(len(a) * _SR / fr))
        step = fr / _SR
        out = _arr.array('h', bytes(2 * m))
        for i in range(m):
            x = i * step; j = int(x); f = x - j
            b = a[j + 1] if j + 1 < len(a) else a[j]
            out[i] = int(a[j] * (1 - f) + b * f)
        a = out
    return a


def _synth(text, out):
    """try the configured / available speech engines; True when `out` holds a wav"""
    q = _VOICE['rate']; v = _VOICE['voice']
    cmd = _VOICE['cmd'] or os.environ.get('BASIX_TTS')
    tf = out + '.txt'
    with open(tf, 'w', encoding='utf-8') as f: f.write(text)
    def sh(argv, inp=None):
        try:
            r = subprocess.run(argv, input=inp, capture_output=True, timeout=120)
            return r.returncode == 0 and os.path.exists(out) and os.path.getsize(out) > 44
        except Exception:
            return False
    try:
        if cmd:
            import shlex
            line = cmd.replace('{textfile}', shlex.quote(tf)).replace('{text}', shlex.quote(text)).replace('{out}', shlex.quote(out))
            try:
                r = subprocess.run(line, shell=True, capture_output=True, timeout=120)
                return r.returncode == 0 and os.path.exists(out)
            except Exception:
                return False
        eng = _VOICE['engine']
        if eng in (None, 'espeak'):
            for b in ('espeak-ng', 'espeak'):
                if _sh.which(b):
                    argv = [b, '-s', str(q), '-w', out, '-f', tf]
                    if v: argv[1:1] = ['-v', v]
                    if sh(argv): return True
        if eng in (None, 'piper'):
            m = v if (v and eng == 'piper') else os.environ.get('BASIX_PIPER_MODEL')
            if m and _sh.which('piper') and sh(['piper', '--model', m, '--output_file', out], inp=text.encode('utf-8')): return True
        if eng in (None, 'flite') and _sh.which('flite'):
            argv = ['flite', '-f', tf, '-o', out]
            if v: argv[1:1] = ['-voice', v]
            if sh(argv): return True
        if eng in (None, 'pico') and _sh.which('pico2wave'):
            if sh(['pico2wave', '-l', v or 'en-US', '-w', out, text]): return True
        if eng in (None, 'say') and _sh.which('say'):
            aif = out + '.aiff'
            argv = ['say', '-o', aif, '-f', tf, '-r', str(q)]
            if v: argv[1:1] = ['-v', v]
            try:
                if subprocess.run(argv, capture_output=True, timeout=120).returncode == 0 and _ffmpeg():
                    ok = subprocess.run([_ffmpeg(), '-y', '-loglevel', 'error', '-i', aif, out], capture_output=True).returncode == 0
                    return ok and os.path.exists(out)
            finally:
                if os.path.exists(aif): os.remove(aif)
        if eng in (None, 'sapi') and _sys.platform == 'win32':
            ps = ("Add-Type -AssemblyName System.Speech; $s=New-Object System.Speech.Synthesis.SpeechSynthesizer;"
                  "$s.Rate=%d; $s.SetOutputToWaveFile('%s'); $s.Speak([IO.File]::ReadAllText('%s')); $s.Dispose()"
                  % (max(-10, min(10, (q - 170) // 12)), out.replace("'", "''"), tf.replace("'", "''")))
            if sh(['powershell', '-NoProfile', '-Command', ps]): return True
    finally:
        if os.path.exists(tf): os.remove(tf)
    return False


def _speech(text):
    """-> (array of samples or None, seconds)  cached on disk by text+voice"""
    key = _hl.sha1(('%s|%s|%s|%s|%s' % (text, _VOICE['engine'], _VOICE['voice'], _VOICE['rate'], _VOICE['cmd'] or os.environ.get('BASIX_TTS'))).encode()).hexdigest()[:16]
    out = os.path.join(_tts_dir(), key + '.wav')
    if not os.path.exists(out):
        if not _synth(text, out):
            if os.path.exists(out): os.remove(out)
            if not _VOICE.get('warned'):
                _VOICE['warned'] = True
                hint = ('Windows: built in (SAPI) - check that PowerShell works' if _sys.platform == 'win32' else
                        'Termux: pkg install espeak ffmpeg' if os.environ.get('TERMUX_VERSION') or 'com.termux' in os.environ.get('PREFIX', '') else
                        'macOS: built in (say)' if _sys.platform == 'darwin' else
                        'Ubuntu/Debian: sudo apt install espeak-ng ffmpeg')
                print('narrate: no speech engine found, captions only. Install one -> ' + hint +
                      '   (or A.set_voice(cmd="mytts {text} {out}"), env BASIX_TTS)')
            return None, len(text) / 15.0 + 0.3
    try:
        a = _read_wav(out)
        return a, len(a) / float(_SR)
    except Exception:
        return None, len(text) / 15.0 + 0.3


def _caption_hl(self, text, d, dur=0.3, size=None, y=None, color='white', lit='yellow', dim='#6b7280'):
    """Subtitle whose words light up one by one while they are spoken (karaoke style): used by narrate().
    Words are timed by their length (plus a short pause after , and a longer one after . ! ?) across the spoken duration;
    already-read words turn white, the current word is yellow, words still to come are dim.  Long text wraps."""
    W, H = self.size
    size = size or self.font_size * 0.85
    cw = size * 0.602
    maxc = max(12, int((W - 110) / cw))
    lines, words = [], []                                   # words: (line, col, text)
    for para in str(text).split('\n'):
        cur, col = [], 0
        row = len(lines)
        for w in para.split():
            if cur and col + 1 + len(w) > maxc:
                lines.append(' '.join(cur)); cur, col = [], 0; row = len(lines)
            if cur:
                col += 1
            words.append((row, col, w)); cur.append(w); col += len(w)
        lines.append(' '.join(cur))
    if not words:
        return None
    lw = max(len(l) for l in lines) * cw
    h = len(lines) * size * 1.3 + 22
    y = (H - h / 2 - 28) if y is None else y
    bg = self.rect(W / 2, y, min(lw + 48, W - 40), h, fill=0x0B0D12, fill_opacity=0.78, stroke=None, radius=12, space='screen', z=20, show=False)
    x0 = W / 2 - lw / 2
    top = y - h / 2 + 11 + size * 0.65
    t0 = self._t
    objs = [bg]
    base = [self.label(w, x0 + col * cw, top + row * size * 1.3, size=size, color=dim, align='left', space='screen', z=21, show=False)
            for row, col, w in words]
    wt = []
    for _, _, w in words:
        wt.append(len(w) + (3 if w[-1:] in ',;:' else 0) + (7 if w[-1:] in '.!?' else 0) + 1.0)
    span = max(0.3, d - 0.35)
    k = span / sum(wt)
    ts, acc = [], 0.15
    for q in wt:
        ts.append(t0 + acc); acc += q * k
    ts.append(t0 + acc)
    hold = max(0.2, d - 0.6)
    for o in [bg] + base:
        o._on()
        o.p0[_OPA] = o.cur[_OPA] = 0.0
        o._tw(_OPA, 1.0, dur, t0=t0)
        o._tw(_OPA, 0.0, dur, t0=t0 + dur + hold)
        o.t_off = t0 + 2 * dur + hold
        objs.append(o) if o is not bg else None
    for i, (row, col, w) in enumerate(words):
        wx = x0 + col * cw
        wy = top + row * size * 1.3
        for colr, last in ((color, True), (lit, False)):
            o = self.label(w, wx, wy, size=size, color=colr, align='left', space='screen', z=22 if last else 23, show=False)
            o._on()
            o.p0[_OPA] = o.cur[_OPA] = 0.0
            o._tw(_OPA, 1.0, 0.08, t0=ts[i])
            if not last:
                o._tw(_OPA, 0.0, 0.12, t0=ts[i + 1])
                o.t_off = t0 + 2 * dur + hold
            else:
                o._tw(_OPA, 0.0, dur, t0=t0 + dur + hold)
                o.t_off = t0 + 2 * dur + hold
            objs.append(o)
    return Group(self, objs)


def _narrate(self, text, caption=True, wait=True, voice=None, speed=1.0, pad=0.25, highlight=True):
    """s.narrate('First we look at the middle element')
    Speaks the text starting now. wait=True (default) pauses the scene until the sentence is finished;
    wait=False lets the animation run while talking. caption=False hides the subtitle.
    highlight=True (default) lights the words up one by one as they are spoken (timed by word length, not by the
    audio itself); highlight=False shows the plain subtitle.
    Without a speech engine the subtitles still appear with an estimated reading time (see README)."""
    if voice is not None:
        old = _VOICE['voice']; _VOICE['voice'] = voice
    try:
        a, d = _speech(str(text))
    finally:
        if voice is not None: _VOICE['voice'] = old
    if a is not None and speed and speed != 1.0:
        a = _arr.array('h', [a[min(len(a) - 1, int(i * speed))] for i in range(int(len(a) / speed))])
        d = len(a) / float(_SR)
    elif speed and speed != 1.0:
        d = d / speed
    cues = self.__dict__.setdefault('_cues', [])
    cues.append((self._t, a, d, str(text)))
    if caption:
        hold = max(0.2, d - 0.6)
        if highlight and not any(ord(ch) > 0x58F for ch in str(text)):
            _caption_hl(self, text, d)
        else:
            _caption(self, text, hold=hold, wait=False)
    if wait and self._par is None:
        self.wait(d + pad)
    self._cue_end = max(getattr(self, '_cue_end', 0.0), self._t + (0 if wait else d))
    return self


def _mix(self):
    """mix all cues into one wav; -> path or None"""
    cues = [c for c in getattr(self, '_cues', []) if c[1] is not None]
    if not cues: return None
    end = max(c[0] + c[2] for c in cues)
    n = int((end + 0.2) * _SR)
    acc = [0] * n
    for t, a, d, _ in cues:
        o = int(t * _SR)
        for i, v in enumerate(a):
            if o + i < n: acc[o + i] += v
    pcm = _arr.array('h', [max(-32768, min(32767, v)) for v in acc])
    if _sys.byteorder == 'big': pcm.byteswap()
    h = _hl.sha1(pcm.tobytes()).hexdigest()[:16]
    p = os.path.join(_tts_dir(), 'mix-%s.wav' % h)
    with _wave.open(p, 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(_SR); w.writeframes(pcm.tobytes())
    return p


_StageMixin.narrate = _narrate
_StageMixin.voice = staticmethod(set_voice)

_spec_orig = Scene._spec


def _spec_audio(self):
    d = _spec_orig(self)
    p = _mix(self)
    d['audio'] = p or ''
    d['duration'] = max(d.get('duration', 0), getattr(self, '_cue_end', 0))
    return d


Scene._spec = _spec_audio


# ===================================================================================================
# Presenter mode: s.pause() stops the preview until a key is pressed (exports ignore pauses)
def _pause(self):
    """s.pause()   in the preview, playback stops here until Space / Enter / Right / click.
    Use it to talk over a slide yourself; mp4/gif exports play straight through."""
    if self._par is None:
        self.__dict__.setdefault('_pauses', []).append(float(self._t))
    return self


_StageMixin.pause = _pause
_spec_prev_pause = Scene._spec


def _spec_pauses(self):
    d = _spec_prev_pause(self)
    d['pauses'] = sorted(set(round(p, 4) for p in getattr(self, '_pauses', []) if p > 0))
    return d


Scene._spec = _spec_pauses


# ===================================================================================================
# Format presets and watermark:  A.Scene(preset='vertical', watermark='@basit')
PRESETS = {                       # name: (size, font_size, margin)
    'hd': ((1280, 720), 28, (64, 48)), 'wide': ((1920, 1080), 38, (96, 72)), '4k': ((3840, 2160), 76, (192, 144)),
    'vertical': ((1080, 1920), 40, (56, 140)), '9:16': ((1080, 1920), 40, (56, 140)), 'shorts': ((1080, 1920), 40, (56, 140)),
    'reels': ((1080, 1920), 40, (56, 140)), 'tiktok': ((1080, 1920), 40, (56, 140)),
    'square': ((1080, 1080), 38, (56, 90)), '1:1': ((1080, 1080), 38, (56, 90)), 'portrait': ((1080, 1350), 38, (56, 110)), '4:5': ((1080, 1350), 38, (56, 110)),
}
_scene_init = Scene.__init__


def _init_preset(self, *a, preset=None, watermark=None, watermark_pos='bottom-right', watermark_opacity=0.55, **kw):
    """preset: 'hd', 'wide' (1920x1080), '4k', 'vertical' / '9:16' / 'shorts' / 'reels' (1080x1920), 'square', 'portrait' (4:5).
    An explicit size= / font_size= / margin= still wins.
    watermark: text shown in a corner for the whole video; watermark_pos: 'bottom-right' 'bottom-left' 'top-right' 'top-left' 'bottom' 'top'."""
    if os.environ.get('BASIX_TEST'):                          # regression runs: half size, few frames per second
        if 'size' in kw: kw['size'] = (int(kw['size'][0]) // 2, int(kw['size'][1]) // 2)
        kw['fps'] = min(int(kw.get('fps', 30)), 6)
    if preset is not None:
        p = PRESETS.get(str(preset).lower())
        if p is None:
            raise ValueError('unknown preset %r (%s)' % (preset, ', '.join(sorted(PRESETS))))
        if len(a) < 2: kw.setdefault('size', p[0] if not os.environ.get('BASIX_TEST') else (p[0][0] // 2, p[0][1] // 2))
        kw.setdefault('font_size', p[1]); kw.setdefault('margin', p[2])
    _scene_init(self, *a, **kw)
    self.preset = preset
    if watermark:
        self.add_watermark(watermark, watermark_pos, watermark_opacity)


def _add_watermark(self, text, pos='bottom-right', opacity=0.55, size=None, color='white'):
    """s.add_watermark('@basit')  -> text pinned to a corner for the whole animation"""
    W, H = self.size
    size = size or max(14, min(W, H) * 0.024)
    mx = size * 1.4
    my = size * (3.4 if str(pos).startswith('bottom') else 1.6)       # keep clear of the subtitle bar's edge
    vert, _, horiz = str(pos).partition('-')
    x, al = {'right': (W - mx, 'right'), 'left': (mx, 'left'), '': (W / 2, 'center')}[horiz]
    y = H - my + size * 0.9 if vert == 'bottom' else my
    o = self.label(text, x, y, size=size, color=color, align=al, opacity=opacity, space='screen', z=30)
    o.t_on = 0.0
    return o


Scene.__init__ = _init_preset
Scene.add_watermark = _add_watermark


# ===================================================================================================
# Diff animation: old code morphs into new code
import difflib as _dl


def git_show(path, rev='HEAD', cwd=None):
    """text of `path` at git revision `rev` (e.g. 'HEAD~1', 'main') -> A.Scene(text=A.git_show('a.py', 'HEAD~1'), name='a.py')"""
    cwd = cwd or (os.path.dirname(os.path.abspath(path)) or '.')
    r = subprocess.run(['git', 'show', '%s:./%s' % (rev, os.path.basename(path))], cwd=cwd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError('git show failed: ' + (r.stderr.strip() or 'unknown error'))
    return r.stdout


def _cur_lines(self):
    return [self.raw[u] for u in self.order]


def _diff(self, new, step=0.5, how='auto', color=True, cps=40, hold=1.0):
    """s.diff('new_version.py')  or  s.diff(new_text)
    Turns the code currently on screen into `new`: removed lines flash red and fade, new lines are typed (or cross-faded
    when they only changed a little) and flash green. Show the old code first (s.show() / s.type()).
    how: 'auto' (type new lines, cross-fade edited ones), 'type' or 'fade' to force one. step: pause between changes."""
    if isinstance(new, str) and '\n' not in new and os.path.exists(new):
        with open(new, encoding='utf-8', errors='replace') as f:
            new = f.read()
    elif isinstance(new, str) and '\n' not in new and os.path.exists(os.path.join(_script_dir[0], new)):
        with open(os.path.join(_script_dir[0], new), encoding='utf-8', errors='replace') as f:
            new = f.read()
    nl = new.split('\n') if isinstance(new, str) else list(new)
    if nl and nl[-1] == '' and isinstance(new, str):
        nl.pop()
    nl = [l.rstrip('\r') for l in nl]
    old = _cur_lines(self)
    ops = _dl.SequenceMatcher(None, old, nl, autojunk=False).get_opcodes()
    k = 0                                                   # logical index (0-based) in the evolving document
    def flash(a, b, col):
        if color and b > a:
            self.highlight(lines=(a + 1, b), color=col, dur=0.2, hold=max(0.4, step * 1.6))
    def gap():
        self.wait(step)
    changed = 0
    for tag, i1, i2, j1, j2 in ops:
        n, m = i2 - i1, j2 - j1
        if tag == 'equal':
            k += n
            continue
        changed += 1
        if tag == 'replace' and n == m:
            for d in range(n):
                sim = _dl.SequenceMatcher(None, old[i1 + d], nl[j1 + d]).ratio()
                mode = how if how != 'auto' else ('fade' if sim >= 0.55 else 'type')
                self.replace(k + d + 1, nl[j1 + d] or ' ', how=mode, cps=cps, dur=0.5)
            flash(k, k + n, 'green')
            k += n
            gap()
            continue
        if n:                                               # removed lines
            flash(k, k + n, 'red')
            self.wait(min(0.7, step * 1.2))
            self.delete((k + 1, k + n))
        if m:                                               # added lines
            self.insert(k, nl[j1:j2], how='fade' if how == 'fade' else 'type', cps=cps)
            flash(k, k + m, 'green')
            k += m
        gap()
    if changed:
        self.wait(hold)
    return self


def _git_diff(self, path, **kw):
    """s.git_diff('main.py')  morph the code on screen into the file on disk (same as s.diff(path)).
    Typical: s = A.Scene(text=A.git_show('main.py', 'HEAD~1'), name='main.py'); s.show(); s.git_diff('main.py')"""
    return _diff(self, path, **kw)


Scene.diff = _diff
Scene.git_diff = _git_diff


# ===================================================================================================
# Data-flow arrows: where does this variable come from?  s.flow('t')
import ast as _ast


class _FlowScan(_ast.NodeVisitor):
    """collects (name, def_pos, use_pos) edges; positions are (lineno, col_chars)"""
    def __init__(self, lines):
        self.lines = lines
        self.scopes = [dict()]
        self.edges = []

    def pos(self, node):
        ln = node.lineno
        src = self.lines[ln - 1] if ln - 1 < len(self.lines) else ''
        col = len(src.encode('utf-8')[:node.col_offset].decode('utf-8', 'ignore'))
        return (ln, col)

    def lookup(self, name):
        for sc in reversed(self.scopes):
            if name in sc:
                return sc[name]
        return None

    def use(self, name, p):
        d = self.lookup(name)
        if d is not None and d != p:
            self.edges.append((name, d, p))

    def define(self, name, p):
        self.scopes[-1][name] = p

    def visit_Name(self, n):
        p = self.pos(n)
        if isinstance(n.ctx, _ast.Load):
            self.use(n.id, p)
        else:
            self.define(n.id, p)

    def visit_Assign(self, n):
        self.visit(n.value)
        for t in n.targets: self.visit(t)

    def visit_AnnAssign(self, n):
        if n.value is not None: self.visit(n.value)
        self.visit(n.target)

    def visit_AugAssign(self, n):
        if isinstance(n.target, _ast.Name):
            p = self.pos(n.target)
            self.use(n.target.id, p)
            self.visit(n.value)
            self.define(n.target.id, p)
        else:
            self.generic_visit(n)

    def visit_For(self, n):
        self.visit(n.iter); self.visit(n.target)
        for b in n.body + n.orelse: self.visit(b)

    visit_AsyncFor = visit_For

    def _comp(self, n):
        self.scopes.append(dict(self.scopes[-1]))
        for g in n.generators:
            self.visit(g.iter); self.visit(g.target)
            for c in g.ifs: self.visit(c)
        for f in ('key', 'value', 'elt'):
            if hasattr(n, f): self.visit(getattr(n, f))
        self.scopes.pop()

    visit_ListComp = visit_SetComp = visit_GeneratorExp = visit_DictComp = _comp

    def _func(self, n):
        for d in n.decorator_list: self.visit(d)
        a = n.args
        for d in a.defaults + [x for x in a.kw_defaults if x is not None]: self.visit(d)
        self.scopes.append({})
        for arg in a.posonlyargs + a.args + a.kwonlyargs + ([a.vararg] if a.vararg else []) + ([a.kwarg] if a.kwarg else []):
            self.define(arg.arg, self.pos(arg))
        for b in n.body: self.visit(b)
        self.scopes.pop()

    visit_FunctionDef = visit_AsyncFunctionDef = _func

    def visit_Lambda(self, n):
        self.scopes.append({})
        for arg in n.args.args: self.define(arg.arg, self.pos(arg))
        self.visit(n.body)
        self.scopes.pop()

    def visit_ClassDef(self, n):
        for b in n.bases: self.visit(b)
        self.scopes.append({})
        for b in n.body: self.visit(b)
        self.scopes.pop()


def _flow_edges(lines):
    tree = _ast.parse('\n'.join(lines))
    sc = _FlowScan(lines)
    sc.visit(tree)
    return sc.edges


def _flow(self, names=None, lines=None, dur=0.6, step=0.2, hold=1.2, clear=True, color=None, width=2.5, first_only=False):
    """s.flow('total')      arrows from where a variable is assigned to where it is used (python code)
    names: a name or list of names (default: every variable).  lines=(a, b): only uses in these lines.
    dur: seconds per arrow, step: pause between arrows, hold: how long they stay, clear=False keeps them.
    color: one colour, or None to give every variable its own.  Returns a Group (fade_out() it later if clear=False)."""
    cur = _cur_lines(self)
    try:
        edges = _flow_edges(cur)
    except SyntaxError as e:
        raise ValueError('flow needs valid Python code on screen (%s)' % e)
    if isinstance(names, str): names = [names]
    if names: edges = [e for e in edges if e[0] in names]
    if lines is not None:
        a, b = (lines, lines) if isinstance(lines, int) else lines
        edges = [e for e in edges if a <= e[2][0] <= b]
    if first_only:
        seen, keep = set(), []
        for e in edges:
            if (e[0], e[1]) not in seen: seen.add((e[0], e[1])); keep.append(e)
        edges = keep
    edges.sort(key=lambda e: (e[2], e[1]))
    pal = ['cyan', 'yellow', 'green', 'orange', 'purple', 'pink', 'blue', 'red']
    cmap = {}
    made = []
    tab = self.tab

    def xcol(ln, col):
        return len(cur[ln - 1][:col].expandtabs(tab))

    def row(ln):
        u = self.order[min(len(self.order) - 1, ln - 1)]
        return self._slot.get(u, float(ln - 1)) + 0.5

    for name, d, u in edges:
        col = color or cmap.setdefault(name, pal[len(cmap) % len(pal)])
        x0 = xcol(*d) + len(name) / 2.0 + 0.0; y0 = row(d[0])
        x1 = xcol(*u) + len(name) / 2.0 + 0.0; y1 = row(u[0])
        if d[0] == u[0]:                                   # same line: arc above the text
            sy0, sy1 = y0 - 0.42, y1 - 0.42
        elif u[0] > d[0]:
            sy0, sy1 = y0 + 0.42, y1 - 0.42
        else:
            sy0, sy1 = y0 - 0.42, y1 + 0.42
        dx, dy = x1 - x0, sy1 - sy0
        L = max(_math.hypot(dx, dy), 1e-6)
        nx, ny = -dy / L, dx / L
        if d[0] == u[0]:
            if ny > 0: nx, ny = -nx, -ny
        elif nx < 0 or (abs(nx) < 1e-6 and ny < 0):
            nx, ny = -nx, -ny
        bulge = min(3.0, 0.5 + 0.18 * L) if d[0] != u[0] or L > 0 else 0.8
        cx, cy = (x0 + x1) / 2 + nx * bulge, (sy0 + sy1) / 2 + ny * bulge
        pts = []
        for i in range(25):
            t = i / 24.0
            pts.append(((1 - t) ** 2 * x0 + 2 * (1 - t) * t * cx + t * t * x1, (1 - t) ** 2 * sy0 + 2 * (1 - t) * t * cy + t * t * sy1))
        body = self.polyline(pts, stroke=col, width=width, space='code', z=6, show=False)
        px, py = pts[-4]
        head = self.arrow(px, py, pts[-1][0], pts[-1][1], stroke=col, width=width, head=11, space='code', z=6, show=False)
        body.create(dur)
        head.fade_in(0.12)
        made += [body, head]
        if step: self.wait(step)
    g = Group(self, made)
    if clear and made:
        self.wait(hold)
        g.fade_out(0.4)
    return g


_StageMixin.flow = _flow


# ===================================================================================================
# Chapters: named markers on the preview timeline (click / [ ] / PageUp / PageDown to jump, hover for a tooltip)
def _chapter(self, name):
    """s.chapter('Binary search')   mark the current time as a chapter. In the player the timeline shows a tick,
    the current chapter name, a hover tooltip; [ and ] (or PageUp / PageDown) jump between chapters."""
    if self._par is None:
        self.__dict__.setdefault('_chapters', []).append((float(self._t), str(name)))
    return self


def _chapters_text(self):
    """YouTube-style chapter list ('0:00 Intro') - paste it into a video description"""
    ch = sorted(getattr(self, '_chapters', []))
    if ch and ch[0][0] > 0.01:
        ch.insert(0, (0.0, 'Intro'))
    return '\n'.join('%d:%02d %s' % (int(t) // 60, int(t) % 60, n) for t, n in ch)


def _chapter_clear(self, name, clear=False, dur=0.5):
    """s.chapter('Name', clear=True) also fades out everything on the stage first"""
    if clear:
        self.clear_stage(dur)
    return _chapter(self, name)


def _clear_stage(self, dur=0.5, keep=()):
    """fade out every object that is on the stage right now (titles/watermark pinned to the screen stay).
    keep=[obj_or_group, 'tagname', ...] leaves some alone.   Explainers (area_model, long_division, pythagoras, unit_circle, derive)
    do this for you unless you pass clear=False."""
    ks = set()
    for k in keep or ():
        if isinstance(k, str):                                  # keep=['title'] -> everything tagged 'title'
            ks.update(id(o) for o in self.objs if k in o.tags)
            continue
        for o in (getattr(k, 'items', None) or [k]):
            ks.add(id(o))
    live = [o for o in self.objs if o.t_on is not None and o.t_on <= self._t + 1e-9 and o.t_off == _INF
            and id(o) not in ks and getattr(o, 'space', 'world') != 'screen']
    if live:
        with self.together():
            for o in live:
                o.fade_out(dur)
    return self

# ---- tags: name groups of objects and act on them together ----------------------------------------
class _Tagging(object):
    def __init__(self, scene, names):
        self.s, self.names = scene, tuple(names)

    def __enter__(self):
        self.old = tuple(getattr(self.s, '_tagctx', ()))
        self.s._tagctx = self.old + self.names
        return self

    def __exit__(self, *a):
        self.s._tagctx = self.old
        return False


def _tagging(self, *names):
    """with s.tagging('intro'):  everything created inside the block (also by helpers like s.fourier) gets the tag(s)"""
    return _Tagging(self, names)


def _tag(self, name, *items):
    """s.tag('bars', a, b, group) tags those objects; returns the Group of everything now carrying the tag"""
    for k in items:
        for o in (k._all() if isinstance(k, Group) else [k]):
            o.tags.add(name)
    return _tagged(self, name, live=False)


def _untag(self, name, *items):
    """s.untag('bars') removes the tag from everything (or only from the given objects)"""
    objs = [o for k in items for o in (k._all() if isinstance(k, Group) else [k])] if items else self.objs
    for o in objs:
        o.tags.discard(name)
    return self


def _tagged(self, name, live=True):
    """s.tagged('bars') -> Group of the objects with that tag that are on the stage now (live=False: all of them).
    Use any Group method on it:  s.tagged('bars').fade_out()   s.tagged('bars').recolor('red')"""
    out = []
    for o in self.objs:
        if name in o.tags:
            if live and not (o.t_on is not None and o.t_on <= self._t + 1e-9 and o.t_off == _INF):
                continue
            out.append(o)
    return Group(self, out)


def _clear_tag(self, name, dur=0.5):
    """s.clear_tag('intro') fades out everything with that tag that is on the stage"""
    g = _tagged(self, name)
    if g.items:
        with self.together():
            for o in g.items:
                o.fade_out(dur)
    return self


def _tags_of(self):
    """s.tags() -> {tag: number of objects}"""
    d = {}
    for o in self.objs:
        for t in o.tags:
            d[t] = d.get(t, 0) + 1
    return d


_StageMixin.tagging = _tagging
_StageMixin.tag = _tag
_StageMixin.untag = _untag
_StageMixin.tagged = _tagged
_StageMixin.clear_tag = _clear_tag
_StageMixin.tags = _tags_of


_StageMixin.chapter = _chapter_clear
_StageMixin.clear_stage = _clear_stage
_StageMixin.wipe = _clear_stage
_StageMixin.chapters_text = _chapters_text
_spec_prev_ch = Scene._spec


def _spec_chapters(self):
    d = _spec_prev_ch(self)
    d['chapters'] = [(t, n) for t, n in sorted(getattr(self, '_chapters', []))][:64]
    return d


Scene._spec = _spec_chapters
_export_prev_ch = Scene.export


def _export_chapters(self, path):
    _export_prev_ch(self, path)
    txt = self.chapters_text()
    if txt:
        try:
            with open(os.path.splitext(path)[0] + '.chapters.txt', 'w', encoding='utf-8') as f:
                f.write(txt + '\n')
        except OSError:
            pass


Scene.export = _export_chapters


# ===================================================================================================
# Sorting visualiser: s.sort_viz('quick')  /  s.sort_viz(my_function)  /  s.sort_race(['bubble', 'quick', 'merge'])
# Any Python function that sorts a list *in place* works: it is run on a recording list, every comparison and every
# element move is captured, and the bars replay them.
import random as _random


class _SV:
    """an element of the recording list (compares like its value, remembers it was compared)"""
    __slots__ = ('v', 'id', 'log')

    def __init__(self, v, i, log):
        self.v, self.id, self.log = v, i, log

    def _c(self, o):
        ov = o.v if isinstance(o, _SV) else o
        if isinstance(o, _SV):
            self.log.cmp(self, o)
        return ov

    def __lt__(self, o): ov = self._c(o); return self.v < ov
    def __le__(self, o): ov = self._c(o); return self.v <= ov
    def __gt__(self, o): ov = self._c(o); return self.v > ov
    def __ge__(self, o): ov = self._c(o); return self.v >= ov
    def __eq__(self, o): ov = self._c(o); return self.v == ov
    def __ne__(self, o): ov = self._c(o); return self.v != ov
    def __hash__(self): return hash(self.v)
    def __int__(self): return int(self.v)
    def __index__(self): return int(self.v)
    def __float__(self): return float(self.v)
    def __repr__(self): return repr(self.v)


class _SLog:
    def __init__(self, values):
        self.events, self.cmps, self.sets = [], 0, 0
        self.items = [_SV(v, i, self) for i, v in enumerate(values)]
        self.limit = 400000

    def cmp(self, a, b):
        self.cmps += 1
        self.events.append(('cmp', a.id, b.id))
        if len(self.events) > self.limit:
            raise RuntimeError('sort recorded too many steps (%d) - use fewer values' % self.limit)


class _SList:
    """the list handed to the sorting function: behaves like a list, records writes"""
    def __init__(self, log):
        self._l = log
        self.a = list(log.items)

    def __len__(self): return len(self.a)
    def __iter__(self): return iter(list(self.a))
    def __reversed__(self): return reversed(list(self.a))
    def __repr__(self): return repr(self.a)

    def __getitem__(self, i):
        return self.a[i]

    def __setitem__(self, i, v):
        if isinstance(i, slice):
            idx = list(range(*i.indices(len(self.a))))
            vals = list(v)
            if len(idx) != len(vals):
                raise ValueError('slice assignment must keep the length')
            for k, x in zip(idx, vals):
                self[k] = x
            return
        if not isinstance(v, _SV):
            raise TypeError('the visualiser only supports sorts that move the elements themselves (no counting / radix sorts)')
        if i < 0: i += len(self.a)
        self.a[i] = v
        self._l.sets += 1
        self._l.events.append(('set', i, v.id))

    def swap(self, i, j):
        self[i], self[j] = self[j], self[i]

    def mark(self, i, color='orange'):
        """highlight the element at index i (it keeps the colour while it moves)"""
        self._l.events.append(('mark', self.a[i].id, color))

    def unmark(self):
        self._l.events.append(('unmark',))


def _s_bubble(a):
    n = len(a)
    for i in range(n):
        done = True
        for j in range(n - 1 - i):
            if a[j] > a[j + 1]:
                a[j], a[j + 1] = a[j + 1], a[j]
                done = False
        if done:
            break


def _s_insertion(a):
    for i in range(1, len(a)):
        key = a[i]
        j = i - 1
        while j >= 0 and a[j] > key:
            a[j + 1] = a[j]
            j -= 1
        a[j + 1] = key


def _s_selection(a):
    n = len(a)
    for i in range(n - 1):
        m = i
        for j in range(i + 1, n):
            if a[j] < a[m]:
                m = j
        if m != i:
            a[i], a[m] = a[m], a[i]


def _s_merge(a):
    def ms(lo, hi):
        if hi - lo < 2:
            return
        mid = (lo + hi) // 2
        ms(lo, mid); ms(mid, hi)
        L, R = a[lo:mid], a[mid:hi]
        i = j = 0
        k = lo
        while i < len(L) and j < len(R):
            if L[i] <= R[j]:
                a[k] = L[i]; i += 1
            else:
                a[k] = R[j]; j += 1
            k += 1
        while i < len(L):
            a[k] = L[i]; i += 1; k += 1
        while j < len(R):
            a[k] = R[j]; j += 1; k += 1
    ms(0, len(a))


def _s_quick(a):
    def qs(lo, hi):
        if lo >= hi:
            return
        a.mark(hi, 'orange')
        p = a[hi]
        i = lo
        for j in range(lo, hi):
            if a[j] < p:
                a[i], a[j] = a[j], a[i]
                i += 1
        a[i], a[hi] = a[hi], a[i]
        a.unmark()
        qs(lo, i - 1); qs(i + 1, hi)
    qs(0, len(a) - 1)


def _s_heap(a):
    n = len(a)

    def sift(i, n):
        while True:
            l, r, m = 2 * i + 1, 2 * i + 2, i
            if l < n and a[l] > a[m]: m = l
            if r < n and a[r] > a[m]: m = r
            if m == i:
                return
            a[i], a[m] = a[m], a[i]
            i = m
    for i in range(n // 2 - 1, -1, -1):
        sift(i, n)
    for end in range(n - 1, 0, -1):
        a[0], a[end] = a[end], a[0]
        sift(0, end)


def _s_shell(a):
    n = len(a)
    gap = n // 2
    while gap > 0:
        for i in range(gap, n):
            t = a[i]
            j = i
            while j >= gap and a[j - gap] > t:
                a[j] = a[j - gap]
                j -= gap
            a[j] = t
        gap //= 2


def _s_cocktail(a):
    lo, hi = 0, len(a) - 1
    while lo < hi:
        for j in range(lo, hi):
            if a[j] > a[j + 1]: a[j], a[j + 1] = a[j + 1], a[j]
        hi -= 1
        for j in range(hi, lo, -1):
            if a[j - 1] > a[j]: a[j], a[j - 1] = a[j - 1], a[j]
        lo += 1


def _s_gnome(a):
    i = 0
    while i < len(a):
        if i == 0 or a[i - 1] <= a[i]:
            i += 1
        else:
            a[i], a[i - 1] = a[i - 1], a[i]
            i -= 1


def _s_comb(a):
    n = len(a)
    gap, swapped = n, True
    while gap > 1 or swapped:
        gap = max(1, int(gap / 1.3))
        swapped = False
        for i in range(n - gap):
            if a[i] > a[i + gap]:
                a[i], a[i + gap] = a[i + gap], a[i]
                swapped = True


SORTS = {'bubble': _s_bubble, 'insertion': _s_insertion, 'selection': _s_selection, 'merge': _s_merge,
         'quick': _s_quick, 'heap': _s_heap, 'shell': _s_shell, 'cocktail': _s_cocktail, 'gnome': _s_gnome, 'comb': _s_comb}


def _sort_events(fn, values):
    log = _SLog(values)
    arr = _SList(log)
    fn(arr)
    return log, arr


class SortViz:
    """bars that replay a sorting run.   v = s.sort_viz('quick');   v.group.fade_out()"""
    def __init__(self, scene, name, fn, values, region, labels, title, counters, color):
        self.s, self.name, self.values, self.n = scene, name, list(values), len(values)
        self.log, self.arr = _sort_events(fn, values)
        final = [x.id for x in self.arr.a]
        if sorted(self.values) != [self.log.items[i].v for i in final] or any(self.log.items[final[k]].v > self.log.items[final[k + 1]].v for k in range(len(final) - 1)):
            raise ValueError('%s did not leave the list sorted (ascending)' % name)
        self.final = final
        x0, y0, x1, y1 = region
        self.region, self.color = region, color
        top = y0 + (34 if title else 0) + (26 if counters else 0) + 10
        base = y1 - (26 if labels else 6)
        maxv = max(abs(v) for v in values) or 1
        w = (x1 - x0) / float(self.n)
        self.bw = max(3.0, w * 0.78)
        self.x0, self.w, self.base, self.hmax = x0, w, base, max(30.0, base - top)
        sc = scene
        self.bars, parts = {}, []
        lsz = max(11, min(22, w * 0.42))
        for i, v in enumerate(values):
            h = max(6.0, self.hmax * (abs(v) / float(maxv)))
            b = sc.rect(self._x(i), base - h / 2, self.bw, h, show=False, radius=min(4, self.bw / 4), z=3, width=2, **_fill_style(color, True))
            self.bars[i] = b
            parts.append(b)
        self.nums = []
        if labels and w >= 22:
            for i, v in enumerate(values):
                self.nums.append(sc.label(str(v), self._x(i), base + 14, size=lsz, color='gray', show=False, z=3))
        self.title = sc.label(title if isinstance(title, str) else name, (x0 + x1) / 2, y0 + 16, size=max(16, min(30, sc.font_size * 0.9)), color='white', show=False, z=3) if title else None
        self.cnt = sc.label('comparisons 0   writes 0', (x0 + x1) / 2, y0 + 16 + (34 if title else 0), size=max(12, min(20, sc.font_size * 0.62)), color='gray', show=False, z=3) if counters else None
        self.parts = parts
        self.pos = {i: i for i in range(self.n)}                # element id -> slot
        self.hot, self.marks, self.at = set(), {}, {i: i for i in range(self.n)}
        self.cc = self.ww = 0
        self.steps = 0

    def _x(self, i):
        return self.x0 + self.w * (i + 0.5)

    def appear(self, dur=0.6):
        with self.s.together():
            for b in self.bars.values():
                b.fade_in(dur)
            for o in self.nums + [self.title, self.cnt]:
                if o is not None:
                    o.fade_in(dur)
        return self

    def _paint(self, i, dur):
        col = self.marks.get(i) or ('yellow' if i in self.hot else None)
        if col is None:
            self.bars[i].recolor(fill=self.color, stroke=self.color, dur=dur, fill_opacity=0.5)
        else:
            self.bars[i].recolor(fill=col, stroke=col, dur=dur, fill_opacity=0.75)

    def _count(self):
        if self.cnt is not None:
            self.cnt.set_text('comparisons %d   writes %d' % (self.cc, self.ww), 'cut')

    def steps_total(self, skip=1):
        """number of animation steps the replay will take"""
        n, pend = 0, False
        for k, e in enumerate(self.log.events):
            if e[0] == 'cmp':
                n += 1 if (skip <= 1 or n % skip == 0) else 0
                pend = False
            elif e[0] == 'set':
                if not pend: n += 1
                pend = True
        return max(1, n)

    def play(self, step=0.25, skip_cmp=1):
        s, ev = self.s, self.log.events
        d = min(0.4, step * 0.85)
        pend, cmpn = [], 0

        def flush():
            if not pend:
                return
            sets = [p for p in pend if p[0] == 'set']
            with s.together():
                for kind, a, b in pend:
                    if kind == 'set':
                        self.at[a] = b
                        self.pos[b] = a
                        self.bars[b].move_to(self._x(a), None, d, 'smooth')
                        if self.nums:
                            self.nums[b].move_to(self._x(a), None, d, 'smooth')
                    elif kind == 'mark':
                        self.marks[a] = b
                        self._paint(a, 0.1)
                    else:
                        for k in list(self.marks):
                            self.marks.pop(k)
                            self._paint(k, 0.15)
                for e2 in list(self.hot):
                    self.hot.discard(e2)
                    if not any(p[0] == 'mark' and p[1] == e2 for p in pend):
                        self._paint(e2, 0.1)
                self.ww += len(sets)
                self._count()
            if sets:
                s.wait(step)
                self.steps += 1
            pend.clear()

        for e in ev:
            if e[0] == 'cmp':
                flush()
                self.cc += 1
                cmpn += 1
                if skip_cmp > 1 and cmpn % skip_cmp:
                    continue
                with s.together():
                    for e2 in list(self.hot):
                        self.hot.discard(e2)
                        self._paint(e2, 0.08)
                    for i in (e[1], e[2]):
                        self.hot.add(i)
                        self._paint(i, 0.08)
                    self._count()
                s.wait(step * 0.8)
                self.steps += 1
            elif e[0] == 'set':
                pend.append(('set', e[1], e[2]))
            elif e[0] == 'mark':
                pend.append(('mark', e[1], e[2]))
            else:
                pend.append(('unmark', 0, 0))
        flush()
        with s.together():
            for e2 in list(self.hot):
                self.hot.discard(e2)
                self._paint(e2, 0.1)
        return self

    def finish(self, color='green', dur=0.25, each=0.035):
        """sweep the bars green from left to right"""
        s = self.s
        for k in range(self.n):
            i = self.final[k]
            self.bars[i].recolor(fill=color, stroke=color, dur=dur, fill_opacity=0.6)
            if each:
                s.wait(each)
        s.wait(dur)
        return self

    @property
    def group(self):
        return Group(self.s, list(self.bars.values()) + [o for o in self.nums + [self.title, self.cnt] if o is not None])


def _sv_values(values, n, seed, unique=True):
    if values is not None:
        return list(values)
    r = _random.Random(seed)
    v = list(range(1, n + 1))
    r.shuffle(v)
    return v


def _sort_viz(self, algo='bubble', values=None, n=16, seed=7, region=None, labels=True, title=True, counters=True,
              step=None, max_seconds=40.0, color='blue', finish=True, hold=1.0, appear=True, keep=False):
    """s.sort_viz('quick')                      animated bars for a sorting algorithm
       s.sort_viz(my_sort, values=[5, 2, 9])    any function that sorts its list argument in place (a[i], a[j] = a[j], a[i] ...)
    algos: bubble insertion selection merge quick heap shell cocktail gnome comb.   values: your numbers (default a shuffled 1..n).
    step: seconds per comparison / move (default: fast enough to fit max_seconds).   keep=True leaves the bars on screen (default: they fade out so the next scene starts clean).   Returns the SortViz."""
    W, H = self.size
    name = algo if isinstance(algo, str) else getattr(algo, '__name__', 'sort')
    fn = SORTS[algo] if isinstance(algo, str) else algo
    if isinstance(algo, str) and algo not in SORTS:
        raise ValueError('unknown sort %r (%s)' % (algo, ', '.join(sorted(SORTS))))
    vals = _sv_values(values, n, seed)
    reg = region or (48, 28, W - 48, H - 40)
    v = SortViz(self, name, fn, vals, reg, labels, (name.replace('_', ' ') + ' sort') if title is True and isinstance(algo, str) else title, counters, color)
    skip = 1
    st = 0.25 if step is None else float(step)
    if step is None:
        tot = v.steps_total()
        st = max(0.035, min(0.25, max_seconds / tot))
        if tot * 0.035 > max_seconds:
            skip = int(tot * 0.035 / max_seconds) + 1
    if appear: v.appear()
    v.play(st, skip)
    if finish: v.finish()
    if hold: self.wait(hold)
    if not keep:
        v.group.fade_out(0.5)
    return v


def _sort_race(self, algos=('bubble', 'insertion', 'quick', 'merge'), values=None, n=20, seed=7, step=None, max_seconds=45.0,
               cols=None, color='blue', hold=1.5, keep=False):
    """s.sort_race(['bubble', 'quick', 'merge'])   several sorts side by side on the same numbers, one operation per tick,
    so the one with fewer steps finishes first"""
    W, H = self.size
    vals = _sv_values(values, n, seed)
    k = len(algos)
    cols = cols or (1 if k == 1 else 2 if k <= 4 else 3)
    rows = (k + cols - 1) // cols
    pw, ph = (W - 60) / float(cols), (H - 90) / float(rows)
    vs = []
    pal = ['blue', 'purple', 'green', 'orange', 'pink', 'cyan']
    for i, a in enumerate(algos):
        r, c = divmod(i, cols)
        reg = (30 + c * pw + 14, 20 + r * ph + 6, 30 + (c + 1) * pw - 14, 20 + (r + 1) * ph - 6)
        name = a if isinstance(a, str) else getattr(a, '__name__', 'sort')
        vs.append(SortViz(self, name, SORTS[a] if isinstance(a, str) else a, vals, reg, labels=False, title=name.replace('_', ' '),
                          counters=True, color=pal[i % len(pal)]))
    tots = [v.steps_total() for v in vs]
    if step is None:
        step = max(0.035, min(0.2, max_seconds / float(max(tots))))
    skip = 1
    if max(tots) * 0.035 > max_seconds:
        skip = int(max(tots) * 0.035 / max_seconds) + 1
    t0 = self._t
    ends = []
    for v in vs:                                            # each panel runs on its own copy of the timeline
        self._t = t0
        v.appear()
        v.play(step, skip)
        ends.append(self._t)
        v.finish(each=0.02)
        v.end = self._t
        ends[-1] = self._t
    self._t = max(ends)
    best = min(range(len(vs)), key=lambda i: (tots[i], vs[i].cc + vs[i].ww))
    lbl = self.label('fewest steps: %s  (%d)' % (vs[best].name, tots[best]), W / 2, H - 22, size=max(16, self.font_size * 0.7), color='yellow', space='screen', z=20, show=False)
    lbl.fade_in(0.4)
    if hold: self.wait(hold)
    if not keep:
        with self.together():
            for v in vs:
                v.group.fade_out(0.5)
            lbl.fade_out(0.5)
    return vs


_StageMixin.sort_viz = _sort_viz
_StageMixin.sort_race = _sort_race


# ============================================================================================
# Mathematics: typeset formulas, animated equation steps
#   f = s.math(r'\frac{a+b}{2} = \sqrt{x^2+1}', 640, 300, size=44)    f.write(1.5)
#   g = f.to(r'...')            tokens that stay (same symbol) glide to their new place, the rest fades
#   s.derive([r'2x+3=11', r'2x=8', r'x=4'], notes=['subtract 3', 'divide by 2'], x=300, y=200)
# ============================================================================================
_MX_GREEK = dict(alpha='α', beta='β', gamma='γ', delta='δ', epsilon='ε', varepsilon='ε', zeta='ζ', eta='η', theta='θ', vartheta='ϑ',
                 iota='ι', kappa='κ', lambda_='λ', mu='μ', nu='ν', xi='ξ', pi='π', rho='ρ', sigma='σ', tau='τ', upsilon='υ',
                 phi='φ', varphi='φ', chi='χ', psi='ψ', omega='ω', Gamma='Γ', Delta='Δ', Theta='Θ', Lambda='Λ', Xi='Ξ', Pi='Π',
                 Sigma='Σ', Phi='Φ', Psi='Ψ', Omega='Ω')
_MX_GREEK['lambda'] = 'λ'
_MX_SYM = dict(cdot='·', times='×', div='÷', pm='±', mp='∓', le='≤', leq='≤', ge='≥', geq='≥', ne='≠', neq='≠', approx='≈',
               equiv='≡', sim='∼', simeq='≃', cong='≅', propto='∝', to='→', rightarrow='→', leftarrow='←', Rightarrow='⇒',
               Leftarrow='⇐', leftrightarrow='↔', Leftrightarrow='⇔', iff='⇔', implies='⇒', mapsto='↦', uparrow='↑', downarrow='↓',
               infty='∞', partial='∂', nabla='∇', **{'in': '∈'}, notin='∉', subset='⊂', subseteq='⊆', supset='⊃', supseteq='⊇',
               cup='∪', cap='∩', emptyset='∅', varnothing='∅', forall='∀', exists='∃', neg='¬', land='∧', lor='∨', wedge='∧',
               vee='∨', ldots='…', cdots='⋯', dots='…', vdots='⋮', degree='°', circ='∘', angle='∠', perp='⊥', parallel='∥',
               therefore='∴', because='∵', prime="′", star='⋆', ll='≪', gg='≫', hbar='ℏ', ell='ℓ', aleph='ℵ', setminus='∖',
               oplus='⊕', otimes='⊗', triangle='△', square='□', langle='⟨', rangle='⟩', lfloor='⌊', rfloor='⌋', lceil='⌈', rceil='⌉',
               checkmark='✓', **{'|': '‖'})
_MX_REL = set('=<>') | set('≤≥≠≈≡∼≃≅∝→←⇒⇐↔⇔↦∈∉⊂⊆⊃⊇∥⊥≪≫↑↓')
_MX_BIN = set('+-−') | set('×÷±∓·∪∩∧∨∖⊕⊗∘⋆')
_MX_FUNCS = set('sin cos tan cot sec csc arcsin arccos arctan sinh cosh tanh log ln lg exp lim max min det dim ker gcd lcm sup inf mod arg Pr deg limsup liminf'.split())
_MX_LIMITS = {'sum', 'prod', 'lim', 'max', 'min', 'sup', 'inf', 'limsup', 'liminf'}
_MX_BB = dict(R='ℝ', N='ℕ', Z='ℤ', Q='ℚ', C='ℂ', P='ℙ', H='ℍ')


def _mx_tokens(src):
    t, i, n = [], 0, len(src)
    while i < n:
        c = src[i]
        if c.isspace():
            i += 1
        elif c == '\\':
            j = i + 1
            if j < n and src[j].isalpha():
                while j < n and src[j].isalpha():
                    j += 1
                name = src[i + 1:j]
                if name in ('text', 'mathrm', 'textbf', 'operatorname', 'mathbf', 'mathit', 'textit', 'mbox') and j < n and src[j] == '{':
                    k, depth = j + 1, 1
                    while k < n and depth:
                        depth += (src[k] == '{') - (src[k] == '}')
                        k += 1
                    t.append(('text', src[j + 1:k - 1])); i = k
                    continue
                if name in ('color', 'textcolor') and j < n and src[j] == '{':
                    k = src.index('}', j)
                    t.append(('color', src[j + 1:k])); i = k + 1
                    continue
                t.append(('cmd', name)); i = j
            else:
                t.append(('cmd', src[j] if j < n else '')); i = j + 1
        elif c in '{}^_&':
            t.append((c, c)); i += 1
        elif c.isdigit() or (c == '.' and i + 1 < n and src[i + 1].isdigit()):
            j = i + 1
            while j < n and (src[j].isdigit() or (src[j] == '.' and j + 1 < n and src[j + 1].isdigit())):
                j += 1
            t.append(('num', src[i:j])); i = j
        elif c.isalpha():
            t.append(('var', c)); i += 1
        else:
            t.append(('ch', c)); i += 1
    return t


class _MxParse:
    def __init__(self, src):
        self.t, self.i = _mx_tokens(src), 0

    def peek(self):
        return self.t[self.i] if self.i < len(self.t) else ('end', '')

    def eat(self):
        v = self.peek(); self.i += 1
        return v

    def row(self, stop=()):
        out = []
        while True:
            k, v = self.peek()
            if k == 'end' or k == '}' or (k == 'cmd' and (v in stop or v == 'end')) or k == '&' or (k == 'cmd' and v == '\\'):
                break
            node = self.atom()
            while self.peek()[0] in ('^', '_'):
                node = self.script(node)
            out.append(node)
        return ('row', out)

    def group(self):
        k, v = self.peek()
        if k == '{':
            self.eat()
            r = self.row()
            if self.peek()[0] == '}':
                self.eat()
            return r
        if k == 'end':
            return ('row', [])
        node = self.atom()
        return ('row', [node])

    def script(self, base):
        sub = sup = None
        while self.peek()[0] in ('^', '_'):
            k = self.eat()[0]
            g = self.group()
            if k == '^':
                sup = g
            else:
                sub = g
        if base[0] == 'script':
            _, b, s0, s1 = base
            return ('script', b, sub or s0, sup or s1)
        return ('script', base, sub, sup)

    def atom(self):
        k, v = self.eat()
        if k == '{':
            r = self.row()
            if self.peek()[0] == '}':
                self.eat()
            return r
        if k == 'num':
            return ('atom', v, 'num')
        if k == 'var':
            return ('atom', v, 'var')
        if k == 'text':
            return ('atom', v, 'text')
        if k == 'color':
            return ('color', v, self.group())
        if k == 'ch':
            if v in '+-':
                return ('atom', '−' if v == '-' else v, 'op')
            if v in '=<>':
                return ('atom', v, 'rel')
            if v in ',;:':
                return ('atom', v, 'punct')
            if v in '([':
                return ('atom', v, 'open')
            if v in ')]':
                return ('atom', v, 'close')
            if v == '°':
                return ('atom', '°', 'deg')
            if v == "'":
                return ('atom', '′', 'sym')
            if v == '*':
                return ('atom', '∗', 'op')
            if v == '/':
                return ('atom', '/', 'sym')
            return ('atom', v, 'sym')
        if k in ('^', '_'):
            self.i -= 1
            return ('atom', '', 'sym')
        if k == 'cmd':
            return self.command(v)
        return ('atom', v, 'sym')

    def command(self, v):
        if v in ('frac', 'dfrac', 'tfrac', 'cfrac'):
            a = self.group(); b = self.group()
            return ('frac', a, b)
        if v == 'binom':
            a = self.group(); b = self.group()
            return ('lr', '(', ('stack', a, b), ')')
        if v == 'sqrt':
            idx = None
            if self.peek()[0] == 'ch' and self.peek()[1] == '[':
                self.eat(); parts = []
                while not (self.peek()[0] == 'ch' and self.peek()[1] == ']') and self.peek()[0] != 'end':
                    parts.append(self.atom())
                self.eat(); idx = ('row', parts)
            return ('sqrt', idx, self.group())
        if v in ('vec', 'hat', 'bar', 'overline', 'underline', 'dot', 'tilde', 'overrightarrow', 'widehat', 'ddot'):
            return ('accent', v, self.group())
        if v in ('overbrace', 'underbrace'):
            return ('accent', 'overline' if v == 'overbrace' else 'underline', self.group())
        if v in ('mathbb', 'mathcal', 'mathfrak', 'boldsymbol', 'bm'):
            g = self.group()
            if v == 'mathbb' and len(g[1]) == 1 and g[1][0][0] == 'atom' and g[1][0][1] in _MX_BB:
                return ('atom', _MX_BB[g[1][0][1]], 'var')
            return g
        if v == 'left':
            d = self.eat()
            ld = self._delim(d)
            body = self.row(stop=('right', 'middle'))
            rd = ''
            if self.peek() == ('cmd', 'right'):
                self.eat(); rd = self._delim(self.eat())
            return ('lr', ld, body, rd)
        if v == 'begin':
            self.eat()
            name = ''
            while self.peek()[0] != '}' and self.peek()[0] != 'end':
                name += self.eat()[1]
            self.eat()
            rows, cur, cell = [], [], []
            while True:
                k, val = self.peek()
                if k == 'end':
                    break
                if k == 'cmd' and val == 'end':
                    self.eat()
                    while self.peek()[0] != '}' and self.peek()[0] != 'end':
                        self.eat()
                    self.eat()
                    break
                if k == '&':
                    self.eat(); cur.append(self.row()); continue
                if k == 'cmd' and val == '\\':
                    self.eat(); rows.append(cur); cur = []; continue
                cur.append(self.row())
            if cur and not (len(cur) == 1 and not cur[0][1]):
                rows.append(cur)
            return ('mat', name, rows)
        if v in ('sum', 'prod', 'int', 'oint', 'iint', 'iiint'):
            sym = dict(sum='∑', prod='∏', int='∫', oint='∮', iint='∬', iiint='∭')[v]
            return ('atom', sym, 'bigop:' + v)
        if v in _MX_FUNCS:
            return ('atom', v, 'fn:' + v)
        if v in ('quad', 'qquad', ',', ';', ':', '!', ' ', 'enspace', 'thinspace'):
            return ('space', dict(quad=1.0, qquad=2.0, enspace=0.5).get(v, 0.2 if v in (',', 'thinspace') else 0.3 if v in (';', ':', ' ') else -0.15))
        if v in ('circ', 'degree', 'deg'):
            return ('atom', '°', 'deg')
        if v in _MX_GREEK:
            return ('atom', _MX_GREEK[v], 'var')
        if v in _MX_SYM:
            ch = _MX_SYM[v]
            return ('atom', ch, 'rel' if ch in _MX_REL else 'op' if ch in _MX_BIN else 'sym')
        if v in ('{', '}', '|', '%', '$', '_', '#', '&'):
            return ('atom', v, 'sym')
        return ('atom', '\\' + v, 'sym')

    def _delim(self, tok):
        k, v = tok
        if k == 'cmd':
            return {'{': '{', '}': '}', '|': '‖', 'langle': '⟨', 'rangle': '⟩', 'lfloor': '⌊', 'rfloor': '⌋', 'lceil': '⌈', 'rceil': '⌉', 'vert': '|', 'Vert': '‖'}.get(v, '')
        return '' if v == '.' else v


from math import cos as _gm_cos, sin as _gm_sin


class _MxBox:
    __slots__ = ('w', 'up', 'dn', 'items')

    def __init__(self, w=0.0, up=0.0, dn=0.0, items=None):
        self.w, self.up, self.dn, self.items = w, up, dn, items or []


def _mx_shift(box, dx, dy):
    out = []
    for it in box.items:
        n = dict(it)
        if it['t'] == 'p':
            n['pts'] = [(a + dx, b + dy) for a, b in it['pts']]
        elif it['t'] == 't':
            n['x'] = it['x'] + dx; n['y'] = it['y'] + dy
        else:
            n['x1'] = it['x1'] + dx; n['x2'] = it['x2'] + dx; n['y1'] = it['y1'] + dy; n['y2'] = it['y2'] + dy
        out.append(n)
    return out


def _mx_ring(S, color, raised=True):
    """the degree sign drawn as a small ring (no font glyph needed, so it renders in every font)"""
    r = 0.1 * S
    cy = -0.36 * S if raised else 0.0
    cx = 0.15 * S
    pts = [(cx + r * _gm_cos(6.2831853 * i / 16.0), cy + r * _gm_sin(6.2831853 * i / 16.0)) for i in range(17)]
    return _MxBox(0.4 * S, 0.56 * S, 0.56 * S, [dict(t='p', pts=pts, w=max(1.6, S * 0.05), key='°', color=color)])


_MXF = {}


def _mx_init():
    """ask the C side which fonts are available (math font level 0/1/2) and cache glyph metrics"""
    if 'lvl' in _MXF:
        return
    lvl = 0
    try:
        lvl = int(basix._anim_mathinfo())
    except Exception:
        lvl = 0
    _MXF['lvl'] = lvl
    _MXF['g'] = {}
    for math in (0, 1):
        try:
            r = basix._anim_glyphs('x', math)
            a, h, ls = r[-1] if r else (59, 75, 75)
        except Exception:
            a, h, ls = 59, 75, 75
        _MXF[('f', math)] = (a / 64.0, h / 64.0, ls / 64.0)


def _mx_hasmath():
    _mx_init()
    return _MXF['lvl'] >= 1


def _mx_glyph(ch, math):
    """(advance, ink_left, ink_right) in em, or None when the font has no such glyph"""
    k = (ch, math)
    g = _MXF['g']
    if k not in g:
        try:
            r = basix._anim_glyphs(ch, 1 if math else 0)
            v = r[0] if r and r[0] is not None else None
            g[k] = None if v is None else (v[0] / 64.0, v[1] / 64.0, v[2] / 64.0)
        except Exception:
            g[k] = (0.602, 0.05, 0.55)
    return g[k]


def _mx_disp(text, kind, math):
    """variables and lower-case greek become math italics (needs the math font and SDL_ttf >= 2.0.18)"""
    if not (math and _MXF['lvl'] >= 2 and kind == 'var'):
        return text
    out = []
    for ch in text:
        o = ord(ch)
        if 'a' <= ch <= 'z':
            c2 = '\u210e' if ch == 'h' else chr(0x1D44E + o - 97)
        elif 'A' <= ch <= 'Z':
            c2 = chr(0x1D434 + o - 65)
        elif 0x3B1 <= o <= 0x3C9:
            c2 = chr(0x1D6FC + o - 0x3B1)
        else:
            c2 = ch
        if c2 != ch and _mx_glyph(c2, True) is None:
            c2 = ch
        out.append(c2)
    return ''.join(out)


def _mx_atom_box(text, size, kind, color):
    """a text atom with proportional width: advance widths in the math font, ink width + small bearings in a mono font"""
    if not text:
        return _MxBox()
    if any(('\u0590' <= c <= '\u08ff') or ('\ufb1d' <= c <= '\ufdff') or ('\ufe70' <= c <= '\ufeff') for c in text):
        try:
            em = float(basix._anim_rtlw(text))
        except Exception:
            em = -1.0
        if em > 0:                                           # Arabic / Urdu: the engine shapes and reorders it; we only reserve its width
            w = em * size * 1.0
            lh = _MXF[('f', 0)][2] * 1.15 if 'lvl' in _MXF else 1.35
            return _MxBox(w, 0.46 * size, 0.46 * size, [dict(t='t', x=w / 2, y=0.0, text=text, size=size, key=text, color=color, style=0, hw=w / 2)])
    math = _mx_hasmath()
    disp = _mx_disp(text, kind, math)
    adv, il, ir = 0.0, None, 0.0
    for ch in disp:
        g = _mx_glyph(ch, math) or _mx_glyph(ch, False) or (0.602, 0.05, 0.55)
        if il is None:
            il = g[1]
        ir = adv + g[2]
        adv += g[0]
    il = il or 0.0
    if math:
        w, shift = adv * size, 0.0
    else:
        bear = 0.07
        w = max(0.0, (ir - il + 2 * bear)) * size
        shift = (adv / 2.0 - (il + ir) / 2.0) * size
    a, h, ls = _MXF[('f', 1 if math else 0)]
    lh = _MXF[('f', 0)][2] * 1.15
    y = 0.25 * size + lh * size / 2.0 - a * size
    up = dn = 0.46 * size
    return _MxBox(w, up, dn, [dict(t='t', x=w / 2 + shift, y=y, text=disp, size=size, key=text, color=color, style=1 if math else 0, hw=w / 2)])


def _mx_lay(node, size, color, ctx=None):
    k = node[0]
    S = max(size, 12.0)
    if k == 'row':
        return _mx_row(node[1], S, color)
    if k == 'atom':
        if node[2] == 'deg':
            return _mx_ring(S, color, raised=True)
        if node[2].startswith('bigop'):
            b = _mx_atom_box(node[1], S * 1.45, node[2], color); b.up = b.dn = 0.8 * S
            for it in b.items:
                it['y'] -= 0.08 * S
            return b
        return _mx_atom_box(node[1], S, node[2], color)
    if k == 'space':
        return _MxBox(node[1] * S)
    if k == 'color':
        return _mx_lay(node[2], S, node[1], ctx)
    if k == 'stack':
        a, b = _mx_lay(node[1], S * 0.9, color), _mx_lay(node[2], S * 0.9, color)
        gap = 0.2 * S
        w = max(a.w, b.w)
        its = _mx_shift(a, (w - a.w) / 2, -(a.dn + gap / 2)) + _mx_shift(b, (w - b.w) / 2, b.up + gap / 2)
        return _MxBox(w, a.up + a.dn + gap / 2, b.up + b.dn + gap / 2, its)
    if k == 'script':
        return _mx_script(node, S, color)
    if k == 'frac':
        a, b = _mx_lay(node[1], S * 0.92, color), _mx_lay(node[2], S * 0.92, color)
        gap = 0.13 * S
        w = max(a.w, b.w) + 0.3 * S
        bw = max(1.6, S * 0.05)
        its = _mx_shift(a, (w - a.w) / 2, -(a.dn + gap)) + _mx_shift(b, (w - b.w) / 2, b.up + gap)
        its.append(dict(t='l', x1=0.05 * S, y1=0.0, x2=w - 0.05 * S, y2=0.0, w=bw, key='bar', color=color))
        return _MxBox(w, a.up + a.dn + gap, b.up + b.dn + gap, its)
    if k == 'sqrt':
        b = _mx_lay(node[2], S, color)
        top = -(b.up + 0.22 * S)
        bot = b.dn + 0.06 * S
        rw = 0.5 * S
        ymid = bot - 0.42 * (bot - top)
        sw = max(1.8, S * 0.055)
        its = [dict(t='p', pts=[(0.0, ymid), (0.16 * S, ymid - 0.04 * S), (0.3 * S, bot), (0.52 * S, top), (rw + b.w + 0.12 * S, top)], w=sw, key='sqrt', color=color)]
        x0 = rw + 0.06 * S
        its += _mx_shift(b, x0, 0)
        w = x0 + b.w + 0.14 * S
        if node[1]:
            ib = _mx_lay(node[1], S * 0.55, color)
            its += _mx_shift(ib, 0.02 * S, ymid - 0.55 * S - ib.dn * 0.2)
        return _MxBox(w, -top, bot, its)
    if k == 'accent':
        b = _mx_lay(node[2], S, color)
        name = node[1]
        sw = max(1.6, S * 0.05)
        its = list(b.items)
        if name in ('underline',):
            y = b.dn + 0.1 * S
            its.append(dict(t='l', x1=0.0, y1=y, x2=b.w, y2=y, w=sw, key='ul', color=color))
            return _MxBox(b.w, b.up, y + 0.1 * S, its)
        y = -(b.up + 0.12 * S)
        if name in ('overline', 'bar'):
            its.append(dict(t='l', x1=0.05 * S, y1=y, x2=b.w - 0.05 * S, y2=y, w=sw, key='ol', color=color))
        elif name in ('vec', 'overrightarrow'):
            its.append(dict(t='a', x1=0.0, y1=y, x2=b.w, y2=y, w=sw, key='vec', color=color))
        elif name in ('hat', 'widehat'):
            m = b.w / 2
            its.append(dict(t='p', pts=[(m - 0.18 * S, y + 0.1 * S), (m, y - 0.06 * S), (m + 0.18 * S, y + 0.1 * S)], w=sw, key='hat', color=color))
        elif name == 'tilde':
            m = b.w / 2
            its.append(dict(t='p', pts=[(m - 0.2 * S, y + 0.03 * S), (m - 0.07 * S, y - 0.07 * S), (m + 0.07 * S, y + 0.07 * S), (m + 0.2 * S, y - 0.03 * S)], w=sw, key='tilde', color=color))
        else:
            m = b.w / 2
            its.append(dict(t='t', x=m, y=y - 0.0 * S, text='¨' if name == 'ddot' else '˙', size=S, key='dot', color=color))
        return _MxBox(b.w, b.up + 0.3 * S, b.dn, its)
    if k == 'lr':
        b = _mx_lay(node[2], S, color) if node[2][0] != 'stack' else _mx_lay(node[2], S, color)
        return _mx_delims(node[1], b, node[3], S, color)
    if k == 'mat':
        return _mx_matrix(node, S, color)
    return _MxBox()


def _mx_row(nodes, S, color):
    its, x, up, dn = [], 0.0, 0.56 * S, 0.56 * S
    prev = None
    for i, nd in enumerate(nodes):
        kind = nd[2] if nd[0] == 'atom' else ('box' if nd[0] != 'space' else 'space')
        pad_l = pad_r = 0.0
        if nd[0] == 'atom':
            if kind == 'rel':
                pad_l = pad_r = 0.3 * S
            elif kind == 'op':
                unary = prev is None or prev in ('op', 'rel', 'open', 'punct', 'bigop') or str(prev).startswith('bigop')
                if not unary:
                    pad_l = pad_r = 0.22 * S
            elif kind == 'punct':
                pad_r = 0.2 * S
            elif kind.startswith('fn:'):
                pad_r = 0.22 * S
        if nd[0] == 'row' or (nd[0] == 'color'):
            kind = 'box'
        b = _mx_lay(nd, S, color)
        x += pad_l
        its += _mx_shift(b, x, 0)
        x += b.w + pad_r
        up, dn = max(up, b.up), max(dn, b.dn)
        prev = kind
    return _MxBox(x, up, dn, its)


def _mx_script(node, S, color):
    _, base, sub, sup = node
    isbig = base[0] == 'atom' and base[2].startswith('bigop')
    nm = base[2].split(':', 1)[1] if isbig else (base[2].split(':', 1)[1] if base[0] == 'atom' and base[2].startswith('fn:') else '')
    big = base[0] == 'atom' and (base[2].startswith('bigop') or base[2].startswith('fn:'))
    ss = max(S * 0.68, 13)
    if isbig:
        bb = _mx_atom_box(base[1], S * (1.7 if nm in ('sum', 'prod') else 2.0), 'sym', color)
        bb.up = (0.8 if nm in ('sum', 'prod') else 0.9) * S
        bb.dn = (1.0 if nm in ('sum', 'prod') else 0.9) * S
        for it in bb.items:
            it['y'] -= 0.1 * S
    else:
        bb = _mx_lay(base, S, color)
    sb = _mx_lay(sub, ss, color) if sub else None
    if sup is not None and sup[0] == 'row' and len(sup[1]) == 1 and sup[1][0][0] == 'atom' and sup[1][0][2] == 'deg' and not sub:
        ring = _mx_ring(S, color, raised=True)
        its = list(bb.items) + _mx_shift(ring, bb.w - 0.1 * S, 0)
        return _MxBox(bb.w - 0.1 * S + ring.w, max(bb.up, 0.56 * S), bb.dn, its)
    sp = _mx_lay(sup, ss, color) if sup else None
    limits = big and nm in _MX_LIMITS
    if limits:
        w = max(bb.w, sb.w if sb else 0, sp.w if sp else 0)
        its = _mx_shift(bb, (w - bb.w) / 2, 0)
        up, dn = bb.up, bb.dn
        gap = 0.04 * S
        if sp:
            its += _mx_shift(sp, (w - sp.w) / 2, -(bb.up + gap + sp.dn)); up = bb.up + gap + sp.up + sp.dn
        if sb:
            its += _mx_shift(sb, (w - sb.w) / 2, bb.dn + gap + sb.up); dn = bb.dn + gap + sb.up + sb.dn
        return _MxBox(w, up, dn, its)
    its = list(bb.items)
    x = bb.w - (0.0 if isbig else 0.02 * S)
    w, up, dn = x, bb.up, bb.dn
    yup = -max(0.335 * S, bb.up * 0.75 - 0.265 * S) if not isbig else -(bb.up * 0.7)
    ydn = max(0.27 * S, bb.dn * 0.8 - 0.1 * S) if not isbig else bb.dn * 0.7
    if base[0] == 'atom' and base[2] in ('num', 'var', 'text', 'sym', 'close', 'open', 'op'):
        pass
    if sp:
        its += _mx_shift(sp, x, yup); w = max(w, x + sp.w); up = max(up, -yup + sp.up)
    if sb:
        its += _mx_shift(sb, x, ydn); w = max(w, x + sb.w); dn = max(dn, ydn + sb.dn)
    return _MxBox(w + 0.04 * S, up, dn, its)


def _mx_delims(ld, body, rd, S, color):
    H = body.up + body.dn
    big = H > 1.35 * S
    pad = (0.24 if big else 0.12) * S
    sw = max(1.8, S * 0.06)
    its, x = [], 0.0

    def one(ch, x0, left):
        if not ch:
            return [], 0.0
        if not big:
            b = _mx_atom_box(ch, S, 'sym', color)
            return _mx_shift(b, x0, 0), b.w
        top, bot = -body.up - 0.08 * S, body.dn + 0.08 * S
        wd = 0.34 * S
        m = (top + bot) / 2
        f = lambda a: x0 + wd * a
        if ch in '()':
            sgn = 1 if ch == '(' else -1
            pts = []
            for j in range(13):
                u = j / 12.0
                bulge = (2 * u - 1) ** 2
                xx = (0.15 + 0.7 * bulge) if ch == '(' else (0.85 - 0.7 * bulge)
                pts.append((f(xx), top + (bot - top) * u))
        elif ch == '[':
            pts = [(f(.8), top), (f(.15), top), (f(.15), bot), (f(.8), bot)]
        elif ch == ']':
            pts = [(f(.2), top), (f(.85), top), (f(.85), bot), (f(.2), bot)]
        elif ch == '⌈':
            pts = [(f(.8), top), (f(.15), top), (f(.15), bot)]
        elif ch == '⌊':
            pts = [(f(.15), top), (f(.15), bot), (f(.8), bot)]
        elif ch == '⌉':
            pts = [(f(.2), top), (f(.85), top), (f(.85), bot)]
        elif ch == '⌋':
            pts = [(f(.85), top), (f(.85), bot), (f(.2), bot)]
        elif ch in '|‖':
            return [dict(t='l', x1=f(.5), y1=top, x2=f(.5), y2=bot, w=sw, key=ch, color=color)], wd
        elif ch == '{':
            d = 0.08 * (bot - top)
            pts = [(f(.85), top), (f(.5), top + d), (f(.5), m - d), (f(.15), m), (f(.5), m + d), (f(.5), bot - d), (f(.85), bot)]
        elif ch == '}':
            d = 0.08 * (bot - top)
            pts = [(f(.15), top), (f(.5), top + d), (f(.5), m - d), (f(.85), m), (f(.5), m + d), (f(.5), bot - d), (f(.15), bot)]
        elif ch == '⟨':
            pts = [(f(.8), top), (f(.2), m), (f(.8), bot)]
        elif ch == '⟩':
            pts = [(f(.2), top), (f(.8), m), (f(.2), bot)]
        else:
            b = _mx_atom_box(ch, S, 'sym', color)
            return _mx_shift(b, x0, 0), b.w
        return [dict(t='p', pts=pts, w=sw, key=ch, color=color)], wd
    l_its, lw = one(ld, 0.0, True)
    its += l_its
    x = lw + (pad if ld else 0)
    its += _mx_shift(body, x, 0)
    x += body.w + (pad if rd else 0)
    r_its, rw = one(rd, x, False)
    its += r_its
    x += rw
    return _MxBox(x, max(body.up, 0.56 * S) + (0.08 * S if big else 0), max(body.dn, 0.56 * S) + (0.08 * S if big else 0), its)


def _mx_matrix(node, S, color):
    _, name, rows = node
    cells = [[_mx_lay(c, S, color) for c in r] for r in rows]
    if not cells:
        return _MxBox()
    nc = max(len(r) for r in cells)
    cwid = [max([r[j].w for r in cells if j < len(r)] or [0]) for j in range(nc)]
    cg, rg = 0.95 * S, 0.3 * S
    rh = [(max(c.up for c in r), max(c.dn for c in r)) for r in cells]
    left = name == 'cases'
    its, ys, ytop = [], [], 0.0
    for i in range(len(cells)):
        ys.append(ytop + rh[i][0]); ytop += rh[i][0] + rh[i][1] + rg
    total = ytop - rg
    mid = total / 2.0
    x = 0.0
    xs = []
    for j in range(nc):
        xs.append(x)
        x += cwid[j] + cg
    w = x - cg
    for i, r in enumerate(cells):
        for j, c in enumerate(r):
            dx = xs[j] + (0 if left else (cwid[j] - c.w) / 2)
            its += _mx_shift(c, dx, ys[i] - mid)
    body = _MxBox(w, mid, total - mid, its)
    ld, rd = {'pmatrix': ('(', ')'), 'bmatrix': ('[', ']'), 'Bmatrix': ('{', '}'), 'vmatrix': ('|', '|'), 'Vmatrix': ('‖', '‖'), 'cases': ('{', ''), 'matrix': ('', ''), 'array': ('', '')}.get(name, ('', ''))
    body.up, body.dn = max(body.up, 0.6 * S), max(body.dn, 0.6 * S)
    return _mx_delims(ld, body, rd, S, color) if (ld or rd) else body


def _mx_parse_layout(src, size, color):
    p = _MxParse(src)
    nodes = []
    while p.peek()[0] != 'end':
        nodes.append(p.row())
        if p.peek()[0] in ('}', '&'):
            p.eat()
        elif p.peek() == ('cmd', '\\'):
            p.eat()
    row = nodes[0] if len(nodes) == 1 else ('row', nodes)
    return _mx_lay(row, float(size), color)


class _FPart:
    __slots__ = ('kind', 'key', 'obj', 'x', 'y', 'x2', 'y2', 'size', 'color', 'hw')

    def __init__(self, kind, key, obj, x, y, x2=0.0, y2=0.0, size=0.0, color='white', hw=0.0):
        self.kind, self.key, self.obj, self.x, self.y, self.x2, self.y2, self.size, self.color, self.hw = kind, key, obj, x, y, x2, y2, size, color, hw


class Formula(Group):
    """a typeset formula (LaTeX-like source).  f = s.math(r'\\frac{a}{b}', x, y, size=44)
        f.write(1.5)  f.fade_in()  f.create()             appear (write = left to right)
        g = f.to(r'...', dur=1.0)                          morph into another formula (equal symbols glide)
        f.color('x', 'yellow')  f.flash('x')  f['x']        work on every symbol 'x' (or a 2+ letter name like 'sin')
        f.box('x')                                         draw a rounded box around symbol(s)
    Supported: ^ _  \\frac \\sqrt[n]{} \\sum \\prod \\int \\lim (limits), \\left( \\right), pmatrix bmatrix vmatrix cases
    (\\begin{pmatrix} a & b \\\\ c & d \\end{pmatrix}), \\vec \\hat \\bar \\overline \\underline, \\text{}, \\color{red}{..},
    greek letters, \\le \\ge \\ne \\approx \\to \\infty \\partial \\nabla \\in \\cup \\cap \\mathbb{R} \\cdot \\times ..."""
    def __init__(self, scene, src, x, y, size=40, color='white', show=True, _box=None, anchor='center'):
        Group.__init__(self, scene, [])
        self.src, self.size, self.color = src, float(size), color
        box = _box or _mx_parse_layout(src, size, color)
        self.box = box
        self.parts = []
        cx, cy = float(x), float(y)
        yc = (box.dn - box.up) / 2.0
        ox = cx - box.w / 2.0 if anchor == 'center' else cx if anchor == 'left' else cx - box.w
        oy = cy - yc
        self.cx, self.cy, self.w = ox + box.w / 2.0, cy, box.w
        for it in box.items:
            t = it['t']
            if t == 't':
                o = scene.label(it['text'], ox + it['x'], oy + it['y'], size=it['size'], color=it['color'], show=False)
                if it.get('style'):
                    o.p0[_AZ] = o.cur[_AZ] = 1.0
                self.parts.append(_FPart('t', it['key'], o, ox + it['x'], oy + it['y'], size=it['size'], color=it['color'], hw=it.get('hw', it['size'] * 0.3)))
            elif t == 'l':
                o = scene.line(ox + it['x1'], oy + it['y1'], ox + it['x2'], oy + it['y2'], stroke=it['color'], width=it['w'], show=False)
                self.parts.append(_FPart('l', it['key'], o, ox + it['x1'], oy + it['y1'], ox + it['x2'], oy + it['y2'], color=it['color']))
            elif t == 'a':
                o = scene.arrow(ox + it['x1'], oy + it['y1'], ox + it['x2'], oy + it['y2'], stroke=it['color'], width=it['w'], head=max(8, size * 0.22), show=False)
                self.parts.append(_FPart('l', it['key'], o, ox + it['x1'], oy + it['y1'], ox + it['x2'], oy + it['y2'], color=it['color']))
            else:
                pts = [(ox + a, oy + b) for a, b in it['pts']]
                o = scene.polyline(pts, stroke=it['color'], width=it['w'], show=False)
                self.parts.append(_FPart('p', it['key'], o, o.x, o.y, color=it['color']))
        self.items = [p.obj for p in self.parts]
        if show:
            self.show()

    def bbox(self):
        """tight box around the glyphs (uses the real glyph widths, follows moves made by .to())"""
        bs = []
        for p in self.parts:
            o = p.obj
            if p.kind == 't':
                x, y = o.cur[_X], o.cur[_Y]
                bs.append((x - p.hw, y - p.size * 0.5, x + p.hw, y + p.size * 0.5))
            else:
                bs.append(o.bbox())
        if not bs:
            return (0.0, 0.0, 0.0, 0.0)
        return (min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs), max(b[3] for b in bs))

    bounds = bbox

    # ---- selection ----
    def __getitem__(self, key):
        return Group(self.s, [p.obj for p in self.parts if p.key == key or (isinstance(key, (list, tuple)) and p.key in key)])

    def keys(self):
        return [p.key for p in self.parts if p.kind == 't']

    def color_part(self, key, color, dur=0.4):
        g = self[key]
        if g.items:
            g.recolor(fill=color, stroke=color, dur=dur)
        return self

    def tint(self, key, color='yellow', dur=0.4):
        """recolour every symbol equal to `key`"""
        return self.color_part(key, color, dur)

    def flash(self, key=None, color='yellow', dur=0.6):
        if key is None:
            return Group.flash(self, color, dur)
        g = self[key]
        if g.items:
            g.flash(color, dur)
        return self

    def box_around(self, key=None, color='yellow', pad=14, radius=8, dur=0.5, width=2.5):
        """a rounded rectangle around one symbol / the whole formula"""
        g = self if key is None else self[key]
        b = g.bbox()
        r = self.s.rect((b[0] + b[2]) / 2, (b[1] + b[3]) / 2, b[2] - b[0] + 2 * pad, b[3] - b[1] + 2 * pad, stroke=color, width=width, radius=radius, show=False)
        r.create(dur)
        return r

    # ---- appearing ----
    def write(self, dur=1.2):
        """reveal left to right"""
        order = sorted(self.parts, key=lambda p: (p.x if p.kind != 'l' else min(p.x, p.x2)))
        n = len(order)
        if n == 0:
            return self
        step = dur / n
        _stagger(self.s, n, step, lambda i: order[i].obj.fade_in(min(0.35, dur)))
        return self

    def create(self, dur=0.8, lag=0.0):
        return Group.create(self, dur, lag)

    # ---- morphing ----
    def to(self, src, dur=1.0, ease='smooth', color=None, anchor=None, x=None, y=None, size=None):
        """morph into another formula: equal symbols move to their new place, others fade out / in.
        Returns the new Formula (use it for the next step)."""
        s = self.s
        nx = self.cx if x is None else x
        ny = self.cy if y is None else y
        new = Formula(s, src, nx, ny, size or self.size, color or self.color, show=False, anchor='center')
        # match tokens in order: text parts by key, lines by order, polylines by key
        used = set()
        pairs = []
        for j, q in enumerate(new.parts):
            best = None
            for i, p in enumerate(self.parts):
                if i in used or p.key != q.key or p.kind != q.kind or p.kind == 'p':
                    continue
                best = i
                break
            if best is not None:
                used.add(best); pairs.append((best, j))
        # keep the pairing order-preserving where possible (avoid crossing for repeated keys)
        pairs.sort(key=lambda t: t[1])
        matched_new = {j for _, j in pairs}
        with s.together():
            for i, j in pairs:
                p, q = self.parts[i], new.parts[j]
                o = p.obj
                if p.kind == 't':
                    o.move_to(q.x, q.y, dur, ease)
                    if abs(p.size - q.size) > 0.5:
                        o._on(); o._tw(_SIZE, q.size, dur, ease)
                    if p.color != q.color:
                        o.recolor(fill=q.color, dur=dur)
                elif p.kind == 'l':
                    o.move_to(q.x, q.y, dur, ease); o.aim(q.x2, q.y2, dur, ease)
                try:
                    s.objs.remove(q.obj)
                except ValueError:
                    pass
                new.parts[j].obj = o
            for i, p in enumerate(self.parts):
                if i not in used:
                    p.obj.fade_out(dur * 0.6)
            for j, q in enumerate(new.parts):
                if j not in matched_new:
                    q.obj.fade_in(dur * 0.6)
        new.items = [p.obj for p in new.parts]
        return new


def _mx_math(self, src, x=None, y=None, size=40, color='white', show=True, anchor='center'):
    """typeset a formula centred at (x, y) -> Formula"""
    W, H = self.size
    return Formula(self, src, W / 2 if x is None else x, H / 2 if y is None else y, size, color, show, anchor=anchor)


def _derive(self, steps, notes=None, x=None, y=None, size=40, gap=None, mode='stack', hold=1.0, dur=0.9, color='white', note_color='yellow',
            align='=', first_dur=1.2, note_size=None, clear=True):
    """show the steps of a derivation.
        mode='stack'   each line appears under the previous one, '=' signs lined up, with a note on the right
        mode='morph'   one line that transforms in place  (equal symbols glide)
    notes[i] explains the move from steps[i] to steps[i+1].   Returns the list of Formulas."""
    W, H = self.size
    if clear:
        self.clear_stage()
    x = W / 2 if x is None else x
    notes = list(notes or [])
    out = []
    note_size = note_size or max(18, int(size * 0.5))
    if mode == 'morph':
        y = H / 2 if y is None else y
        f = self.math(steps[0], x, y, size, color, show=False)
        f.write(first_dur)
        out.append(f)
        for i, st in enumerate(steps[1:]):
            self.wait(hold)
            nt = None
            with self.together():
                g = f.to(st, dur)
                if i < len(notes) and notes[i]:
                    b = g.bbox()
                    nt = self.label(notes[i], x, b[3] + size * 0.9, size=note_size, color=note_color, show=False)
                    nt.fade_in(dur * 0.8)
            self.wait(hold * 0.6)
            if nt is not None:
                nt.fade_out(0.3)
            f = g
            out.append(f)
        return out
    n = len(steps)
    boxes = [_mx_parse_layout(st, size, color) for st in steps]
    pad = gap if gap else size * 0.55
    tot = sum(b.up + b.dn for b in boxes) + pad * (n - 1)
    cy = (H / 2 - tot / 2) if y is None else y - tot / 2
    fs, yy = [], cy
    for st, bx in zip(steps, boxes):
        yy += bx.up
        fs.append(Formula(self, st, x, yy, size, color, show=False, _box=bx))
        yy += bx.dn + pad
    # line the steps up: on the first '=' when the first line has one, otherwise on the left edge
    def eqx(f):
        for p in f.parts:
            if p.kind == 't' and p.key == align:
                return p.x
        return None

    def left(f):
        return min([p.x - p.size * 0.3 for p in f.parts if p.kind == 't'] or [f.cx - f.w / 2])
    ref = fs[0]
    use_eq = eqx(ref) is not None and ref.parts[0].key != align
    for f in fs[1:]:
        d = (eqx(ref) - eqx(f)) if (use_eq and eqx(f) is not None) else (left(ref) - left(f))
        if abs(d) > 0.01:
            for p in f.parts:
                o = p.obj
                for ob in (o.cur, o.p0):
                    ob[_X] += d
                    if p.kind == 'l':
                        ob[_X2] += d
    allb = [f.bbox() for f in fs]
    dx = x - (min(b[0] for b in allb) + max(b[2] for b in allb)) / 2.0
    if abs(dx) > 0.01:
        for f in fs:
            for p in f.parts:
                for ob in (p.obj.cur, p.obj.p0):
                    ob[_X] += dx
                    if p.kind == 'l':
                        ob[_X2] += dx
    fs[0].write(first_dur)
    out.append(fs[0])
    for i in range(1, n):
        self.wait(hold * 0.5)
        with self.together():
            fs[i].fade_in(dur)
            if i - 1 < len(notes) and notes[i - 1]:
                b = fs[i].bbox()
                self.label(notes[i - 1], b[2] + 40, fs[i].cy - size * 0.55, size=note_size, color=note_color, align='left', show=False).fade_in(dur)
        out.append(fs[i])
    self.wait(hold)
    return out


Scene.math = _mx_math
Scene.derive = _derive


# ============================================================================================
# Basics: number line, fractions, area model, long division, Pythagorean theorem
# ============================================================================================
class NumberLine(Group):
    """nl = s.number_line((-5, 5, 1), y=300, width=900);  nl.create()
        nl.point(2, 'yellow', label='a')        a dot on the line (returns the dot)
        nl.hop(2, 5, label='+3')                an arc from 2 to 5 (addition / subtraction as jumps)
        nl.interval(1, 4, left='closed', right='open', color='green')       nl.interval(2, None)  -> to infinity
        nl.c2p(v) -> (x, y) pixels"""
    def __init__(self, scene, rng=(-5, 5, 1), x=None, y=None, width=900, color='gray', numbers=True, label_size=None, show=False):
        Group.__init__(self, scene, [])
        W, H = scene.size
        self.lo, self.hi = float(rng[0]), float(rng[1])
        self.step = float(rng[2]) if len(rng) > 2 else 1.0
        self.cx, self.cy, self.width = float(W / 2 if x is None else x), float(H / 2 if y is None else y), float(width)
        self.ls = label_size or max(16, int(scene.size[1] / 32))
        self.color = color
        main = scene.arrow(self.cx - self.width / 2 - 20, self.cy, self.cx + self.width / 2 + 20, self.cy, stroke=color, width=3, head=14, show=False)
        self.items.append(main)
        n = int(round((self.hi - self.lo) / self.step))
        for i in range(n + 1):
            v = self.lo + i * self.step
            px, py = self.c2p(v)
            self.items.append(scene.line(px, py - 9, px, py + 9, stroke=color, width=2.5, show=False))
            if numbers:
                txt = ('%g' % v).replace('-', '−')
                self.items.append(scene.label(txt, px, py + 14 + self.ls * 0.8, size=self.ls, color='white', show=False))

    def c2p(self, v):
        return self.cx - self.width / 2 + (float(v) - self.lo) / (self.hi - self.lo) * self.width, self.cy

    def point(self, v, color='yellow', label=None, r=9, above=True):
        px, py = self.c2p(v)
        d = self.s.dot(px, py, r=r, fill=color, show=False)
        if label is not None:
            t = self.s.label(str(label), px, py - (28 if above else -34) - self.ls * 0.3, size=self.ls * 1.1, color=color, show=False)
            d.label = t
            d.fade_in(0.4)
            t.fade_in(0.4)
        else:
            d.pop(0.4)
        return d

    def hop(self, a, b, label=None, color='orange', dur=0.8, height=None):
        import math
        x0, y0 = self.c2p(a); x1, y1 = self.c2p(b)
        h = height if height is not None else max(40, min(110, abs(x1 - x0) * 0.35))
        n = 24
        pts = []
        for i in range(n + 1):
            u = i / float(n)
            pts.append((x0 + (x1 - x0) * u, y0 - 12 - h * 4 * u * (1 - u)))
        arc = self.s.polyline(pts, stroke=color, width=3.5, show=False)
        sgn = 1 if x1 >= x0 else -1
        head = self.s.arrow(pts[-3][0], pts[-3][1], x1, y1 - 10, stroke=color, width=3.5, head=14, show=False)
        lab = self.s.label(str(label), (x0 + x1) / 2, y0 - 12 - h - 22, size=self.ls * 1.15, color=color, show=False) if label is not None else None
        with self.s.together():
            arc.create(dur)
            if lab is not None:
                lab.fade_in(dur)
        head.fade_in(0.15)
        g = Group(self.s, [o for o in (arc, head, lab) if o is not None])
        return g

    def interval(self, a, b, left='closed', right='closed', color='green', dur=0.8):
        s = self.s
        x0 = self.c2p(a)[0] if a is not None else self.cx - self.width / 2 - 20
        x1 = self.c2p(b)[0] if b is not None else self.cx + self.width / 2 + 20
        y = self.cy
        bar = s.line(x0, y, x1, y, stroke=color, width=8, show=False)
        items = [bar]
        for v, kind, px in ((a, left, x0), (b, right, x1)):
            if v is None:
                continue
            items.append(s.circle(px, y, 10, fill=(color if kind == 'closed' else '#1e2127'), stroke=color, width=3, show=False))
        bar.create(dur)
        for o in items[1:]:
            o.pop(0.3)
        return Group(s, items)


def _mx_number_line(self, rng=(-5, 5, 1), x=None, y=None, width=900, **kw):
    return NumberLine(self, rng, x, y, width, **kw)


class FractionViz(Group):
    """f = s.fraction(3, 4, kind='bar'|'pie', x=640, y=300, w=640)    f.create();  f.shade(2, 1)  (animate to 2/4)
        f.equiv(2)      cut every part in 2 -> 6/8, label morphs          f.label  (a Formula)"""
    def __init__(self, scene, n, d, kind='bar', x=None, y=None, w=640, h=None, color='blue', label=True, show=False, size=None):
        Group.__init__(self, scene, [])
        W, H = scene.size
        self.n, self.d, self.kind, self.color = n, d, kind, color
        self.cx, self.cy = float(W / 2 if x is None else x), float(H / 2 if y is None else y)
        self.w = float(w); self.h = float(h or (w / 5 if kind == 'bar' else w))
        self.cells, self.cuts = [], []
        self.fs = size or max(30, int(self.w / 9))
        if kind == 'bar':
            cw = self.w / d
            for i in range(d):
                c = scene.rect(self.cx - self.w / 2 + cw * (i + 0.5), self.cy, cw, self.h, fill=color, fill_opacity=0.0 if i >= n else 0.85, stroke='white', width=3, show=False)
                self.cells.append(c)
        else:
            import math
            r = self.w / 2
            for i in range(d):
                a0, a1 = -math.pi / 2 + 2 * math.pi * i / d, -math.pi / 2 + 2 * math.pi * (i + 1) / d
                pts = [(self.cx, self.cy)] + [(self.cx + r * math.cos(a0 + (a1 - a0) * k / 12.0), self.cy + r * math.sin(a0 + (a1 - a0) * k / 12.0)) for k in range(13)]
                c = scene.polygon(pts, fill=color, fill_opacity=0.0 if i >= n else 0.85, stroke='white', width=3, show=False)
                self.cells.append(c)
        self.items += self.cells
        self.label = None
        if label:
            self.label = Formula(scene, r'\frac{%d}{%d}' % (n, d), self.cx, self._label_y(), self.fs, 'white', show=False)
            self.items += self.label.items

    def _label_y(self):
        return self.cy + (self.h / 2 if self.kind == 'bar' else self.w / 2) + self.fs * 1.5

    def shade(self, n, dur=0.8):
        """animate the shaded parts to `n`"""
        with self.s.together():
            for i, c in enumerate(self.cells):
                c.recolor(fill=self.color, fill_opacity=0.85 if i < n else 0.0, dur=dur)
            if self.label is not None:
                self.label = self.label.to(r'\frac{%d}{%d}' % (n, self.d), dur)
        self.n = n
        return self

    def equiv(self, m, dur=1.0):
        """split every part into m equal pieces: n/d -> nm/dm"""
        import math
        s = self.s
        lines = []
        d = self.d
        for i in range(d):
            for k in range(1, m):
                u = (i + k / float(m)) / d
                if self.kind == 'bar':
                    px = self.cx - self.w / 2 + self.w * u
                    lines.append(s.line(px, self.cy - self.h / 2, px, self.cy + self.h / 2, stroke='white', width=2, show=False))
                else:
                    a = -math.pi / 2 + 2 * math.pi * u
                    lines.append(s.line(self.cx, self.cy, self.cx + self.w / 2 * math.cos(a), self.cy + self.w / 2 * math.sin(a), stroke='white', width=2, show=False))
        with s.together():
            for ln in lines:
                ln.create(dur)
            if self.label is not None:
                self.label = self.label.to(r'\frac{%d}{%d}' % (self.n * m, self.d * m), dur)
        self.cuts += lines
        self.items += lines
        self.n, self.d = self.n * m, self.d * m
        return self


def _mx_fraction(self, n, d, kind='bar', x=None, y=None, w=640, **kw):
    return FractionViz(self, n, d, kind, x, y, w, **kw)


def _mx_area_model(self, a, b, x=None, y=None, size=600, color='blue', hold=1.0, dur=0.8, clear=True):
    """multiplication as area:  s.area_model(23, 14)  splits both numbers by place value, shows the four
    partial products and adds them up"""
    W, H = self.size
    if clear:
        self.clear_stage()
    x = W / 2 - 60 if x is None else x
    y = H / 2 + 10 if y is None else y

    def parts(v):
        sv = str(int(v)); out = []
        for i, ch in enumerate(sv):
            if ch != '0':
                out.append(int(ch) * 10 ** (len(sv) - i - 1))
        return out or [0]
    pa, pb = parts(a), parts(b)
    tot_a, tot_b = float(sum(pa)), float(sum(pb))
    gw, gh = float(size), float(size) * 0.55
    mn = 0.2
    def widths(ps, total):
        raw = [max(p / total, mn) for p in ps]
        k = sum(raw)
        return [r / k for r in raw]
    wa, wb = widths(pa, tot_a), widths(pb, tot_b)
    x0, y0 = x - gw / 2, y - gh / 2
    fs = max(22, int(size / 12))
    items, cells = [], []
    cols = ['blue', 'green', 'orange', 'pink', 'purple', 'cyan']
    xs, cx_ = [], x0
    for wi in wa:
        xs.append((cx_, cx_ + gw * wi)); cx_ += gw * wi
    ys, cy_ = [], y0
    for hi in wb:
        ys.append((cy_, cy_ + gh * hi)); cy_ += gh * hi
    # factor labels
    with self.together():
        for i, p in enumerate(pa):
            items.append(self.label(str(p), (xs[i][0] + xs[i][1]) / 2, y0 - fs * 0.9, size=fs, color='yellow', show=False).fade_in(dur))
        for j, p in enumerate(pb):
            items.append(self.label(str(p), x0 - fs * 1.1, (ys[j][0] + ys[j][1]) / 2, size=fs, color='yellow', show=False).fade_in(dur))
    self.wait(0.3)
    prods = []
    k = 0
    for j, q in enumerate(pb):
        for i, p in enumerate(pa):
            r = self.rect((xs[i][0] + xs[i][1]) / 2, (ys[j][0] + ys[j][1]) / 2, xs[i][1] - xs[i][0], ys[j][1] - ys[j][0],
                          fill=cols[k % len(cols)], fill_opacity=0.35, stroke=cols[k % len(cols)], width=3, show=False)
            t = self.label('%d' % (p * q), (xs[i][0] + xs[i][1]) / 2, (ys[j][0] + ys[j][1]) / 2, size=fs, color='white', show=False)
            r.create(dur * 0.6)
            t.fade_in(dur * 0.5)
            items += [r, t]
            prods.append(p * q)
            k += 1
    self.wait(0.4)
    eq = r'%d \times %d = ' % (a, b) + ' + '.join(str(p) for p in prods) + ' = %d' % (a * b)
    f = Formula(self, eq, W / 2, y0 + gh + fs * 2.4, int(fs * 1.3), 'white', show=False)
    f.write(1.2)
    self.wait(hold)
    return Group(self, items + f.items)


def _mx_long_division(self, dividend, divisor, x=None, y=None, size=44, hold=1.0, step=0.9, clear=True):
    """long division, digit by digit:  s.long_division(7258, 6)"""
    W, H = self.size
    if clear:
        self.clear_stage()
    ds = str(int(dividend)); dv = int(divisor)
    n = len(ds)
    cw = 0.602 * size
    rowh = size * 1.3
    x0 = (W / 2 - n * cw / 2 + (len(str(dv)) + 1) * cw / 2) if x is None else x
    if y is None:
        size = min(size, (H * 0.86 - H * 0.08) / (1.3 * (2 * n + 3)))
        rowh = size * 1.3
        cw = 0.602 * size
        x0 = (W / 2 - n * cw / 2 + (len(str(dv)) + 1) * cw / 2) if x is None else x
    y0 = (H * 0.08 + rowh * 0.5) if y is None else y
    lab = lambda t, cx, row, col='white': self.label(t, cx, y0 + rowh * row, size=size, color=col, show=False)
    col_x = lambda i: x0 + i * cw + cw / 2
    div_lbl = lab(str(dv), x0 - cw * 0.9 - len(str(dv)) * cw / 2, 1, 'yellow')
    br = self.polyline([(x0 + n * cw + 6, y0 + rowh * 0.5), (x0 - cw * 0.4, y0 + rowh * 0.5), (x0 - cw * 0.4, y0 + rowh * 1.5)], stroke='white', width=3, show=False)
    digs = [lab(ch, col_x(i), 1) for i, ch in enumerate(ds)]
    with self.together():
        div_lbl.fade_in(0.5); br.create(0.6)
        for d_ in digs:
            d_.fade_in(0.5)
    items = [div_lbl, br] + digs
    self.wait(0.4)
    rem, base, started, q_str = 0, 1, False, ''
    for i in range(n):
        cur = rem * 10 + int(ds[i])
        if not started and cur < dv and i < n - 1:
            rem = cur
            continue
        started = True
        q = cur // dv
        prod = q * dv
        q_str += str(q)
        qt = lab(str(q), col_x(i), 0, 'green')
        qt.fade_in(step * 0.4)
        ps = str(prod)
        prow = base + 1
        pl = [lab(ch, col_x(i - (len(ps) - 1) + k), prow, 'orange') for k, ch in enumerate(ps)]
        mn = lab('−', col_x(i - len(ps)), prow, 'orange')
        with self.together():
            for o in pl:
                o.fade_in(step * 0.5)
            mn.fade_in(step * 0.5)
        w = max(len(ps), len(str(cur)))
        ln = self.line(col_x(i - w) + cw * 0.3, y0 + rowh * (prow + 0.5), col_x(i) + cw * 0.5, y0 + rowh * (prow + 0.5), stroke='white', width=2.5, show=False)
        ln.create(step * 0.3)
        rem = cur - prod
        rs = str(rem)
        rrow = prow + 1
        rl = [lab(ch, col_x(i - (len(rs) - 1) + k), rrow) for k, ch in enumerate(rs)]
        with self.together():
            for o in rl:
                o.fade_in(step * 0.5)
        items += [qt] + pl + [mn, ln] + rl
        self.wait(step * 0.3)
        if i + 1 < n:
            nd = lab(ds[i + 1], col_x(i + 1), rrow, 'yellow')
            nd.fade_in(step * 0.4)
            items.append(nd)
            self.wait(step * 0.3)
        base = rrow
    res = r'%s \div %d = %s' % (ds, dv, q_str.lstrip('0') or '0') + (r' \ \text{R} \ %d' % rem if rem else '')
    f = Formula(self, res, W / 2, y0 + rowh * (base + 1.8), int(size * 0.9), 'white', show=False)
    f.write(1.0)
    self.wait(hold)
    return Group(self, items + f.items)


Scene.number_line = _mx_number_line
Scene.fraction = _mx_fraction
Scene.area_model = _mx_area_model
Scene.long_division = _mx_long_division


def _mx_pythagoras(self, a=3, b=4, x=None, y=None, unit=None, hold=1.0, dur=1.6, clear=True):
    """Pythagorean theorem by rearrangement: four equal right triangles in a square of side a+b leave a c-square;
    they slide to leave an a-square and a b-square.   s.pythagoras(3, 4)"""
    import math
    W, H = self.size
    if clear:
        self.clear_stage()
    a, b = float(a), float(b)
    L = a + b
    k = unit or min((H * 0.62) / L, (W * 0.5) / L)
    cx0 = (W / 2 - 40) if x is None else x
    cy0 = (H / 2 + 10) if y is None else y
    ox, oy = cx0 - L * k / 2, cy0 - L * k / 2
    P = lambda p: (ox + p[0] * k, oy + p[1] * k)
    frame = self.rect(cx0, cy0, L * k, L * k, stroke='white', width=3, show=False)
    frame.create(0.8)
    T = [[(0, 0), (a, 0), (0, b)], [(L, 0), (L, a), (a, 0)], [(L, L), (b, L), (L, a)], [(0, L), (0, b), (b, L)]]
    cols = ['blue', 'green', 'orange', 'pink']
    tri = []
    for i, t in enumerate(T):
        o = self.polygon([P(p) for p in t], fill=cols[i], fill_opacity=0.45, stroke=cols[i], width=3, show=False)
        tri.append(o)
    sq = self.polygon([P((a, 0)), P((L, a)), P((b, L)), P((0, b))], fill='yellow', fill_opacity=0.28, stroke='yellow', width=3, show=False)
    with self.together():
        for o in tri:
            o.fade_in(0.8)
    sq.fade_in(0.8)
    c = math.hypot(a, b)
    cl = self.math(r'c^2', *P((L / 2, L / 2)), size=int(max(26, k * 1.3)), color='yellow', show=False)
    cl.fade_in(0.5)
    self.wait(0.8)
    # target layout: a-square top-left, b-square bottom-right, triangles fill the two rectangles
    def canon(t):
        best = None
        for r in range(3):
            q = [t[(r + i) % 3] for i in range(3)]
            v1, v2 = (q[1][0] - q[0][0], q[1][1] - q[0][1]), (q[2][0] - q[0][0], q[2][1] - q[0][1])
            if abs(v1[0] * v2[0] + v1[1] * v2[1]) < 1e-6:
                la, lb = math.hypot(*v1), math.hypot(*v2)
                if abs(la - a) > 1e-6:
                    q = [q[0], q[2], q[1]]
                best = q
                break
        return best

    def cross(q):
        return (q[1][0] - q[0][0]) * (q[2][1] - q[0][1]) - (q[1][1] - q[0][1]) * (q[2][0] - q[0][0])
    targets = []
    for (rx, ry, rw, rh) in ((a, 0, b, a), (0, a, a, b)):
        cs = [(rx, ry), (rx + rw, ry), (rx + rw, ry + rh), (rx, ry + rh)]
        for diag in ((0, 2), (1, 3)):
            o1 = [cs[diag[0]], cs[diag[1]]]
            others = [c_ for c_ in cs if c_ not in o1]
            tris = [[o1[0], o1[1], others[0]], [o1[0], o1[1], others[1]]]
            cq = [canon(t) for t in tris]
            if all(cross(q) * cross(canon(T[0])) > 0 for q in cq):
                targets += cq
                break
    srcs = [canon(t) for t in T]
    if abs(a - b) < 1e-9:
        targets = targets or []
    with self.together():
        sq.fade_out(0.6); cl.fade_out(0.5)
    used = set()
    moves = []
    for i, q in enumerate(srcs):
        for j, r in enumerate(targets):
            if j in used:
                continue
            ang = math.degrees(math.atan2(r[1][1] - r[0][1], r[1][0] - r[0][0]) - math.atan2(q[1][1] - q[0][1], q[1][0] - q[0][0]))
            moves.append((i, j, ang, (sum(p[0] for p in r) / 3.0, sum(p[1] for p in r) / 3.0)))
            used.add(j)
            break
    with self.together():
        for i, j, ang, cen in moves:
            px, py = P(cen)
            tri[i].move_to(px, py, dur)
            tri[i].rotate(ang, dur)
    asq = self.rect(*P((a / 2, a / 2)), a * k, a * k, fill='purple', fill_opacity=0.35, stroke='purple', width=3, show=False)
    bsq = self.rect(*P((a + b / 2, a + b / 2)), b * k, b * k, fill='cyan', fill_opacity=0.35, stroke='cyan', width=3, show=False)
    al = self.math(r'a^2', *P((a / 2, a / 2)), size=int(max(26, k * 1.1)), show=False)
    bl = self.math(r'b^2', *P((a + b / 2, a + b / 2)), size=int(max(26, k * 1.1)), show=False)
    with self.together():
        asq.fade_in(0.7); bsq.fade_in(0.7); al.fade_in(0.7); bl.fade_in(0.7)
    self.wait(0.6)
    f = self.math(r'a^2 + b^2 = c^2', W - 250, H / 2 - 20, size=44, show=False)
    f.write(1.0)
    n = self.math(r'%g^2 + %g^2 = %g^2' % (a, b, c) if abs(c - round(c)) < 1e-9 else r'%g^2 + %g^2 = c^2' % (a, b), W - 250, H / 2 + 60, size=36, color='yellow', show=False)
    n.fade_in(0.8)
    self.wait(hold)
    return Group(self, [frame, asq, bsq] + tri + f.items + n.items + al.items + bl.items)


Scene.pythagoras = _mx_pythagoras


# ============================================================================================
# Geometry: constructions, triangle centres, transformations, unit circle
#   g = s.geometry(unit=70)            math coordinates (y up), origin at the centre unless x/y are given
#   A, B, C = g.point(-3,-1,'A'), g.point(3,-1,'B'), g.point(0,3,'C')
#   t = g.triangle(A, B, C);  t.centroid();  t.circumcenter();  t.incenter();  t.orthocenter();  t.euler_line()
# ============================================================================================
import math as _gm


class Pt:
    def __init__(self, g, x, y, name=None, dot=None, label=None, color='white'):
        self.g, self.x, self.y, self.name, self.dot, self.label, self.color = g, float(x), float(y), name, dot, label, color

    @property
    def px(self):
        return self.g.p2(self.x, self.y)

    def __iter__(self):
        return iter((self.x, self.y))

    def dist(self, o):
        return _gm.hypot(self.x - o.x, self.y - o.y)


def _g_xy(p):
    return (p.x, p.y) if isinstance(p, Pt) else (float(p[0]), float(p[1]))


class GeoPoly:
    def __init__(self, g, pts, obj, color):
        self.g, self.pts, self.obj, self.color = g, [tuple(map(float, p)) for p in pts], obj, color

    def _image(self, pts, color, dur, how, ghost=True):
        g = self.g
        o = g.s.polygon([g.p2(*p) for p in self.pts], fill=color, fill_opacity=0.35, stroke=color, width=3, show=False)
        o.fade_in(0.3)
        return GeoPoly(g, self.pts, o, color)

    def _go(self, new_pts, color, dur, rigid=None):
        g, s = self.g, self.g.s
        im = self._image(new_pts, color, dur, None)
        if rigid is None:
            ox, oy = im.obj.x, im.obj.y
            target = [g.p2(*p) for p in new_pts]
            im.obj.morph_pts([v for p in target for v in (p[0] - ox, p[1] - oy)], dur)
        else:
            cen, deg = rigid
            c0 = (sum(p[0] for p in self.pts) / len(self.pts), sum(p[1] for p in self.pts) / len(self.pts))
            c1 = (sum(p[0] for p in new_pts) / len(new_pts), sum(p[1] for p in new_pts) / len(new_pts))
            a0 = _gm.atan2(c0[1] - cen[1], c0[0] - cen[0])
            r = _gm.hypot(c0[0] - cen[0], c0[1] - cen[1])
            path = [g.p2(cen[0] + r * _gm.cos(a0 + _gm.radians(deg) * i / 24.0), cen[1] + r * _gm.sin(a0 + _gm.radians(deg) * i / 24.0)) for i in range(25)]
            with s.together():
                im.obj.follow(path, dur)
                im.obj.rotate(-deg, dur)
        im.pts = [tuple(map(float, p)) for p in new_pts]
        return im

    def reflect(self, A, B, color='orange', dur=1.2, show_line=True):
        (x0, y0), (x1, y1) = _g_xy(A), _g_xy(B)
        dx, dy = x1 - x0, y1 - y0
        n = dx * dx + dy * dy
        new = []
        for (x, y) in self.pts:
            t = ((x - x0) * dx + (y - y0) * dy) / n
            fx, fy = x0 + t * dx, y0 + t * dy
            new.append((2 * fx - x, 2 * fy - y))
        if show_line:
            self.g.line(A, B, color='gray', width=2, dur=0.5)
        return self._go(new, color, dur)

    def rotate(self, center, deg, color='orange', dur=1.4):
        cx, cy = _g_xy(center)
        c, s_ = _gm.cos(_gm.radians(deg)), _gm.sin(_gm.radians(deg))
        new = [(cx + (x - cx) * c - (y - cy) * s_, cy + (x - cx) * s_ + (y - cy) * c) for x, y in self.pts]
        return self._go(new, color, dur, rigid=((cx, cy), deg))

    def translate(self, dx, dy, color='orange', dur=1.0):
        new = [(x + dx, y + dy) for x, y in self.pts]
        im = self._image(new, color, dur, None)
        px0, py0 = self.g.p2(0, 0); px1, py1 = self.g.p2(dx, dy)
        im.obj.shift(px1 - px0, py1 - py0, dur)
        im.pts = new
        return im

    def dilate(self, center, k, color='orange', dur=1.2):
        cx, cy = _g_xy(center)
        return self._go([(cx + (x - cx) * k, cy + (y - cy) * k) for x, y in self.pts], color, dur)


class Tri:
    def __init__(self, g, A, B, C, poly):
        self.g, self.A, self.B, self.C, self.poly = g, A, B, C, poly

    def _tidy(self, lines, clean):
        """fade the construction lines out once the centre is marked (clean=False keeps them)"""
        if clean and lines:
            self.g.s.wait(0.5)
            with self.g.s.together():
                for o in lines:
                    o.fade_out(0.5)

    def sides(self):
        A, B, C = self.A, self.B, self.C
        return B.dist(C), C.dist(A), A.dist(B)

    def _mid(self, P, Q):
        return ((P.x + Q.x) / 2, (P.y + Q.y) / 2)

    def centroid(self, color='green', dur=0.6, clean=True):
        g, A, B, C = self.g, self.A, self.B, self.C
        L = []
        for P, Q, R in ((A, B, C), (B, C, A), (C, A, B)):
            m = self._mid(Q, R)
            L.append(g.seg(P, m, color=color, width=2.5, dur=dur, dashed=False))
        G = g.point((A.x + B.x + C.x) / 3, (A.y + B.y + C.y) / 3, 'G', color=color)
        self._tidy(L, clean)
        return G

    def circumcenter(self, color='cyan', dur=0.6, clean=True):
        g, A, B, C = self.g, self.A, self.B, self.C
        cons = []
        for P, Q in ((A, B), (B, C), (C, A)):
            mx, my = self._mid(P, Q)
            dx, dy = Q.x - P.x, Q.y - P.y
            L = _gm.hypot(dx, dy)
            nx, ny = -dy / L, dx / L
            cons.append(g.seg((mx - nx * 1.6, my - ny * 1.6), (mx + nx * 1.6, my + ny * 1.6), color=color, width=2.5, dur=dur))
        d = 2 * (A.x * (B.y - C.y) + B.x * (C.y - A.y) + C.x * (A.y - B.y))
        ux = ((A.x ** 2 + A.y ** 2) * (B.y - C.y) + (B.x ** 2 + B.y ** 2) * (C.y - A.y) + (C.x ** 2 + C.y ** 2) * (A.y - B.y)) / d
        uy = ((A.x ** 2 + A.y ** 2) * (C.x - B.x) + (B.x ** 2 + B.y ** 2) * (A.x - C.x) + (C.x ** 2 + C.y ** 2) * (B.x - A.x)) / d
        O = g.point(ux, uy, 'O', color=color)
        self._tidy(cons, clean)
        g.circle(O, r=_gm.hypot(A.x - ux, A.y - uy), color=color, dur=1.0)
        return O

    def incenter(self, color='yellow', dur=0.6, clean=True):
        g, A, B, C = self.g, self.A, self.B, self.C
        L = []
        a, b, c = self.sides()
        ix, iy = (a * A.x + b * B.x + c * C.x) / (a + b + c), (a * A.y + b * B.y + c * C.y) / (a + b + c)
        for P in (A, B, C):
            L.append(g.seg(P, (ix, iy), color=color, width=2.5, dur=dur))
        I = g.point(ix, iy, 'I', color=color)
        self._tidy(L, clean)
        area = abs((B.x - A.x) * (C.y - A.y) - (C.x - A.x) * (B.y - A.y)) / 2
        g.circle(I, r=2 * area / (a + b + c), color=color, dur=1.0)
        return I

    def orthocenter(self, color='pink', dur=0.6, clean=True):
        g, A, B, C = self.g, self.A, self.B, self.C
        feet, L = [], []
        for P, Q, R in ((A, B, C), (B, C, A), (C, A, B)):
            dx, dy = R.x - Q.x, R.y - Q.y
            t = ((P.x - Q.x) * dx + (P.y - Q.y) * dy) / (dx * dx + dy * dy)
            f = (Q.x + t * dx, Q.y + t * dy)
            L.append(g.seg(P, f, color=color, width=2.5, dur=dur))
            feet.append(f)
        # intersection of two altitudes
        (x1, y1), (x2, y2) = (A.x, A.y), feet[0]
        (x3, y3), (x4, y4) = (B.x, B.y), feet[1]
        den = (x1 - x2) * (y3 - y4) - (y1 - y2) * (x3 - x4)
        px = ((x1 * y2 - y1 * x2) * (x3 - x4) - (x1 - x2) * (x3 * y4 - y3 * x4)) / den
        py = ((x1 * y2 - y1 * x2) * (y3 - y4) - (y1 - y2) * (x3 * y4 - y3 * x4)) / den
        H = g.point(px, py, 'H', color=color)
        self._tidy(L, clean)
        return H

    def euler_line(self, G, O, H, color='white'):
        g = self.g
        dx, dy = H.x - O.x, H.y - O.y
        L = _gm.hypot(dx, dy) or 1.0
        return g.seg((O.x - dx / L * 1.2, O.y - dy / L * 1.2), (H.x + dx / L * 1.2, H.y + dy / L * 1.2), color=color, width=3, dur=0.9)


class Geo(Group):
    """geometry canvas with math coordinates (y up).  Everything animates when created."""
    def __init__(self, scene, x=None, y=None, unit=70, grid=False):
        Group.__init__(self, scene, [])
        W, H = scene.size
        self.cx, self.cy, self.unit = float(W / 2 if x is None else x), float(H / 2 if y is None else y), float(unit)
        if grid:
            for i in range(-int(W / unit), int(W / unit) + 1):
                px = self.cx + i * unit
                if 0 <= px <= W:
                    self.items.append(scene.line(px, 0, px, H, stroke='#3a3f4b', width=1, z=-2))
            for j in range(-int(H / unit), int(H / unit) + 1):
                py = self.cy + j * unit
                if 0 <= py <= H:
                    self.items.append(scene.line(0, py, W, py, stroke='#3a3f4b', width=1, z=-2))

    def p2(self, x, y):
        return self.cx + x * self.unit, self.cy - y * self.unit

    def point(self, x, y, name=None, color='white', r=7, dx=14, dy=-18, show=True):
        px, py = self.p2(x, y)
        d = self.s.dot(px, py, r=r, fill=color, show=False)
        lab = self.s.label(name, px + dx, py + dy, size=max(22, int(self.unit * 0.38)), color=color, show=False) if name else None
        p = Pt(self, x, y, name, d, lab, color)
        if show:
            d.pop(0.35)
            if lab is not None:
                lab.fade_in(0.35)
        self.items += [o for o in (d, lab) if o is not None]
        return p

    def seg(self, A, B, color='white', width=3, dur=0.7, dashed=False):
        (x0, y0), (x1, y1) = _g_xy(A), _g_xy(B)
        o = self.s.line(*self.p2(x0, y0), *self.p2(x1, y1), stroke=color, width=width, show=False)
        o.create(dur)
        self.items.append(o)
        return o

    def line(self, A, B, color='white', width=2.5, dur=0.7):
        (x0, y0), (x1, y1) = _g_xy(A), _g_xy(B)
        dx, dy = x1 - x0, y1 - y0
        L = _gm.hypot(dx, dy) or 1.0
        k = 2600.0 / self.unit
        return self.seg((x0 - dx / L * k, y0 - dy / L * k), (x0 + dx / L * k, y0 + dy / L * k), color, width, dur)

    def circle(self, C, r=None, through=None, color='white', width=3, dur=0.9, fill=None):
        cx, cy = _g_xy(C)
        if r is None:
            tx, ty = _g_xy(through)
            r = _gm.hypot(tx - cx, ty - cy)
        o = self.s.circle(*self.p2(cx, cy), r * self.unit, stroke=color, width=width, fill=fill, fill_opacity=0.15 if fill else None, show=False)
        o.create(dur)
        self.items.append(o)
        return o

    def poly(self, pts, color='blue', fill_opacity=0.3, dur=0.9, names=None):
        o = self.s.polygon([self.p2(*_g_xy(p)) for p in pts], fill=color, fill_opacity=fill_opacity, stroke=color, width=3, show=False)
        o.create(dur)
        self.items.append(o)
        return GeoPoly(self, [_g_xy(p) for p in pts], o, color)

    def triangle(self, A, B, C, color='blue', dur=0.9):
        poly = self.poly([A, B, C], color=color, dur=dur)
        return Tri(self, A, B, C, poly)

    def midpoint(self, A, B, name='M', color='yellow'):
        return self.point((A.x + B.x) / 2, (A.y + B.y) / 2, name, color=color)

    def angle(self, A, V, B, label=True, r=0.7, color='yellow', dur=0.6):
        ax, ay = _g_xy(A); vx, vy = _g_xy(V); bx, by = _g_xy(B)
        a0, a1 = _gm.atan2(ay - vy, ax - vx), _gm.atan2(by - vy, bx - vx)
        d = (a1 - a0 + _gm.pi) % (2 * _gm.pi) - _gm.pi
        deg = abs(_gm.degrees(d))
        items = []
        if abs(deg - 90) < 0.6:
            u = (_gm.cos(a0), _gm.sin(a0)); w = (_gm.cos(a1), _gm.sin(a1))
            k = r * 0.55
            pts = [self.p2(vx + u[0] * k, vy + u[1] * k), self.p2(vx + (u[0] + w[0]) * k, vy + (u[1] + w[1]) * k), self.p2(vx + w[0] * k, vy + w[1] * k)]
            arc = self.s.polyline(pts, stroke=color, width=3, show=False)
        else:
            pts = [self.p2(vx + r * _gm.cos(a0 + d * i / 20.0), vy + r * _gm.sin(a0 + d * i / 20.0)) for i in range(21)]
            arc = self.s.polyline(pts, stroke=color, width=3, show=False)
        arc.create(dur)
        items.append(arc)
        if label:
            txt = label if isinstance(label, str) else r'%.0f^\circ' % deg
            am = a0 + d / 2
            t = Formula(self.s, txt, *self.p2(vx + (r + 0.45) * _gm.cos(am), vy + (r + 0.45) * _gm.sin(am)), size=max(22, int(self.unit * 0.34)), color=color, show=False)
            t.fade_in(dur)
            items += t.items
        self.items += items
        return Group(self.s, items)

    def perp_bisector(self, A, B, color='cyan', clean=True):
        """compass-and-straightedge: two circles, their crossings, the line through them"""
        r = A.dist(B)
        c1 = self.circle(A, r=r, color='gray', dur=0.9, width=2)
        c2 = self.circle(B, r=r, color='gray', dur=0.9, width=2)
        mx, my = (A.x + B.x) / 2, (A.y + B.y) / 2
        dx, dy = B.x - A.x, B.y - A.y
        h = r * _gm.sqrt(3) / 2
        nx, ny = -dy / r, dx / r
        P = self.point(mx + nx * h, my + ny * h, None, color=color)
        Q = self.point(mx - nx * h, my - ny * h, None, color=color)
        ln = self.line(P, Q, color=color, dur=0.8)
        M = self.midpoint(A, B)
        if clean:
            with self.s.together():
                c1.fade_out(0.5); c2.fade_out(0.5)
        return ln, M


def _mx_geometry(self, x=None, y=None, unit=70, grid=False):
    return Geo(self, x, y, unit, grid)


_UC_EXACT = {0: ('0', '1'), 30: (r'\frac{1}{2}', r'\frac{\sqrt{3}}{2}'), 45: (r'\frac{\sqrt{2}}{2}', r'\frac{\sqrt{2}}{2}'),
             60: (r'\frac{\sqrt{3}}{2}', r'\frac{1}{2}'), 90: ('1', '0'), 120: (r'\frac{\sqrt{3}}{2}', r'-\frac{1}{2}'),
             135: (r'\frac{\sqrt{2}}{2}', r'-\frac{\sqrt{2}}{2}'), 150: (r'\frac{1}{2}', r'-\frac{\sqrt{3}}{2}'), 180: ('0', '-1'),
             210: (r'-\frac{1}{2}', r'-\frac{\sqrt{3}}{2}'), 225: (r'-\frac{\sqrt{2}}{2}', r'-\frac{\sqrt{2}}{2}'),
             240: (r'-\frac{\sqrt{3}}{2}', r'-\frac{1}{2}'), 270: ('-1', '0'), 300: (r'-\frac{\sqrt{3}}{2}', r'\frac{1}{2}'),
             315: (r'-\frac{\sqrt{2}}{2}', r'\frac{\sqrt{2}}{2}'), 330: (r'-\frac{1}{2}', r'\frac{\sqrt{3}}{2}'), 360: ('0', '1')}


def _mx_unit_circle(self, angles=(30, 45, 60, 90, 180), x=None, y=None, r=None, wave=True, hold=1.0, sweep=2.0, step=4, clear=True):
    """the unit circle: a radius sweeps to each angle, sin (red) and cos (blue) are the projections,
    exact values are shown, and sin traces its wave on the right."""
    W, H = self.size
    if clear:
        self.clear_stage()
    r = r or H * 0.27
    cx = (W * 0.27 if wave else W / 2) if x is None else x
    cy = H * 0.5 if y is None else y
    items = []
    ax1 = self.arrow(cx - r * 1.3, cy, cx + r * 1.3, cy, stroke='gray', width=2, show=False)
    ax2 = self.arrow(cx, cy + r * 1.25, cx, cy - r * 1.25, stroke='gray', width=2, show=False)
    circ = self.circle(cx, cy, r, stroke='white', width=3, show=False)
    with self.together():
        ax1.create(0.6); ax2.create(0.6); circ.create(1.2)
    items += [ax1, ax2, circ]
    wx0 = cx + r * 1.75
    wlen = W - wx0 - 50
    if wave:
        wa = self.arrow(wx0 - 10, cy, wx0 + wlen + 10, cy, stroke='gray', width=2, show=False)
        wb = self.arrow(wx0, cy + r * 1.25, wx0, cy - r * 1.25, stroke='gray', width=2, show=False)
        with self.together():
            wa.create(0.6); wb.create(0.6)
        items += [wa, wb]
        tl = self.label('θ', wx0 + wlen + 20, cy + 22, size=24, color='gray', show=False); tl.fade_in(0.4)
        items.append(tl)
    rad = self.line(cx, cy, cx + r, cy, stroke='yellow', width=4, show=False)
    dot = self.dot(cx + r, cy, r=8, fill='yellow', show=False)
    cosl = self.line(cx, cy, cx + r, cy, stroke='cyan', width=5, show=False)
    sinl = self.line(cx + r, cy, cx + r, cy, stroke='pink', width=5, show=False)
    wdot = self.dot(wx0, cy, r=7, fill='pink', show=False) if wave else None
    with self.together():
        for o in (rad, dot, cosl, sinl) + ((wdot,) if wave else ()):
            o.fade_in(0.4)
    items += [rad, dot, cosl, sinl] + ([wdot] if wave else [])
    ang_lbl = None
    val = None
    cur = 0
    prev_pt = (wx0, cy)
    for tgt in angles:
        n = max(2, int(abs(tgt - cur) / step))
        dt = sweep * abs(tgt - cur) / 90.0 / n if tgt != cur else 0.0
        for i in range(1, n + 1):
            a = cur + (tgt - cur) * i / n
            px, py = cx + r * _gm.cos(_gm.radians(a)), cy - r * _gm.sin(_gm.radians(a))
            with self.together():
                rad.aim(px, py, dt, 'linear'); dot.move_to(px, py, dt, 'linear')
                cosl.aim(px, cy, dt, 'linear')
                sinl.move_to(px, cy, dt, 'linear'); sinl.aim(px, py, dt, 'linear')
                if wave:
                    qx, qy = wx0 + wlen * _gm.radians(a) / (2 * _gm.pi), py
                    wdot.move_to(qx, qy, dt, 'linear')
                    seg = self.line(prev_pt[0], prev_pt[1], qx, qy, stroke='pink', width=3, show=False)
                    seg.fade_in(dt)
                    items.append(seg)
                    prev_pt = (qx, qy)
        cur = tgt
        s_t, c_t = _UC_EXACT.get(int(round(tgt)) % 361, (('%.3f' % _gm.sin(_gm.radians(tgt))), ('%.3f' % _gm.cos(_gm.radians(tgt)))))
        txt = r'\theta = %d^\circ \qquad \cos\theta = %s \qquad \sin\theta = %s' % (tgt, c_t, s_t)
        new = Formula(self, txt, W / 2, H - 55, 36, 'white', show=False)
        if val is None:
            new.fade_in(0.5)
        else:
            val = val.to(txt, 0.6)
            new = val
        val = new
        self.wait(hold)
    return Group(self, items + (val.items if val else []))


Scene.geometry = _mx_geometry
Scene.unit_circle = _mx_unit_circle


# ===================================================================================================
# Algebra: function explorer, balance-scale equation solving, graphical solving, systems, sequences
# ===================================================================================================
import re as _re_alg
from fractions import Fraction as _Fr


def _alg_prep(src):
    """'2x + 3' / '(x+1)(x-2)' / 'x^2'  ->  python source (implicit multiplication, ^ as power)"""
    t = str(src).replace('^', '**').replace('−', '-').replace('×', '*').replace('÷', '/')
    t = _re_alg.sub(r'(\d|\))\s*([A-Za-z_(])', r'\1*\2', t)
    t = _re_alg.sub(r'\)\s*\(', ')*(', t)
    return t


def _alg_fn(src, params=None, names=('x',)):
    """callable f(x, ...) from an expression string; params are extra named constants"""
    if callable(src):
        return src
    code = compile(_alg_prep(src), '<alg>', 'eval')
    consts = dict(params or {})

    def g(*a):
        env = dict(_GN)
        env.update(consts)
        env.update(zip(names, a))
        return eval(code, {'__builtins__': {}}, env)
    return g


def _fr_tex(v, signed=False):
    v = _Fr(v).limit_denominator(10000)
    if v.denominator == 1:
        s = str(abs(v.numerator))
    else:
        s = r'\frac{%d}{%d}' % (abs(v.numerator), v.denominator)
    return ('-' if v < 0 else ('+' if signed else '')) + s


def _lin_tex(a, c, v='x'):
    """a*v + c as TeX"""
    a, c = _Fr(a), _Fr(c)
    out = ''
    if a != 0:
        if a == 1:
            out = v
        elif a == -1:
            out = '-' + v
        else:
            out = _fr_tex(a) + v
    if c != 0 or not out:
        if not out:
            out = _fr_tex(c)
        else:
            out += (' - ' if c < 0 else ' + ') + _fr_tex(abs(c))
    return out


def _lin_parse(side):
    """a*x + c from a one-variable linear expression"""
    f = _alg_fn(side)
    c = f(0.0)
    a = f(1.0) - c
    return _Fr(a).limit_denominator(10000), _Fr(c).limit_denominator(10000)


def _alg_pop_note(txt, how):
    return txt


# ---------------------------------------------------------------------------------------------------
class Explorer(Group):
    """a function with live parameters:
        ex = s.function_explorer('a*x^2 + b*x + c', params={'a': 1, 'b': 0, 'c': 0}, y_range=(-6, 6, 2))
        ex.create()
        ex.sweep('a', -2, dur=3)          drag a smoothly from its current value to -2 (the curve follows)
        ex.set(b=2, c=-1, dur=1)          change several at once
        ex.mark_roots(); ex.mark_vertex()  roots / extreme point of the current curve"""
    def __init__(self, scene, expr, params, x_range, y_range, x, y, width, height, color, tex, size):
        Group.__init__(self, scene, [])
        self.s = scene
        self.expr = expr
        self.params = dict(params)
        self.names = list(params)
        self.color = color
        self.tex = tex
        W, H = scene.size
        self.ax = scene.axes(x_range=x_range, y_range=y_range, x=x, y=y, width=width, height=height)
        self.plot = self.ax.plot(lambda t: self._f(t), color=color)
        self.size = size
        by = self.ax.cy - height / 2 - size * 0.7
        self.readout = scene.label(self._readout(), self.ax.cx, by, size=size, color='yellow', show=False)
        self.title = scene.math(self._title(), self.ax.cx, by - size * 1.6, size * 1.15, 'white', show=False) if tex else None
        self.marks = []
        self.items = [self.readout] + ([self.title] if self.title is not None else [])

    def _f(self, t, params=None):
        return _alg_fn(self.expr, params or self.params)(t)

    def _readout(self, params=None):
        p = params or self.params
        return '    '.join('%s = %s' % (k, _fmt(p[k])) for k in self.names)

    def _title(self, params=None):
        p = params or self.params
        t = self.tex
        for k in self.names:
            v = p[k]
            vs = _fmt(round(v, 2)).replace('-', '')
            v = -1 if p[k] < 0 else 1
            t = t.replace('{%s}' % k, vs if v >= 0 else '(-%s)' % vs)
        return t

    def create(self, dur=1.2):
        self.ax.create(dur)
        self.plot.create(dur)
        with self.s.together():
            for o in self.items:
                if isinstance(o, Formula):
                    o.write(0.8)
                else:
                    o.fade_in(0.6)
        return self

    def _apply(self, new, dur, ease='smooth'):
        """morph the curve to the parameter values in `new`, updating the readout on the way"""
        old = dict(self.params)
        n = max(6, int(dur * 8))
        for i in range(1, n + 1):
            u = _ease_py(ease, i / float(n))
            cur = {k: old[k] + (new[k] - old[k]) * u for k in self.names}
            fn = (lambda p: (lambda t: _alg_fn(self.expr, p)(t)))(cur)
            with self.s.together():
                self.plot.morph_to(fn, dur / n, 'linear')
                self.readout.set_text(self._readout(cur), 'cut')
        self.params = dict(new)
        if self.title is not None:
            self.title = self.title.to(self._title(), 0.4)
            self.items[-1] = self.title

    def sweep(self, name, to, dur=3.0, ease='smooth'):
        new = dict(self.params)
        new[name] = float(to)
        self._apply(new, dur, ease)
        return self

    def set(self, dur=1.0, **vals):
        new = dict(self.params)
        for k, v in vals.items():
            new[k] = float(v)
        self._apply(new, dur)
        return self

    def mark_roots(self, color='green'):
        pts = _alg_roots(lambda t: self._f(t), self.ax.xmin, self.ax.xmax)
        ds = []
        for r in pts:
            px, py = self.ax.c2p(r, 0)
            ds.append(self.s.dot(px, py, r=8, fill=color, show=False))
            ds.append(self.s.label('x = %s' % _fmt(round(r, 3)), px, py + 26, size=max(16, self.size * 0.55), color=color, show=False))
        with self.s.together():
            for d in ds:
                d.fade_in(0.5)
        self.marks += ds
        return Group(self.s, ds)

    def mark_vertex(self, color='orange'):
        best, bx = None, None
        n = 400
        for i in range(n + 1):
            x = self.ax.xmin + (self.ax.xmax - self.ax.xmin) * i / n
            y = _safe(lambda t: self._f(t), x)
            if y is None:
                continue
            if best is None or abs(y) > 1e-12 and False:
                best, bx = y, x
        ys = [(_safe(lambda t: self._f(t), self.ax.xmin + (self.ax.xmax - self.ax.xmin) * i / n), i) for i in range(n + 1)]
        ys = [(y, i) for y, i in ys if y is not None]
        if not ys:
            return None
        lo = min(ys); hi = max(ys)
        y, i = lo if abs(lo[0]) <= abs(hi[0]) or True else hi
        # choose the interior extremum (a parabola's vertex) when there is one
        inner = [(y, i) for y, i in (lo, hi) if 2 < i < n - 2]
        y, i = inner[0] if inner else lo
        x = self.ax.xmin + (self.ax.xmax - self.ax.xmin) * i / n
        px, py = self.ax.c2p(x, y)
        d = self.s.dot(px, py, r=8, fill=color, show=False)
        t = self.s.label('(%s, %s)' % (_fmt(round(x, 2)), _fmt(round(y, 2))), px + 14, py - 22, size=max(16, self.size * 0.55), color=color, align='left', show=False)
        with self.s.together():
            d.fade_in(0.5); t.fade_in(0.5)
        self.marks += [d, t]
        return Group(self.s, [d, t])


def _alg_roots(f, lo, hi, n=800):
    """real roots of f in [lo, hi] by sign change + bisection"""
    out = []
    prev_x, prev_y = None, None
    for i in range(n + 1):
        x = lo + (hi - lo) * i / float(n)
        y = _safe(f, x)
        if y is None:
            prev_x = prev_y = None
            continue
        if abs(y) < 1e-12:
            if not out or abs(out[-1] - x) > (hi - lo) / n * 1.5:
                out.append(x)
        elif prev_y is not None and prev_y * y < 0:
            a, b = prev_x, x
            fa = prev_y
            for _ in range(60):
                m = (a + b) / 2
                fm = _safe(f, m)
                if fm is None:
                    break
                if fa * fm <= 0:
                    b = m
                else:
                    a, fa = m, fm
            r = (a + b) / 2
            if abs(f(r)) < 1e-3 * max(1.0, abs(prev_y), abs(y)):    # skip poles (sign flip through infinity)
                out.append(r)
        prev_x, prev_y = x, y
    return out


def _alg_explorer(self, expr, params=None, x_range=(-6, 6, 1), y_range=(-6, 6, 2), x=None, y=None, width=820, height=380,
                  color='yellow', tex=None, size=30, clear=True):
    """live-parameter function explorer (see Explorer).  `params` = {'a': 1, 'b': 0}; `tex` e.g. r'y = {a}x^2 + {b}x + {c}'
    (placeholders {a}, {b} are replaced by the current values)."""
    W, H = self.size
    if clear:
        self.clear_stage()
    params = params or {}
    if tex is None:
        tex = 'y = ' + str(expr).replace('*', '').replace('**', '^')
        for k in params:
            tex = tex.replace(k, '{%s}' % k) if len(k) == 1 and False else tex
    return Explorer(self, expr, {k: float(v) for k, v in params.items()}, x_range, y_range, x, H * 0.6 if y is None else y,
                    width, height, color, tex, size)


# ---------------------------------------------------------------------------------------------------
def _balance_draw(self, cx, cy, w, ltxt, rtxt, size):
    """a balance beam with two pans; returns (items, left_label, right_label)"""
    half = w / 2.0
    items = []
    beam = self.line(cx - half, cy, cx + half, cy, stroke='white', width=6, show=False)
    post = self.polygon([(cx, cy), (cx - 26, cy + 70), (cx + 26, cy + 70)], fill='#3a3f4b', stroke='white', width=3, show=False)
    base = self.line(cx - 60, cy + 70, cx + 60, cy + 70, stroke='white', width=6, show=False)
    items += [beam, post, base]
    labs = []
    for sx, txt in ((-1, ltxt), (1, rtxt)):
        px = cx + sx * half * 0.78
        s1 = self.line(px, cy, px - 46, cy + 44, stroke='gray', width=2.5, show=False)
        s2 = self.line(px, cy, px + 46, cy + 44, stroke='gray', width=2.5, show=False)
        pan = self.rect(px, cy + 50, 120, 12, fill='#2b6cb0' if sx < 0 else '#c05621', stroke=None, radius=6, show=False)
        lab = self.label(txt, px, cy + 16 + 50 + size * 0.2 + 18, size=size, color='white', show=False)
        items += [s1, s2, pan, lab]
        labs.append(lab)
    return items, labs[0], labs[1]


def _alg_solve_linear(self, eq, var='x', size=44, hold=1.0, dur=0.8, balance=True, clear=True):
    """solve a linear equation like a balance scale:   s.solve_linear('3x + 2 = x + 10')
    Every move is applied to BOTH sides (pans stay level, the equation is rewritten with a note)."""
    W, H = self.size
    if clear:
        self.clear_stage()
    lhs, rhs = [t.strip() for t in str(eq).split('=')]
    a1, c1 = _lin_parse(lhs.replace(var, 'x'))
    a2, c2 = _lin_parse(rhs.replace(var, 'x'))
    steps = [r'%s = %s' % (_lin_tex(a1, c1, var), _lin_tex(a2, c2, var))]
    notes, sides = [], [(_lin_tex(a1, c1, var), _lin_tex(a2, c2, var))]

    def add(a, c, b, d, note):
        steps.append('%s = %s' % (_lin_tex(a, c, var), _lin_tex(b, d, var)))
        sides.append((_lin_tex(a, c, var), _lin_tex(b, d, var)))
        notes.append(note)
    if a2 != 0 and a1 != a2:
        add(a1 - a2, c1, 0, c2, r'subtract %s from both sides' % _lin_tex(a2, 0, var).replace('\\frac', '\\frac'))
        a1, a2 = a1 - a2, _Fr(0)
    elif a2 != 0 and a1 == a2:
        a1 -= a2
        a2 = _Fr(0)
        add(a1, c1, 0, c2, 'the %s terms cancel' % var)
    if c1 != 0:
        add(a1, 0, a2, c2 - c1, ('subtract %s from both sides' % _fr_tex(c1)) if c1 > 0 else ('add %s to both sides' % _fr_tex(-c1)))
        c2 -= c1
        c1 = _Fr(0)
    if a1 == 0:
        txt = 'no %s left: %s' % (var, 'always true (infinitely many solutions)' if c2 == 0 else 'never true (no solution)')
        notes.append(txt)
    elif a1 != 1:
        add(1, 0, 0, c2 / a1, ('divide both sides by %s' % _fr_tex(a1)) if a1 != -1 else 'multiply both sides by -1')
        sol = c2 / a1
    if a1 == 1:
        sol = c2
    steps = steps[:len(notes) + 1]
    y0 = H * 0.66 if balance else H / 2
    items = []
    L = R = None
    if balance:
        clean = lambda t: t.replace('\\frac', '').replace('{', '').replace('}', '/')
        bits, L, R = _balance_draw(self, W / 2, 170, 560, clean(sides[0][0]), clean(sides[0][1]), max(24, int(size * 0.7)))
        with self.together():
            for o in bits:
                o.fade_in(0.6)
    fs = self.derive(steps, notes, y=y0, size=size, hold=hold, dur=dur, clear=False) if False else None
    # animate the steps one by one so the pans can follow
    boxes = [_mx_parse_layout(st, size, 'white') for st in steps]
    pad = size * 0.6
    tot = sum(b.up + b.dn for b in boxes) + pad * (len(steps) - 1)
    yy = y0 - tot / 2
    fl = []
    for st, bx in zip(steps, boxes):
        yy += bx.up
        fl.append(Formula(self, st, W / 2 - 120, yy, size, 'white', show=False, _box=bx))
        yy += bx.dn + pad
    fl[0].write(1.0)
    for i in range(1, len(fl)):
        self.wait(hold * 0.6)
        with self.together():
            fl[i].fade_in(dur)
            note = self.label(notes[i - 1], W / 2 + 230, fl[i].cy, size=max(18, int(size * 0.48)), color='yellow', align='left', show=False)
            note.fade_in(dur)
            if balance:
                for lab, t in ((L, sides[i][0]), (R, sides[i][1])):
                    lab.set_text(t.replace('\\frac', '').replace('{', '/').replace('}', ''), 'fade', dur * 0.7)
                    lab.flash('yellow', dur)
    self.wait(hold)
    if a1 != 0:
        box = fl[-1].box_around(color='green') if hasattr(fl[-1], 'box_around') else None
        if box is not None:
            box.fade_in(0.5)
        chk = self.label('check: %s' % _alg_check(eq, var, sol), W / 2, H - 50, size=max(20, int(size * 0.5)), color='green', show=False)
        chk.fade_in(0.6)
        self.wait(hold)
    return fl


def _alg_check(eq, var, sol):
    lhs, rhs = [t.strip() for t in str(eq).split('=')]
    f, g = _alg_fn(lhs.replace(var, 'x')), _alg_fn(rhs.replace(var, 'x'))
    s = _fmt(float(sol))
    sv = float(sol)
    return '%s = %s  ->  %s = %s' % ('left', _fmt(f(sv)), 'right', _fmt(g(sv)))


# ---------------------------------------------------------------------------------------------------
def _alg_solve_graph(self, lhs, rhs=None, x_range=(-5, 5, 1), y_range=(-5, 5, 1), x=None, y=None, width=820, height=420, hold=1.0, clear=True, size=30):
    """solve f(x) = g(x) by graphing both sides:  s.solve_graph('x^2 - 2', 'x')  (or one argument: f(x) = 0).
    The crossing points drop to the x-axis and are labelled."""
    W, H = self.size
    if clear:
        self.clear_stage()
    rhs = '0' if rhs is None else rhs
    f, g = _alg_fn(lhs), _alg_fn(rhs)
    ax = self.axes(x_range=x_range, y_range=y_range, x=x, y=H * 0.55 if y is None else y, width=width, height=height)
    ax.create(1.0)
    pf = ax.plot(f, color='yellow')
    pg = ax.plot(g, color='cyan') if str(rhs).strip() != '0' else None
    top = ax.cy - height / 2 - 34
    t1 = self.math('y = %s' % str(lhs).replace('**', '^'), W / 2 - 200, top, 32, 'yellow', show=False)
    items = [t1]
    t2 = self.math('y = %s' % str(rhs).replace('**', '^'), W / 2 + 200, top, 32, 'cyan', show=False) if pg is not None else None
    with self.together():
        pf.create(1.3)
        t1.write(1.0)
        if pg is not None:
            pg.create(1.3)
            t2.write(1.0)
    roots = _alg_roots(lambda t: f(t) - g(t), ax.xmin, ax.xmax)
    out = []
    for r in roots:
        yv = f(r)
        px, py = ax.c2p(r, yv)
        ax0 = ax.c2p(r, 0)
        d = self.dot(px, py, r=9, fill='red', show=False)
        d.pop(0.4)
        v = self.line(px, py, ax0[0], ax0[1], stroke='red', width=2.5, show=False)
        v.create(0.6)
        lab = self.label('x = %s' % _fmt(round(r, 4)), ax0[0], ax0[1] + 30, size=size * 0.75, color='red', show=False)
        lab.fade_in(0.5)
        out += [d, v, lab]
        self.wait(0.3)
    if not roots:
        n = self.label('no real solutions in view', W / 2, H - 50, size=size, color='red', show=False)
        n.fade_in(0.6)
        out.append(n)
    else:
        res = self.math(r'x = ' + r',\ '.join(_fmt(round(r, 3)) for r in roots), W / 2, H - 50, size, 'red', show=False)
        res.write(0.8)
        out.append(res)
    self.wait(hold)
    return Group(self, out)


# ---------------------------------------------------------------------------------------------------
def _alg_system(self, eqs, x_range=(-6, 6, 1), y_range=(-6, 6, 1), x=None, y=None, width=520, height=440, hold=1.0, size=34, clear=True):
    """a system of two linear equations in x and y, shown as lines that cross at the solution:
        s.system(['2x + y = 5', 'x - y = 1'])"""
    W, H = self.size
    if clear:
        self.clear_stage()
    co = []
    for e in eqs[:2]:
        l, r = [t.strip() for t in e.split('=')]
        g = _alg_fn('(%s) - (%s)' % (l, r), names=('x', 'y'))
        c0 = g(0.0, 0.0)
        a, b = g(1.0, 0.0) - c0, g(0.0, 1.0) - c0
        co.append((_Fr(a).limit_denominator(1000), _Fr(b).limit_denominator(1000), _Fr(-c0).limit_denominator(1000)))
    (a1, b1, c1), (a2, b2, c2) = co
    colors = ('yellow', 'cyan')
    ax = self.axes(x_range=x_range, y_range=y_range, x=W * 0.68 if x is None else x, y=H * 0.52 if y is None else y, width=width, height=height)
    ax.create(1.0)
    texs = []
    for (a, b, c), col, yy in zip(co, colors, (H * 0.2, H * 0.34)):
        texs.append(self.math('%s %s %s = %s' % (_lin_tex(a, 0, 'x'), '+' if b >= 0 else '-', _lin_tex(abs(b), 0, 'y'), _fr_tex(c)), W * 0.2, yy, size, col, show=False)
                    if b != 0 else self.math('%s = %s' % (_lin_tex(a, 0, 'x'), _fr_tex(c)), W * 0.2, yy, size, col, show=False))
    plots = []
    for (a, b, c), col in zip(co, colors):
        if b != 0:
            p = ax.plot(lambda t, a=a, b=b, c=c: float((c - a * _Fr(t).limit_denominator(10 ** 6)) / b), color=col)
        else:
            xv = float(c / a)
            p = ax.vline(xv, color=col, width=3.5)
        plots.append(p)
    for tx, p in zip(texs, plots):
        with self.together():
            tx.write(0.9)
            p.create(1.2)
    det = a1 * b2 - a2 * b1
    out = list(texs) + plots
    if det == 0:
        same = (a1 * c2 == a2 * c1 and b1 * c2 == b2 * c1)
        m = self.label('same line: infinitely many solutions' if same else 'parallel lines: no solution', W * 0.2, H * 0.62, size=size * 0.8, color='red', show=False)
        m.fade_in(0.6)
        out.append(m)
    else:
        xs, ys = (c1 * b2 - c2 * b1) / det, (a1 * c2 - a2 * c1) / det
        px, py = ax.c2p(float(xs), float(ys))
        d = self.dot(px, py, r=10, fill='red', show=False)
        d.pop(0.5)
        d.flash('white', 0.6)
        rx = self.math(r'x = %s,\quad y = %s' % (_fr_tex(xs), _fr_tex(ys)), W * 0.2, H * 0.5, size * 1.15, 'red', show=False)
        rx.write(1.0)
        e1 = self.label('(%s, %s) is on both lines' % (_fr_tex(xs).replace('\\frac', '').replace('{', '').replace('}', '/') if False else _fmt(float(xs)), _fmt(float(ys))),
                        W * 0.2, H * 0.62, size=size * 0.6, color='gray', show=False)
        e1.fade_in(0.5)
        out += [d, rx, e1]
    self.wait(hold)
    return Group(self, out)


# ---------------------------------------------------------------------------------------------------
def _alg_sequence(self, kind='arith', first=1, step=2, n=8, y=None, size=40, hold=1.0, clear=True, total=True):
    """a sequence as a row of terms with the rule between them, its formula and the running sum:
        s.sequence('arith', first=3, step=4)    3, 7, 11, ...     a_n = a_1 + (n-1)d     S_n = n(a_1 + a_n)/2
        s.sequence('geo', first=2, step=3, n=6)  2, 6, 18, ...     a_n = a_1 r^(n-1)      S_n = a_1(r^n - 1)/(r - 1)
        s.sequence('fib', n=9)                   1, 1, 2, 3, 5 ...  each term is the sum of the two before"""
    W, H = self.size
    if clear:
        self.clear_stage()
    kind = {'arithmetic': 'arith', 'geometric': 'geo', 'fibonacci': 'fib'}.get(kind, kind)
    terms = []
    a, b = _Fr(first), _Fr(first)
    for i in range(n):
        if kind == 'fib':
            terms.append(_Fr(1) if i < 2 else terms[-1] + terms[-2])
        elif kind == 'geo':
            terms.append(_Fr(first) * _Fr(step) ** i)
        else:
            terms.append(_Fr(first) + _Fr(step) * i)
    cw = min(120.0, (W - 160.0) / n)
    x0 = W / 2 - cw * (n - 1) / 2
    ry = H * 0.3 if y is None else y
    cells = []
    for i, t in enumerate(terms):
        cx = x0 + i * cw
        r = self.rect(cx, ry, cw - 12, cw - 12 if cw < 90 else 78, fill='#2b3a55', stroke='cyan', width=2.5, radius=10, show=False)
        lab = self.math(_fr_tex(t), cx, ry, size * (0.9 if len(_fr_tex(t)) < 5 else 0.62), 'white', show=False)
        idx = self.math('a_{%d}' % (i + 1), cx, ry - 56, size * 0.5, 'gray', show=False)
        cells.append((r, lab, idx))
    for r, lab, idx in cells:
        with self.together():
            r.fade_in(0.25)
            lab.fade_in(0.25)
            idx.fade_in(0.25)
        self.wait(0.12)
    items = [o for c in cells for o in c]
    opl = {'arith': ('+%s' % _fr_tex(step)).replace('+-', '-'), 'geo': r'\times %s' % _fr_tex(step), 'fib': '+'}[kind]
    arcs = []
    for i in range(min(n - 1, 4 if kind == 'fib' else n - 1)):
        xa, xb = x0 + i * cw, x0 + (i + 1) * cw
        if kind == 'fib':
            lab = self.math(r'a_{%d} + a_{%d}' % (i + 1, i + 2), (xa + xb) / 2 + cw / 2, ry + cw * 0.82, size * 0.42, 'yellow', show=False)
        else:
            lab = self.math(opl, (xa + xb) / 2, ry + cw * 0.78, size * 0.55, 'yellow', show=False)
        pts = [((xa + (xb - xa) * u / 16.0), ry + cw * 0.42 + 18 * 4 * (u / 16.0) * (1 - u / 16.0)) for u in range(17)]
        ar = self.polyline(pts, stroke='yellow', width=3, show=False)
        with self.together():
            ar.create(0.35)
            lab.fade_in(0.35)
        arcs += [ar, lab]
    self.wait(hold * 0.4)
    fy = H * 0.62
    out = items + arcs
    if kind == 'arith':
        f1 = r'a_n = a_1 + (n-1)\,d = %s' % _lin_tex(step, _Fr(first) - _Fr(step), 'n')
        f2 = r'S_n = \frac{n\,(a_1 + a_n)}{2}'
        sn = sum(terms)
        f3 = r'S_{%d} = \frac{%d\,(%s + %s)}{2} = %s' % (n, n, _fr_tex(terms[0]), _fr_tex(terms[-1]), _fr_tex(sn))
    elif kind == 'geo':
        f1 = r'a_n = a_1\, r^{\,n-1} = %s \cdot %s^{\,n-1}' % (_fr_tex(first), _fr_tex(step))
        f2 = r'S_n = \frac{a_1\,(r^n - 1)}{r - 1}'
        sn = sum(terms)
        f3 = r'S_{%d} = %s' % (n, _fr_tex(sn))
        if abs(_Fr(step)) < 1 and _Fr(step) != 0:
            f3 += r'\ \to\ \frac{a_1}{1-r} = %s' % _fr_tex(_Fr(first) / (1 - _Fr(step)))
    else:
        f1 = r'a_n = a_{n-1} + a_{n-2}'
        f2 = r'\frac{a_{n+1}}{a_n} \to \varphi \approx 1.618'
        sn = sum(terms)
        f3 = r'S_{%d} = %s' % (n, _fr_tex(sn))
    fm1 = self.math(f1, W / 2, fy, size * 0.95, 'white', show=False)
    fm1.write(1.0)
    out.append(fm1)
    if total:
        self.wait(hold * 0.5)
        fm2 = self.math(f2, W / 2, fy + size * 2.0, size * 0.95, 'orange', show=False)
        fm2.write(1.0)
        fm3 = self.math(f3, W / 2, fy + size * 4.1, size * 0.95, 'green', show=False)
        self.wait(hold * 0.4)
        fm3.write(1.0)
        out += [fm2, fm3]
    self.wait(hold)
    return Group(self, out)


Scene.function_explorer = _alg_explorer
Scene.solve_linear = _alg_solve_linear
Scene.solve_graph = _alg_solve_graph
Scene.system = _alg_system
Scene.sequence = _alg_sequence


# ===================================================================================================
# Calculus: derivative (secant -> tangent, slope curve), limits, Riemann sums -> integral, area between curves
# ===================================================================================================
def _cal_simpson(f, a, b, n=400):
    h = (b - a) / float(n)
    t = (_safe(f, a) or 0.0) + (_safe(f, b) or 0.0)
    for i in range(1, n):
        v = _safe(f, a + i * h) or 0.0
        t += (4 if i % 2 else 2) * v
    return t * h / 3.0


def _cal_deriv(f, x, h=1e-5):
    y1, y0 = _safe(f, x + h), _safe(f, x - h)
    return None if y1 is None or y0 is None else (y1 - y0) / (2 * h)


def _cal_tex(src):
    return str(src).replace('**', '^').replace('*', r'\,').replace('sqrt(', r'\sqrt{').replace('sin(', r'\sin(').replace('cos(', r'\cos(')


def _cal_derivative(self, f, x0=1.0, x_range=(-1, 4, 1), y_range=(-1, 6, 1), h0=2.0, trace=True, tex=None, x=None, y=None,
                    width=760, height=300, hold=1.0, size=30, clear=True):
    """the derivative as a limit:  s.derivative('x^2', x0=1)
    a secant swings into the tangent as h -> 0 (slope shown), then the point slides along the curve and traces
    the slope function f'(x) on a second set of axes (trace=True)."""
    W, H = self.size
    if clear:
        self.clear_stage()
    fn = _alg_fn(f)
    ax = self.axes(x_range=x_range, y_range=y_range, x=W / 2 if x is None else x, y=H * (0.36 if trace else 0.5) if y is None else y,
                   width=width, height=height if trace else height + 120)
    ax.create(1.0)
    pl = ax.plot(fn, color='yellow')
    pl.create(1.2)
    tex = tex or ('f(x) = ' + _cal_tex(f))
    ft = self.math(tex, 150, 60, size, 'yellow', show=False)
    ft.write(0.8)
    y0 = fn(x0)
    P = ax.dot(x0, y0, color='white', r=8)
    Q = ax.dot(x0 + h0, fn(x0 + h0), color='orange', r=8)
    P.fade_in(0.4); Q.fade_in(0.4)
    L = (x_range[1] - x_range[0]) * 0.28

    def secant(h):
        m = (fn(x0 + h) - y0) / h
        a, b = ax.c2p(x0 - L, y0 - m * L), ax.c2p(x0 + L, y0 + m * L)
        return m, a, b
    m, a, b = secant(h0)
    sec = self.line(a[0], a[1], b[0], b[1], stroke='orange', width=3.5, show=False)
    sec.create(0.6)
    ro = self.label('', W - 250, 60, size=size * 0.85, color='orange', show=False)
    ro.set_text('h = %s    slope = %s' % (_fmt(h0), _fmt(round(m, 3))), 'cut')
    ro.fade_in(0.4)
    self.wait(0.4)
    hs = [h0 * (0.5 ** k) for k in range(1, 9)]
    for h in hs:
        m, a, b = secant(h)
        q = ax.c2p(x0 + h, fn(x0 + h))
        with self.together():
            Q.move_to(q[0], q[1], 0.55, 'smooth')
            sec.move_to(a[0], a[1], 0.55, 'smooth')
            sec.aim(b[0], b[1], 0.55, 'smooth')
            ro.set_text('h = %s    slope = %s' % (_fmt(round(h, 4)), _fmt(round(m, 3))), 'cut')
    d0 = _cal_deriv(fn, x0)
    self.wait(0.3)
    sec.recolor(stroke='green', dur=0.4)
    lim = self.math(r"f'(x_0) = \lim_{h \to 0} \frac{f(x_0+h) - f(x_0)}{h} = %s" % _fmt(round(d0, 3)), W / 2, H - 52 if trace else H - 70, size, 'green', show=False)
    lim.write(1.2)
    out = [pl, ft, P, Q, sec, ro, lim, ax]
    self.wait(hold)
    if trace:
        Q.fade_out(0.3); ro.fade_out(0.3)
        ax2 = self.axes(x_range=x_range, y_range=(-max(2.0, abs(y_range[1])), max(2.0, abs(y_range[1])), max(1, int(abs(y_range[1]) // 3) or 1)),
                        x=W / 2 if x is None else x, y=H * 0.76, width=width, height=150)
        ax2.create(0.8)
        t2 = self.math(r"f'(x)", 150, H * 0.62, size, 'green', show=False)
        t2.write(0.6)
        xs = [x_range[0] + (x_range[1] - x_range[0]) * i / 48.0 for i in range(49)]
        S = ax2.dot(xs[0], _cal_deriv(fn, xs[0]) or 0, color='green', r=7)
        px0, py0 = ax.c2p(xs[0], fn(xs[0]))
        P.move_to(px0, py0, 0.5)
        S.fade_in(0.3)
        prev = ax2.c2p(xs[0], max(ax2.ymin, min(ax2.ymax, _cal_deriv(fn, xs[0]) or 0)))
        segs = []
        for xv in xs[1:]:
            mm = _cal_deriv(fn, xv) or 0
            mm = max(ax2.ymin, min(ax2.ymax, mm))
            p = ax.c2p(xv, fn(xv))
            r = ax2.c2p(xv, mm)
            a, b = ax.c2p(xv - L, fn(xv) - mm * L), ax.c2p(xv + L, fn(xv) + mm * L)
            with self.together():
                P.move_to(p[0], p[1], 0.09, 'linear')
                sec.move_to(a[0], a[1], 0.09, 'linear'); sec.aim(b[0], b[1], 0.09, 'linear')
                S.move_to(r[0], r[1], 0.09, 'linear')
                sg = self.line(prev[0], prev[1], r[0], r[1], stroke='green', width=3.5, show=False)
                sg.fade_in(0.09)
            segs.append(sg)
            prev = r
        out += [ax2, t2, S] + segs
        self.wait(hold)
    return Group(self, [o for o in out if o is not None])


def _cal_limit(self, f, a=1.0, x_range=None, y_range=None, x=None, y=None, width=760, height=380, hold=1.0, size=30, clear=True):
    """a limit by squeezing in from both sides:  s.limit('(x^2 - 1)/(x - 1)', a=1)
    dots close in from the left (cyan) and the right (orange) while the values f(x) are listed; a hole is drawn if f(a) is undefined."""
    W, H = self.size
    if clear:
        self.clear_stage()
    fn = _alg_fn(f)
    L = (_safe(fn, a - 1e-7) or 0.0 + (_safe(fn, a + 1e-7) or 0.0)) if False else None
    vl, vr = _safe(fn, a - 1e-6), _safe(fn, a + 1e-6)
    lim = vl if vl is not None else vr
    x_range = x_range or (a - 3, a + 3, 1)
    if y_range is None:
        c = lim if lim is not None else 0
        y_range = (c - 3, c + 3, 1)
    ax = self.axes(x_range=x_range, y_range=y_range, x=W * 0.38 if x is None else x, y=H * 0.52 if y is None else y, width=width * 0.8, height=height)
    ax.create(1.0)
    pl = ax.plot(fn, color='yellow')
    pl.create(1.2)
    ft = self.math(r'\lim_{x \to %s} %s' % (_fmt(a), _cal_tex('f(x)')) if False else r'f(x) = ' + _cal_tex(f), W * 0.38, 55, size, 'yellow', show=False)
    ft.write(0.8)
    out = [ax, pl, ft]
    if lim is None:
        m = self.label('the function has no finite value near %s' % _fmt(a), W / 2, H - 62, size=size, color='red', show=False)
        m.fade_in(0.6)
        return Group(self, out + [m])
    hole = _safe(fn, a) is None
    ds = [1.0, 0.5, 0.1, 0.01, 0.001]
    dl = ax.dot(a - ds[0], fn(a - ds[0]), color='cyan', r=8)
    dr = ax.dot(a + ds[0], fn(a + ds[0]), color='orange', r=8)
    dl.fade_in(0.3); dr.fade_in(0.3)
    tx = W * 0.82
    head = self.label('x      f(x)', tx, 120, size=size * 0.75, color='white', show=False)
    head.fade_in(0.4)
    rows = []
    for i, d in enumerate(ds):
        xl, xr = a - d, a + d
        pl_, pr_ = ax.c2p(xl, fn(xl)), ax.c2p(xr, fn(xr))
        with self.together():
            dl.move_to(pl_[0], pl_[1], 0.7, 'smooth')
            dr.move_to(pr_[0], pr_[1], 0.7, 'smooth')
            t1 = self.label('%s   %s' % (('%.4g' % xl), ('%.5g' % fn(xl))), tx, 160 + i * 34, size=size * 0.7, color='cyan', show=False)
            t2 = self.label('%s   %s' % (('%.4g' % xr), ('%.5g' % fn(xr))), tx, 160 + (i + len(ds)) * 34 + 20, size=size * 0.7, color='orange', show=False)
            t1.fade_in(0.5); t2.fade_in(0.5)
        rows += [t1, t2]
    c = ax.c2p(a, lim)
    if hole:
        ring = self.circle(c[0], c[1], 9, fill='#1e2127', stroke='red', width=3, show=False)
        ring.pop(0.5)
        out.append(ring)
    else:
        dd = self.dot(c[0], c[1], r=8, fill='red', show=False)
        dd.pop(0.5)
        out.append(dd)
    res = self.math(r'\lim_{x \to %s} f(x) = %s' % (_fmt(a), _fmt(round(lim, 4))), W / 2, H - 64, size * 1.2, 'red', show=False)
    res.write(1.0)
    self.wait(hold)
    return Group(self, out + [dl, dr, head, res] + rows)


def _cal_integral(self, f, a=0.0, b=3.0, ns=(4, 8, 16, 40), kind='mid', x_range=None, y_range=None, x=None, y=None, width=820, height=380, hold=0.8, size=30, clear=True):
    """a definite integral as the limit of Riemann sums:  s.integral('x^2', 0, 3)
    rectangles refine (ns = how many each round) while the sum approaches the exact area."""
    W, H = self.size
    if clear:
        self.clear_stage()
    fn = _alg_fn(f)
    xs = [a + (b - a) * i / 60.0 for i in range(61)]
    vs = [v for v in (_safe(fn, t) for t in xs) if v is not None]
    x_range = x_range or (min(0, a) - 0.5, b + 0.5, 1)
    y_range = y_range or (min(0, min(vs)) - 0.5, max(vs) * 1.15 + 0.5, max(1, int((max(vs) + 1) // 5) or 1))
    ax = self.axes(x_range=x_range, y_range=y_range, x=W / 2 if x is None else x, y=H * 0.52 if y is None else y, width=width, height=height)
    ax.create(1.0)
    pl = ax.plot(fn, color='yellow')
    pl.create(1.2)
    ft = self.math(r'\int_{%s}^{%s} %s \, dx' % (_fmt(a), _fmt(b), _cal_tex(f)), W / 2, 55, size * 1.2, 'yellow', show=False)
    ft.write(0.9)
    exact = _cal_simpson(fn, a, b)
    out = [ax, pl, ft]
    prev = None
    sumlab = None
    for n in ns:
        dx = (b - a) / float(n)
        tot = 0.0
        for i in range(n):
            xa = a + i * dx
            xe = xa if kind == 'left' else xa + dx if kind == 'right' else xa + dx / 2
            tot += (_safe(fn, xe) or 0.0) * dx
        g = ax.riemann(pl, a, b, n=n, kind=kind, color='green', opacity=0.4)
        txt = r'n = %d \qquad \sum f(x_i)\,\Delta x = %s' % (n, '%.4f' % tot)
        with self.together():
            g.fade_in(0.7)
            if prev is not None:
                prev.fade_out(0.7)
            if sumlab is None:
                sumlab = self.math(txt, W / 2, H - 62, size, 'green', show=False)
                sumlab.write(0.7)
            else:
                sumlab = sumlab.to(txt, 0.7)
        prev = g
        self.wait(hold)
    ar = ax.area(pl, a, b, color='green', opacity=0.35)
    with self.together():
        ar.fade_in(0.8)
        prev.fade_out(0.8)
        sumlab = sumlab.to(r'\int_{%s}^{%s} f(x)\,dx = %s' % (_fmt(a), _fmt(b), '%.4f' % exact), 0.9)
    self.wait(hold * 1.4)
    return Group(self, out + [ar, sumlab])


def _cal_area_between(self, f, g, a=None, b=None, x_range=(-3, 3, 1), y_range=(-3, 6, 1), x=None, y=None, width=820, height=380, hold=1.0, size=30, clear=True):
    """the area between two curves:  s.area_between('x^2', 'x + 2')  (limits default to where they cross)"""
    W, H = self.size
    if clear:
        self.clear_stage()
    ff, gg = _alg_fn(f), _alg_fn(g)
    ax = self.axes(x_range=x_range, y_range=y_range, x=W / 2 if x is None else x, y=H * 0.52 if y is None else y, width=width, height=height)
    ax.create(1.0)
    p1, p2 = ax.plot(ff, color='yellow'), ax.plot(gg, color='cyan')
    with self.together():
        p1.create(1.2); p2.create(1.2)
    t1 = self.math('y = ' + _cal_tex(f), W * 0.25, 55, size, 'yellow', show=False)
    t2 = self.math('y = ' + _cal_tex(g), W * 0.75, 55, size, 'cyan', show=False)
    with self.together():
        t1.write(0.8); t2.write(0.8)
    out = [ax, p1, p2, t1, t2]
    if a is None or b is None:
        rts = _alg_roots(lambda t: ff(t) - gg(t), ax.xmin, ax.xmax)
        if len(rts) < 2:
            m = self.label('the curves do not enclose a region here', W / 2, H - 62, size=size, color='red', show=False)
            m.fade_in(0.6)
            return Group(self, out + [m])
        a, b = rts[0], rts[-1]
        for r in (a, b):
            c = ax.c2p(r, ff(r))
            d = self.dot(c[0], c[1], r=8, fill='red', show=False)
            d.pop(0.4)
            out.append(d)
    n = 90
    top = [ax.c2p(a + (b - a) * i / n, max(ax.ymin, min(ax.ymax, ff(a + (b - a) * i / n)))) for i in range(n + 1)]
    bot = [ax.c2p(a + (b - a) * i / n, max(ax.ymin, min(ax.ymax, gg(a + (b - a) * i / n)))) for i in range(n, -1, -1)]
    poly = self.polygon(top + bot, fill='green', fill_opacity=0.4, stroke=None, show=False)
    poly.fade_in(1.0)
    val = abs(_cal_simpson(lambda t: ff(t) - gg(t), a, b))
    res = self.math(r'A = \int_{%s}^{%s} \left| f(x) - g(x) \right| dx = %s' % (_fmt(round(a, 3)), _fmt(round(b, 3)), '%.4f' % val), W / 2, H - 64, size, 'green', show=False)
    res.write(1.2)
    self.wait(hold)
    return Group(self, out + [poly, res])


Scene.derivative = _cal_derivative
Scene.limit = _cal_limit
Scene.integral = _cal_integral
Scene.area_between = _cal_area_between


# ===================================================================================================
# Linear algebra: vectors, span, projection, matrix transformations of the plane (det, eigenvectors)
# ===================================================================================================
class _LaPlane:
    """a plane with its origin on screen: unit = pixels per 1.0; y points up"""
    def __init__(self, scene, unit=55.0, cx=None, cy=None):
        W, H = scene.size
        self.s, self.u = scene, float(unit)
        self.cx = W / 2.0 if cx is None else cx
        self.cy = H * 0.54 if cy is None else cy

    def p(self, x, y):
        return (self.cx + x * self.u, self.cy - y * self.u)

    def ghost(self, n=None, ext=None):
        """a faint grid that fills the screen"""
        W, H = self.s.size
        nx, ny = int(W / 2.0 / self.u) + 2, int(H / 2.0 / self.u) + 2
        nx, ny = max(nx, int((self.cx) / self.u) + 2), max(ny, int(self.cy / self.u) + 2)
        out = []
        for k in range(-nx, nx + 1):
            a, b = self.p(k, -ny), self.p(k, ny)
            col = '#6b7280' if k == 0 else '#2f343f'
            out.append(self.s.line(a[0], a[1], b[0], b[1], stroke=col, width=2.2 if k == 0 else 1.2, show=False))
        for k in range(-ny, ny + 1):
            c, d = self.p(-nx, k), self.p(nx, k)
            col = '#6b7280' if k == 0 else '#2f343f'
            out.append(self.s.line(c[0], c[1], d[0], d[1], stroke=col, width=2.2 if k == 0 else 1.2, show=False))
        return out


def _la_fmt(v):
    """integers as they are, simple fractions (denominator <= 12) as \\frac, anything else as a short decimal (0.545, -0.1569)"""
    v = float(v)
    if abs(v - round(v)) < 1e-9:
        return str(int(round(v)))
    fr = _Fr(v).limit_denominator(12)
    if abs(float(fr) - v) < 1e-9:
        return _fr_tex(fr)
    return '%.4g' % v


def _la_p(v):
    s = _la_fmt(v)
    return '(%s)' % s if s.startswith('-') else s


def _la_vec_tex(v):
    return r'\begin{pmatrix} %s \\ %s \end{pmatrix}' % (_la_fmt(v[0]), _la_fmt(v[1]))


def _la_vector_add(self, u=(3, 1), v=(1, 2), unit=60, hold=1.0, size=34, clear=True):
    """vector addition tip-to-tail:  s.vector_add((3, 1), (1, 2))   (the parallelogram shows u + v = v + u)"""
    W, H = self.size
    if clear:
        self.clear_stage()
    pl = _LaPlane(self, unit)
    g = pl.ghost()
    with self.together():
        for o in g:
            o.fade_in(0.6)
    o0 = pl.p(0, 0)
    pu, pv, ps = pl.p(*u), pl.p(*v), pl.p(u[0] + v[0], u[1] + v[1])
    au = self.arrow(o0[0], o0[1], pu[0], pu[1], stroke='cyan', width=5, show=False)
    av = self.arrow(o0[0], o0[1], pv[0], pv[1], stroke='orange', width=5, show=False)
    lu = self.math('u = ' + _la_vec_tex(u), 140, 70, size, 'cyan', show=False)
    lv = self.math('v = ' + _la_vec_tex(v), 140, 150, size, 'orange', show=False)
    with self.together():
        au.create(0.8); lu.write(0.8)
    with self.together():
        av.create(0.8); lv.write(0.8)
    self.wait(0.4)
    v2 = self.arrow(pv[0] * 0 + pu[0], pu[1], ps[0], ps[1], stroke='orange', width=4, opacity=0.9, show=False)
    u2 = self.arrow(pv[0], pv[1], ps[0], ps[1], stroke='cyan', width=4, opacity=0.5, show=False)
    v2.create(0.9)
    sm = self.arrow(o0[0], o0[1], ps[0], ps[1], stroke='green', width=6, show=False)
    ls = self.math(r'u + v = ' + _la_vec_tex((u[0] + v[0], u[1] + v[1])), 150, 250, size, 'green', show=False)
    self.wait(0.3)
    u2.create(0.9)
    with self.together():
        sm.create(1.0); ls.write(1.0)
    self.wait(hold)
    return Group(self, g + [au, av, v2, u2, sm, lu, lv, ls])


def _la_span(self, u=(2, 1), v=(-1, 1), rng=3, unit=48, hold=1.0, size=32, clear=True):
    """span of two vectors: every combination a*u + b*v (dots), a whole plane or just a line:  s.span((2, 1), (-1, 1))"""
    W, H = self.size
    if clear:
        self.clear_stage()
    pl = _LaPlane(self, unit)
    g = pl.ghost()
    with self.together():
        for o in g:
            o.fade_in(0.6)
    o0 = pl.p(0, 0)
    pu, pv = pl.p(*u), pl.p(*v)
    au = self.arrow(o0[0], o0[1], pu[0], pu[1], stroke='cyan', width=5, show=False)
    av = self.arrow(o0[0], o0[1], pv[0], pv[1], stroke='orange', width=5, show=False)
    lab = self.math(r'a\,u + b\,v', 160, 70, size * 1.15, 'white', show=False)
    with self.together():
        au.create(0.8); av.create(0.8); lab.write(0.8)
    det = u[0] * v[1] - u[1] * v[0]
    pts = sorted(((a, b) for a in range(-rng, rng + 1) for b in range(-rng, rng + 1)), key=lambda t: abs(t[0]) + abs(t[1]))
    ds = []
    for a, b in pts:
        x, y = a * u[0] + b * v[0], a * u[1] + b * v[1]
        if abs(x) > 11 or abs(y) > 6:
            continue
        c = pl.p(x, y)
        d = self.dot(c[0], c[1], r=5, fill='yellow', show=False)
        ds.append(d)
    k = 0
    while k < len(ds):
        with self.together():
            for d in ds[k:k + 6]:
                d.fade_in(0.25)
        self.wait(0.07)
        k += 6
    txt = (r'\mathrm{span}\{u, v\} = \text{the whole plane}' if abs(det) > 1e-9 else r'\mathrm{span}\{u, v\} = \text{only a line}  (u \parallel v)')
    res = self.math(txt, W / 2, H - 55, size * 1.1, 'green' if abs(det) > 1e-9 else 'red', show=False)
    res.write(1.0)
    self.wait(hold)
    return Group(self, g + [au, av, lab, res] + ds)


def _la_projection(self, u=(3, 2), v=(4, 0), unit=60, hold=1.0, size=32, clear=True):
    """projection of u onto v and the dot product:  s.projection((3, 2), (4, 1))"""
    W, H = self.size
    if clear:
        self.clear_stage()
    pl = _LaPlane(self, unit, cx=W * 0.35)
    g = pl.ghost(5, 7)
    with self.together():
        for o in g:
            o.fade_in(0.6)
    o0 = pl.p(0, 0)
    pu, pv = pl.p(*u), pl.p(*v)
    vv = v[0] * v[0] + v[1] * v[1]
    uv = u[0] * v[0] + u[1] * v[1]
    k = uv / float(vv)
    pr = (k * v[0], k * v[1])
    pp = pl.p(*pr)
    av = self.arrow(o0[0], o0[1], pv[0], pv[1], stroke='orange', width=5, show=False)
    au = self.arrow(o0[0], o0[1], pu[0], pu[1], stroke='cyan', width=5, show=False)
    with self.together():
        av.create(0.8); au.create(0.8)
    drop = self.line(pu[0], pu[1], pu[0], pu[1], stroke='gray', width=2.5, show=False)
    drop.fade_in(0.01)
    drop.aim(pp[0], pp[1], 0.9)
    sh = self.arrow(o0[0], o0[1], pp[0], pp[1], stroke='green', width=7, show=False)
    sh.create(0.9)
    dd = self.dot(pp[0], pp[1], r=7, fill='green', show=False)
    dd.pop(0.4)
    X = W * 0.74
    t1 = self.math(r'u = ' + _la_vec_tex(u) + r',\ v = ' + _la_vec_tex(v), X, 120, size * 0.95, 'white', show=False)
    t2 = self.math(r'u \cdot v = %s \cdot %s + %s \cdot %s = %s' % (_la_p(u[0]), _la_p(v[0]), _la_p(u[1]), _la_p(v[1]), _la_fmt(uv)), X, 230, size * 0.95, 'yellow', show=False)
    t3 = self.math(r'\mathrm{proj}_v u = \frac{u \cdot v}{v \cdot v}\, v = %s\, v' % _la_fmt(k), X, 350, size * 0.95, 'green', show=False)
    t4 = self.math(r'= ' + _la_vec_tex(pr), X, 485, size * 0.95, 'green', show=False)
    for t in (t1, t2, t3, t4):
        t.write(0.9)
        self.wait(0.3)
    self.wait(hold)
    return Group(self, g + [av, au, drop, sh, dd, t1, t2, t3, t4])


def _la_eig(M):
    a, b, c, d = M[0][0], M[0][1], M[1][0], M[1][1]
    tr, dt = a + d, a * d - b * c
    disc = tr * tr / 4.0 - dt
    if disc < -1e-12:
        return []
    r = _math.sqrt(max(disc, 0.0))
    out = []
    for lam in ((tr / 2 + r), (tr / 2 - r)) if r > 1e-9 else (tr / 2,):
        if abs(b) > 1e-9:
            v = (b, lam - a)
        elif abs(c) > 1e-9:
            v = (lam - d, c)
        else:
            v = (1.0, 0.0) if abs(lam - a) < 1e-9 else (0.0, 1.0)
        n = _math.hypot(v[0], v[1])
        out.append((lam, (v[0] / n, v[1] / n)))
    if r < 1e-9 and abs(b) < 1e-9 and abs(c) < 1e-9 and abs(a - d) < 1e-9:
        out = [(a, (1.0, 0.0)), (a, (0.0, 1.0))]
    return out


def _la_transform(self, M=((1, 1), (0, 1)), dur=3.0, unit=55, eigen=True, hold=1.0, size=34, clear=True):
    """a 2x2 matrix as a transformation of the plane:  s.transform(((2, 1), (1, 2)))
    the grid bends, i-hat (green) and j-hat (red) land on the matrix columns, the unit square becomes a parallelogram
    whose area is |det|.  With eigen=True the eigenvector lines are drawn at the end (vectors on them only stretch)."""
    W, H = self.size
    if clear:
        self.clear_stage()
    a, b = float(M[0][0]), float(M[0][1])
    c, d = float(M[1][0]), float(M[1][1])
    pl = _LaPlane(self, unit)
    ghost = pl.ghost()
    for o in ghost:
        o.p0[_OPA] = o.cur[_OPA] = 0.0
    with self.together():
        for o in ghost:
            o.fade_in(0.5)
    # the grid must still cover the whole screen when the matrix stretches or squashes the plane: find how far in the source
    # plane the screen reaches (screen radius / smallest stretch over the whole morph) and draw that many grid lines
    Wd, Hd = W, H
    rad = max(_math.hypot(Wd - pl.cx, Hd - pl.cy), _math.hypot(pl.cx, Hd - pl.cy), _math.hypot(Wd - pl.cx, pl.cy), _math.hypot(pl.cx, pl.cy)) / float(unit)
    smin = 1.0
    for i in range(0, 41):
        t_ = i / 40.0
        m00, m01, m10, m11 = 1 + (a - 1) * t_, b * t_, c * t_, 1 + (d - 1) * t_
        S_ = m00 * m00 + m01 * m01 + m10 * m10 + m11 * m11
        dt_ = m00 * m11 - m01 * m10
        smin = min(smin, _math.sqrt(max((S_ - _math.sqrt(max(S_ * S_ - 4 * dt_ * dt_, 0.0))) / 2.0, 0.0)))
    reach = rad / max(smin, 0.05)
    N = int(min(max(_math.ceil(reach) + 1, 9), 70))
    EXT = min(max(reach + 3, 13), 90)

    def T(x, y, t=1.0):
        mx, my = (1 + (a - 1) * t) * x + (b * t) * y, (c * t) * x + (1 + (d - 1) * t) * y
        return pl.p(mx, my)
    grid = []
    for k in range(-N, N + 1):
        col = '#4f8fd6' if k else '#9ec5f4'
        e1, e2 = T(k, -EXT, 0), T(k, EXT, 0)
        e3, e4 = T(-EXT, k, 0), T(EXT, k, 0)
        grid.append(('v', k, self.line(e1[0], e1[1], e2[0], e2[1], stroke=col, width=2.4 if k == 0 else 1.6, show=False)))
        grid.append(('h', k, self.line(e3[0], e3[1], e4[0], e4[1], stroke=col, width=2.4 if k == 0 else 1.6, show=False)))
    sq0 = [T(0, 0, 0), T(1, 0, 0), T(1, 1, 0), T(0, 1, 0)]
    sq = self.polygon(sq0, fill='yellow', fill_opacity=0.28, stroke='yellow', width=2.5, show=False)
    o0 = pl.p(0, 0)
    ai = self.arrow(o0[0], o0[1], T(1, 0, 0)[0], T(1, 0, 0)[1], stroke='green', width=6, show=False)
    aj = self.arrow(o0[0], o0[1], T(0, 1, 0)[0], T(0, 1, 0)[1], stroke='red', width=6, show=False)
    ml = self.math(r'M = \begin{pmatrix} %s & %s \\ %s & %s \end{pmatrix}' % tuple(_la_fmt(v) for v in (a, b, c, d)), 150, 85, size * 1.15, 'white', show=False)
    with self.together():
        for _, _, o in grid:
            o.fade_in(0.6)
        sq.fade_in(0.6); ai.fade_in(0.6); aj.fade_in(0.6); ml.write(0.9)
    self.wait(0.5)
    # every point travels in a straight line from its place to its image (the matrix is applied linearly in t), so ONE
    # smooth tween per object is exact, with no steps in between (this is what makes the motion look like Manim's)
    with self.together():
        for kind, k, o in grid:
            if kind == 'v':
                p1, p2 = T(k, -EXT, 1), T(k, EXT, 1)
            else:
                p1, p2 = T(-EXT, k, 1), T(EXT, k, 1)
            o.set_line(p1[0], p1[1], p2[0], p2[1], dur, 'smooth')
        q = [T(0, 0, 1), T(1, 0, 1), T(1, 1, 1), T(0, 1, 1)]
        qcx, qcy = sum(p[0] for p in q) / 4.0, sum(p[1] for p in q) / 4.0
        sq.move_to(qcx, qcy, dur, 'smooth')
        sq.morph_pts([v for p in q for v in (p[0] - qcx, p[1] - qcy)], dur, 'smooth')
        e1, e2 = T(1, 0, 1), T(0, 1, 1)
        ai.aim(e1[0], e1[1], dur, 'smooth'); aj.aim(e2[0], e2[1], dur, 'smooth')
    det = a * d - b * c
    dtx = r'\det M = %s \cdot %s - %s \cdot %s = %s' % (_la_p(a), _la_p(d), _la_p(b), _la_p(c), _la_fmt(det))
    dl = self.math(dtx, W * 0.74, 85, size * 0.95, 'yellow', show=False)
    dl.write(1.0)
    note = ('area scaled by %s' % _fmt(round(abs(det), 3))) if abs(det) > 1e-9 else 'the plane collapses onto a line (det = 0)'
    if det < -1e-9:
        note += ', orientation flipped'
    nl = self.label(note, W * 0.74, 140, size=size * 0.62, color='yellow', show=False)
    nl.fade_in(0.6)
    out = ghost + [o for _, _, o in grid] + [sq, ai, aj, ml, dl, nl]
    self.wait(hold)
    if eigen:
        ev = _la_eig(((a, b), (c, d)))
        cols = ['#ff8ad8', '#8affc1']
        k = 0
        for lam, v in ev:
            if k >= 2:
                break
            p1, p2 = pl.p(-9 * v[0], -9 * v[1]), pl.p(9 * v[0], 9 * v[1])
            ln = self.line(p1[0], p1[1], p2[0], p2[1], stroke=cols[k], width=3.5, show=False)
            tip = pl.p(1.8 * v[0] * (1 if lam >= 0 else -1) * min(abs(lam), 2.5) / max(abs(lam), 1e-9) * abs(lam) / max(abs(lam), 1.0), 0) if False else None
            lb = self.math(r'\lambda_%d = %s' % (k + 1, _la_fmt(round(lam, 3))), W * 0.74, 215 + k * 58, size * 0.95, cols[k], show=False)
            with self.together():
                ln.create(0.9); lb.write(0.9)
            out += [ln, lb]
            k += 1
        if not ev:
            m = self.label('no real eigenvectors\n(a rotation turns every direction)', W * 0.74, 215, size=size * 0.6, color='red', show=False)
            m.fade_in(0.6)
            out.append(m)
        else:
            m = self.label('on these lines vectors are only stretched', W * 0.74, 215 + min(len(ev), 2) * 58, size=size * 0.55, color='gray', show=False)
            m.fade_in(0.6)
            out.append(m)
        self.wait(hold)
    return Group(self, out)


Scene.vector_add = _la_vector_add
Scene.span = _la_span
Scene.projection = _la_projection
Scene.transform = _la_transform


# =====================================================================================================
#  non-linear maps: the grid bends (Manim's ApplyPointwiseFunction / complex maps)
# =====================================================================================================
def _wp_tex(expr):
    """a small expression -> TeX for the warp label:  exp(z/3) -> \\exp\\left(z/3\\right),  sqrt(z) -> \\sqrt{z},  z^2, pi, ..."""
    t = expr.replace('**', '^')
    # sqrt(...) with balanced brackets
    while 'sqrt(' in t:
        i = t.index('sqrt(')
        d, j = 0, i + 4
        while j < len(t):
            d += (t[j] == '(') - (t[j] == ')')
            if d == 0:
                break
            j += 1
        t = t[:i] + r'\sqrt{' + t[i + 5:j] + '}' + t[j + 1:]
    t = re.sub(r'(?<![\\a-zA-Z])(sin|cos|tan|exp|log|ln|sinh|cosh)\b', lambda m_: '\\' + m_.group(1), t)
    t = re.sub(r'(?<![\\a-zA-Z])pi\b', r'\\pi ', t)
    t = re.sub(r'\^(\w+|\([^()]*\))', lambda m_: '^{' + m_.group(1).strip('()') + '}', t)
    t = t.replace('(', r'\left(').replace(')', r'\right)').replace('*', r'\,')
    return t


def _wp_split(text):
    """'x + sin(y), y - 1'  ->  ['x + sin(y)', 'y - 1']  (split at the comma that is not inside brackets)"""
    d, cur, out = 0, '', []
    for ch in text:
        if ch in '([':
            d += 1
        elif ch in ')]':
            d -= 1
        if ch == ',' and d == 0:
            out.append(cur); cur = ''
        else:
            cur += ch
    out.append(cur)
    return [t.strip() for t in out if t.strip()]


def _wp_cfun(expr):
    import cmath as _cm
    ns = {'__builtins__': {}, 'sin': _cm.sin, 'cos': _cm.cos, 'tan': _cm.tan, 'exp': _cm.exp, 'log': _cm.log, 'ln': _cm.log,
          'sqrt': _cm.sqrt, 'sinh': _cm.sinh, 'cosh': _cm.cosh, 'abs': abs, 'conj': lambda z: z.conjugate(), 'pi': _math.pi,
          'e': _math.e, 'i': 1j, 'j': 1j}
    code = compile(expr.replace('^', '**'), '<warp>', 'eval')

    def f(x, y):
        ns['z'] = complex(x, y)
        try:
            w = complex(eval(code, ns))
        except (ZeroDivisionError, OverflowError, ValueError):
            return float('nan'), float('nan')
        return w.real, w.imag
    return f


def _la_warp(self, f='x + 0.4*sin(y), y + 0.4*sin(x)', dur=3.0, unit=55, tex=None, hold=1.0, size=32, clear=True):
    """a NON-linear map of the plane: the grid lines bend. Every point glides in a straight line to its image.
        s.warp('x + 0.4*sin(y), y + 0.4*sin(x)')        two expressions in x and y (a ripple)
        s.warp('z^2')                                    a complex function of z = x + iy (also exp(z), 1/z, sin(z) ...)
        s.warp(lambda x, y: (x + y*y/4, y))              any Python function (x, y) -> (x', y')
    tex= sets the label; unit = pixels per 1.0; the unit square is drawn deformed (yellow)."""
    W, H = self.size
    if clear:
        self.clear_stage()
    pl = _LaPlane(self, unit)
    if callable(f):
        fn, lab = f, (tex or r'(x,\,y) \mapsto f(x,\,y)')
    else:
        txt = str(f)
        parts = _wp_split(txt)
        has_xy = bool(re.search(r'\b[xy]\b', txt))
        if len(parts) == 1 and not has_xy:
            cf = _wp_cfun(parts[0])
            fn = cf
            lab = tex or (r'z \mapsto ' + _wp_tex(parts[0]))
        else:
            if len(parts) != 2:
                raise ValueError('warp needs two expressions "fx, fy" in x and y, or one expression in z')
            gx, gy = _alg_fn(parts[0], names=('x', 'y')), _alg_fn(parts[1], names=('x', 'y'))
            fn = lambda x, y: (gx(x, y), gy(x, y))
            lab = tex or (r'(x,\,y) \mapsto \left(%s,\; %s\right)' % (_wp_tex(parts[0]), _wp_tex(parts[1])))
    ghost = pl.ghost()
    for o in ghost:
        o.p0[_OPA] = o.cur[_OPA] = 0.0
    with self.together():
        for o in ghost:
            o.fade_in(0.5)
    rad = max(_math.hypot(W - pl.cx, H - pl.cy), _math.hypot(pl.cx, H - pl.cy), _math.hypot(W - pl.cx, pl.cy), _math.hypot(pl.cx, pl.cy)) / float(unit)
    N = int(min(max(_math.ceil(rad) + 1, 8), 24))
    step = 0.25
    LIM = 6000.0

    def img(x, y):
        try:
            u, v = fn(x, y)
            u, v = float(u), float(v)
        except Exception:                                          # noqa  (outside the domain)
            u, v = float('nan'), float('nan')
        px, py = pl.p(u, v)
        if px != px or py != py:                                   # not defined here: stay where the last point was
            return None
        return (max(-LIM, min(LIM, px)), max(-LIM, min(LIM, py)))

    def curve(points):
        """image of a list of source points; undefined ones copy their neighbour so the curve keeps its point count"""
        out, last = [], None
        for (x, y) in points:
            q = img(x, y)
            if q is None:
                q = last
            out.append(q)
            if q is not None:
                last = q
        first = next((q for q in out if q is not None), pl.p(0, 0))
        return [q if q is not None else first for q in out]
    lines = []
    for k in range(-N, N + 1):
        col = '#4f8fd6' if k else '#9ec5f4'
        sw = 2.4 if k == 0 else 1.6
        n = int(2 * N / step) + 1
        src_v = [(k, -N + i * step) for i in range(n)]
        src_h = [(-N + i * step, k) for i in range(n)]
        for src in (src_v, src_h):
            p0 = [pl.p(x, y) for x, y in src]
            ln = self.polyline(p0, stroke=col, width=sw, show=False)
            lines.append((ln, curve(src)))
    # the unit square, edges sampled so it bends too
    m = 16
    edge = [(i / float(m), 0.0) for i in range(m)] + [(1.0, i / float(m)) for i in range(m)] + \
           [(1.0 - i / float(m), 1.0) for i in range(m)] + [(0.0, 1.0 - i / float(m)) for i in range(m)]
    sq = self.polygon([pl.p(x, y) for x, y in edge], fill='yellow', fill_opacity=0.28, stroke='yellow', width=2.5, show=False)
    sq_img = curve(edge)
    ml = self.math(lab, 330, 80, size, 'white', show=False)
    with self.together():
        for ln, _ in lines:
            ln.fade_in(0.6)
        sq.fade_in(0.6); ml.write(0.9)
    self.wait(0.5)
    with self.together():
        for ln, tgt in lines:
            ax_, ay_ = ln.cur[_X], ln.cur[_Y]
            ln.morph_pts([v for q in tgt for v in (q[0] - ax_, q[1] - ay_)], dur, 'smooth')
        ax_, ay_ = sq.cur[_X], sq.cur[_Y]
        sq.morph_pts([v for q in sq_img for v in (q[0] - ax_, q[1] - ay_)], dur, 'smooth')
    out = ghost + [ln for ln, _ in lines] + [sq, ml]
    self.wait(hold)
    return Group(self, out)


Scene.warp = _la_warp


# ===================================================================================================
# 3D linear algebra & maps: transform3d (a 3x3 matrix), span3d (line / plane / space), warp3d (bending space)
# ===================================================================================================
class _Sp3:
    """a 3D view with the axes through the origin; model coordinates in -R..R. Everything drawn through it follows the camera."""
    def __init__(self, scene, R, size=250, azim=-55, elev=24, cx=None, cy=None):
        W, H = scene.size
        self.s, self.R = scene, float(R)
        self.a = Axes3D(scene, (-R, R), (-R, R), (-R, R), x=W * 0.62 if cx is None else cx, y=H * 0.56 if cy is None else cy,
                        size=size, azim=azim, elev=elev, floor=False, labels=(None, None, None), zscale=1.0)
        self.items = []                                        # (obj, model points, kind)

    def n(self, p):
        return (p[0] / self.R, p[1] / self.R, p[2] / self.R)

    def line(self, pts, color='white', width=2.0, opa=1.0, reg=True):
        o = self.a._line3([self.n(p) for p in pts], color, width, opa)
        self.a._all.append(o)
        if reg:
            self.items.append((o, [tuple(p) for p in pts], 'pts'))
        return o

    def poly(self, pts, fill='yellow', opa=0.18, reg=True):
        a = self.a
        o = self.s._mk('poly', 'world', 1, False, x=0, y=0)
        o.pts = [v for p in pts for v in a._proj(self.n(p))]
        o.p0[_X] = o.cur[_X] = a._dx
        o.p0[_Y] = o.cur[_Y] = a._dy
        self.s._style(o, fill, None, 1.0, 1.0, opa)
        a._lines.append((o, [self.n(p) for p in pts]))
        a._all.append(o)
        if reg:
            self.items.append((o, [tuple(p) for p in pts], 'pts'))
        return o

    def dot(self, p, color='yellow', r=6, reg=True):
        o = self.a._anchor(self.s.dot(0, 0, r=r, fill=color, show=False, z=4), self.n(p))
        self.a._all.append(o)
        if reg:
            self.items.append((o, [tuple(p)], 'dot'))
        return o

    def label(self, text, p, color='white', size=None, dx=0, dy=0, reg=True):
        o = self.a._anchor(self.s.label(text, 0, 0, size=size, color=color, show=False, z=4), self.n(p))
        self.a._all.append(o)
        o._off = (dx, dy)
        if dx or dy:
            o.p0[_X] += dx
            o.p0[_Y] += dy
            o.cur = list(o.p0)
        if reg:
            self.items.append((o, [tuple(p)], 'dot'))
        return o

    @staticmethod
    def arrow_pts(tail, tip, head=0.3, spread=0.12):
        d = [tip[i] - tail[i] for i in range(3)]
        L = _math.sqrt(sum(v * v for v in d))
        if L < 1e-9:
            return [tuple(tail), tuple(tip)]
        u = [v / L for v in d]
        h = min(head, 0.45 * L)
        ref = (0, 0, 1) if abs(u[2]) < 0.9 else (1, 0, 0)
        p = [u[1] * ref[2] - u[2] * ref[1], u[2] * ref[0] - u[0] * ref[2], u[0] * ref[1] - u[1] * ref[0]]
        pl = _math.sqrt(sum(v * v for v in p)) or 1.0
        p = [v / pl for v in p]
        q = [u[1] * p[2] - u[2] * p[1], u[2] * p[0] - u[0] * p[2], u[0] * p[1] - u[1] * p[0]]
        base = [tip[i] - h * u[i] for i in range(3)]
        w = spread * h / 0.3
        out = [tuple(tail), tuple(tip)]
        for s_, v in ((1, p), (-1, p), (1, q), (-1, q)):
            out += [tuple(base[i] + s_ * w * v[i] for i in range(3)), tuple(tip)]
        return out

    def arrow(self, tail, tip, color='white', width=4.0, reg=True):
        o = self.line(self.arrow_pts(tail, tip), color, width, 1.0, reg=False)
        if reg:
            self.items.append((o, (tuple(tail), tuple(tip)), 'arrow'))
        return o

    def axes(self, color='#6b7280', ext=1.0):
        R = self.R * ext
        objs = []
        for i, name in enumerate('xyz'):
            e = [0, 0, 0]
            e[i] = R
            m = [0, 0, 0]
            m[i] = -R
            objs.append(self.line([tuple(m), tuple(e)], color, 2.0, 1.0, reg=False))
            lp = [0, 0, 0]
            lp[i] = R * 1.07
            objs.append(self.label(name, tuple(lp), color, size=max(16, self.s.font_size * 0.7), reg=False))
        return objs

    # ---- moving things (the camera stays where it is) ----
    def go(self, mapper, dur, ease='smooth'):
        """send every registered item to mapper(point); call inside  with scene.together():"""
        a = self.a
        for o, src, kind in self.items:
            if kind == 'pts':
                new = [mapper(p) for p in src]
                o.morph_pts([v for p in new for v in a._proj(self.n(p))], dur, ease)
                for i, (oo, _) in enumerate(a._lines):
                    if oo is o:
                        a._lines[i] = (o, [self.n(p) for p in new])
                        break
            elif kind == 'arrow':
                tl, tp = mapper(src[0]), mapper(src[1])
                new = self.arrow_pts(tl, tp)
                o.morph_pts([v for p in new for v in a._proj(self.n(p))], dur, ease)
                for i, (oo, _) in enumerate(a._lines):
                    if oo is o:
                        a._lines[i] = (o, [self.n(p) for p in new])
                        break
            else:
                p = mapper(src[0])
                px, py = a._proj(self.n(p))
                dx, dy = getattr(o, '_off', (0, 0))
                o.move_to(px + a._dx + dx, py + a._dy + dy, dur, ease)
                for i, (oo, _) in enumerate(a._anchors):
                    if oo is o:
                        a._anchors[i] = (o, self.n(p))
                        break
        self.items = [(o, ([mapper(p) for p in src] if kind == 'pts' else (mapper(src[0]), mapper(src[1])) if kind == 'arrow'
                           else [mapper(src[0])]), kind) for o, src, kind in self.items]


def _l3_mul(M, p):
    return tuple(M[i][0] * p[0] + M[i][1] * p[1] + M[i][2] * p[2] for i in range(3))


def _l3_det(M):
    return (M[0][0] * (M[1][1] * M[2][2] - M[1][2] * M[2][1]) - M[0][1] * (M[1][0] * M[2][2] - M[1][2] * M[2][0])
            + M[0][2] * (M[1][0] * M[2][1] - M[1][1] * M[2][0]))


def _l3_rank(vs, tol=1e-9):
    rows = [list(map(float, v)) for v in vs]
    r = 0
    for c in range(3):
        piv = max(range(r, len(rows)), key=lambda i: abs(rows[i][c]), default=None)
        if piv is None or abs(rows[piv][c]) < tol:
            continue
        rows[r], rows[piv] = rows[piv], rows[r]
        for i in range(len(rows)):
            if i != r:
                f = rows[i][c] / rows[r][c]
                rows[i] = [x - f * y for x, y in zip(rows[i], rows[r])]
        r += 1
        if r == len(rows):
            break
    return r


def _l3_eig(M):
    """real eigenpairs of a 3x3 matrix: [(lambda, unit eigenvector)]"""
    a = M
    c2 = -(a[0][0] + a[1][1] + a[2][2])
    c1 = (a[0][0] * a[1][1] - a[0][1] * a[1][0]) + (a[0][0] * a[2][2] - a[0][2] * a[2][0]) + (a[1][1] * a[2][2] - a[1][2] * a[2][1])
    c0 = -_l3_det(a)
    # roots of x^3 + c2 x^2 + c1 x + c0 (Cardano via the depressed cubic, real roots only)
    p = c1 - c2 * c2 / 3.0
    q = 2 * c2 ** 3 / 27.0 - c2 * c1 / 3.0 + c0
    disc = (q / 2.0) ** 2 + (p / 3.0) ** 3
    roots = []
    if disc > 1e-12:
        sq = _math.sqrt(disc)
        u = _math.copysign(abs(-q / 2.0 + sq) ** (1 / 3.0), -q / 2.0 + sq)
        v = _math.copysign(abs(-q / 2.0 - sq) ** (1 / 3.0), -q / 2.0 - sq)
        roots = [u + v - c2 / 3.0]
    elif p == 0 and abs(q) < 1e-12:
        roots = [-c2 / 3.0]
    else:
        r = _math.sqrt(max(-p / 3.0, 1e-30))
        th = _math.acos(max(-1.0, min(1.0, -q / (2 * r ** 3))))
        roots = [2 * r * _math.cos((th + 2 * _math.pi * k) / 3.0) - c2 / 3.0 for k in range(3)]
    out = []
    for lam in sorted(set(round(x, 9) for x in roots)):
        B = [[a[i][j] - (lam if i == j else 0.0) for j in range(3)] for i in range(3)]
        best, bv = 0.0, None
        for i in range(3):
            for j in range(i + 1, 3):
                cr = (B[i][1] * B[j][2] - B[i][2] * B[j][1], B[i][2] * B[j][0] - B[i][0] * B[j][2], B[i][0] * B[j][1] - B[i][1] * B[j][0])
                n = _math.sqrt(sum(t * t for t in cr))
                if n > best:
                    best, bv = n, cr
        if bv is not None and best > 1e-7:
            out.append((lam, tuple(t / best for t in bv)))
    return out


def _l3_cube(sp, mapper=None, color='yellow'):
    V = {(x, y, z): (float(x), float(y), float(z)) for x in (0, 1) for y in (0, 1) for z in (0, 1)}
    faces = [[(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)], [(0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)],
             [(0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1)], [(0, 1, 0), (1, 1, 0), (1, 1, 1), (0, 1, 1)],
             [(0, 0, 0), (0, 1, 0), (0, 1, 1), (0, 0, 1)], [(1, 0, 0), (1, 1, 0), (1, 1, 1), (1, 0, 1)]]
    objs = []
    for f in faces:
        objs.append(sp.poly([V[c] for c in f], color, 0.16))
    loops = [[(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (0, 0, 0)], [(0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1), (0, 0, 1)]]
    for lp in loops:
        objs.append(sp.line([V[c] for c in lp], color, 2.6))
    for c in ((0, 0), (1, 0), (1, 1), (0, 1)):
        objs.append(sp.line([V[(c[0], c[1], 0)], V[(c[0], c[1], 1)]], color, 2.6))
    return objs


def _l3_matrix_tex(M):
    return r'\begin{pmatrix} %s & %s & %s \\ %s & %s & %s \\ %s & %s & %s \end{pmatrix}' % tuple(_la_fmt(M[i][j]) for i in range(3) for j in range(3))


def _la3_transform(self, M=((1, 1, 0), (0, 1, 0), (0, 0, 1)), dur=3.0, N=2, eigen=True, orbit=110, size=270, hold=1.0,
                   fsize=30, clear=True, azim=-55, elev=24):
    """a 3x3 matrix as a transformation of space:  s.transform3d(((2, 0, 1), (0, 1, 0), (0, 0, 1)))
    the grid on the three coordinate planes bends (straight and parallel), i-hat (green), j-hat (red) and k-hat (blue) land on the
    matrix columns, the unit cube becomes a parallelepiped of volume |det|; eigen=True then draws the real eigenvector lines;
    orbit = degrees the camera turns at the end so you can see the depth (0 = stay)."""
    W, H = self.size
    M = [[float(v) for v in row] for row in M]
    if clear:
        self.clear_stage()
    ap = lambda p: _l3_mul(M, p)
    ext = 1.0
    for x in (0, 1):
        for y in (0, 1):
            for z in (0, 1):
                ext = max(ext, max(abs(v) for v in ap((x, y, z))))
    gext = max(max(abs(c) for c in ap((x, y, z))) for x in (-N, N) for y in (-N, N) for z in (-N, N))   # where the grid ends up
    R = max(float(N), _math.ceil(max(1.3 * ext, 0.7 * gext)))
    sp = _Sp3(self, R, size, azim, elev)
    ax_objs = sp.axes()
    grid, gcol = [], '#4f8fd6'
    for k in range(-N, N + 1):
        col = gcol if k else '#9ec5f4'
        sw = 1.4
        grid.append(sp.line([(-N, k, 0), (N, k, 0)], col, sw, 0.8))        # xy plane
        grid.append(sp.line([(k, -N, 0), (k, N, 0)], col, sw, 0.8))
        grid.append(sp.line([(-N, 0, k), (N, 0, k)], col, sw, 0.8))        # xz plane
        grid.append(sp.line([(k, 0, -N), (k, 0, N)], col, sw, 0.8))
        grid.append(sp.line([(0, -N, k), (0, N, k)], col, sw, 0.8))        # yz plane
        grid.append(sp.line([(0, k, -N), (0, k, N)], col, sw, 0.8))
    cube = _l3_cube(sp)
    bas = [sp.arrow((0, 0, 0), (1, 0, 0), '#4cd964', 5), sp.arrow((0, 0, 0), (0, 1, 0), '#ff5a5f', 5), sp.arrow((0, 0, 0), (0, 0, 1), '#4fa8ff', 5)]
    ml = self.math(r'M = ' + _l3_matrix_tex(M), 205, 100, fsize * 1.05, 'white', show=False)
    with self.together():
        for o in ax_objs:
            o.create(0.8) if o.kind == _SK['polyline'] else o.fade_in(0.6)
        for o in grid:
            o.fade_in(0.8)
        ml.write(1.0)
    with self.together():
        for o in cube:
            o.fade_in(0.7)
        for o in bas:
            o.create(0.8)
    self.wait(0.5)
    with self.together():
        sp.go(ap, dur, 'smooth')
    det = _l3_det(M)
    dl = self.math(r'\det M = %s' % _la_fmt(round(det, 4)), 205, 235, fsize * 0.95, 'yellow', show=False)
    dl.write(0.9)
    note = ('volume scaled by %s' % _fmt(round(abs(det), 3))) if abs(det) > 1e-9 else 'space collapses onto a plane or a line (det = 0)'
    if det < -1e-9:
        note += ', orientation flipped'
    nl = self.label(note, 40, 285, size=fsize * 0.62, color='yellow', align='left', show=False)
    nl.fade_in(0.6)
    out = ax_objs + grid + cube + bas + [ml, dl, nl]
    self.wait(hold)
    if eigen:
        ev = _l3_eig(M)
        cols = ['#ff8ad8', '#8affc1', '#ffd36e']
        for k, (lam, v) in enumerate(ev[:3]):
            e = R * 0.96
            ln = sp.line([(-e * v[0], -e * v[1], -e * v[2]), (e * v[0], e * v[1], e * v[2])], cols[k], 3.6, 1.0, reg=False)
            lb = self.math(r'\lambda_%d = %s' % (k + 1, _la_fmt(round(lam, 3))), 205, 345 + k * 52, fsize * 0.9, cols[k], show=False)
            with self.together():
                ln.create(0.9); lb.write(0.9)
            out += [ln, lb]
        if not ev:
            m = self.label('no real eigenvectors', 40, 345, size=fsize * 0.6, color='red', align='left', show=False)
            m.fade_in(0.6)
            out.append(m)
        self.wait(0.5)
    if orbit:
        sp.a.rotate(orbit, 0, dur=4.0)
    self.wait(hold)
    return Group(self, out)


def _la3_span(self, vectors=((2, 0, 0), (0, 2, 0), (1, 1, 2)), R=None, orbit=140, size=270, hold=1.0, fsize=30, clear=True,
              azim=-55, elev=24):
    """the span of 1, 2 or 3 vectors in space: a line, a plane or all of space.  s.span3d([(2, 1, 0), (0, 1, 2)])
    the combinations a*u + b*v (+ c*w) appear as dots; dependent vectors are reported"""
    W, H = self.size
    vs = [tuple(float(c) for c in v) for v in vectors][:3]
    if clear:
        self.clear_stage()
    ext = max(2.0, max(abs(c) for v in vs for c in v))
    R = R or _math.ceil(ext * 1.6)
    sp = _Sp3(self, R, size, azim, elev)
    ax_objs = sp.axes()
    cols = ['#4fc3f7', '#ffb74d', '#81c784']
    names = ['u', 'v', 'w']
    arrows, labs = [], []
    for i, v in enumerate(vs):
        arrows.append(sp.arrow((0, 0, 0), v, cols[i], 5, reg=False))
        labs.append(sp.label(names[i], tuple(1.12 * c for c in v), cols[i], size=fsize * 0.85, reg=False))
    rk = _l3_rank(vs)
    with self.together():
        for o in ax_objs:
            o.create(0.8) if o.kind == _SK['polyline'] else o.fade_in(0.6)
    with self.together():
        for o in arrows:
            o.create(0.9)
        for o in labs:
            o.fade_in(0.9)
    self.wait(0.4)
    out = ax_objs + arrows + labs
    tl = self.math(r'\operatorname{span}\{%s\}' % ',\\,'.join(names[:len(vs)]), 190, 90, fsize * 1.15, 'yellow', show=False)
    tl.write(0.9)
    out.append(tl)
    comb = lambda co: tuple(sum(co[i] * vs[i][k] for i in range(len(vs))) for k in range(3))
    parts = []
    if rk == 1:
        u = next(v for v in vs if any(abs(c) > 1e-9 for c in v))
        L = R * 0.98 / max(abs(c) for c in u)
        ln = sp.line([tuple(-L * c for c in u), tuple(L * c for c in u)], '#fff176', 4.5, 1.0, reg=False)
        ln.create(1.6)
        parts.append(ln)
        what = 'a line through the origin'
    elif rk == 2:
        ind = [vs[0]]
        for v in vs[1:]:
            if _l3_rank(ind + [v]) > len(ind):
                ind.append(v)
        u, w = ind[0], ind[1]
        ex = 1.7
        quad = [comb2 for comb2 in ()]
        P = lambda a_, b_: tuple(a_ * u[k] + b_ * w[k] for k in range(3))
        pl = sp.poly([P(-ex, -ex), P(ex, -ex), P(ex, ex), P(-ex, ex)], '#fff176', 0.2, reg=False)
        pl.fade_in(1.4)
        parts.append(pl)
        dots = []
        for a_ in range(-2, 3):
            for b_ in range(-2, 3):
                dots.append(sp.dot(P(a_, b_), '#fff176', 4.5, reg=False))
        with self.together():
            for d in dots:
                d.fade_in(0.9)
        parts += dots
        nrm = (u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0])
        nl_ = _math.sqrt(sum(c * c for c in nrm)) or 1.0
        sc_ = 1.5
        na = sp.arrow((0, 0, 0), tuple(sc_ * c / nl_ for c in nrm), '#ff8ad8', 3.5, reg=False)
        na.create(0.9)
        nlab = sp.label('n', tuple(1.15 * sc_ * c / nl_ for c in nrm), '#ff8ad8', size=fsize * 0.8, reg=False)
        nlab.fade_in(0.6)
        parts += [na, nlab]
        what = 'a plane through the origin  (normal n = u x v)'
    else:
        dots = []
        for a_ in (-1, 0, 1):
            for b_ in (-1, 0, 1):
                for c_ in (-1, 0, 1):
                    dots.append(sp.dot(comb((a_, b_, c_)), '#fff176', 4.5, reg=False))
        with self.together():
            for d in dots:
                d.fade_in(1.0)
        parts += dots
        P = lambda a_, b_, c_: comb((a_, b_, c_))
        para = []
        for f_ in ([(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)], [(0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)],
                   [(0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1)], [(0, 1, 0), (1, 1, 0), (1, 1, 1), (0, 1, 1)],
                   [(0, 0, 0), (0, 1, 0), (0, 1, 1), (0, 0, 1)], [(1, 0, 0), (1, 1, 0), (1, 1, 1), (1, 0, 1)]):
            para.append(sp.poly([P(*c) for c in f_], '#fff176', 0.15, reg=False))
        with self.together():
            for q in para:
                q.fade_in(1.0)
        parts += para
        what = 'all of 3D space'
    out += parts
    msg = what if rk == len(vs) else '%s  -  the vectors are dependent (rank %d of %d)' % (what, rk, len(vs))
    ml = self.label(msg, 40, 150, size=fsize * 0.62, color='yellow', align='left', show=False)
    ml.fade_in(0.7)
    out.append(ml)
    self.wait(hold)
    if orbit:
        sp.a.rotate(orbit, 0, dur=4.5)
    self.wait(hold)
    return Group(self, out)


def _la3_warp(self, f='x + 0.5*sin(y), y + 0.5*sin(z), z + 0.5*sin(x)', dur=3.0, N=2, orbit=110, size=270, hold=1.0, fsize=30,
              clear=True, azim=-55, elev=24, tex=None, samples=18):
    """a NON-linear map of space: the grid lines on the three coordinate planes (and the unit cube) bend.
        s.warp3d('x + 0.5*sin(y), y + 0.5*sin(z), z + 0.5*sin(x)')     three expressions in x, y, z
        s.warp3d(lambda x, y, z: (x, y, z + 0.3*(x*x + y*y)))          any Python function (x, y, z) -> (x', y', z')"""
    W, H = self.size
    if clear:
        self.clear_stage()
    if callable(f):
        fn, lab = f, (tex or r'(x,y,z) \mapsto f(x,y,z)')
    else:
        parts = _wp_split(str(f))
        if len(parts) != 3:
            raise ValueError('warp3d needs three expressions "fx, fy, fz" in x, y, z')
        g3 = [_alg_fn(p, names=('x', 'y', 'z')) for p in parts]
        fn = lambda x, y, z: tuple(g(x, y, z) for g in g3)
        lab = tex or (r'(x,y,z) \mapsto \left(%s,\; %s,\; %s\right)' % tuple(_wp_tex(p) for p in parts))
    last = [(0.0, 0.0, 0.0)]

    def mp(p):
        try:
            q = tuple(float(c) for c in fn(*p))
            if any(c != c or abs(c) > 1e3 for c in q):
                raise ValueError
            last[0] = q
            return q
        except Exception:                                      # noqa  (undefined here: keep the last good point)
            return last[0]
    # size the view from where the grid ends up
    ext = float(N)
    for x in (-N, 0, N):
        for y in (-N, 0, N):
            for z in (-N, 0, N):
                ext = max(ext, max(abs(c) for c in mp((x, y, z))))
    R = max(float(N), _math.ceil(min(ext, 20.0) * 1.1))
    sp = _Sp3(self, R, size, azim, elev)
    ax_objs = sp.axes()
    grid = []

    def seg(a_, b_):
        return [tuple(a_[i] + (b_[i] - a_[i]) * t / float(samples) for i in range(3)) for t in range(samples + 1)]
    for k in range(-N, N + 1):
        col = '#4f8fd6' if k else '#9ec5f4'
        for (a_, b_) in (((-N, k, 0), (N, k, 0)), ((k, -N, 0), (k, N, 0)), ((-N, 0, k), (N, 0, k)), ((k, 0, -N), (k, 0, N)),
                         ((0, -N, k), (0, N, k)), ((0, k, -N), (0, k, N))):
            grid.append(sp.line(seg(a_, b_), col, 1.4, 0.8))
    cube = []
    V = {(x, y, z): (float(x), float(y), float(z)) for x in (0, 1) for y in (0, 1) for z in (0, 1)}
    for lp in ([(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (0, 0, 0)], [(0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1), (0, 0, 1)]):
        pts = []
        for c1, c2 in zip(lp, lp[1:]):
            pts += seg(V[c1], V[c2])[:-1]
        pts.append(V[lp[-1]])
        cube.append(sp.line(pts, '#fff176', 3.0))
    for c in ((0, 0), (1, 0), (1, 1), (0, 1)):
        cube.append(sp.line(seg(V[(c[0], c[1], 0)], V[(c[0], c[1], 1)]), '#fff176', 3.0))
    ml = self.math(lab, W / 2, 55, fsize * 0.9, 'white', show=False)
    with self.together():
        for o in ax_objs:
            o.create(0.8) if o.kind == _SK['polyline'] else o.fade_in(0.6)
        for o in grid:
            o.fade_in(0.8)
        for o in cube:
            o.fade_in(0.8)
        ml.write(1.0)
    self.wait(0.5)
    with self.together():
        sp.go(mp, dur, 'smooth')
    out = ax_objs + grid + cube + [ml]
    self.wait(hold)
    if orbit:
        sp.a.rotate(orbit, 0, dur=4.0)
    self.wait(hold)
    return Group(self, out)


Scene.transform3d = _la3_transform
Scene.span3d = _la3_span
Scene.warp3d = _la3_warp


# ---------------------------------------------------------------------------------------------------------
# Homogeneous transformations: 3x3 in 2D, 4x4 in 3D  (translation and perspective become matrices too)
# ---------------------------------------------------------------------------------------------------------
def _hm_ident(n):
    return [[1.0 if i == j else 0.0 for j in range(n)] for i in range(n)]


def _hm_mm(A, B):
    n = len(A)
    return [[sum(A[i][k] * B[k][j] for k in range(n)) for j in range(n)] for i in range(n)]


def _hm_step(step, dim):
    """one step -> (matrix, name, list of matrices that make it up in small pieces)
        ('translate', tx, ty[, tz])   ('rotate', deg)  or 3D ('rotate', deg, 'x'|'y'|'z')   ('scale', s) / ('scale', sx, sy[, sz])
        ('shear', kx, ky) 2D / ('shear', kxy, kxz, kyx, kyz, kzx, kzy) 3D   ('perspective', px, py) 2D / ('perspective', d) 3D
        or a raw (dim+1)x(dim+1) matrix"""
    n = dim + 1
    if not isinstance(step, (tuple, list)) or (step and isinstance(step[0], (tuple, list))):
        M = [[float(v) for v in r] for r in step]
        if len(M) != n or any(len(r) != n for r in M):
            raise ValueError('homogeneous: a raw step must be %dx%d' % (n, n))
        return M, 'M', [M]
    kind = str(step[0]).lower()
    a = [float(v) for v in step[1:] if not isinstance(v, str)]
    M = _hm_ident(n)
    if kind in ('translate', 'move', 't'):
        if len(a) != dim:
            raise ValueError('translate needs %d numbers' % dim)
        for i in range(dim):
            M[i][dim] = a[i]
        return M, 'translate', [M]
    if kind in ('scale', 's'):
        if len(a) == 1:
            a = a * dim
        if len(a) != dim:
            raise ValueError('scale needs 1 or %d numbers' % dim)
        for i in range(dim):
            M[i][i] = a[i]
        return M, 'scale', [M]
    if kind in ('rotate', 'rot', 'r'):
        ang = a[0] if a else 0.0
        axis = 'z'
        for v in step[1:]:
            if isinstance(v, str):
                axis = v.lower()
        pieces = max(1, int(_math.ceil(abs(ang) / 60.0)))
        def rot(th):
            c, sn = _math.cos(_math.radians(th)), _math.sin(_math.radians(th))
            R = _hm_ident(n)
            if dim == 2 or axis == 'z':
                R[0][0], R[0][1], R[1][0], R[1][1] = c, -sn, sn, c
            elif axis == 'x':
                R[1][1], R[1][2], R[2][1], R[2][2] = c, -sn, sn, c
            else:
                R[0][0], R[0][2], R[2][0], R[2][2] = c, sn, -sn, c
            return R
        return rot(ang), 'rotate', [rot(ang / pieces) for _ in range(pieces)]
    if kind in ('shear', 'sh'):
        if dim == 2:
            kx, ky = (a + [0.0, 0.0])[:2]
            M[0][1], M[1][0] = kx, ky
        else:
            v = (a + [0.0] * 6)[:6]
            M[0][1], M[0][2], M[1][0], M[1][2], M[2][0], M[2][1] = v
        return M, 'shear', [M]
    if kind in ('perspective', 'persp', 'p'):
        if dim == 2:
            px, py = (a + [0.0, 0.0])[:2]
            M[2][0], M[2][1] = px, py
        else:
            d = a[0] if a else 4.0
            M[3][2] = 1.0 / d
        return M, 'perspective', [M]
    raise ValueError('homogeneous: unknown step %r' % (kind,))


def _hm_parse(spec, dim):
    """spec: one raw matrix, or a list of steps -> list of (M, name, pieces)"""
    if isinstance(spec, (tuple, list)) and spec and isinstance(spec[0], (tuple, list)) and spec[0] and \
            not isinstance(spec[0][0], (str, tuple, list)) and len(spec) == dim + 1:
        return [_hm_step(spec, dim)]
    if isinstance(spec, (tuple, list)) and spec and isinstance(spec[0], str):
        return [_hm_step(spec, dim)]                              # a single ('rotate', 45) step
    return [_hm_step(st, dim) for st in spec]


def _hm_apply(M, p):
    n = len(M)
    v = list(p) + [1.0]
    w = [sum(M[i][j] * v[j] for j in range(n)) for i in range(n)]
    if abs(w[-1]) < 1e-6:
        raise ValueError('w = 0')
    return tuple(w[i] / w[-1] for i in range(n - 1))


def _hm_tex(M, hi=None):
    n = len(M)
    rows = r' \\ '.join(' & '.join(_la_fmt(M[i][j]) for j in range(n)) for i in range(n))
    return r'\begin{pmatrix} %s \end{pmatrix}' % rows


_HM_NAME = {'translate': 'translate', 'rotate': 'rotate', 'scale': 'scale', 'shear': 'shear', 'perspective': 'perspective', 'M': 'apply'}


def _hm_title(step, k, total):
    nm = step[1]
    head = ('step %d / %d: ' % (k + 1, total)) if total > 1 else ''
    return head + _HM_NAME.get(nm, nm)


def _la_homogeneous(self, steps, dur=2.0, unit=55, hold=0.8, size=26, clear=True, show_w=True, orbit=0, N=2,
                    azim=-55, elev=24, view=250, dim=None):
    """homogeneous transformations: translation and perspective become ordinary matrix products.
        s.homogeneous(((1, 0, 2), (0, 1, 1), (0, 0, 1)))                       one 3x3 matrix  -> acts on the plane (2D)
        s.homogeneous([('rotate', 45), ('translate', 2, 1), ('scale', 1.5)])   a pipeline, one step at a time (2D)
        s.homogeneous(M4)  /  s.homogeneous([('rotate', 60, 'z'), ('translate', 1, 0, 1)])   4x4 -> space (3D)
    Steps: translate, rotate (deg; 3D: axis 'x','y','z'), scale, shear, perspective (2D: px, py; 3D: d), or a raw matrix.
    dim=2 or 3 forces the dimension when the steps alone are ambiguous (e.g. only ('scale', 2)).
    A point (x, y) is lifted to (x, y, 1), multiplied, and divided by the last coordinate w.  The label shows the matrix of the
    current step and, at the end, the product M = M_n ... M_1.  Rotations are split into pieces of at most 60 degrees."""
    W, H = self.size
    if dim is not None:
        pass
    elif isinstance(steps, (tuple, list)) and steps and isinstance(steps[0], (tuple, list)) and steps[0] and \
            not isinstance(steps[0][0], (str, tuple, list)):
        dim = len(steps) - 1                                     # a raw matrix
    else:
        dim = None
        for st in (steps if (isinstance(steps, (tuple, list)) and steps and not isinstance(steps[0], str)) else [steps]):
            if isinstance(st, (tuple, list)) and st and isinstance(st[0], (tuple, list)):
                dim = len(st) - 1
                break
            if isinstance(st, (tuple, list)) and st and str(st[0]).lower() in ('translate', 'move', 't', 'scale', 's', 'shear', 'sh',
                                                                               'perspective', 'persp', 'p', 'rotate', 'rot', 'r'):
                nums = [v for v in st[1:] if not isinstance(v, str)]
                ax = [v for v in st[1:] if isinstance(v, str)]
                if str(st[0]).lower() in ('translate', 'move', 't') and len(nums) == 3:
                    dim = 3
                elif str(st[0]).lower() in ('translate', 'move', 't') and len(nums) == 2:
                    dim = 2
                elif ax and ax[0].lower() in ('x', 'y'):
                    dim = 3
                elif len(nums) == 3 and str(st[0]).lower() in ('scale', 's'):
                    dim = 3
                elif str(st[0]).lower() in ('perspective', 'persp', 'p') and len(nums) == 1:
                    dim = 3
                elif str(st[0]).lower() in ('perspective', 'persp', 'p') and len(nums) == 2:
                    dim = 2
                elif len(nums) == 6 and str(st[0]).lower() in ('shear', 'sh'):
                    dim = 3
                elif str(st[0]).lower() in ('shear', 'sh') and len(nums) == 2:
                    dim = 2
                if dim:
                    break
        if dim is None:
            dim = 2 if not (isinstance(steps, (tuple, list)) and any(isinstance(st, (tuple, list)) and len(st) > 2 and
                                                                     any(isinstance(v, str) and v.lower() in ('x', 'y', 'z') for v in st[1:])
                                                                     for st in steps)) else 3
    if dim not in (2, 3):
        raise ValueError('homogeneous: matrix must be 3x3 (2D) or 4x4 (3D)')
    seq = _hm_parse(steps, dim)
    total = len(seq)
    if clear:
        self.clear_stage()
    acc = _hm_ident(dim + 1)
    pieces_all = []                                              # (list of (cumulative matrix after piece), step index)
    for k, (M, nm, pcs) in enumerate(seq):
        plist = []
        cur = acc
        for pm in pcs:
            cur = _hm_mm(pm, cur)
            plist.append(cur)
        acc = _hm_mm(M, acc)
        pieces_all.append(plist)
    final = acc

    def show_label(txt_obj_old, tex, x, y, sz):
        o = self.math(tex, x, y, sz, 'white', show=False)
        if txt_obj_old is not None:
            txt_obj_old.fade_out(0.3)
        o.write(0.6)
        return o

    if dim == 2:
        pl = _LaPlane(self, unit)
        ghost = pl.ghost()
        for o in ghost:
            o.p0[_OPA] = o.cur[_OPA] = 0.0
        with self.together():
            for o in ghost:
                o.fade_in(0.5)
        rad = max(_math.hypot(W - pl.cx, H - pl.cy), _math.hypot(pl.cx, H - pl.cy), _math.hypot(W - pl.cx, pl.cy),
                  _math.hypot(pl.cx, pl.cy)) / float(unit)
        NN = int(min(max(_math.ceil(rad) + 1, 8), 20))
        step_ = 0.25
        LIM = 6000.0

        def img(M, x, y):
            try:
                u, v = _hm_apply(M, (x, y))
            except Exception:                                    # noqa  (w = 0: the point is at infinity)
                return None
            px, py = pl.p(u, v)
            if px != px or py != py:
                return None
            return (max(-LIM, min(LIM, px)), max(-LIM, min(LIM, py)))

        def curve(M, points):
            out, last = [], None
            for (x, y) in points:
                q = img(M, x, y)
                if q is None:
                    q = last
                out.append(q)
                if q is not None:
                    last = q
            first = next((q for q in out if q is not None), pl.p(0, 0))
            return [q if q is not None else first for q in out]
        lines = []
        for k in range(-NN, NN + 1):
            col = '#4f8fd6' if k else '#9ec5f4'
            sw = 2.4 if k == 0 else 1.6
            n = int(2 * NN / step_) + 1
            for src in ([(k, -NN + i * step_) for i in range(n)], [(-NN + i * step_, k) for i in range(n)]):
                ln = self.polyline([pl.p(x, y) for x, y in src], stroke=col, width=sw, show=False)
                lines.append((ln, src))
        corners = [(0, 0), (0.3, 0), (0.3, 0.55), (0.7, 0.55), (0.7, 0.8), (0.3, 0.8), (0.3, 1.1), (0.9, 1.1), (0.9, 1.4), (0, 1.4)]
        F = []
        for (a_, b_) in zip(corners, corners[1:] + corners[:1]):
            for i in range(8):
                F.append((a_[0] + (b_[0] - a_[0]) * i / 8.0, a_[1] + (b_[1] - a_[1]) * i / 8.0))
        sq = self.polygon([pl.p(x, y) for x, y in F], fill='yellow', fill_opacity=0.3, stroke='yellow', width=2.5, show=False)
        od = self.dot(pl.p(0, 0)[0], pl.p(0, 0)[1], r=7, fill='#ff6b6b', show=False)
        lab = self.math(r'(x,\,y) \to (x,\,y,\,1)' if show_w else r'(x,\,y)', W * 0.5, 50, size, 'white', show=False)
        with self.together():
            for ln, _ in lines:
                ln.fade_in(0.6)
            sq.fade_in(0.6)
            od.fade_in(0.6)
            lab.write(0.8)
        self.wait(0.6)
        cur_lab = lab
        for k, plist in enumerate(pieces_all):
            title = _hm_title(seq[k], k, total)
            tl = self.label(title, 40, 50, size=size * 0.85, color='yellow', align='left', show=False)
            ml = self.math(r'M_{%d} = %s' % (k + 1, _hm_tex(seq[k][0])), 190, 140, size * 0.9, 'white', show=False)
            with self.together():
                cur_lab.fade_out(0.3)
                tl.fade_in(0.4)
                ml.write(0.7)
            cur_lab = tl
            self.wait(0.4)
            share = float(dur) / max(1, len(plist))
            for cum in plist:
                with self.together():
                    for ln, src in lines:
                        tgt = curve(cum, src)
                        ax_, ay_ = ln.cur[_X], ln.cur[_Y]
                        ln.morph_pts([v for q in tgt for v in (q[0] - ax_, q[1] - ay_)], share, 'smooth')
                    tgt = curve(cum, F)
                    ax_, ay_ = sq.cur[_X], sq.cur[_Y]
                    sq.morph_pts([v for q in tgt for v in (q[0] - ax_, q[1] - ay_)], share, 'smooth')
                    q = img(cum, 0, 0)
                    if q is not None:
                        od.move_to(q[0], q[1], share, 'smooth')
            self.wait(0.4)
            ml.fade_out(0.3)
        keep = [ln for ln, _ in lines] + [sq, od, cur_lab]
        if total > 1:
            fm = self.math(r'M = %s = %s' % (_hm_prod(total), _hm_tex(final)), 230, 150, size * 0.9, 'white', show=False)
            fm.write(1.0)
            keep.append(fm)
        self.wait(hold)
        return Group(self, ghost + keep)

    # ---- 3D ----
    last = [(0.0, 0.0, 0.0)]

    def mp_for(M):
        def mp(p):
            try:
                q = _hm_apply(M, p)
                if any(c != c or abs(c) > 1e3 for c in q):
                    raise ValueError
                last[0] = q
                return q
            except Exception:                                    # noqa
                return last[0]
        return mp
    ext = float(N)
    for cum_list in pieces_all:
        for cum in cum_list:
            mp = mp_for(cum)
            for x in (-N, 0, N):
                for y in (-N, 0, N):
                    for z in (-N, 0, N):
                        ext = max(ext, max(abs(c) for c in mp((x, y, z))))
    R = max(float(N), _math.ceil(min(ext, 20.0) * 1.1))
    sp = _Sp3(self, R, view, azim, elev)
    ax_objs = sp.axes()
    samples = 14

    def seg(a_, b_):
        return [tuple(a_[i] + (b_[i] - a_[i]) * t / float(samples) for i in range(3)) for t in range(samples + 1)]
    grid = []
    for k in range(-N, N + 1):
        col = '#4f8fd6' if k else '#9ec5f4'
        for (a_, b_) in (((-N, k, 0), (N, k, 0)), ((k, -N, 0), (k, N, 0)), ((-N, 0, k), (N, 0, k)), ((k, 0, -N), (k, 0, N)),
                         ((0, -N, k), (0, N, k)), ((0, k, -N), (0, k, N))):
            grid.append(sp.line(seg(a_, b_), col, 1.4, 0.8))
    cube = []
    V = {(x, y, z): (float(x), float(y), float(z)) for x in (0, 1) for y in (0, 1) for z in (0, 1)}
    for lp in ([(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (0, 0, 0)], [(0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1), (0, 0, 1)]):
        pts = []
        for c1, c2 in zip(lp, lp[1:]):
            pts += seg(V[c1], V[c2])[:-1]
        pts.append(V[lp[-1]])
        cube.append(sp.line(pts, '#fff176', 3.0))
    for c in ((0, 0), (1, 0), (1, 1), (0, 1)):
        cube.append(sp.line(seg(V[(c[0], c[1], 0)], V[(c[0], c[1], 1)]), '#fff176', 3.0))
    od = sp.dot((0, 0, 0), '#ff6b6b', 7)
    lab = self.math(r'(x,\,y,\,z) \to (x,\,y,\,z,\,1)' if show_w else r'(x,\,y,\,z)', W * 0.5, 50, size, 'white', show=False)
    with self.together():
        for o in ax_objs:
            o.create(0.8) if o.kind == _SK['polyline'] else o.fade_in(0.6)
        for o in grid + cube:
            o.fade_in(0.8)
        od.fade_in(0.6)
        lab.write(0.8)
    self.wait(0.6)
    cur_lab = lab
    for k, plist in enumerate(pieces_all):
        title = _hm_title(seq[k], k, total)
        tl = self.label(title, 40, 50, size=size * 0.85, color='yellow', align='left', show=False)
        ml = self.math(r'M_{%d} = %s' % (k + 1, _hm_tex(seq[k][0])), 150, 190, size * 0.62, 'white', show=False)
        with self.together():
            cur_lab.fade_out(0.3)
            tl.fade_in(0.4)
            ml.write(0.7)
        cur_lab = tl
        self.wait(0.4)
        share = float(dur) / max(1, len(plist))
        prev = _hm_ident(dim + 1)
        for pi, cum in enumerate(plist):
            base = plist[pi - 1] if pi else (pieces_all[k - 1][-1] if k else prev)
            inc = _hm_mm(cum, _hm_inverse(base))
            with self.together():
                sp.go(mp_for(inc), share, 'smooth')
        self.wait(0.4)
        ml.fade_out(0.3)
    if orbit:
        sp.a.rotate(orbit, 0, dur=4.0)
    keep = ax_objs + grid + cube + [od, cur_lab]
    if total > 1:
        fm = self.math(r'M = %s = %s' % (_hm_prod(total), _hm_tex(final)), 170, 200, size * 0.6, 'white', show=False)
        fm.write(1.0)
        keep.append(fm)
    self.wait(hold)
    return Group(self, keep)


def _hm_prod(total):
    return r' \cdot '.join('M_{%d}' % k for k in range(total, 0, -1))


def _hm_inverse(M):
    """Gauss-Jordan inverse of a small matrix"""
    n = len(M)
    A = [list(map(float, M[i])) + [1.0 if i == j else 0.0 for j in range(n)] for i in range(n)]
    for c in range(n):
        piv = max(range(c, n), key=lambda r: abs(A[r][c]))
        if abs(A[piv][c]) < 1e-12:
            raise ValueError('homogeneous: a step is not invertible')
        A[c], A[piv] = A[piv], A[c]
        d = A[c][c]
        A[c] = [v / d for v in A[c]]
        for r in range(n):
            if r != c:
                f = A[r][c]
                if f:
                    A[r] = [a - f * b for a, b in zip(A[r], A[c])]
    return [row[n:] for row in A]


Scene.homogeneous = _la_homogeneous


# ===================================================================================================
# Probability & statistics: law of large numbers, bell curve, binomial, central limit theorem, Bayes, describe
# ===================================================================================================
def _pr_cdf(z):
    return 0.5 * (1.0 + _math.erf(z / _math.sqrt(2.0)))


def _pr_nfmt(v, nd=4):
    return ('%.' + str(nd) + 'f') % v


def _pr_lln(self, p=0.5, n=300, seed=3, hold=1.0, size=30, clear=True):
    """law of large numbers: the running share of heads wanders, then settles at p:   s.law_of_large_numbers(0.5, n=300)"""
    W, H = self.size
    if clear:
        self.clear_stage()
    rnd = _random.Random(seed)
    flips = [1 if rnd.random() < p else 0 for _ in range(n)]
    ax = self.axes(x_range=(0, n, max(1, n // 5)), y_range=(0, 1, 0.25), x=W * 0.58, y=H * 0.55, width=820, height=380)
    ax.create(1.0)
    t = self.math(r'\frac{\text{heads}}{\text{flips}} \to p = %s' % _fmt(p), W / 2, 60, size * 1.2, 'yellow', show=False)
    t.write(0.9)
    pa, pb = ax.c2p(0, p), ax.c2p(n, p)
    pl = self.line(pa[0], pa[1], pb[0], pb[1], stroke='#e0556b', width=2.5, show=False)
    pl.create(0.8)
    rd = self.label('', 150, H * 0.5, size=size * 0.85, color='white', show=False)
    rd.set_text('flips = 0\nheads = 0\nshare = -', 'cut')
    rd.fade_in(0.4)
    cks = sorted(set(max(1, int(1.07 ** i)) for i in range(0, 200) if 1.07 ** i <= n) | {n})
    heads, k0, prev = 0, 0, None
    segs = [pl, t, rd]
    cum = []
    h = 0
    for f in flips:
        h += f
        cum.append(h)
    for k in cks:
        pt = ax.c2p(k, cum[k - 1] / float(k))
        if prev is not None:
            sg = self.line(prev[0], prev[1], pt[0], pt[1], stroke='cyan', width=3, show=False)
            with self.together():
                sg.fade_in(0.07)
                rd.set_text('flips = %d\nheads = %d\nshare = %s' % (k, cum[k - 1], _pr_nfmt(cum[k - 1] / float(k), 3)), 'cut')
            segs.append(sg)
            self.wait(0.03)
        prev = pt
    self.wait(hold)
    return Group(self, [ax] + segs)


def _pr_bell(self, mu=0.0, sigma=1.0, rule=True, shade=None, hold=1.0, size=30, clear=True):
    """the normal curve with the 68-95-99.7 rule (rule=True) or the probability of an interval:
        s.bell_curve(0, 1)            s.bell_curve(100, 15, rule=False, shade=(85, 130))"""
    W, H = self.size
    if clear:
        self.clear_stage()
    pk = 1.0 / (sigma * _math.sqrt(2 * _math.pi))
    ax = self.axes(x_range=(mu - 4 * sigma, mu + 4 * sigma, sigma), y_range=(0, pk * 1.25, pk / 2.0), x=W / 2, y=H * 0.56, width=980, height=400, numbers=False)
    ax.create(1.0)
    f = lambda x: pk * _math.exp(-0.5 * ((x - mu) / sigma) ** 2)
    pl = ax.plot(f, color='yellow')
    pl.create(1.4)
    tt = self.math(r'f(x) = \frac{1}{\sigma\sqrt{2\pi}}\, e^{-\frac{(x-\mu)^2}{2\sigma^2}}', W / 2, 62, size * 1.1, 'white', show=False)
    tt.write(1.2)
    out = [ax, pl, tt]
    for k in range(-4, 5):
        c = ax.c2p(mu + k * sigma, 0)
        lb = self.math(('\\mu' if k == 0 else ('\\mu %s %s\\sigma' % ('+' if k > 0 else '-', abs(k) if abs(k) > 1 else ''))), c[0], c[1] + 30, size * 0.62, 'gray', show=False)
        lb.fade_in(0.4)
        out.append(lb)
    if rule:
        for kk, col, op, txt in ((3, '#2f6fb0', 0.45, '99.7\\%'), (2, '#3d8fd1', 0.5, '95\\%'), (1, '#7ec8ff', 0.6, '68\\%')):
            ar = ax.area(pl, mu - kk * sigma, mu + kk * sigma, color=col, opacity=op)
            ar.fade_in(0.9)
            pr = 2 * _pr_cdf(kk) - 1
            lb = self.math(r'\mu \pm %s\sigma:\ %s' % (kk if kk > 1 else '', _pr_nfmt(pr * 100, 1) + '\\%'), W * 0.82, H * 0.2 + (3 - kk) * 52, size, col, show=False)
            lb.write(0.8)
            out += [ar, lb]
            self.wait(0.5)
    if shade:
        a, b = shade
        ar = ax.area(pl, max(a, ax.xmin), min(b, ax.xmax), color='#3d8fd1', opacity=0.55)
        ar.fade_in(1.0)
        pr = _pr_cdf((b - mu) / sigma) - _pr_cdf((a - mu) / sigma)
        lb = self.math(r'P(%s < X < %s) = %s' % (_fmt(a), _fmt(b), _pr_nfmt(pr, 4)), W * 0.78, H * 0.2, size * 1.1, '#7ec8ff', show=False)
        lb.write(1.0)
        out += [ar, lb]
    self.wait(hold)
    return Group(self, out)


def _pr_binomial(self, n=10, p=0.5, highlight=None, hold=1.0, size=30, clear=True):
    """binomial distribution as bars:   s.binomial(10, 0.5, highlight=(4, 6))   (highlight = P(lo <= X <= hi))"""
    W, H = self.size
    if clear:
        self.clear_stage()
    pm = [_math.comb(n, k) * p ** k * (1 - p) ** (n - k) for k in range(n + 1)]
    top = max(pm) * 1.2
    ax = self.axes(x_range=(-0.5, n + 0.5, 1), y_range=(0, top, top / 4), x=W / 2, y=H * 0.58, width=900, height=380, numbers=False)
    ax.create(1.0)
    tt = self.math(r'P(X=k) = \binom{n}{k}\, p^k (1-p)^{n-k}, \quad n = %d,\ p = %s' % (n, _fmt(p)), W / 2, 62, size * 1.05, 'white', show=False)
    tt.write(1.2)
    out = [ax, tt]
    bars = []
    bw = ax.w / (n + 1) * 0.8
    base = ax.c2p(0, 0)[1]
    for k, v in enumerate(pm):
        c = ax.c2p(k, 0)
        hgt = max(1.0, v / top * ax.h)
        b = self.rect(c[0], base - 0.5, bw, 1.0, fill='#3d8fd1', stroke=None, show=False)
        lb = self.label(str(k), c[0], base + 24, size=size * 0.65, color='gray', show=False)
        bars.append((b, hgt, c[0], lb))
    with self.together():
        for b, hgt, cx, lb in bars:
            b.fade_in(0.2)
            lb.fade_in(0.4)
    with self.together():
        for b, hgt, cx, lb in bars:
            b.resize(h=hgt, dur=1.2)
            b.move_to(cx, base - hgt / 2, 1.2)
    out += [b for b, _, _, _ in bars] + [lb for _, _, _, lb in bars]
    mean = n * p
    mc = ax.c2p(mean, 0)
    ml = self.line(mc[0], base, mc[0], base - ax.h, stroke='yellow', width=2.5, show=False)
    ml.create(0.6)
    mt = self.math(r'\mu = np = %s,\ \ \sigma = \sqrt{np(1-p)} = %s' % (_fmt(round(mean, 3)), _pr_nfmt(_math.sqrt(n * p * (1 - p)), 3)), W * 0.72, 130, size * 0.85, 'yellow', show=False)
    mt.write(1.0)
    out += [ml, mt]
    if highlight:
        lo, hi = highlight
        pr = sum(pm[k] for k in range(max(0, lo), min(n, hi) + 1))
        with self.together():
            for k, (b, _, _, _) in enumerate(bars):
                if lo <= k <= hi:
                    b.recolor(fill='#f2a33a', dur=0.6)
        hl = self.math(r'P(%d \le X \le %d) = %s' % (lo, hi, _pr_nfmt(pr, 4)), W * 0.72, 190, size, '#f2a33a', show=False)
        hl.write(1.0)
        out.append(hl)
    self.wait(hold)
    return Group(self, out)


def _pr_clt(self, source='uniform', n=8, trials=240, seed=5, hold=1.0, size=28, clear=True):
    """central limit theorem: averages of n draws pile up into a bell, whatever the source:
        s.clt('uniform', n=8)    s.clt('dice', n=10)    s.clt('exp', n=20)    s.clt('coin', n=30)"""
    W, H = self.size
    if clear:
        self.clear_stage()
    rnd = _random.Random(seed)
    srcs = {
        'uniform': (lambda: rnd.random(), 0.5, _math.sqrt(1 / 12.0), 'U(0,1)', (0, 1)),
        'dice': (lambda: float(rnd.randint(1, 6)), 3.5, _math.sqrt(35 / 12.0), 'die', (1, 6)),
        'exp': (lambda: rnd.expovariate(1.0), 1.0, 1.0, 'Exp(1)', (0, 5)),
        'coin': (lambda: float(rnd.random() < 0.5), 0.5, 0.5, 'coin', (0, 1)),
    }
    draw, mu, sd, nm, (slo, shi) = srcs[source]
    sm = sd / _math.sqrt(n)
    lo, hi = mu - 3.6 * sm, mu + 3.6 * sm
    B = 25
    bwid = (hi - lo) / B
    # source distribution (small, top-left)
    sx0, sy0, sw, sh = 60, 90, 320, 150
    ssamp = [draw() for _ in range(4000)]
    sb = 24
    scnt = [0] * sb
    for v in ssamp:
        scnt[min(sb - 1, max(0, int((v - slo) / float(shi - slo) * sb)))] += 1
    smax = max(scnt)
    sbars = []
    for i, c in enumerate(scnt):
        hh = c / float(smax) * sh
        sbars.append(self.rect(sx0 + (i + 0.5) * sw / sb, sy0 + sh - hh / 2, sw / sb * 0.9, max(1, hh), fill='#b07cd8', stroke=None, show=False))
    st = self.label('one draw (%s)' % nm, sx0 + sw / 2, sy0 - 28, size=size * 0.8, color='#b07cd8', show=False)
    with self.together():
        for b in sbars:
            b.fade_in(0.8)
        st.fade_in(0.6)
    ax = self.axes(x_range=(lo, hi, (hi - lo) / 6), y_range=(0, 1, 1), x=W * 0.6, y=H * 0.56, width=860, height=380, numbers=True, ticks=True)
    ax.create(0.9)
    mt = self.math(r'\bar{X} = \frac{X_1 + \dots + X_{%d}}{%d}' % (n, n), W * 0.6, 60, size * 1.3, 'yellow', show=False)
    mt.write(1.0)
    cnt = self.label('trials = 0', W * 0.82, 150, size=size, color='white', show=False)
    cnt.fade_in(0.4)
    base = ax.c2p(lo, 0)[1]
    d = max(4.0, min(14.0, 330.0 / (0.2 * trials)))
    stack = [0] * B
    dots = []
    k = 0
    batch = max(1, trials // 40)
    done = 0
    while done < trials:
        grp = []
        for _ in range(min(batch, trials - done)):
            m = sum(draw() for _ in range(n)) / float(n)
            bi = min(B - 1, max(0, int((m - lo) / bwid)))
            x = ax.c2p(lo + (bi + 0.5) * bwid, 0)[0]
            y = base - (stack[bi] + 0.5) * d - 2
            stack[bi] += 1
            c = self.circle(x, y - 90, d / 2 * 0.92, fill='#4fc3f7', stroke=None, show=False)
            grp.append((c, x, y))
        with self.together():
            for c, x, y in grp:
                c.fade_in(0.12)
                c.move_to(x, y, 0.3, 'smooth')
            done += len(grp)
            cnt.set_text('trials = %d' % done, 'cut')
        dots += [c for c, _, _ in grp]
        self.wait(0.02)
    out = [ax, mt, cnt, st] + sbars + dots
    # theoretical bell on top
    scale = trials * bwid
    mxp = max(1e-9, max(stack))
    f = lambda x: scale / (sm * _math.sqrt(2 * _math.pi)) * _math.exp(-0.5 * ((x - mu) / sm) ** 2)
    pts = []
    for i in range(121):
        x = lo + (hi - lo) * i / 120.0
        pts.append((ax.c2p(x, 0)[0], base - f(x) * d))
    bell = self.polyline(pts, stroke='#ff7043', width=4, show=False)
    bell.create(1.4)
    fm = self.math(r'\bar{X} \approx \mathcal{N}\!\left(\mu,\ \frac{\sigma^2}{n}\right) = \mathcal{N}(%s,\ %s^2)' % (_fmt(round(mu, 3)), _pr_nfmt(sm, 3)), W * 0.6, H - 30, size * 0.95, '#ff7043', show=False)
    fm.write(1.2)
    self.wait(hold)
    return Group(self, out + [bell, fm])


def _pr_bayes(self, prior=0.05, sens=0.9, fpr=0.1, names=('sick', 'healthy'), hold=1.0, size=28, clear=True):
    """Bayes' rule as an area diagram:   s.bayes(prior=0.05, sens=0.9, fpr=0.1)
    the square is everyone; the bright cells are the people who test positive; the share of those who are really sick is P(D | +)."""
    W, H = self.size
    if clear:
        self.clear_stage()
    L = 400.0
    x0, y0 = 90.0, 150.0
    wd = prior * L
    wh = L - wd
    tp = prior * sens
    fp = (1 - prior) * fpr
    post = tp / (tp + fp) if tp + fp > 0 else 0.0
    base = self.rect(x0 + L / 2, y0 + L / 2, L, L, fill=None, stroke='white', width=3, show=False)
    base.create(0.8)
    d_all = self.rect(x0 + wd / 2, y0 + L / 2, wd, L, fill='#2f6fb0', stroke=None, fill_opacity=0.35, show=False)
    h_all = self.rect(x0 + wd + wh / 2, y0 + L / 2, wh, L, fill='#7a7f8a', stroke=None, fill_opacity=0.25, show=False)
    with self.together():
        d_all.fade_in(0.8); h_all.fade_in(0.8)
    l1 = self.label('%s  %s%%' % (names[0], _fmt(prior * 100)), x0 + wd / 2, y0 - 22, size=size * 0.8, color='#7ec8ff', show=False)
    l2 = self.label('%s  %s%%' % (names[1], _fmt(round((1 - prior) * 100, 3))), x0 + wd + wh / 2, y0 - 22, size=size * 0.8, color='gray', show=False)
    with self.together():
        l1.fade_in(0.5); l2.fade_in(0.5)
    self.wait(0.4)
    d_pos = self.rect(x0 + wd / 2, y0 + L * sens / 2, wd, L * sens, fill='#4fc3f7', stroke=None, show=False)
    h_pos = self.rect(x0 + wd + wh / 2, y0 + L * fpr / 2, wh, L * fpr, fill='#f2a33a', stroke=None, show=False)
    with self.together():
        d_pos.fade_in(0.9); h_pos.fade_in(0.9)
    X = W * 0.68
    n1000 = 1000
    t1 = self.math(r'\text{of 1000 people: } %d \text{ sick}, \ %d \text{ healthy}' % (round(prior * n1000), round((1 - prior) * n1000)), X, 150, size * 0.95, 'white', show=False)
    t2 = self.math(r'\text{positive tests: } \color{#4fc3f7}{%s}\ \text{sick} + \color{#f2a33a}{%s}\ \text{healthy}' % (_fmt(round(tp * n1000, 2)), _fmt(round(fp * n1000, 2))), X, 225, size * 0.95, 'white', show=False) if False else \
        self.math(r'\text{positive tests: } %s \text{ sick} + %s \text{ healthy}' % (_fmt(round(tp * n1000, 2)), _fmt(round(fp * n1000, 2))), X, 225, size * 0.95, 'white', show=False)
    t1.write(0.9); self.wait(0.3); t2.write(0.9); self.wait(0.4)
    t3 = self.math(r'P(D\,|\,+) = \frac{P(+|D)\,P(D)}{P(+)}', X, 330, size * 1.0, 'yellow', show=False)
    t3.write(1.1)
    t3b = self.math(r'= \frac{%s \cdot %s}{%s \cdot %s + %s \cdot %s}' % (_fmt(sens), _fmt(prior), _fmt(sens), _fmt(prior), _fmt(fpr), _fmt(round(1 - prior, 4))), X, 440, size * 1.0, 'yellow', show=False)
    t3b.write(1.1)
    t4 = self.math(r'= %s \approx %s\%%' % (_pr_nfmt(post, 3), _fmt(round(post * 100, 1))), X, 550, size * 1.4, 'green', show=False)
    t4.write(1.0)
    t5 = self.label('a positive test is far from certain\nwhen the condition is rare', X, 650, size=size * 0.75, color='gray', show=False)
    t5.fade_in(0.8)
    self.wait(hold)
    return Group(self, [base, d_all, h_all, d_pos, h_pos, l1, l2, t1, t2, t3, t3b, t4, t5])


def _pr_describe(self, data, hold=1.0, size=28, clear=True, label=None):
    """summarise a list of numbers: dot plot, mean (triangle), median (line), box of the quartiles, spread:   s.describe([2, 3, 3, 4, 5, 9])"""
    W, H = self.size
    if clear:
        self.clear_stage()
    xs = sorted(float(v) for v in data)
    n = len(xs)
    mean = sum(xs) / n
    var = sum((v - mean) ** 2 for v in xs) / max(1, n - 1)
    sd = _math.sqrt(var)

    def q(p):
        k = (n - 1) * p
        f = int(_math.floor(k))
        c = min(n - 1, f + 1)
        return xs[f] + (xs[c] - xs[f]) * (k - f)
    med, q1, q3 = q(0.5), q(0.25), q(0.75)
    lo, hi = xs[0], xs[-1]
    pad = max(1.0, (hi - lo) * 0.12)
    a, b = lo - pad, hi + pad
    X0, X1, Y = 120.0, W - 120.0, H * 0.7
    sx = lambda v: X0 + (v - a) / (b - a) * (X1 - X0)
    axl = self.line(X0, Y, X1, Y, stroke='gray', width=3, show=False)
    axl.create(0.8)
    step = 1
    span = hi - lo
    for st in (1, 2, 5, 10, 20, 50, 100, 200, 500, 1000):
        step = st
        if span / st <= 12:
            break
    tk = []
    v = _math.ceil(a / step) * step
    while v <= b:
        p = sx(v)
        tk.append(self.line(p, Y - 7, p, Y + 7, stroke='gray', width=2, show=False))
        tk.append(self.label(_fmt(v), p, Y + 28, size=size * 0.65, color='gray', show=False))
        v += step
    with self.together():
        for t in tk:
            t.fade_in(0.5)
    dots, cnt = [], {}
    r = 11.0
    for v in xs:
        k = cnt.get(v, 0)
        cnt[v] = k + 1
        c = self.circle(sx(v), Y - 20 - k * 2 * r - 6 - 60, r * 0.95, fill='#4fc3f7', stroke=None, show=False)
        dots.append((c, sx(v), Y - 20 - k * 2 * r - 6))
    for c, x, y in dots:
        with self.together():
            c.fade_in(0.2)
            c.move_to(x, y, 0.4)
        self.wait(0.06)
    out = [axl] + tk + [c for c, _, _ in dots]
    # box plot below the axis
    by = Y + 90
    bx = self.rect((sx(q1) + sx(q3)) / 2, by, sx(q3) - sx(q1), 40, fill='#f2a33a', stroke='#f2a33a', fill_opacity=0.25, show=False)
    wl = self.line(sx(lo), by, sx(q1), by, stroke='#f2a33a', width=3, show=False)
    wr = self.line(sx(q3), by, sx(hi), by, stroke='#f2a33a', width=3, show=False)
    ml = self.line(sx(med), by - 20, sx(med), by + 20, stroke='#f2a33a', width=5, show=False)
    with self.together():
        bx.fade_in(0.6); wl.create(0.6); wr.create(0.6); ml.create(0.6)
    mp = self.polygon([(sx(mean), Y + 6), (sx(mean) - 11, Y + 26), (sx(mean) + 11, Y + 26)], fill='red', stroke=None, show=False)
    mp.pop(0.5)
    ml_ = self.label('mean', sx(mean), Y + 48, size=size * 0.65, color='red', show=False)
    ml_.fade_in(0.4)
    t = self.math(r'n = %d,\quad \bar{x} = %s,\quad \tilde{x} = %s,\quad s = %s,\quad \mathrm{IQR} = %s' % (n, _fmt(round(mean, 3)), _fmt(round(med, 3)), _fmt(round(sd, 3)), _fmt(round(q3 - q1, 3))), W / 2, 80, size * 1.05, 'white', show=False)
    t.write(1.2)
    note = 'mean is pulled by the outlier' if (hi - med) > 3 * max(1e-9, (q3 - q1)) and mean - med > 0.5 * max(sd, 1e-9) else ''
    out += [bx, wl, wr, ml, mp, ml_, t]
    if note:
        nn = self.label(note, W / 2, 140, size=size * 0.8, color='red', show=False)
        nn.fade_in(0.6)
        out.append(nn)
    self.wait(hold)
    return Group(self, out)


Scene.law_of_large_numbers = _pr_lln
Scene.bell_curve = _pr_bell
Scene.binomial = _pr_binomial
Scene.clt = _pr_clt
Scene.bayes = _pr_bayes
Scene.describe = _pr_describe


# ===================================================================================================
# Advanced: complex plane, Euler's formula, Fourier epicycles, slope fields (ODEs), vector fields, Taylor series
# ===================================================================================================
def _ad_hex(c):
    return '#%02x%02x%02x' % tuple(max(0, min(255, int(round(v)))) for v in c)


def _ad_mix(a, b, t):
    t = max(0.0, min(1.0, t))
    return _ad_hex([a[i] + (b[i] - a[i]) * t for i in range(3)])


def _ad_cx(z):
    z = complex(z)
    re, im = _la_fmt(round(z.real, 4)), _la_fmt(round(abs(z.imag), 4))
    if abs(z.imag) < 1e-9:
        return re
    if abs(z.real) < 1e-9:
        return ('-' if z.imag < 0 else '') + ('' if abs(abs(z.imag) - 1) < 1e-9 else im) + 'i'
    return '%s %s %si' % (re, '-' if z.imag < 0 else '+', '' if abs(abs(z.imag) - 1) < 1e-9 else im)


def _ad_complex_mul(self, z1=(1, 1), z2=(0, 1), unit=90, hold=1.0, size=30, clear=True):
    """multiplying complex numbers = rotate and scale:   s.complex_mul((2, 1), (0, 1))   (z as (re, im) or complex)"""
    W, H = self.size
    if clear:
        self.clear_stage()
    z1, z2 = complex(*z1) if not isinstance(z1, complex) else z1, complex(*z2) if not isinstance(z2, complex) else z2
    pl = _LaPlane(self, unit, cx=W * 0.38)
    g = pl.ghost()
    with self.together():
        for o in g:
            o.fade_in(0.6)
    lre = self.label('Re', pl.p(0, 0)[0] + 5.7 * unit, pl.cy - 14, size=size * 0.7, color='gray', show=False)
    lim = self.label('Im', pl.cx + 14, pl.cy - 3.4 * unit, size=size * 0.7, color='gray', show=False)
    o0 = pl.p(0, 0)
    a1 = self.arrow(o0[0], o0[1], *pl.p(z1.real, z1.imag), stroke='cyan', width=5, show=False)
    a2 = self.arrow(o0[0], o0[1], *pl.p(z2.real, z2.imag), stroke='orange', width=5, show=False)
    X = W * 0.76
    t1 = self.math(r'z_1 = %s = %s\,e^{i\,%s^\circ}' % (_ad_cx(z1), _fmt(round(abs(z1), 3)), _fmt(round(_math.degrees(_math.atan2(z1.imag, z1.real)), 1))), X, 110, size * 0.95, 'cyan', show=False)
    t2 = self.math(r'z_2 = %s = %s\,e^{i\,%s^\circ}' % (_ad_cx(z2), _fmt(round(abs(z2), 3)), _fmt(round(_math.degrees(_math.atan2(z2.imag, z2.real)), 1))), X, 200, size * 0.95, 'orange', show=False)
    with self.together():
        a1.create(0.8); t1.write(0.9); lre.fade_in(0.5); lim.fade_in(0.5)
    with self.together():
        a2.create(0.8); t2.write(0.9)
    self.wait(0.4)
    r1, th1 = abs(z1), _math.atan2(z1.imag, z1.real)
    r2, th2 = abs(z2), _math.atan2(z2.imag, z2.real)
    prod = z1 * z2
    ghost = self.arrow(o0[0], o0[1], *pl.p(z1.real, z1.imag), stroke='cyan', width=3, opacity=0.35, show=False)
    ghost.fade_in(0.01)
    pa = self.arrow(o0[0], o0[1], *pl.p(z1.real, z1.imag), stroke='green', width=6, show=False)
    pa.fade_in(0.4)
    n = 30
    arc = []
    for i in range(1, n + 1):
        u = _ease_py('smooth', i / float(n))
        r = r1 * (1 + (r2 - 1) * u)
        th = th1 + th2 * u
        p = pl.p(r * _math.cos(th), r * _math.sin(th))
        pa.aim(p[0], p[1], 2.0 / n, 'linear')
        arc.append(p)
        self.wait(0.0)
    tp = self.math(r'z_1 z_2 = (%s)(%s) = %s' % (_ad_cx(z1), _ad_cx(z2), _ad_cx(prod)), X, 310, size * 0.95, 'green', show=False)
    tp.write(1.0)
    tp2 = self.math(r'|z_1 z_2| = |z_1||z_2|,\quad \theta = \theta_1 + \theta_2', X, 400, size * 0.85, 'white', show=False)
    tp2.write(1.0)
    self.wait(hold)
    return Group(self, g + [lre, lim, a1, a2, ghost, pa, t1, t2, tp, tp2])


def _ad_euler(self, theta=_math.pi, unit=150, hold=1.0, size=32, clear=True):
    """e^{i*theta} walks along the unit circle (cos and sin are its shadows):   s.euler(3.14159)  ->  e^{i pi} = -1"""
    W, H = self.size
    if clear:
        self.clear_stage()
    pl = _LaPlane(self, unit, cx=W * 0.36, cy=H * 0.52)
    g = pl.ghost()
    with self.together():
        for o in g:
            o.fade_in(0.5)
    c = pl.p(0, 0)
    ring = self.circle(c[0], c[1], unit, fill=None, stroke='#7ec8ff', width=3, show=False)
    ring.create(1.0)
    X = W * 0.74
    tt = self.math(r'e^{i\theta} = \cos\theta + i\,\sin\theta', X, 90, size * 1.15, 'yellow', show=False)
    tt.write(1.1)
    ar = self.arrow(c[0], c[1], *pl.p(1, 0), stroke='yellow', width=5, show=False)
    ar.create(0.4)
    cs = self.line(pl.p(1, 0)[0], pl.p(1, 0)[1], pl.p(1, 0)[0], pl.p(1, 0)[1], stroke='#ff7043', width=4, show=False)
    sn = self.line(pl.p(1, 0)[0], pl.p(1, 0)[1], pl.p(1, 0)[0], pl.p(1, 0)[1], stroke='#66bb6a', width=4, show=False)
    cs.fade_in(0.01); sn.fade_in(0.01)
    rd = self.label('', X, 190, size=size * 0.9, color='white', show=False)
    rd.set_text('theta = 0.00\ncos = 1.00\nsin = 0.00', 'cut')
    rd.fade_in(0.4)
    n = max(24, int(abs(theta) * 14))
    dur = 3.0
    trail = []
    for i in range(1, n + 1):
        th = theta * _ease_py('smooth', i / float(n))
        px, py = _math.cos(th), _math.sin(th)
        pt = pl.p(px, py)
        with self.together():
            ar.aim(pt[0], pt[1], dur / n, 'linear')
            cs.move_to(pl.p(px / 2, 0)[0], pl.p(0, 0)[1], dur / n, 'linear'); cs.aim(pl.p(px, 0)[0], pl.p(0, 0)[1], dur / n, 'linear')
            sn.move_to(pt[0], pl.p(0, 0)[1], dur / n, 'linear'); sn.aim(pt[0], pt[1], dur / n, 'linear')
            rd.set_text('theta = %.2f\ncos = %.2f\nsin = %.2f' % (th, px, py), 'cut')
    out = g + [ring, ar, cs, sn, tt, rd]
    if abs(theta - _math.pi) < 1e-3:
        e1 = self.math(r'e^{i\pi} = \cos\pi + i \sin\pi = -1', X, 330, size * 1.1, 'green', show=False)
        e1.write(1.2)
        self.wait(0.4)
        e2 = self.math(r'e^{i\pi} + 1 = 0', X, 430, size * 1.5, 'green', show=False)
        e2.write(1.0)
        out += [e1, e2]
    self.wait(hold)
    return Group(self, out)


def _ad_roots(self, n=5, unit=170, hold=1.0, size=32, clear=True):
    """the n-th roots of unity are the corners of a regular polygon on the unit circle:  s.roots_of_unity(5)"""
    W, H = self.size
    if clear:
        self.clear_stage()
    pl = _LaPlane(self, unit, cx=W * 0.36, cy=H * 0.52)
    g = pl.ghost()
    with self.together():
        for o in g:
            o.fade_in(0.5)
    c = pl.p(0, 0)
    ring = self.circle(c[0], c[1], unit, fill=None, stroke='#7ec8ff', width=3, show=False)
    ring.create(0.9)
    X = W * 0.74
    tt = self.math(r'z^{%d} = 1 \ \Rightarrow\ z = e^{2\pi i k / %d}' % (n, n), X, 100, size * 1.1, 'yellow', show=False)
    tt.write(1.1)
    pts = [pl.p(_math.cos(2 * _math.pi * k / n), _math.sin(2 * _math.pi * k / n)) for k in range(n)]
    out = g + [ring, tt]
    prev = None
    ds = []
    for k, p in enumerate(pts):
        ln = self.line(c[0], c[1], p[0], p[1], stroke='gray', width=2, show=False)
        d = self.dot(p[0], p[1], r=9, fill='#ff7043', show=False)
        lab = self.math(r'k=%d' % k, p[0] + 34 * _math.cos(2 * _math.pi * k / n), p[1] - 34 * _math.sin(2 * _math.pi * k / n), size * 0.6, 'white', show=False)
        with self.together():
            ln.create(0.4); d.pop(0.4); lab.fade_in(0.4)
        out += [ln, d, lab]
        ds.append(p)
    poly = self.polygon(ds, fill='#ff7043', fill_opacity=0.15, stroke='#ff7043', width=3, show=False)
    poly.fade_in(0.9)
    out.append(poly)
    t2 = self.math(r'\text{sum of the roots} = 0,\qquad \text{each step turns } %s^\circ' % _fmt(round(360.0 / n, 2)), X, 250, size * 0.8, 'white', show=False)
    t2.write(1.0)
    out.append(t2)
    self.wait(hold)
    return Group(self, out)


def _ad_fourier(self, kind='square', terms=5, dur=8.0, hold=1.0, size=28, clear=True):
    """Fourier series as spinning circles (epicycles) that draw the wave:   s.fourier('square', terms=5)
    kind = 'square' | 'sawtooth' | 'triangle'.   Each circle is one harmonic; the tip's height is traced to the right."""
    W, H = self.size
    if clear:
        self.clear_stage()
    R = 130.0
    if kind == 'sawtooth':
        ks = list(range(1, terms + 1))
        amp = lambda k: 2.0 / (_math.pi * k) * (1 if k % 2 else -1)
        name = r'\frac{2}{\pi}\left(\sin t - \frac{\sin 2t}{2} + \frac{\sin 3t}{3} - \dots\right)'
    elif kind == 'triangle':
        ks = [2 * i + 1 for i in range(terms)]
        amp = lambda k: 8.0 / (_math.pi ** 2 * k * k) * (1 if (k // 2) % 2 == 0 else -1)
        name = r'\frac{8}{\pi^2}\left(\sin t - \frac{\sin 3t}{9} + \frac{\sin 5t}{25} - \dots\right)'
    else:
        kind = 'square'
        ks = [2 * i + 1 for i in range(terms)]
        amp = lambda k: 4.0 / (_math.pi * k)
        name = r'\frac{4}{\pi}\left(\sin t + \frac{\sin 3t}{3} + \frac{\sin 5t}{5} + \dots\right)'
    cx0, cy0 = 250.0, H * 0.5
    tt = self.math(r'f(t) \approx ' + name, W / 2, 70, size * 1.05, 'yellow', show=False)
    tt.write(1.2)
    cnt = self.label('%d harmonic%s' % (terms, '' if terms == 1 else 's'), W * 0.82, H - 50, size=size * 0.85, color='white', show=False)
    cnt.fade_in(0.5)
    wx0 = 520.0
    wl = 600.0
    axl = self.line(wx0, cy0, wx0 + wl, cy0, stroke='#4b5563', width=2, show=False)
    axl.fade_in(0.5)

    def state(t):
        x, y = cx0, cy0
        cs = []
        for k in ks:
            r = amp(k) * R
            nx, ny = x + r * _math.cos(k * t - _math.pi / 2) * -1 * -1, y
            # y component = r*sin(k t); x component uses the matching cosine (so the circle's tip is (r cos(kt - pi/2)... )
            nx = x + r * _math.sin(k * t + _math.pi / 2) if False else x + r * _math.cos(k * t)
            ny = y - r * _math.sin(k * t)
            cs.append((x, y, abs(r), nx, ny))
            x, y = nx, ny
        return cs
    st0 = state(0.0)
    rings = [self.circle(c[0], c[1], max(2.0, c[2]), fill=None, stroke='#4fc3f7', width=2, opacity=0.8, show=False) for c in st0]
    rads = [self.line(c[0], c[1], c[3], c[4], stroke='white', width=2.5, show=False) for c in st0]
    tipd = self.dot(st0[-1][3], st0[-1][4], r=6, fill='#ff7043', show=False)
    with self.together():
        for o in rings + rads:
            o.fade_in(0.6)
        tipd.fade_in(0.6)
    conn = self.line(st0[-1][3], st0[-1][4], wx0, st0[-1][4], stroke='#ff7043', width=1.5, opacity=0.6, show=False)
    conn.fade_in(0.3)
    n = int(dur * 14)
    T = 2 * _math.pi * 1.0
    wave = []
    prev = (wx0, st0[-1][4])
    for i in range(1, n + 1):
        t = T * i / float(n)
        cs = state(t)
        tipx, tipy = cs[-1][3], cs[-1][4]
        wxp = wx0 + wl * i / float(n)
        with self.together():
            for r_, l_, c in zip(rings, rads, cs):
                r_.move_to(c[0], c[1], dur / n, 'linear')
                l_.move_to(c[0], c[1], dur / n, 'linear'); l_.aim(c[3], c[4], dur / n, 'linear')
            tipd.move_to(tipx, tipy, dur / n, 'linear')
            conn.move_to(tipx, tipy, dur / n, 'linear'); conn.aim(wxp, tipy, dur / n, 'linear')
            sg = self.line(prev[0], prev[1], wxp, tipy, stroke='#ff7043', width=3.5, show=False)
            sg.fade_in(dur / n)
        wave.append(sg)
        prev = (wxp, tipy)
    self.wait(hold)
    return Group(self, [tt, cnt, axl, tipd, conn] + rings + rads + wave)


def _ad_slope_field(self, f='x - y', solutions=((0, 1), (0, -1), (0, 2), (0, -2)), unit=70, step=0.8, hold=1.0, size=30, clear=True):
    """an ODE y' = f(x, y) as a slope field, with solution curves started at the given points:
        s.slope_field('x - y', solutions=[(0, 1), (0, -2)])"""
    W, H = self.size
    if clear:
        self.clear_stage()
    pl = _LaPlane(self, unit, cx=W / 2, cy=H * 0.56)
    fn = _alg_fn(f, names=('x', 'y'))
    g = []
    c = pl.p(0, 0)
    xm, ym = W / 2.0 / unit - 0.2, (H - 120) / 2.0 / unit
    ax1 = self.line(pl.p(-xm, 0)[0], c[1], pl.p(xm, 0)[0], c[1], stroke='#6b7280', width=2, show=False)
    ax2 = self.line(c[0], pl.p(0, -ym)[1], c[0], pl.p(0, ym)[1], stroke='#6b7280', width=2, show=False)
    tt = self.math(r"y' = " + _cal_tex(f).replace('y', 'y'), W / 2, 55, size * 1.2, 'yellow', show=False)
    with self.together():
        ax1.fade_in(0.5); ax2.fade_in(0.5); tt.write(1.0)
    segs = []
    L = step * 0.38
    nx, ny = int(xm / step), int(ym / step)
    mx = 1.0
    for i in range(-nx, nx + 1):
        for j in range(-ny, ny + 1):
            x, y = i * step, j * step
            m = _safe(lambda t: fn(x, y), 0)
            if m is None:
                continue
            ang = _math.atan(m)
            dx, dy = L * _math.cos(ang), L * _math.sin(ang)
            col = _ad_mix((92, 140, 200), (240, 160, 60), min(1.0, abs(m) / 3.0))
            segs.append(self.line(pl.p(x - dx, y - dy)[0], pl.p(x - dx, y - dy)[1], pl.p(x + dx, y + dy)[0], pl.p(x + dx, y + dy)[1], stroke=col, width=2.4, show=False))
    with self.together():
        for s_ in segs:
            s_.fade_in(1.2)
    self.wait(0.5)
    out = [ax1, ax2, tt] + segs
    cols = ['#ff7043', '#66bb6a', '#ab47bc', '#26c6da', '#ffee58']

    def rk(x, y, h):
        k1 = fn(x, y); k2 = fn(x + h / 2, y + h / 2 * k1); k3 = fn(x + h / 2, y + h / 2 * k2); k4 = fn(x + h, y + h * k3)
        return y + h / 6.0 * (k1 + 2 * k2 + 2 * k3 + k4)
    for si, (x0, y0) in enumerate(solutions):
        pts = []
        for sgn in (-1, 1):
            x, y = float(x0), float(y0)
            part = [(x, y)]
            for _ in range(400):
                try:
                    y = rk(x, y, sgn * 0.04)
                except Exception:
                    break
                x += sgn * 0.04
                if abs(x) > xm or abs(y) > ym or y != y:
                    break
                part.append((x, y))
            pts.append(part)
        full = list(reversed(pts[0])) + pts[1][1:]
        if len(full) < 2:
            continue
        pp = [pl.p(a, b) for a, b in full]
        pp = pp[::3] + [pp[-1]]
        cv = self.polyline(pp, stroke=cols[si % len(cols)], width=4, show=False)
        d = self.dot(pl.p(x0, y0)[0], pl.p(x0, y0)[1], r=7, fill=cols[si % len(cols)], show=False)
        d.pop(0.3)
        cv.create(1.4)
        out += [cv, d]
    self.wait(hold)
    return Group(self, out)


def _ad_vector_field(self, fx='-y', fy='x', unit=70, step=0.9, particles=14, flow=5.0, hold=1.0, size=30, clear=True):
    """a 2D vector field with particles carried along it:   s.vector_field('-y', 'x')   (a swirl)"""
    W, H = self.size
    if clear:
        self.clear_stage()
    pl = _LaPlane(self, unit, cx=W / 2, cy=H * 0.56)
    fxx, fyy = _alg_fn(fx, names=('x', 'y')), _alg_fn(fy, names=('x', 'y'))
    xm, ym = W / 2.0 / unit - 0.2, (H - 120) / 2.0 / unit
    tt = self.math(r'\vec{F}(x, y) = \left( %s,\ %s \right)' % (_cal_tex(fx), _cal_tex(fy)), W / 2, 55, size * 1.2, 'yellow', show=False)
    tt.write(1.0)
    nx, ny = int(xm / step), int(ym / step)
    vals = []
    for i in range(-nx, nx + 1):
        for j in range(-ny, ny + 1):
            x, y = i * step, j * step
            a, b = _safe(lambda t: fxx(x, y), 0), _safe(lambda t: fyy(x, y), 0)
            if a is None or b is None:
                continue
            vals.append((x, y, a, b, _math.hypot(a, b)))
    mm = max([v[4] for v in vals] or [1.0]) or 1.0
    arrows = []
    for x, y, a, b, m in vals:
        if m < 1e-9:
            continue
        ln = step * 0.8 * (0.35 + 0.65 * m / mm)
        ux, uy = a / m, b / m
        p1, p2 = pl.p(x - ux * ln / 2, y - uy * ln / 2), pl.p(x + ux * ln / 2, y + uy * ln / 2)
        arrows.append(self.arrow(p1[0], p1[1], p2[0], p2[1], stroke=_ad_mix((90, 140, 210), (250, 120, 60), m / mm), width=2.6, head=8, show=False))
    with self.together():
        for a_ in arrows:
            a_.fade_in(1.0)
    self.wait(0.4)
    rnd = _random.Random(7)
    ps = []
    for _ in range(particles):
        x, y = rnd.uniform(-xm * 0.8, xm * 0.8), rnd.uniform(-ym * 0.8, ym * 0.8)
        ps.append([x, y, self.dot(pl.p(x, y)[0], pl.p(x, y)[1], r=7, fill='white', show=False)])
    with self.together():
        for p in ps:
            p[2].pop(0.4)
    n = int(flow * 12)
    h = 0.5 / 12.0 * (1.0 / max(mm, 1e-6)) * 3.0
    for i in range(n):
        with self.together():
            for p in ps:
                x, y = p[0], p[1]
                k1 = (fxx(x, y), fyy(x, y))
                k2 = (fxx(x + h / 2 * k1[0], y + h / 2 * k1[1]), fyy(x + h / 2 * k1[0], y + h / 2 * k1[1]))
                x2, y2 = x + h * k2[0], y + h * k2[1]
                if abs(x2) > xm or abs(y2) > ym:
                    x2, y2 = rnd.uniform(-xm * 0.8, xm * 0.8), rnd.uniform(-ym * 0.8, ym * 0.8)
                    q = pl.p(x2, y2)
                    p[2].move_to(q[0], q[1], 0.01)
                else:
                    q = pl.p(x2, y2)
                    p[2].move_to(q[0], q[1], 1.0 / 12.0, 'linear')
                p[0], p[1] = x2, y2
    self.wait(hold)
    return Group(self, [tt] + arrows + [p[2] for p in ps])


_TAYLOR = {
    'sin': (lambda x: _math.sin(x), lambda n: (0 if n % 2 == 0 else ((-1) ** ((n - 1) // 2)) / float(_math.factorial(n))), r'\sin x'),
    'cos': (lambda x: _math.cos(x), lambda n: (0 if n % 2 == 1 else ((-1) ** (n // 2)) / float(_math.factorial(n))), r'\cos x'),
    'exp': (lambda x: _math.exp(x), lambda n: 1.0 / _math.factorial(n), r'e^x'),
    'ln1p': (lambda x: _math.log(1 + x) if x > -1 else None, lambda n: 0 if n == 0 else ((-1) ** (n + 1)) / float(n), r'\ln(1+x)'),
}


def _ad_taylor(self, fn='sin', degrees=(1, 3, 5, 7, 9, 11), x_range=None, y_range=None, hold=0.8, size=30, clear=True):
    """a Taylor polynomial (around 0) hugging its function a little wider with every term:
        s.taylor('sin')   s.taylor('exp', degrees=(1, 2, 3, 4, 5))   (fn: 'sin' 'cos' 'exp' 'ln1p')"""
    W, H = self.size
    if clear:
        self.clear_stage()
    f, coef, tex = _TAYLOR[fn]
    if x_range is None:
        x_range = (-8, 8, 2) if fn in ('sin', 'cos') else ((-3, 3, 1) if fn == 'exp' else (-1, 3, 1))
    if y_range is None:
        y_range = (-3, 3, 1) if fn in ('sin', 'cos') else ((-1, 8, 2) if fn == 'exp' else (-3, 2, 1))
    ax = self.axes(x_range=x_range, y_range=y_range, x=W / 2, y=H * 0.58, width=980, height=420)
    ax.create(1.0)
    pf = ax.plot(lambda t: f(t), color='yellow')
    pf.create(1.2)
    ft = self.math(tex, 120, 55, size * 1.2, 'yellow', show=False)
    ft.write(0.8)
    out = [ax, pf, ft]
    prev, prevt = None, None
    for dg in degrees:
        co = [coef(k) for k in range(dg + 1)]
        poly = lambda t, co=co: sum(c * t ** k for k, c in enumerate(co))
        pp = ax.plot(poly, color='#ff7043')
        terms = []
        for k, c in enumerate(co):
            if abs(c) < 1e-12:
                continue
            q = _Fr(c).limit_denominator(10 ** 7)
            num = abs(q.numerator)
            den = q.denominator
            coefs = ('' if (num == 1 and den == 1 and k > 0) else (str(num) if den == 1 else r'\frac{%d}{%d}' % (num, den)))
            mon = ('' if k == 0 else ('x' if k == 1 else 'x^{%d}' % k))
            body = coefs + mon if (coefs or mon) else '1'
            if not coefs and not mon:
                body = '1'
            terms.append(('-' if c < 0 else '+', body))
        tx = ''
        for i, (sg, body) in enumerate(terms[:8]):
            tx += (('-' if sg == '-' else '') if i == 0 else (' - ' if sg == '-' else ' + ')) + body
        if len(terms) > 8:
            tx += r' + \dots'
        lab = self.math(r'T_{%d}(x) = %s' % (dg, tx), W / 2, H - 50, size * 0.95, '#ff7043', show=False)
        with self.together():
            pp.create(1.0)
            lab.write(1.0)
            if prev is not None:
                prev.fade_out(0.6)
                prevt.fade_out(0.6)
        prev, prevt = pp, lab
        self.wait(hold)
    return Group(self, out + [prev, prevt])


Scene.complex_mul = _ad_complex_mul
Scene.euler = _ad_euler
Scene.roots_of_unity = _ad_roots
Scene.fourier = _ad_fourier
Scene.slope_field = _ad_slope_field
Scene.vector_field = _ad_vector_field
Scene.taylor = _ad_taylor



# ---------------------------------------------------------------------------------------------------------------------
# built-in concept films used by s.explain
# ---------------------------------------------------------------------------------------------------------------------
_EX_C = {}


def _ex_concept(cid, title, keys, beats):
    _EX_C[cid] = dict(id=cid, title=title, keys=keys, beats=beats)


def _ex_bs_beats():
    vals, target = [3, 8, 12, 17, 23, 31, 42, 56], 31
    code = ["vals = %r" % vals, "a = s.array(vals, 640, 360, cell=72)", "a.appear()",
            "p_lo = a.pointer('lo', 0, 'cyan', side='below')", "p_hi = a.pointer('hi', %d, 'orange', side='below')" % (len(vals) - 1)]
    beats = [('chapter', 'Binary search'),
             ('say', 'We look for %d in a sorted list. Instead of checking every item, we halve the search window.' % target),
             ('do', '\n'.join(code))]
    lo, hi, first = 0, len(vals) - 1, True
    while lo <= hi:
        mid = (lo + hi) // 2
        step = ["p_mid = a.pointer('mid', %d, 'yellow', side='above')" % mid] if first else ["p_mid.move_to(%d)" % mid]
        step.append("a.mark(%d, 'yellow')" % mid)
        beats.append(('do', '\n'.join(step)))
        first = False
        if vals[mid] == target:
            beats.append(('say', 'The middle item is %d - found it, at index %d.' % (vals[mid], mid)))
            beats.append(('do', "a.mark(%d, 'green')" % mid))
            break
        elif vals[mid] < target:
            beats.append(('say', '%d is smaller than %d, so everything up to the middle can go.' % (vals[mid], target)))
            beats.append(('do', "a.dim(%d, %d)\np_lo.move_to(%d)" % (lo, mid, mid + 1)))
            lo = mid + 1
        else:
            beats.append(('say', '%d is bigger than %d, so everything after the middle can go.' % (vals[mid], target)))
            beats.append(('do', "a.dim(%d, %d)\np_hi.move_to(%d)" % (mid, hi, mid - 1)))
            hi = mid - 1
    beats += [('say', 'Each step halves the window, so n items need only about log2(n) steps.'),
              ('math', r'O(\log n)')]
    return beats


_ex_concept('linear-transformation', 'Linear transformations', ['linear transformation', 'matrix', 'matrices', 'linear map', 'shear'], [
    ('chapter', 'A matrix moves the plane'),
    ('say', 'A 2 by 2 matrix is a machine that moves every point of the plane. Straight lines stay straight, the origin stays put.'),
    ('do', "s.transform(((1, 1), (0, 1)), eigen=False)"),
    ('say', 'The columns of the matrix are where the basis vectors land. This one is a shear.'),
    ('chapter', 'Rotation'),
    ('do', "s.transform(((0, -1), (1, 0)), eigen=False)"),
    ('say', 'Rotation by 90 degrees: the first column is (0, 1), the second is (-1, 0).'),
    ('chapter', 'Squashing'),
    ('do', "s.transform(((1, 2), (2, 4)), eigen=False)"),
    ('say', 'When the columns point the same way the whole plane collapses onto a line: the determinant is zero.'),
])
_ex_concept('determinant', 'The determinant', ['determinant', 'det', 'area scaling', 'singular'], [
    ('chapter', 'Determinant = area scale factor'),
    ('say', 'The determinant tells how much the matrix stretches areas. The unit square turns into a parallelogram.'),
    ('do', "s.transform(((2, 0), (0, 1.5)), eigen=False)"),
    ('say', 'Here the area becomes 2 times 1.5 = 3 times larger.'),
    ('chapter', 'Negative determinant'),
    ('do', "s.transform(((1, 0), (0, -1)), eigen=False)"),
    ('say', 'A negative determinant means the plane was flipped over, like a mirror.'),
    ('chapter', 'Zero determinant'),
    ('do', "s.transform(((1, 2), (2, 4)), eigen=False)"),
    ('say', 'Determinant zero: the area vanishes and the matrix cannot be undone.'),
])
_ex_concept('eigenvectors', 'Eigenvalues and eigenvectors', ['eigenvector', 'eigenvectors', 'eigenvalue', 'eigenvalues', 'eigen'], [
    ('chapter', 'Directions that survive'),
    ('say', 'Most vectors are knocked off their line by a matrix. Eigenvectors are the special ones that are only stretched.'),
    ('do', "s.transform(((2, 1), (1, 2)), eigen=True)"),
    ('say', 'The stretch factor along each of those lines is the eigenvalue: here 3 and 1.'),
    ('math', r'A v = \lambda v'),
    ('chapter', 'No real eigenvectors'),
    ('do', "s.transform(((0, -1), (1, 0)), eigen=True)"),
    ('say', 'A pure rotation turns every direction, so it has no real eigenvectors.'),
])
_ex_concept('span', 'Span and linear independence', ['span', 'linear independence', 'basis', 'linearly independent', 'linear combination'], [
    ('chapter', 'Span'),
    ('say', 'The span of some vectors is everything you can reach by scaling and adding them.'),
    ('do', "s.span((2, 1), (-1, 1))"),
    ('say', 'Two vectors that do not point along the same line reach the whole plane.'),
    ('do', "s.span((2, 1), (4, 2))"),
    ('say', 'When one vector is a multiple of the other they are dependent: the span is only a line.'),
    ('chapter', 'In 3D'),
    ('do', "s.span3d([(2, 0, 0), (0, 2, 0)])"),
    ('say', 'In space two vectors give a plane, three independent vectors fill all of space.'),
    ('do', "s.span3d([(2, 0, 0), (0, 2, 0), (1, 1, 2)])"),
])
_ex_concept('vectors', 'Vectors, dot product and projection', ['vector', 'vectors', 'dot product', 'projection', 'vector addition'], [
    ('chapter', 'Adding vectors'),
    ('say', 'To add vectors, place them tip to tail. The order does not matter.'),
    ('do', "s.vector_add((3, 1), (1, 2))"),
    ('chapter', 'Projection and the dot product'),
    ('say', 'The projection of u onto v is the shadow of u on the line of v. The dot product measures that shadow times the length of v.'),
    ('do', "s.projection((3, 2), (4, 1))"),
])
_ex_concept('3d-transformation', 'Matrices in 3D', ['3d', 'three dimensions', 'transform3d', 'space transformation', '3x3'], [
    ('chapter', 'A 3 by 3 matrix moves space'),
    ('say', 'In three dimensions the grid becomes planes, and the unit cube becomes a parallelepiped.'),
    ('do', "s.transform3d(((1, 0.5, 0), (0, 1, 0.5), (0.3, 0, 1.2)))"),
    ('say', 'Its volume is the determinant. The camera orbits so you can see the shape from all sides.'),
])
_ex_concept('nonlinear-maps', 'Non-linear maps', ['nonlinear', 'non-linear', 'warp', 'bend the grid', 'bend', '1/z', 'z^2', 'conformal map', 'conformal', 'complex function', 'complex map'], [
    ('chapter', 'When lines bend'),
    ('say', 'A non-linear map can bend the grid. Every point glides to its image.'),
    ('do', "s.warp('x + 0.4*sin(y), y + 0.4*sin(x)')"),
    ('chapter', 'Complex squaring'),
    ('say', 'Treat the plane as complex numbers and square them: angles double, lengths square.'),
    ('do', "s.warp('z^2/6')"),
    ('chapter', 'The exponential'),
    ('do', "s.warp('exp(z/3)')"),
    ('say', 'The exponential turns horizontal lines into rays and vertical lines into circles.'),
])
_ex_concept('homogeneous', 'Homogeneous coordinates', ['homogeneous', 'homogeneous coordinates', 'translation matrix', 'affine', 'perspective projection', 'perspective', 'camera projection', '4x4'], [
    ('chapter', 'Why add a 1?'),
    ('say', 'A translation is not a 2 by 2 matrix. Adding a third coordinate equal to 1 turns it into one.'),
    ('do', "s.homogeneous(((1, 0, 2), (0, 1, 1), (0, 0, 1)))"),
    ('chapter', 'Chaining steps'),
    ('say', 'Now rotation, translation and scaling are all matrices, so a pipeline is a product of matrices.'),
    ('do', "s.homogeneous([('rotate', 45), ('translate', 2, 1), ('scale', 1.5)])"),
    ('chapter', 'Perspective'),
    ('say', 'Change the last row and the point is divided by w: parallel lines now meet.'),
    ('do', "s.homogeneous([('perspective', 0.15, 0.1)])"),
    ('chapter', 'In 3D'),
    ('say', 'The same idea in space uses 4 by 4 matrices.'),
    ('do', "s.homogeneous([('rotate', 60, 'z'), ('translate', 1, 0, 1), ('perspective', 6)])"),
])
_ex_concept('complex-numbers', 'Complex numbers', ['complex', 'complex numbers', 'imaginary', 'euler formula', 'roots of unity', "euler's formula"], [
    ('chapter', 'Multiplying is rotating'),
    ('say', 'A complex number is a point in the plane. Multiplying adds the angles and multiplies the lengths.'),
    ('do', "s.complex_mul((2, 1), (0, 1))"),
    ('chapter', "Euler's formula"),
    ('do', "s.euler(3.14159)"),
    ('say', 'e to the i theta walks along the unit circle. At theta = pi it lands on minus one.'),
    ('chapter', 'Roots of unity'),
    ('do', "s.roots_of_unity(5)"),
    ('say', 'The solutions of z to the n = 1 are the corners of a regular polygon.'),
])
_ex_concept('trigonometry', 'Sine, cosine and the unit circle', ['trigonometry', 'trig', 'sine', 'cosine', 'unit circle', 'sin', 'cos'], [
    ('chapter', 'The unit circle'),
    ('say', 'Sine and cosine are the height and width of a point that travels around a circle of radius one.'),
    ('do', "s.unit_circle()"),
])
_ex_concept('fourier', 'Fourier series', ['fourier', 'fourier series', 'epicycles', 'harmonics', 'waves'], [
    ('chapter', 'Waves from circles'),
    ('say', 'Any repeating wave is a sum of simple circles spinning at multiples of one frequency.'),
    ('do', "s.fourier('square', terms=5)"),
    ('say', 'More circles give a sharper square wave.'),
    ('chapter', 'A different wave'),
    ('do', "s.fourier('sawtooth', terms=6)"),
])
_ex_concept('derivative', 'The derivative', ['derivative', 'derivatives', 'slope', 'tangent', 'differentiation', 'rate of change'], [
    ('chapter', 'Slope as a limit'),
    ('say', 'The derivative is the slope of the tangent: shrink the secant line until it touches the curve at one point.'),
    ('do', "s.derivative('x^2', x0=1)"),
    ('chapter', 'Limits'),
    ('say', 'Squeezing in from both sides shows what a function approaches even where it is undefined.'),
    ('do', "s.limit('(x^2 - 1)/(x - 1)', a=1)"),
])
_ex_concept('integral', 'The integral', ['integral', 'integrals', 'integration', 'area under curve', 'riemann'], [
    ('chapter', 'Area as a limit of sums'),
    ('say', 'Cut the area under the curve into thin rectangles. More rectangles, better answer.'),
    ('do', "s.integral('x^2', 0, 3)"),
    ('chapter', 'Between two curves'),
    ('do', "s.area_between('x^2', 'x + 2')"),
    ('say', 'The area between two curves is the integral of their difference.'),
])
_ex_concept('taylor', 'Taylor series', ['taylor', 'taylor series', 'maclaurin', 'polynomial approximation', 'power series'], [
    ('chapter', 'Polynomials that hug a curve'),
    ('say', 'Every extra term makes the polynomial match the function over a wider stretch.'),
    ('do', "s.taylor('sin')"),
    ('chapter', 'The exponential'),
    ('do', "s.taylor('exp', degrees=(1, 2, 3, 4, 5))"),
])
_ex_concept('newton', "Newton's method and bisection", ['newton', "newton's method", 'root finding', 'bisection', 'find roots', 'square root'], [
    ('chapter', 'Slide down the tangent'),
    ('say', 'Start with a guess, follow the tangent to the x axis, and repeat. The guesses close in on the root very fast.'),
    ('do', "s.newton('x^2 - 2', 2)"),
    ('chapter', 'Bisection'),
    ('say', 'Slower but safer: if the function changes sign on an interval, a root is inside. Halve the interval again and again.'),
    ('do', "s.bisection('x^2 - 2', 1, 2)"),
])
_ex_concept('gradient-descent', 'Gradient descent', ['gradient descent', 'optimization', 'optimisation', 'minimize', 'machine learning', 'learning rate'], [
    ('chapter', 'Rolling downhill'),
    ('say', 'To find a minimum, step opposite to the slope. The learning rate sets the step size.'),
    ('do', "s.gradient_descent('x^2 + 2*sin(2*x)', 3, lr=0.1)"),
])
_ex_concept('differential-equations', 'Differential equations', ['differential equation', 'ode', 'euler method', "euler's method", 'slope field', 'differential equations'], [
    ('chapter', 'Slope fields'),
    ('say', 'A differential equation gives a slope at every point. Solutions are curves that follow those slopes.'),
    ('do', "s.slope_field('x - y')"),
    ('chapter', "Euler's method"),
    ('say', 'To compute a solution, take small straight steps along the slope. Smaller steps get closer to the true curve.'),
    ('do', "s.euler_ode('x - y', 0, 1, h=0.4)"),
])
_ex_concept('vector-fields', 'Vector fields', ['vector field', 'vector fields', 'flow', 'curl', 'divergence', 'swirl'], [
    ('chapter', 'A vector at every point'),
    ('say', 'A vector field attaches an arrow to every point. Particles dropped in it are carried along the arrows.'),
    ('do', "s.vector_field('-y', 'x')"),
])
_ex_concept('probability', 'Probability and statistics', ['probability', 'statistics', 'normal distribution', 'bell curve', 'binomial', 'bayes', 'central limit theorem', 'law of large numbers'], [
    ('chapter', 'The normal curve'),
    ('say', 'About 68 percent of the data lies within one standard deviation of the mean, 95 percent within two.'),
    ('do', "s.bell_curve()"),
    ('chapter', 'Binomial'),
    ('say', 'Count the heads in ten fair coin tosses: the counts pile up around five.'),
    ('do', "s.binomial(10, 0.5, highlight=(4, 6))"),
    ('chapter', 'Law of large numbers'),
    ('do', "s.law_of_large_numbers(0.5, n=300)"),
    ('say', 'The more tosses, the closer the running share of heads gets to one half.'),
    ('chapter', 'Central limit theorem'),
    ('do', "s.clt('uniform', n=8)"),
    ('say', 'Averages of many draws form a bell, whatever the original distribution looked like.'),
    ('chapter', "Bayes' rule"),
    ('do', "s.bayes(prior=0.05, sens=0.9, fpr=0.1)"),
    ('say', 'A positive test for a rare condition is still often a false alarm, because healthy people outnumber sick ones.'),
])
_ex_concept('pythagoras', 'The Pythagorean theorem', ['pythagoras', 'pythagorean', 'right triangle', 'hypotenuse'], [
    ('chapter', 'Rearranging squares'),
    ('say', 'Four copies of a right triangle fit in a big square in two ways. What is left over shows that a squared plus b squared equals c squared.'),
    ('do', "s.pythagoras(3, 4)"),
])
_ex_concept('algebra', 'Solving equations', ['algebra', 'solve', 'equation', 'equations', 'linear equation', 'system of equations', 'simultaneous'], [
    ('chapter', 'A balance scale'),
    ('say', 'Whatever you do to one side of an equation, do to the other, and it stays balanced.'),
    ('do', "s.solve_linear('3x + 2 = x + 10')"),
    ('chapter', 'Two equations'),
    ('say', 'Each equation is a line. The solution of the system is where the lines cross.'),
    ('do', "s.system(('x + y = 5', 'x - y = 1'))"),
    ('chapter', 'Any equation'),
    ('do', "s.solve_graph('x^2 - 2', 'x')"),
    ('say', 'Graph both sides: the solutions are the crossing points.'),
])
_ex_concept('arithmetic', 'Arithmetic by hand', ['arithmetic', 'multiplication', 'division', 'long division', 'fractions', 'place value'], [
    ('chapter', 'Multiplication as area'),
    ('say', 'Split each number by place value and the product becomes the area of four rectangles.'),
    ('do', "s.area_model(23, 14)"),
    ('chapter', 'Long division'),
    ('do', "s.long_division(7258, 6)"),
    ('say', 'Long division is the same step repeated digit by digit: divide, multiply, subtract, bring down.'),
])
_ex_concept('sequences', 'Sequences and sums', ['sequence', 'sequences', 'series', 'arithmetic sequence', 'geometric sequence', 'fibonacci', 'summation', 'sigma'], [
    ('chapter', 'Arithmetic'),
    ('do', "s.sequence('arith', first=3, step=4)"),
    ('chapter', 'Geometric'),
    ('do', "s.sequence('geo', first=2, step=3, n=6)"),
    ('chapter', 'Fibonacci'),
    ('do', "s.sequence('fib', n=9)"),
    ('chapter', 'A sum is a loop'),
    ('say', 'The sigma sign is just a for loop that adds its terms.'),
    ('do', "s.sum_loop('i**2', 1, 5)"),
])
_ex_concept('sorting', 'Sorting algorithms', ['sort', 'sorting', 'bubble sort', 'quick sort', 'quicksort', 'merge sort', 'sorting algorithm'], [
    ('chapter', 'Bubble sort'),
    ('say', 'Bubble sort keeps swapping neighbours that are in the wrong order.'),
    ('do', "s.sort_viz('bubble', n=14)"),
    ('chapter', 'Quick sort'),
    ('say', 'Quick sort picks a pivot, puts smaller values on one side and larger on the other, then repeats on both halves.'),
    ('do', "s.sort_viz('quick', n=14)"),
    ('chapter', 'A race'),
    ('do', "s.sort_race(['bubble', 'insertion', 'quick', 'merge'])"),
    ('say', 'The same numbers, four algorithms: the difference between n squared and n log n is plain to see.'),
])
_ex_concept('binary-search', 'Binary search', ['binary search', 'search', 'logarithm', 'divide and conquer'], _ex_bs_beats())
_ex_concept('recursion', 'Recursion', ['recursion', 'recursive', 'fibonacci recursion', 'call stack', 'call tree'], [
    ('chapter', 'A function that calls itself'),
    ('say', 'Fibonacci is defined by itself: each number is the sum of the two before. Every call spawns two smaller calls.'),
    ('do', "def fib(n):\n    return n if n < 2 else fib(n - 1) + fib(n - 2)\n\ns.call_tree(fib, 5)"),
    ('say', 'Notice how the same small calls repeat again and again. That waste is why recursion can be slow.'),
])
_ex_concept('complexity', 'Big-O and time complexity', ['complexity', 'big o', 'big-o', 'time complexity', 'running time', 'growth rate'], [
    ('chapter', 'Measuring growth'),
    ('say', 'We time real code on bigger and bigger inputs and see how the running time grows.'),
    ('do', "def bubble(a):\n    a = list(a)\n    for i in range(len(a)):\n        for j in range(len(a) - 1 - i):\n            if a[j] > a[j + 1]:\n                a[j], a[j + 1] = a[j + 1], a[j]\n    return a\n\ns.complexity({'bubble sort': bubble, 'built-in sorted': sorted})"),
    ('say', 'Bubble sort curves upward like n squared; the built-in sort grows like n log n.'),
])
_ex_concept('stack-queue', 'Stacks and queues', ['stack', 'queue', 'stacks', 'queues', 'lifo', 'fifo', 'data structure'], [
    ('chapter', 'Stack: last in, first out'),
    ('do', "st = s.stack(400, 560)\nst.appear()\nfor v in (1, 2, 3):\n    st.push(v)"),
    ('say', 'A stack is like a pile of plates: you add and remove at the top.'),
    ('do', "st.pop()\nst.pop()"),
    ('chapter', 'Queue: first in, first out'),
    ('do', "q = s.queue(840, 360)\nq.appear()\nfor v in (1, 2, 3):\n    q.enqueue(v)"),
    ('say', 'A queue is a line at a shop: the first to arrive is served first.'),
    ('do', "q.dequeue()\nq.dequeue()"),
])
_ex_concept('linked-list', 'Linked lists', ['linked list', 'linked lists', 'pointer', 'pointers'], [
    ('chapter', 'Nodes that point to the next'),
    ('do', "ll = s.linked_list([3, 7, 9], 420, 360)\nll.appear()"),
    ('say', 'Each node stores a value and a pointer to the next node.'),
    ('do', "ll.append(12)\nll.insert(1, 5)"),
    ('say', 'Inserting only rewires two pointers; nothing has to shift.'),
    ('do', "ll.remove(2)"),
])
_ex_concept('binary-search-tree', 'Binary search trees', ['bst', 'binary search tree', 'tree', 'binary tree'], [
    ('chapter', 'Smaller left, bigger right'),
    ('do', "t = s.bst()\nfor v in (8, 3, 10, 1, 6, 14, 4):\n    t.insert(v)"),
    ('say', 'Every value goes left if it is smaller and right if it is bigger, so searching halves the candidates each step.'),
    ('do', "t.find(6)"),
    ('do', "t.traverse('inorder')"),
    ('say', 'Visiting left, node, right in order lists the values sorted.'),
])
_ex_concept('functions', 'Transforming functions', ['function', 'functions', 'parabola', 'quadratic', 'graph transformation', 'parameters'], [
    ('chapter', 'What do the parameters do?'),
    ('say', 'Change a, b and c and watch the parabola move.'),
    ('do', "s.function_explorer('a*x^2 + b*x + c', params={'a': 1, 'b': 0, 'c': 0}, tex=r'y = {a}x^2 + {b}x + {c}')"),
])




# ---------------------------------------------------------------------------------------------------------------------
# s.explain(anything): a concept by name, a formula, an equation, a matrix, a function, a number, a list, a graph
# ---------------------------------------------------------------------------------------------------------------------
def _ex_stem(text):
    return ' '.join(re.sub(r"(?<=[a-z0-9])s$", '', w) for w in re.findall(r"[a-z0-9^/+\-]+", text.lower()))


def _ex_match(query, n=3):
    import difflib
    q = ' ' + _ex_stem(query) + ' '
    toks = set(q.split())
    scored = []
    for cid, c in _EX_C.items():
        sc = 0.0
        for k in c['keys'] + [c['title'].lower(), cid.replace('-', ' ')]:
            ks = _ex_stem(k)
            if ' ' + ks + ' ' in q:
                sc += 3.0 + len(k) / 20.0
            else:
                kt = set(ks.split())
                if kt and kt <= toks:
                    sc += 2.0
                elif kt & toks:
                    sc += 0.6 * len(kt & toks) / len(kt)
            sc += difflib.SequenceMatcher(None, query.lower(), k.lower()).ratio() * 0.4
        scored.append((sc, cid))
    scored.sort(reverse=True)
    return scored[:n]


def _ex_g(v):
    v = float(v)
    if abs(v - round(v)) < 1e-9:
        return str(int(round(v)))
    return '%.4g' % v


def _ex_say(self, text, voice=False):
    if voice:
        self.narrate(text)
    else:
        self.say(text, hold=round(max(1.8, 0.058 * len(text) + 0.6), 1))


def _ex_math(self, tex, size=54, hold=1.5):
    W, H = self.size
    m = self.math(tex, W / 2, H / 2 - 20, size, show=False)
    m.write(1.2)
    self.wait(hold)
    m.fade_out(0.4)


def _ex_play(self, beats, voice=False):
    ns = {'s': self, '__name__': '_explain'}                    # shared, so a later beat can use what an earlier one made
    for kind, val in beats:
        if kind == 'chapter':
            self.chapter(val, clear=True)
        elif kind == 'say':
            _ex_say(self, val, voice)
        elif kind == 'math':
            _ex_math(self, val)
        elif kind == 'do':
            exec(val, ns)


def _ex_try(self, label, fn):
    """one chapter that must not take the whole film down"""
    try:
        fn()
    except Exception as e:                                       # noqa
        print('explain: skipped "%s": %s: %s' % (label, type(e).__name__, e))


_EX_FUNCS = ('sin', 'cos', 'tan', 'exp', 'ln', 'log', 'sqrt', 'abs', 'pi', 'e', 'asin', 'acos', 'atan', 'sinh', 'cosh', 'tanh')


def _ex_is_expr(src):
    t = re.sub(r'\b(%s)\b' % '|'.join(_EX_FUNCS), '', src.replace('^', '**'))
    letters = set(re.findall(r'[A-Za-z]+', t))
    return bool(re.search(r'[0-9x]', t)) and letters <= {'x', 'y'} and bool(re.search(r'[0-9x()]', t)) and \
        not re.fullmatch(r'\s*[0-9]*\s*', t)


def _ex_nice_step(span, maxticks=12):
    for st in (0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100, 200, 500):
        if span / st <= maxticks:
            return st
    return 1000


def _ex_analyse(fn):
    """roots, extrema and a good window for y = fn(x)"""
    lo, hi, n = -12.0, 12.0, 961
    xs = [lo + (hi - lo) * i / (n - 1.0) for i in range(n)]
    ys = []
    for x in xs:
        try:
            v = float(fn(x))
        except Exception:                                        # noqa
            v = float('nan')
        ys.append(v if (v == v and abs(v) < 1e6) else float('nan'))
    roots, ext = [], []
    for i in range(1, n):
        a, b = ys[i - 1], ys[i]
        if a == a and b == b and a * b < 0 and abs(b - a) < 50:
            x0, x1 = xs[i - 1], xs[i]
            for _ in range(50):
                xm = (x0 + x1) / 2.0
                if fn(x0) * fn(xm) <= 0:
                    x1 = xm
                else:
                    x0 = xm
            roots.append((x0 + x1) / 2.0)
        elif a == 0.0 and b == b:
            roots.append(xs[i - 1])
        if 1 < i < n - 1:
            p, c, nx = ys[i - 1], ys[i], ys[i + 1]
            if p == p and c == c and nx == nx and ((c > p and c >= nx) or (c < p and c <= nx)) and (c != p or c != nx):
                ext.append(xs[i])
    return xs, ys, roots[:6], ext[:4]


def _ex_window(xs, ys, roots, ext):
    pts = roots + ext + [0.0]
    lo, hi = min(pts) - 1.5, max(pts) + 1.5
    if hi - lo < 6:
        c = (hi + lo) / 2.0
        lo, hi = c - 3, c + 3
    if hi - lo > 24:
        lo, hi = max(lo, -12), min(hi, 12)
    fin = [x for x, y in zip(xs, ys) if y == y]
    if fin:
        if min(fin) > lo:
            lo = min(fin)
            hi = max(hi, lo + 6.0)
        if max(fin) < hi:
            hi = max(fin)
            lo = min(lo, hi - 6.0)
    st = _ex_nice_step(hi - lo)
    # a hole inside the window (1/x at 0): keep the longer side, a little away from the hole
    runs, cur = [], None
    for x, y in zip(xs, ys):
        if lo <= x <= hi:
            if y == y:
                cur = [x, x] if cur is None else [cur[0], x]
            elif cur is not None:
                runs.append(cur)
                cur = None
    if cur is not None:
        runs.append(cur)
    clipped = False
    if len(runs) > 1 or (runs and (runs[0][0] > lo + 0.1 or runs[0][1] < hi - 0.1)):
        a, b = max(runs, key=lambda r: (round(r[1] - r[0], 6), r[0]))
        lcl, rcl = a > lo + 0.1, b < hi - 0.1
        lo2, hi2 = (a + 0.25 if lcl else lo), (b - 0.25 if rcl else hi)
        if hi2 - lo2 < 4.0:
            if lcl and not rcl:
                hi2 = lo2 + 4.0
            elif rcl and not lcl:
                lo2 = hi2 - 4.0
        lo, hi, clipped = lo2, hi2, True
    if clipped:
        lo, hi = _math.ceil(lo / 0.25) * 0.25, _math.floor(hi / 0.25) * 0.25
    else:
        lo, hi = _math.floor(lo / st) * st, _math.ceil(hi / st) * st
    vals = [y for x, y in zip(xs, ys) if lo <= x <= hi and y == y]
    ymin, ymax = (min(vals), max(vals)) if vals else (-3, 3)
    ymin, ymax = max(min(ymin, 0.0), -40.0), min(max(ymax, 0.0), 40.0)
    pad = 0.12 * max(ymax - ymin, 1.0)
    ymin, ymax = ymin - pad, ymax + pad
    ys_ = _ex_nice_step(ymax - ymin, 8)
    ymin, ymax = _math.floor(ymin / ys_) * ys_, _math.ceil(ymax / ys_) * ys_
    return (lo, hi, st), (ymin, ymax, ys_)


def _ex_quadratic(self, lhs_minus_rhs, src, voice):
    """derive the roots of a quadratic step by step"""
    f = lhs_minus_rhs
    c = f(0.0)
    a = (f(1.0) + f(-1.0)) / 2.0 - c
    b = (f(1.0) - f(-1.0)) / 2.0
    if abs(a) < 1e-12:
        return False
    def term(co, var, first=False):
        if abs(co) < 1e-12:
            return ''
        sign = '-' if co < 0 else ('' if first else '+')
        mag = abs(co)
        mags = '' if (abs(mag - 1) < 1e-9 and var) else _la_fmt(mag)
        return (sign + ' ' if not first else sign) + mags + var + ' '
    eq = (term(a, 'x^2', True) + term(b, 'x') + term(c, '')).strip() + ' = 0'
    D = b * b - 4 * a * c
    steps = [eq, r'x = \frac{-b \pm \sqrt{b^2 - 4ac}}{2a}',
             r'a = %s,\; b = %s,\; c = %s' % (_la_fmt(a), _la_fmt(b), _la_fmt(c)),
             r'x = \frac{%s \pm \sqrt{%s}}{%s}' % (_la_fmt(-b), _la_fmt(D), _la_fmt(2 * a))]
    if D > 1e-12:
        r1, r2 = (-b + _math.sqrt(D)) / (2 * a), (-b - _math.sqrt(D)) / (2 * a)
        steps.append(r'x = %s \quad \text{or} \quad x = %s' % (_la_fmt(r1), _la_fmt(r2)))
        say = 'The discriminant %s is positive, so there are two real solutions.' % _ex_g(D)
    elif abs(D) <= 1e-12:
        steps.append(r'x = %s' % _la_fmt(-b / (2 * a)))
        say = 'The discriminant is zero: one repeated solution, where the parabola just touches the axis.'
    else:
        re_, im = -b / (2 * a), _math.sqrt(-D) / (2 * abs(a))
        steps.append(r'x = %s \pm %s\,i' % (_la_fmt(re_), _la_fmt(im)))
        say = 'The discriminant %s is negative: no real solutions, the parabola never reaches the axis.' % _ex_g(D)
    self.chapter('The quadratic formula', clear=True)
    _ex_say(self, 'Every quadratic a x squared plus b x plus c = 0 is solved by the same formula.', voice)
    self.derive(steps, hold=1.5)
    _ex_say(self, say, voice)
    return True


def _ex_expr(self, src, voice=False):
    """a formula y = f(x), or an equation (or two) to solve"""
    s0 = src.strip()
    self.title(s0, 2.0)
    eqs = [p.strip() for p in re.split(r'[;]|\band\b|,(?=[^()]*(?:\(|$))', s0) if '=' in p]
    if len(eqs) >= 2 and all(re.fullmatch(r'[^=<>!]+=[^=<>!]+', e) for e in eqs[:2]):
        self.chapter('Two equations, two unknowns', clear=True)
        _ex_say(self, 'Each equation is a line. The solution is the point where the lines cross.', voice)
        self.system(tuple(eqs[:2]))
        return
    if '=' in s0 and not re.search(r'[<>!]=|==', s0):
        lhs, rhs = [p.strip() for p in s0.split('=', 1)]
        fl, fr = _alg_fn(lhs, names=('x',)), _alg_fn(rhs, names=('x',))
        f = lambda x: fl(x) - fr(x)
        d2 = abs(f(2.0) - 2 * f(1.0) + f(0.0))
        d3 = abs(f(3.0) - 3 * f(2.0) + 3 * f(1.0) - f(0.0))
        if d2 < 1e-9:
            self.chapter('Solving step by step', clear=True)
            _ex_say(self, 'Do the same thing to both sides so the equation stays balanced, until x is alone.', voice)
            try:
                self.solve_linear(s0)
                return
            except Exception as e:                               # noqa
                print('explain: solve_linear could not parse it (%s); graphing instead' % e)
        elif d3 < 1e-8 and _ex_quadratic(self, f, s0, voice):
            pass
        self.chapter('Graph both sides', clear=True)
        _ex_say(self, 'Draw both sides as curves: the solutions are where they cross.', voice)
        xs, ys, roots, ext = _ex_analyse(f)
        xr, yr = _ex_window(xs, ys, roots, ext)
        self.solve_graph(lhs, rhs, x_range=xr, y_range=yr)
        return
    fn = _alg_fn(s0, names=('x',))
    xs, ys, roots, ext = _ex_analyse(fn)
    xr, yr = _ex_window(xs, ys, roots, ext)
    rs = ', '.join(_ex_g(round(r, 4)) for r in roots[:3])

    def graph():
        self.chapter('The graph', clear=True)
        _ex_say(self, 'The function sends every x to a height y. Plot all of them and you get a curve.' +
                ((' It crosses the x axis at x = %s: these are the roots.' % rs) if roots else ' It never crosses the x axis, so there are no real roots.'), voice)
        self.solve_graph(s0, x_range=xr, y_range=yr)

    def slope():
        x0 = next((c for c in (1.0, 0.5, 2.0, -1.0, 1.5, 3.0, 4.0) if xr[0] < c < xr[1] and _ex_slope(fn, c) > 0.2), None)
        if x0 is None:
            x0 = (xr[0] + xr[1]) / 2.0
        m = (fn(x0 + 1e-5) - fn(x0 - 1e-5)) / 2e-5
        self.chapter('The slope', clear=True)
        _ex_say(self, 'The derivative is the slope of the tangent. At x = %s it is about %s.%s' % (
            _ex_g(x0), _ex_g(round(m, 4)), (' The slope is zero at the peaks and valleys, near x = %s.' % ', '.join(_ex_g(round(e, 2)) for e in ext[:3])) if ext else ''), voice)
        self.derivative(s0, x0=x0, x_range=xr, y_range=yr)

    def area():
        if len(roots) >= 2:
            a, b = roots[0], roots[1]
        else:
            a = 0.0 if xr[0] < 0 < xr[1] else xr[0]
            b = a + min(3.0, xr[1] - a)
        n = 2000
        h = (b - a) / n
        tot = sum(fn(a + (i + 0.5) * h) for i in range(n)) * h
        self.chapter('The area', clear=True)
        _ex_say(self, 'The integral adds up thin strips under the curve. From %s to %s the signed area is about %s.' % (
            _ex_g(round(a, 3)), _ex_g(round(b, 3)), _ex_g(round(tot, 4))), voice)
        self.integral(s0, a, b, x_range=xr, y_range=yr)

    def newton():
        r = roots[0]
        x0 = r + 1.0 if _ex_slope(fn, r + 1.0) > 0.05 else r - 1.0
        self.chapter('Finding a root', clear=True)
        _ex_say(self, "Newton's method: start with a guess, slide down the tangent to the axis, repeat.", voice)
        self.newton(s0, x0, x_range=xr, y_range=yr)

    def taylor():
        key = {'sin(x)': 'sin', 'cos(x)': 'cos', 'exp(x)': 'exp', 'e^x': 'exp'}.get(s0.replace(' ', '').lower())
        if key:
            self.chapter('As a polynomial', clear=True)
            _ex_say(self, 'Close to 0 the function looks like a polynomial; more terms fit a wider stretch.', voice)
            self.taylor(key)
    for label, f_ in (('graph', graph), ('slope', slope), ('area', area), ('newton', newton if roots else None), ('taylor', taylor)):
        if f_:
            _ex_try(self, label, f_)


def _ex_slope(fn, c):
    try:
        v = abs((fn(c + 1e-4) - fn(c - 1e-4)) / 2e-4)
        return v if v == v else 0.0
    except Exception:                                            # noqa
        return 0.0


def _ex_det_words(d):
    if abs(d) < 1e-9:
        return 'The determinant is 0: the matrix flattens space onto a lower dimension and cannot be undone.'
    s = 'The determinant is %s: areas (volumes) are multiplied by %s' % (_ex_g(d), _ex_g(abs(d)))
    return s + (', and the orientation is flipped like in a mirror.' if d < 0 else '.')


def _ex_pm(M):
    n = len(M)
    return r'\begin{pmatrix} %s \end{pmatrix}' % r' \\ '.join(' & '.join(_la_fmt(M[i][j]) for j in range(n)) for i in range(n))


def _ex_matrix(self, M, voice=False, homogeneous=False, as_vectors=False):
    M = [[float(v) for v in r] for r in M]
    n = len(M)
    self.title('A %dx%d matrix' % (n, n), 2.0)
    if as_vectors and n == 2:
        u, v = tuple(M[0]), tuple(M[1])
        self.chapter('Two vectors', clear=True)
        _ex_say(self, 'Place the vectors tip to tail: their sum is the diagonal of the parallelogram.', voice)
        self.vector_add(u, v)
        self.chapter('What they span', clear=True)
        self.span(u, v)
        self.chapter('Projection', clear=True)
        _ex_say(self, 'The projection of the first vector onto the second is its shadow; the dot product measures it.', voice)
        self.projection(u, v)
        return
    if homogeneous or n == 4:
        self.chapter('A homogeneous transformation', clear=True)
        _ex_say(self, 'The extra row and column let translation and perspective be matrices too.', voice)
        self.homogeneous(tuple(tuple(r) for r in M))
        return
    if n == 2:
        a, b, c, d = M[0][0], M[0][1], M[1][0], M[1][1]
        det, tr = a * d - b * c, a + d
        self.chapter('The matrix moves the plane', clear=True)
        _ex_say(self, 'The columns are where the basis vectors land: (%s, %s) and (%s, %s). Everything else follows.' % tuple(_ex_g(v) for v in (a, c, b, d)), voice)
        self.transform(tuple(tuple(r) for r in M), eigen=False)
        self.chapter('The determinant', clear=True)
        _ex_say(self, _ex_det_words(det), voice)
        _ex_math(self, r'\det = %s \cdot %s - %s \cdot %s = %s' % (_la_fmt(a), _la_fmt(d), _la_fmt(b), _la_fmt(c), _la_fmt(det)), 46)
        disc = tr * tr - 4 * det
        self.chapter('Eigenvectors', clear=True)
        if disc >= 0:
            l1, l2 = (tr + _math.sqrt(disc)) / 2, (tr - _math.sqrt(disc)) / 2
            _ex_say(self, 'Some directions are only stretched, not turned. The stretch factors are the eigenvalues: %s and %s.' % (_ex_g(l1), _ex_g(l2)), voice)
            self.transform(tuple(tuple(r) for r in M), eigen=True)
        else:
            _ex_say(self, 'Every direction is turned, so there are no real eigenvectors (the eigenvalues are complex).', voice)
        if abs(det) > 1e-9:
            self.chapter('Undoing it', clear=True)
            inv = [[d / det, -b / det], [-c / det, a / det]]
            _ex_say(self, 'Since the determinant is not zero the matrix can be undone. The inverse is:', voice)
            _ex_math(self, r'M^{-1} = ' + _ex_pm(inv), 46, 2.0)
        return
    if n == 3:
        det = _l3_det(M)
        self.chapter('The matrix moves space', clear=True)
        _ex_say(self, 'A 3 by 3 matrix bends the grid of planes and turns the unit cube into a parallelepiped.', voice)
        self.transform3d(tuple(tuple(r) for r in M))
        self.chapter('Volume and rank', clear=True)
        _ex_say(self, _ex_det_words(det) + ' The rank (how many dimensions survive) is %d.' % _l3_rank(M), voice)
        _ex_math(self, _ex_pm(M), 40, 2.0)
        return
    raise ValueError('explain: a matrix must be 2x2, 3x3 or 4x4')


def _ex_sorts(fn):
    """'inplace', 'returns' or None"""
    try:
        a = [5, 2, 9, 1, 7]
        b = list(a)
        r = fn(b)
        if b == sorted(a):
            return 'inplace'
        if isinstance(r, (list, tuple)) and list(r) == sorted(a):
            return 'returns'
    except Exception:                                            # noqa
        pass
    return None


def _ex_callable(self, fn, args, voice=False):
    name = getattr(fn, '__name__', 'f')
    code = getattr(fn, '__code__', None)
    recursive = bool(code and name in code.co_names)
    kind = _ex_sorts(fn)
    self.title(name + '()', 2.0)
    if recursive:
        if not args:
            args = (5,)
        self.chapter('The calls', clear=True)
        _ex_say(self, '%s calls itself on smaller inputs. Every call is a node: orange while running, green with its answer when it returns.' % name, voice)
        self.call_tree(fn, *args)
        _ex_say(self, 'Repeated sub-calls show where the time goes.', voice)
        return
    if kind:
        self.chapter('Watching it sort', clear=True)
        _ex_say(self, '%s puts numbers in order. Watch every comparison and swap.' % name, voice)
        if kind == 'inplace':
            self.sort_viz(fn, values=list(args[0]) if args and isinstance(args[0], (list, tuple)) else None)
        self.chapter('How fast is it?', clear=True)
        _ex_say(self, 'Time it on bigger and bigger lists to see the growth rate, against the built-in sort.', voice)
        self.complexity({name: fn, 'built-in sorted': sorted})
        return
    self.chapter('What it does', clear=True)
    try:
        res = fn(*args)
        _ex_say(self, '%s(%s) returns %r.' % (name, ', '.join(repr(a) for a in args), res), voice)
    except Exception as e:                                       # noqa
        _ex_say(self, 'Calling %s(%s) raised %s.' % (name, ', '.join(repr(a) for a in args), type(e).__name__), voice)
    self.chapter('How fast is it?', clear=True)
    _ex_try(self, 'complexity', lambda: self.complexity({name: fn}))


def _ex_factor(n):
    out, p = [], 2
    while p * p <= n and p < 10 ** 7:
        while n % p == 0:
            out.append(p)
            n //= p
        p += 1 if p == 2 else 2
    if n > 1:
        out.append(n)
    return out


def _ex_int(self, n, m=None, voice=False):
    W, H = self.size
    if m is not None:
        a, b = int(n), int(m)
        self.title('The greatest common divisor of %d and %d' % (a, b), 2.0)
        self.chapter("Euclid's algorithm", clear=True)
        _ex_say(self, 'Divide the bigger number by the smaller; the remainder replaces the bigger one. Repeat until the remainder is 0.', voice)
        steps, x, y = [], max(a, b), min(a, b)
        while y:
            steps.append(r'%d = %d \cdot %d + %d' % (x, x // y, y, x % y))
            x, y = y, x % y
        fs_ = self.derive(steps, hold=1.2, align='=')
        g = x
        _ex_say(self, 'The last non-zero remainder, %d, is the greatest common divisor. The least common multiple is %d.' % (g, a * b // g), voice)
        for f_ in fs_:
            f_.fade_out(0.4)
        _ex_math(self, r'\gcd(%d,%d) = %d' % (a, b, g), 54)
        return
    n = int(n)
    self.title('The number %d' % n, 2.0)
    self.chapter('In binary', clear=True)
    bits = [int(c) for c in bin(n)[2:]]
    _ex_say(self, 'Computers write %d with two symbols only: %s. Each place is worth twice the one to its right.' % (n, bin(n)[2:]), voice)
    arr = self.array(bits, W / 2.0, H / 2.0, cell=min(70, int(W * 0.8 / max(len(bits), 1))))
    arr.appear()
    self.wait(0.5)
    parts = [str(2 ** (len(bits) - 1 - i)) for i, bt in enumerate(bits) if bt]
    _ex_say(self, '%s = %s' % (n, ' + '.join(parts)), voice)
    if n >= 2:
        self.chapter('Prime factors', clear=True)
        fs = _ex_factor(n)
        if len(fs) == 1:
            _ex_say(self, '%d is prime: nothing but 1 and itself divides it.' % n, voice)
            _ex_math(self, r'%d \text{ is prime}' % n, 54)
        else:
            _ex_say(self, 'Every number is a product of primes in exactly one way. Peel them off from the smallest.', voice)
            steps, rest = [], n
            for i, p in enumerate(fs[:-1]):
                rest //= p
                steps.append('%d = %s \\cdot %d' % (n, ' \\cdot '.join(str(q) for q in fs[:i + 1]), rest))
            pw = {}
            for p in fs:
                pw[p] = pw.get(p, 0) + 1
            steps.append('%d = %s' % (n, ' \\cdot '.join(('%d^{%d}' % (p, e)) if e > 1 else str(p) for p, e in sorted(pw.items()))))
            self.derive(steps, hold=1.2, align='=')
            nd = 1
            for e in pw.values():
                nd *= e + 1
            _ex_say(self, 'So %d has %d divisors.' % (n, nd), voice)


def _ex_list(self, vals, voice=False):
    W, H = self.size
    v = [float(x) for x in vals]
    vi = [int(x) if abs(x - round(x)) < 1e-9 else x for x in v]
    self.title('A list of %d numbers' % len(v), 2.0)
    self.chapter('The data', clear=True)
    arr = self.array(vi, W / 2.0, H / 2.0, cell=min(70, int(W * 0.85 / max(len(v), 1))))
    arr.appear()
    s = sorted(v)
    mean = sum(v) / len(v)
    med = s[len(s) // 2] if len(s) % 2 else (s[len(s) // 2 - 1] + s[len(s) // 2]) / 2.0
    lo_i, hi_i = v.index(min(v)), v.index(max(v))
    arr.mark(lo_i, 'cyan')
    arr.mark(hi_i, 'orange')
    _ex_say(self, 'The smallest value is %s (blue), the largest is %s (orange).' % (_ex_g(min(v)), _ex_g(max(v))), voice)
    if all(abs(x - round(x)) < 1e-9 and 0 < x < 10 ** 4 for x in v) and len(v) <= 40:
        self.chapter('Sorted', clear=True)
        _ex_say(self, 'Putting them in order makes the middle value easy to find.', voice)
        self.sort_viz('merge', values=[int(round(x)) for x in v])
    self.chapter('Summary', clear=True)
    _ex_say(self, 'The mean is %s, the median is %s, and the values spread over a range of %s.' % (_ex_g(mean), _ex_g(med), _ex_g(max(v) - min(v))), voice)
    var = sum((x - mean) ** 2 for x in v) / len(v)
    _ex_math(self, r'\bar{x} = %s, \quad \sigma = %s' % (_ex_g(mean), _ex_g(_math.sqrt(var))), 46, 2.0)


def _ex_graph(self, adj, voice=False):
    W, H = self.size
    nodes = list(adj.keys())
    for vs in adj.values():
        for u in vs:
            if u not in nodes:
                nodes.append(u)
    directed = any(a not in adj.get(b, []) for a in adj for b in adj[a])
    seen, edges = set(), []
    for a in adj:
        for b in adj[a]:
            key = (a, b) if directed else tuple(sorted((str(a), str(b))))
            if key not in seen:
                seen.add(key)
                edges.append((a, b))
    self.title('A graph with %d nodes and %d edges' % (len(nodes), len(edges)), 2.0)
    self.chapter('The graph', clear=True)
    _ex_say(self, 'Nodes are things, edges are connections between them.', voice)
    g = self.graph(nodes, edges, center=(W / 2.0, H / 2.0), radius=min(H * 0.32, 230), directed=directed)
    g.appear()
    start = nodes[0]
    self.chapter('Breadth-first search', clear=False)
    _ex_say(self, 'Breadth-first search from %s visits everything one step away, then two steps away, and so on.' % start, voice)
    g.bfs(start)
    g.unmark()
    self.chapter('Depth-first search', clear=False)
    _ex_say(self, 'Depth-first search goes as deep as it can along one path, and only then backs up.', voice)
    g.dfs(start)


def _ex_explain(self, what=None, *args, voice=False, **kw):
    """explain anything in maths or computer science.  Every form below plays a short film with subtitles.
        s.explain('eigenvectors')                 a concept by name (see s.concepts()): 'fourier', 'binary search', 'bayes' ...
        s.explain('x^3 - 3x')                     a formula: graph, roots, slope, area, Newton's method (sin(x), cos(x), exp(x) add a Taylor series)
        s.explain('x^2 - 5x + 6 = 0')             an equation: solved step by step (the quadratic formula, balance scale, or both sides graphed)
        s.explain('x + y = 5, x - y = 1')         two equations: the lines and where they cross
        s.explain(((2, 1), (1, 2)))               a 2x2 / 3x3 matrix: transformation, determinant, eigenvectors, inverse
        s.explain(M, homogeneous=True)            a 4x4 matrix or a 3x3 homogeneous matrix;  as_vectors=True: rows as two vectors
        s.explain(fib, 5)                         a Python function: recursive -> call tree; a sort -> bars + speed test; otherwise its result and speed
        s.explain(360)  /  s.explain(48, 18)      a number (binary, prime factors, divisors)  /  two numbers (Euclid's gcd)
        s.explain([5, 2, 9, 1, 7])                a list of numbers: min, max, sorted, mean, median, spread
        s.explain({'A': 'BC', 'B': 'AD', ...})    a graph (adjacency): breadth-first and depth-first search
    voice=True speaks instead of showing subtitles."""
    if what is None:
        print('concepts:', ', '.join(sorted(_EX_C)))
        return
    if isinstance(what, str):
        txt = what.strip()
        if _ex_is_expr(txt):
            return _ex_expr(self, txt, voice)
        best = _ex_match(txt)
        top, cid = best[0]
        if top < 2.0:
            raise ValueError('explain: no explanation for %r. Closest: %s. Give a formula, an equation, a matrix, a function, a number, '
                             'a list or a graph instead, or see s.concepts().' % (txt, ', '.join(c for _, c in best)))
        c = _EX_C[cid]
        self.title(c['title'], 2.0)
        _ex_play(self, c['beats'], voice)
        self.chapter('Recap', clear=True)
        _ex_say(self, 'That was: %s.' % c['title'], voice)
        return
    if isinstance(what, dict):
        return _ex_graph(self, {k: list(v) for k, v in what.items()}, voice)
    if callable(what):
        return _ex_callable(self, what, args, voice)
    if isinstance(what, bool):
        raise ValueError('explain: not a thing I can explain')
    if isinstance(what, int):
        return _ex_int(self, what, args[0] if args else None, voice)
    if isinstance(what, (tuple, list)) and what:
        if all(isinstance(r, (tuple, list)) for r in what):
            return _ex_matrix(self, what, voice, **kw)
        if all(isinstance(x, (int, float)) for x in what):
            return _ex_list(self, what, voice)
    raise ValueError('explain: cannot explain %r' % (what,))


def _ex_concepts(self):
    """the names of the built-in concept explanations"""
    return sorted(_EX_C)


Scene.explain = _ex_explain
Scene.concepts = _ex_concepts


scene = Scene          # alias: A.scene(...) == A.Scene(...)


# =====================================================================================================
#  numerical methods: bisection, Newton, gradient descent, Euler's method - each step drawn next to its numbers
# =====================================================================================================
def _nm_f(v):
    return '%.6g' % v


def _nm_axes(self, fn, x_range, y_range, title, size, W, H, color='yellow'):
    ax = self.axes(x_range=x_range, y_range=y_range, x=W / 2, y=H * 0.52, width=1000, height=380)
    ax.create(1.0)
    pl = ax.plot(fn, color=color)
    pl.create(1.0)
    ft = self.math(title, 140, 55, size, color, show=False)
    ft.write(0.7)
    return ax, pl, ft


def _nm_bisection(self, f, a, b, steps=8, x_range=None, y_range=None, tex=None, hold=0.5, size=28, clear=True):
    """bisection: halve a bracket [a, b] with f(a) f(b) < 0 until the root is pinned down
        s.bisection('x^3 - 2', 1, 2)      s.bisection(lambda x: cos(x) - x, 0, 1, steps=10)"""
    W, H = self.size
    if clear:
        self.clear_stage()
    fn = _alg_fn(f)
    fa, fb = fn(a), fn(b)
    if fa * fb > 0:
        raise ValueError('bisection needs f(a) and f(b) of opposite sign')
    pad = (b - a) * 0.6
    x_range = x_range or (_math.floor(a - pad), _math.ceil(b + pad), max(1, round((b - a + 2 * pad) / 6)))
    ys = [fn(a + (b - a) * i / 40.0) for i in range(41)]
    if y_range is None:
        lo, hi = min(ys + [0]), max(ys + [0])
        st = max(1, round((hi - lo) / 5))
        y_range = (_math.floor(lo / st) * st - st, _math.ceil(hi / st) * st + st, st)
    ax, pl, ft = _nm_axes(self, fn, x_range, y_range, tex or ('f(x) = ' + _cal_tex(f)), size, W, H)
    out = [ax, pl, ft]
    zero = ax.c2p(0, 0)[1]
    lo_m = self.line(*ax.c2p(a, 0), *ax.c2p(a, fa), stroke='#4fc3f7', width=3, show=False)
    hi_m = self.line(*ax.c2p(b, 0), *ax.c2p(b, fb), stroke='#ff7043', width=3, show=False)
    with self.together():
        lo_m.create(0.5); hi_m.create(0.5)
    info = self.label('', W / 2, H - 40, size=size * 0.9, color='white', show=False)
    info.fade_in(0.3)
    out += [lo_m, hi_m, info]
    mid_dot = None
    for k in range(steps):
        m = (a + b) / 2.0
        fm = fn(m)
        px, py = ax.c2p(m, fm)
        if mid_dot is None:
            mid_dot = ax.dot(m, fm, color='green', r=8)
            mid_dot.fade_in(0.3)
            out.append(mid_dot)
        else:
            mid_dot.move_to(px, py, 0.5, 'smooth')
        info.set_text('step %d   a=%s   b=%s   mid=%s   f(mid)=%s' % (k + 1, _nm_f(a), _nm_f(b), _nm_f(m), _nm_f(fm)), 'cut')
        self.wait(hold)
        if fa * fm <= 0:
            b, fb = m, fm
            old, col = hi_m, '#ff7043'
        else:
            a, fa = m, fm
            old, col = lo_m, '#4fc3f7'
        nl = self.line(*ax.c2p(m, 0), *ax.c2p(m, fm), stroke=col, width=3, show=False)
        with self.together():
            old.fade_out(0.4)
            nl.create(0.4)
        out.append(nl)
        if col == '#ff7043':
            hi_m = nl
        else:
            lo_m = nl
    root = (a + b) / 2.0
    res = self.math(r'x^* \approx %s' % _nm_f(root), W - 220, 55, size, 'green', show=False)
    res.write(0.7)
    out.append(res)
    self.wait(0.6)
    return Group(self, out)


def _nm_newton(self, f, x0, steps=5, x_range=None, y_range=None, tex=None, hold=0.5, size=28, clear=True):
    """Newton's method: slide down the tangent to the x-axis, repeat
        s.newton('x^2 - 2', 2)      s.newton('cos(x) - x', 1, x_range=(-1, 3, 1))"""
    W, H = self.size
    if clear:
        self.clear_stage()
    fn = _alg_fn(f)
    x_range = x_range or (_math.floor(x0 - 3), _math.ceil(x0 + 2), 1)
    ys = [fn(x_range[0] + (x_range[1] - x_range[0]) * i / 60.0) for i in range(61)]
    ys = [v for v in ys if v is not None and abs(v) < 1e6]
    if y_range is None:
        yr = max(abs(fn(x0)), 1.0)
        st = max(1, round(yr / 2))
        y_range = (-_math.ceil(yr / st) * st, 2 * _math.ceil(yr / st) * st, st)
    ax, pl, ft = _nm_axes(self, fn, x_range, y_range, tex or ('f(x) = ' + _cal_tex(f)), size, W, H)
    out = [ax, pl, ft]
    info = self.label('', W / 2, H - 40, size=size * 0.9, color='white', show=False)
    info.fade_in(0.3)
    out.append(info)
    x = float(x0)
    ex, ey = x_range[1] - x_range[0], y_range[1] - y_range[0]
    for k in range(steps):
        y = fn(x)
        d = _cal_deriv(fn, x)
        if not d:
            break
        xn = x - y / d
        up = self.line(*ax.c2p(x, 0), *ax.c2p(x, y), stroke='#4fc3f7', width=2.5, show=False)
        P = ax.dot(x, y, color='white', r=7)
        L = ex * 0.6
        t1 = ax.c2p(x - L, y - d * L)
        t2 = ax.c2p(xn, 0)
        dl = x - xn
        ta, tb = x + 0.35 * dl, xn - 0.25 * dl
        tan = self.line(*ax.c2p(ta, y + d * (ta - x)), *ax.c2p(tb, y + d * (tb - x)), stroke='#ff7043', width=3.5, show=False)
        nd = ax.dot(xn, 0, color='green', r=8)
        info.set_text('step %d   x=%s   f(x)=%s   f\'(x)=%s   next x=%s' % (k + 1, _nm_f(x), _nm_f(y), _nm_f(d), _nm_f(xn)), 'cut')
        up.create(0.4)
        P.fade_in(0.2)
        tan.create(0.6)
        nd.fade_in(0.3)
        out += [up, P, tan, nd]
        self.wait(hold)
        x = xn
    res = self.math(r'x^* \approx %s' % _nm_f(x), W - 220, 55, size, 'green', show=False)
    res.write(0.7)
    out.append(res)
    self.wait(0.6)
    return Group(self, out)


def _nm_gradient(self, f, x0, lr=0.1, steps=14, x_range=(-4, 4, 1), y_range=None, tex=None, hold=0.35, size=28, clear=True):
    """gradient descent on a 1-D function: roll downhill by  x <- x - lr * f'(x)
        s.gradient_descent('x^2 + 2*sin(2*x)', 3, lr=0.1)"""
    W, H = self.size
    if clear:
        self.clear_stage()
    fn = _alg_fn(f)
    ys = [fn(x_range[0] + (x_range[1] - x_range[0]) * i / 60.0) for i in range(61)]
    if y_range is None:
        lo, hi = min(ys), max(ys)
        st = max(1, round((hi - lo) / 5))
        y_range = (_math.floor(lo / st) * st - st, _math.ceil(hi / st) * st + st, st)
    ax, pl, ft = _nm_axes(self, fn, x_range, y_range, tex or ('f(x) = ' + _cal_tex(f)), size, W, H)
    out = [ax, pl, ft]
    info = self.label('', W / 2, H - 40, size=size * 0.9, color='white', show=False)
    info.fade_in(0.3)
    lrt = self.math(r"x \leftarrow x - \eta f'(x),\quad \eta = %s" % _nm_f(lr), W - 330, 55, size * 0.9, 'orange', show=False)
    lrt.write(0.7)
    out += [info, lrt]
    x = float(x0)
    ball = ax.dot(x, fn(x), color='orange', r=10)
    ball.fade_in(0.3)
    out.append(ball)
    for k in range(steps):
        d = _cal_deriv(fn, x)
        xn = x - lr * d
        xn = min(max(xn, x_range[0]), x_range[1])
        info.set_text('step %d   x=%s   f(x)=%s   f\'(x)=%s' % (k + 1, _nm_f(x), _nm_f(fn(x)), _nm_f(d)), 'cut')
        px, py = ax.c2p(xn, fn(xn))
        tr = ax.dot(x, fn(x), color='#6b7280', r=3.5)
        tr.fade_in(0.15)
        out.append(tr)
        ball.move_to(px, py, 0.4, 'smooth')
        self.wait(hold)
        x = xn
    res = self.math(r'x \approx %s' % _nm_f(x), W - 220, H - 90, size, 'green', show=False)
    res.write(0.6)
    out.append(res)
    self.wait(0.6)
    return Group(self, out)


def _nm_euler(self, dydx, x0=0.0, y0=1.0, h=0.5, steps=6, x_range=None, y_range=None, tex=None, hold=0.45, size=28, clear=True):
    """Euler's method for y' = f(x, y): follow the slope in small straight steps, compared with the true curve (RK4)
        s.euler_ode('y', 0, 1, h=0.5, steps=6)     s.euler_ode('x - y', 0, 1, h=0.4)"""
    W, H = self.size
    if clear:
        self.clear_stage()
    fn = _alg_fn(dydx, names=('x', 'y'))
    xe = x0 + h * steps

    def rk4(xs, ys, xt, n=60):
        hh = (xt - xs) / n
        for _ in range(n):
            k1 = fn(xs, ys); k2 = fn(xs + hh / 2, ys + hh * k1 / 2)
            k3 = fn(xs + hh / 2, ys + hh * k2 / 2); k4 = fn(xs + hh, ys + hh * k3)
            ys += hh * (k1 + 2 * k2 + 2 * k3 + k4) / 6
            xs += hh
        return ys
    xs_ = [x0 + (xe - x0) * i / 40.0 for i in range(41)]
    ex = [rk4(x0, y0, t) if t > x0 else y0 for t in xs_]
    lo, hi = min(ex + [y0]), max(ex + [y0])
    x_range = x_range or (_math.floor(x0), _math.ceil(xe), max(1, round((xe - x0) / 5)))
    if y_range is None:
        st = max(1, round((hi - lo) / 5))
        y_range = (_math.floor(lo / st) * st - st, _math.ceil(hi / st) * st + st, st)
    ax = self.axes(x_range=x_range, y_range=y_range, x=W / 2, y=H * 0.52, width=1000, height=380)
    ax.create(1.0)
    table = {round(t, 9): v for t, v in zip(xs_, ex)}
    exact = ax.plot(lambda t: rk4(x0, y0, t) if t > x0 + 1e-12 else y0, color='yellow')
    exact.create(1.0)
    ft = self.math(tex or (r"y' = %s,\quad y(%s) = %s" % (_cal_tex(dydx), _nm_f(x0), _nm_f(y0))), 230, 55, size, 'yellow', show=False)
    ft.write(0.7)
    info = self.label('', W / 2, H - 40, size=size * 0.9, color='white', show=False)
    info.fade_in(0.3)
    out = [ax, exact, ft, info]
    x, y = float(x0), float(y0)
    P = ax.dot(x, y, color='white', r=7)
    P.fade_in(0.2)
    out.append(P)
    for k in range(steps):
        m = fn(x, y)
        xn, yn = x + h, y + h * m
        seg = self.line(*ax.c2p(x, y), *ax.c2p(xn, yn), stroke='orange', width=3.5, show=False)
        info.set_text('step %d   x=%s   y=%s   slope=%s   y_next = y + h*slope = %s' % (k + 1, _nm_f(x), _nm_f(y), _nm_f(m), _nm_f(yn)), 'cut')
        seg.create(0.5)
        q = ax.c2p(xn, yn)
        P.move_to(q[0], q[1], 0.3, 'smooth')
        out.append(seg)
        self.wait(hold)
        x, y = xn, yn
    err = abs(y - rk4(x0, y0, x))
    res = self.math(r'\text{error at } x=%s:\ %s' % (_nm_f(x), _nm_f(err)), W - 300, 55, size * 0.9, '#ff7043', show=False)
    res.write(0.7)
    out.append(res)
    self.wait(0.6)
    return Group(self, out)


Scene.bisection = _nm_bisection
Scene.newton = _nm_newton
Scene.gradient_descent = _nm_gradient
Scene.euler_ode = _nm_euler


# =====================================================================================================
#  function tracer: run a real Python function and animate its call tree
# =====================================================================================================
def _ct_collect(fn, args, kwargs, max_nodes):
    """run fn(*args) and record every (recursive) call: returns (nodes, result); node = dict(id, parent, args, ret, kids, depth)"""
    import sys as _s
    code = getattr(fn, '__wrapped__', fn).__code__
    nodes, stack = [], []
    names = code.co_varnames[:code.co_argcount]

    def prof(frame, event, arg):
        if frame.f_code is not code:
            return
        if event == 'call':
            if len(nodes) >= max_nodes:
                raise RuntimeError('trace: more than %d calls (raise max_nodes or use smaller input)' % max_nodes)
            a = [frame.f_locals.get(n) for n in names]
            nd = dict(id=len(nodes), parent=stack[-1] if stack else None, args=a, ret=None, kids=[], depth=len(stack), done=False)
            if stack:
                nodes[stack[-1]]['kids'].append(nd['id'])
            nodes.append(nd)
            stack.append(nd['id'])
        elif event == 'return' and stack:
            i = stack.pop()
            nodes[i]['ret'] = arg
            nodes[i]['done'] = True
    old = _s.getprofile()
    _s.setprofile(prof)
    try:
        res = fn(*args, **kwargs)
    finally:
        _s.setprofile(old)
    return nodes, res


def _ct_short(v, n=9):
    t = repr(v) if not isinstance(v, float) else '%.4g' % v
    return t if len(t) <= n else t[:n - 1] + '…'


def _ct_trace(self, fn, *args, max_nodes=90, title=None, size=26, speed=1.0, clear=True, **kwargs):
    """run a real recursive Python function and animate its call tree: nodes light up (orange) when called and turn
    green with their return value when they come back
        def fib(n): return n if n < 2 else fib(n - 1) + fib(n - 2)
        s.call_tree(fib, 5)
    returns (Group, result); extra keyword arguments go to the function; max_nodes limits how many calls are drawn"""
    W, H = self.size
    nodes, res = _ct_collect(fn, args, kwargs, max_nodes)
    if clear:
        self.clear_stage()
    if not nodes:
        return Group(self, []), res
    # tidy layout: leaves get consecutive slots, parents sit above the middle of their children
    leaf = [0]
    xs = {}

    def place(i):
        k = nodes[i]['kids']
        if not k:
            xs[i] = float(leaf[0]); leaf[0] += 1
        else:
            for c in k:
                place(c)
            xs[i] = (xs[k[0]] + xs[k[-1]]) / 2.0
    _s2 = __import__('sys')
    lim = _s2.getrecursionlimit()
    _s2.setrecursionlimit(max(lim, 3000))
    place(0)
    nleaf = max(leaf[0], 1)
    maxd = max(n['depth'] for n in nodes)
    left, right, top, bot = 90, W - 90, 130, H - 90
    sx = (right - left) / max(nleaf - 1, 1) if nleaf > 1 else 0
    sy = (bot - top) / max(maxd, 1)
    sx = min(sx, 120)
    sy = min(sy, 110)
    r = max(11, min(26, (min(sx, sy) if nleaf > 1 else sy) * 0.42))
    cx0 = W / 2 - (nleaf - 1) * sx / 2
    pos = {i: (cx0 + xs[i] * sx, top + nodes[i]['depth'] * sy) for i in xs}
    name = getattr(fn, '__name__', 'f')
    ttl = self.label(title or ('%s(%s)' % (name, ', '.join(_ct_short(a, 14) for a in args))), W / 2, 50, size=size * 1.1, color='yellow', show=False)
    ttl.fade_in(0.4)
    cnt = self.label('', W - 200, 50, size=size * 0.85, color='white', show=False)
    cnt.fade_in(0.3)
    out = [ttl, cnt]
    obj = {}
    dt = max(0.12, min(0.45, 16.0 / (2 * len(nodes)))) / max(speed, 0.1)
    fs = max(9, r * 0.8)
    ncalls = [0]
    done = [0]

    def label_of(n):
        a = n['args'][:1] if len(n['args']) > 2 else n['args']      # many arguments: show the first one
        t = ','.join(_ct_short(v, 5) for v in a)
        return t if len(t) <= 6 else t[:5] + '…'
    # replay the events in the order they happened
    events = []

    def walk(i):
        events.append(('call', i))
        for c in nodes[i]['kids']:
            walk(c)
        events.append(('ret', i))
    walk(0)
    for ev, i in events:
        n = nodes[i]
        x, y = pos[i]
        if ev == 'call':
            ncalls[0] += 1
            circ = self.circle(x, y, r, fill='#ff9800', stroke='white', width=1.5, show=False)
            lab = self.label(label_of(n), x, y, size=fs, color='#111111', show=False)
            parts = [circ, lab]
            if n['parent'] is not None:
                px, py = pos[n['parent']]
                edge = self.line(px, py + r, x, y - r, stroke='#9aa5b1', width=2, show=False, z=-1)
                parts.append(edge)
            with self.together():
                circ.fade_in(dt); lab.fade_in(dt)
                if n['parent'] is not None:
                    edge.create(dt)
                cnt.set_text('calls %d   depth %d' % (ncalls[0], n['depth'] + 1), 'cut')
            obj[i] = (circ, lab)
            out += parts
        else:
            circ, lab = obj[i]
            rv = self.label('= ' + _ct_short(n['ret'], 8), x, y + r + fs * 0.9, size=fs * 0.85, color='#81c784', show=False)
            with self.together():
                circ.recolor(fill='#43a047', dur=dt)
                rv.fade_in(dt)
            out.append(rv)
            done[0] += 1
    fin = self.math(r'\Rightarrow\ %s' % ('\\text{%s}' % _ct_short(res, 24) if not isinstance(res, (int, float)) else _ct_short(res, 24)), W / 2, H - 45, size * 1.2, 'green', show=False)
    fin.write(0.8)
    out.append(fin)
    self.wait(0.8)
    return Group(self, out), res


Scene.call_tree = _ct_trace


# =====================================================================================================
#  complexity plot: time real code on growing inputs and draw the curves (O(n), O(n log n), O(n^2) ...)
# =====================================================================================================
_CX_MODELS = [('1', r'O(1)', lambda n: 1.0), ('log n', r'O(\log n)', lambda n: _math.log(n)),
              ('n', r'O(n)', lambda n: float(n)), ('n log n', r'O(n \log n)', lambda n: n * _math.log(n)),
              ('n^2', r'O(n^2)', lambda n: float(n) ** 2), ('n^3', r'O(n^3)', lambda n: float(n) ** 3),
              ('2^n', r'O(2^n)', lambda n: 2.0 ** min(n, 900))]


def _cx_nice(v):
    if v <= 0:
        return 1.0
    e = 10 ** _math.floor(_math.log10(v))
    for m in (1, 2, 2.5, 5, 10):
        if v <= m * e:
            return m * e
    return 10 * e


def _cx_fit(pts):
    """pick the growth model (c * g(n)) that best matches the measured (n, t) in log space"""
    pts = [(n, t) for n, t in pts if n > 1 and t > 0]
    if len(pts) < 3:
        return None
    best = None
    for key, tex, g in _CX_MODELS:
        try:
            ls = [_math.log(t) - _math.log(g(n)) for n, t in pts]
        except (ValueError, ZeroDivisionError):
            continue
        m = sum(ls) / len(ls)
        err = sum((v - m) ** 2 for v in ls)
        if best is None or err < best[0]:
            best = (err, key, tex)
    return best[1], best[2]


def _cx_complexity(self, algos, make=None, sizes=None, repeat=3, budget=1.0, title=None, size=28, clear=True):
    """time real code on growing inputs, draw the curves and name each growth rate:
        s.complexity({'bubble': bubble_sort, 'built-in': sorted})
        s.complexity([f, g], make=lambda n: (list(range(n)), n // 2), sizes=[100, 200, 400, 800])
    make(n) builds the input (a tuple is unpacked into several arguments; default: a shuffled list of n ints);
    sizes default to doubling from 64 until a call takes longer than `budget` seconds (or n reaches 2^18);
    the fastest of `repeat` runs is used. Returns (Group, {name: [(n, seconds), ...]})."""
    import time as _t
    import random as _r
    W, H = self.size
    if isinstance(algos, dict):
        items = list(algos.items())
    else:
        items = [(getattr(f, '__name__', 'f%d' % i), f) for i, f in enumerate(algos if isinstance(algos, (list, tuple)) else [algos])]
    if make is None:
        def make(n):
            rng = _r.Random(1)
            a = list(range(n))
            rng.shuffle(a)
            return a

    def run(fn, n):
        best = None
        for k in range(repeat):
            a = make(n)
            a = a if isinstance(a, tuple) else (a,)
            t0 = _t.perf_counter()
            fn(*a)
            dt = _t.perf_counter() - t0
            best = dt if best is None else min(best, dt)
            if dt > 0.2:
                break
        return best
    data = {}
    for name, fn in items:
        pts = []
        if sizes:
            for n in sizes:
                pts.append((n, run(fn, n)))
        else:
            n = 64
            while n <= 2 ** 18:
                t = run(fn, n)
                pts.append((n, t))
                if t > budget:
                    break
                n *= 2
        data[name] = pts
    if clear:
        self.clear_stage()
    nmax = max(p[-1][0] for p in data.values())
    tmax = max(t for p in data.values() for _, t in p) * 1000.0
    # axes show the range where every curve exists, up to the longest
    sx_, sy_ = _cx_nice(nmax / 4.0), _cx_nice(tmax / 4.0)
    xs, ys = _math.ceil(nmax / sx_) * sx_, _math.ceil(tmax * 1.02 / sy_) * sy_
    ax = self.axes(x_range=(0, xs, sx_), y_range=(0, ys, sy_), x=W / 2 - 110, y=H * 0.52, width=860, height=400)
    ax.create(1.0)
    ttl = self.label(title or 'running time vs input size n', W / 2, 50, size=size * 1.05, color='yellow', show=False)
    ttl.fade_in(0.4)
    yl = self.label('ms', 140, 120, size=size * 0.8, color='#9aa5b1', show=False)
    xl = self.label('n', W / 2 - 110 + 450, H * 0.52 + 235, size=size * 0.8, color='#9aa5b1', show=False)
    yl.fade_in(0.3); xl.fade_in(0.3)
    cols = ['#ff7043', '#4fc3f7', '#81c784', '#ffd54f', '#ba68c8', '#f06292']
    out = [ax, ttl, yl, xl]
    for i, (name, pts) in enumerate(data.items()):
        col = cols[i % len(cols)]
        px = [p[0] for p in pts]
        py = [p[1] * 1000.0 for p in pts]

        def f(x, px=px, py=py):
            if x <= px[0]:
                return py[0] * x / px[0]
            for j in range(1, len(px)):
                if x <= px[j]:
                    u = (x - px[j - 1]) / float(px[j] - px[j - 1])
                    return py[j - 1] + u * (py[j] - py[j - 1])
            return py[-1]
        pl = ax.plot(f, x_range=(0, px[-1]), color=col, width=4)
        fit = _cx_fit(pts)
        yy = 130 + i * 60
        sw = self.rect(W - 255, yy, 22, 22, fill=int(col[1:], 16), stroke=None, radius=4, show=False)
        nm = self.label(name, W - 235, yy, size=size * 0.85, color=col, align='left', show=False)
        with self.together():
            pl.create(1.5)
            sw.fade_in(0.4); nm.fade_in(0.4)
        if fit:
            cl = self.math(r'\approx ' + fit[1], W - 160, yy + 28, size * 0.85, col, show=False)
            cl.write(0.6)
            out.append(cl)
        out += [pl, sw, nm]
        self.wait(0.4)
    self.wait(0.8)
    return Group(self, out), data


Scene.complexity = _cx_complexity


# =====================================================================================================
#  formula -> code: a sum / product written as maths, as a loop, and run step by step
# =====================================================================================================
def _fc_tex(expr, var):
    import re as _re
    t = _cal_tex(expr)
    t = _re.sub(r'\^(\w+)', r'^{\1}', t)
    return t.replace('(', r'\left(').replace(')', r'\right)') if len(t) < 28 else t


def _fc_sum(self, expr='i**2', lo=1, hi=5, var='i', product=False, hold=0.7, size=28, clear=True):
    """a sum (or product) as maths, as the loop that computes it, and the loop running term by term
        s.sum_loop('i**2', 1, 5)       s.sum_loop('2*i - 1', 1, 6)       s.sum_loop('i', 1, 5, product=True)   # 5!"""
    W, H = self.size
    if clear:
        self.clear_stage()
    f = _alg_fn(expr, names=(var,))
    sym = r'\prod' if product else r'\sum'
    op, init, acc = ('*=', 1, 'result') if product else ('+=', 0, 'total')
    terms = [f(k) for k in range(lo, hi + 1)]
    tex = r'%s_{%s=%d}^{%d} %s' % (sym, var, lo, hi, _fc_tex(expr, var))
    ft = self.math(tex, W / 2, 95, size * 1.7, 'yellow', show=False)
    ft.write(1.0)
    # the loop
    lines = ['%s = %d' % (acc, init), 'for %s in range(%d, %d):' % (var, lo, hi + 1), '    %s %s %s' % (acc, op, expr.replace('^', '**')), 'print(%s)' % acc]
    lh = size * 1.5
    x0, y0 = 150, 230
    bg = self.rect(x0 + 270, y0 + lh * 1.5 + 2, 560, lh * 4 + 30, fill=0x151821, stroke=0x3b4252, width=1.5, radius=10, show=False, z=-2)
    bg.fade_in(0.4)
    hl = self.rect(x0 + 270, y0, 548, lh, fill=0x2a3350, stroke=None, radius=6, show=False, z=-1)
    labs = []
    for i, ln in enumerate(lines):
        lb = self.label(ln, x0 + 12, y0 + i * lh, size=size * 0.95, color='white', align='left', show=False)
        labs.append(lb)
    with self.together():
        for lb in labs:
            lb.fade_in(0.6)
    hl.fade_in(0.2)
    panel = self.label('', 740, y0 + lh * 0.5, size=size, color='#4fc3f7', align='left', show=False)
    panel.fade_in(0.3)
    out = [ft, bg, hl, panel] + labs
    self.wait(0.4)
    # run it
    tot = float(init)
    tot = int(tot)
    hl.move_to(x0 + 270, y0, 0.3, 'smooth')
    panel.set_text('%s = %d' % (acc, init), 'cut')
    self.wait(hold * 0.6)
    cell = min(130, (W - 160) / max(len(terms), 1))
    row_y = 470
    cx0 = W / 2 - cell * (len(terms) - 1) / 2
    for n, k in enumerate(range(lo, hi + 1)):
        hl.move_to(x0 + 270, y0 + lh, 0.25, 'smooth')
        panel.set_text('%s = %d     %s = %d' % (var, k, acc, tot), 'cut')
        self.wait(hold * 0.4)
        hl.move_to(x0 + 270, y0 + lh * 2, 0.25, 'smooth')
        tot = tot * terms[n] if product else tot + terms[n]
        tot = int(tot) if abs(tot - round(tot)) < 1e-9 else tot
        bx = self.rect(cx0 + n * cell, row_y, cell * 0.86, 62, fill=0x24304a, stroke=0x4fc3f7, width=2, radius=8, show=False)
        tl = self.label(_nm_f(terms[n]), cx0 + n * cell, row_y - 6, size=size, color='white', show=False)
        rl = self.label('%s %s' % ('x' if product else '+', ''), cx0 + n * cell, row_y + 34, size=size * 0.6, color='#9aa5b1', show=False)
        rt = self.label('= ' + _nm_f(tot), cx0 + n * cell, row_y + 62, size=size * 0.75, color='#81c784', show=False)
        with self.together():
            bx.fade_in(0.35); tl.fade_in(0.35); rt.fade_in(0.35)
            panel.set_text('%s = %d     %s = %s' % (var, k, acc, _nm_f(tot)), 'cut')
        out += [bx, tl, rt, rl]
        self.wait(hold * 0.5)
    hl.move_to(x0 + 270, y0 + lh * 3, 0.3, 'smooth')
    res = self.math(r'%s_{%s=%d}^{%d} %s = %s' % (sym, var, lo, hi, _fc_tex(expr, var), _nm_f(tot)), W / 2, H - 70, size * 1.4, 'green', show=False)
    res.write(1.0)
    out.append(res)
    self.wait(0.8)
    return Group(self, out), tot


Scene.sum_loop = _fc_sum
