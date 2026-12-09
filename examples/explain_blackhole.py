# Black holes and the singularity - a physics lesson written with the Basix animation engine.
#
# Everything you see is computed, not drawn by hand:
#   * the bending of light is the real Schwarzschild photon orbit  u'' = -u + 3u^2  (integrated here),
#   * the picture of the glowing disk is ray-traced backwards from the camera (the same method as the Interstellar images),
#   * the stars are moved by the true deflection angle,
#   * the light cones and the falling observer come from the Eddington-Finkelstein form of the metric.
#
# Needs Basix 3.49 (s.glow, wrapped subtitles).   Play:  :anim   |  basix --anim explain_blackhole.py
# Export:  basix --anim explain_blackhole.py --export blackhole.mp4          VOICE = True speaks instead of subtitles.
import math
import random

VOICE = False
W, H = 1280, 720
CX, CY = 640, 330
BG = '#02030a'
code = "num = 10/0"

s = A.Scene(text=code, name='blackhole.py', size=(W, H), line_numbers=False)


# ======================================================================================================================
# physics (units: G = c = 1, lengths in M = GM/c^2, the horizon is at r = 2M)
# ======================================================================================================================
RS = 2.0
BC = 3 * math.sqrt(3)                              # the critical impact parameter, 5.196 M: light with less than this falls in


def _step(u, w, h):
    k1u, k1w = w, -u + 3 * u * u
    u2, w2 = u + 0.5 * h * k1u, w + 0.5 * h * k1w
    k2u, k2w = w2, -u2 + 3 * u2 * u2
    u3, w3 = u + 0.5 * h * k2u, w + 0.5 * h * k2w
    k3u, k3w = w3, -u3 + 3 * u3 * u3
    u4, w4 = u + h * k3u, w + h * k3w
    k4u, k4w = w4, -u4 + 3 * u4 * u4
    return u + h * (k1u + 2 * k2u + 2 * k3u + k4u) / 6, w + h * (k1w + 2 * k2w + 2 * k3w + k4w) / 6


def trace_u(b, dphi=0.01, phimax=2 * math.pi + 0.3):
    """a photon that comes from far away with impact parameter b: u = 1/r as a function of the swept angle phi"""
    u, w = 0.0, 1.0 / b
    out = [u]
    for _ in range(int(phimax / dphi)):
        u, w = _step(u, w, dphi)
        out.append(u)
        if u > 0.5:                                 # r < 2M: through the horizon
            return out, True
        if u < 0 and w < 0:                         # back out to infinity
            return out, False
    return out, False


def deflection(b, dphi=0.005):
    """the total angle a ray sweeps (pi for a straight line); None if it is captured"""
    if b <= BC:
        return None
    u, w, phi = 0.0, 1.0 / b, 0.0
    for _ in range(int(40 / dphi)):
        un, wn = _step(u, w, dphi)
        phi += dphi
        if un > 0.5:
            return None
        if un <= 0 and wn < 0:
            f = u / (u - un) if u != un else 0
            return phi - dphi + dphi * f
        u, w = un, wn
    return None


def _grid_b():
    g = [0.25 + 4.9 * i / 99 for i in range(100)]                       # inside the shadow: the near side of the disk
    g += [BC + 10 ** (-5 + 6.6 * i / 139) for i in range(140)]           # hugging the critical value
    g += [12 + 28 * i / 39 for i in range(1, 40)]
    return sorted(set(round(x, 7) for x in g))


def _u_at(tr, phi, dphi=0.01):
    f = phi / dphi
    i = int(f)
    if i + 1 >= len(tr):
        return None
    return tr[i] + (tr[i + 1] - tr[i]) * (f - i)


def disk_images(theta0_deg, r_in=6.0, r_out=20.0, n_r=9, n_a=80):
    """images of a thin disk (radii r_in..r_out) seen at inclination theta0 from its axis.
    For the primary (k=0) and the secondary (k=1) image: table[j][i] = (sx, sy, g) or None, the position on the sky in M
    and g, the shift of the light's frequency from the disk's motion and from gravity (g > 1: bluer and brighter)."""
    th = math.radians(theta0_deg)
    A_ = math.cos(th)
    bs = _grid_b()
    trs = [trace_u(b) for b in bs]
    rings = [r_in * (r_out / r_in) ** (j / float(n_r - 1)) for j in range(n_r)]
    out = [[[None] * (n_a + 1) for _ in rings] for _ in (0, 1)]
    for i in range(n_a + 1):
        al = 2 * math.pi * i / n_a
        B_ = math.sin(al) * math.sin(th)
        phi0 = math.atan2(-A_, B_) % math.pi              # where the ray crosses the plane of the disk
        for k in (0, 1):
            pc = phi0 + k * math.pi
            rc = []
            for (tr, cap), b in zip(trs, bs):
                u = _u_at(tr, pc)
                rc.append((1.0 / u) if (u is not None and u > 1e-6 and not (cap and len(tr) * 0.01 < pc)) else None)
            for j, r in enumerate(rings):
                for q in range(len(bs) - 1):
                    a, c = rc[q], rc[q + 1]
                    if a is None or c is None:
                        continue
                    if (a - r) * (c - r) <= 0 and a != c:
                        f = (r - a) / (c - a)
                        b = bs[q] + (bs[q + 1] - bs[q]) * f
                        gf = math.sqrt(max(1 - 3.0 / r, 1e-4)) / (1 + r ** -1.5 * b * math.sin(th) * math.cos(al))
                        out[k][j][i] = (b * math.cos(al), b * math.sin(al), gf)
                        break
    return rings, out


D_OBS = 22.0                                          # how far away the camera is, in M (it sets the size of the Einstein ring)


def _lens_tables():
    bl, gl = [], []
    b = BC + 0.002
    while b < 90:
        d = deflection(b)
        if d is not None:
            bl.append(b)
            gl.append(b - D_OBS * (d - math.pi))      # lens equation:  where the star really is  =  where it looks - deflection
        b += 0.02 + 0.04 * (b - BC) / 4
    return bl, gl


def _invert(bl, gl, target):
    lo, hi = 0, len(bl) - 1
    if target <= gl[0]:
        return bl[0]
    if target >= gl[-1]:
        return bl[-1] + (target - gl[-1])
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if gl[mid] < target:
            lo = mid
        else:
            hi = mid
    f = (target - gl[lo]) / (gl[hi] - gl[lo])
    return bl[lo] + f * (bl[hi] - bl[lo])


def heat(t):
    """a glowing-gas colour for a temperature t between 0 (dull red) and 1 (blue-white)"""
    stops = [(0.0, (0.30, 0.05, 0.02)), (0.25, (0.85, 0.22, 0.05)), (0.5, (1.0, 0.58, 0.16)), (0.75, (1.0, 0.84, 0.52)),
             (1.0, (1.0, 0.96, 0.88)), (1.25, (0.82, 0.90, 1.0))]
    t = max(0.0, min(1.25, t))
    for (t0, c0), (t1, c1) in zip(stops, stops[1:]):
        if t <= t1:
            f = (t - t0) / (t1 - t0)
            c = [c0[i] + (c1[i] - c0[i]) * f for i in range(3)]
            return '#%02x%02x%02x' % tuple(int(255 * v) for v in c)
    return '#d1e6ff'


# ======================================================================================================================
# helpers
# ======================================================================================================================
def say(text):
    if VOICE:
        s.narrate(text)
    else:
        s.say(text, hold=round(max(1.8, 0.05 * len(text) + 0.8), 1))


def fade_in(objs, dur=0.6):
    with s.together():
        for o in objs:
            o.fade_in(dur)


def fade_out(objs, dur=0.5):
    with s.together():
        for o in objs:
            o.fade_out(dur)


def tag(text, x, y, color='#ffffff', size=22, align='left'):
    """a label on a dark pill so it stays readable over lines: returns [pill, label]"""
    w = len(text) * size * 0.6 + 22
    cx = x + w / 2 - 11 if align == 'left' else (x - w / 2 + 11 if align == 'right' else x)
    pill = s.rect(cx, y, w, size + 14, fill='#05070d', stroke=None, fill_opacity=0.8, radius=8, z=9, show=False)
    lab = s.label(text, x, y, size=size, color=color, align=align, z=10, show=False)
    return [pill, lab]


def backdrop():
    return s.rect(W / 2, H / 2, W + 4, H + 4, fill=BG, stroke=None, space='screen', z=-9, show=True)


def stars(n, seed, margin=10):
    """a field of stars: [(dot, x, y)]"""
    rnd = random.Random(seed)
    out = []
    for _ in range(n):
        x, y = rnd.uniform(margin, W - margin), rnd.uniform(margin, 600)
        size = rnd.choice((0.8, 0.9, 1.0, 1.1, 1.3, 1.6, 2.0))
        tint = rnd.choice(('#ffffff', '#dbe7ff', '#fff1d6', '#c9d8ff', '#ffe0c2'))
        d = s.dot(x, y, r=size, fill=tint, opacity=rnd.uniform(0.35, 1.0), z=1, show=False)
        out.append((d, x, y))
    return out


def ball(x, y, r, color, glow=1.0, z=2):
    """a lit sphere: a soft halo, a body, a highlight"""
    halo = s.glow(x, y, r * 2.4, color, 0.55 * glow, z=z, show=False)
    body = s.circle(x, y, r, fill=color, stroke=None, z=z + 1, show=False)
    hi = s.glow(x - r * 0.3, y - r * 0.3, r * 0.75, '#ffffff', 0.45, z=z + 2, show=False)
    return [halo, body, hi]


# ======================================================================================================================
s.title('Black holes and the singularity', 2.6)
backdrop()

# ======================================================================================================================
# 1. How dense does something have to be?
# ======================================================================================================================
s.chapter('How fast must you go to leave?', clear=True)
backdrop()
say('To leave a planet for good you have to beat its escape speed. Squeeze the same mass into a smaller ball and the escape speed climbs.')
f1 = s.math(r'v_{\mathrm{esc}} = \sqrt{\frac{2GM}{r}}', W / 2, 78, 52, show=False)
f1.write(1.4)
rows = [('Earth', 11.2, '#4fc3f7'), ('Sun', 618.0, '#ffd54f'), ('White dwarf', 6800.0, '#ffffff'),
        ('Neutron star', 176000.0, '#b388ff'), ('Black hole', 299792.0, '#ff6e40')]
X0, X1, Y0, DY = 330, 1040, 190, 74


def lx(v):                                          # log scale: 5 km/s ... 300,000 km/s
    return X0 + (math.log10(v) - math.log10(5.0)) / (math.log10(3.2e5) - math.log10(5.0)) * (X1 - X0)


bars = []
for i, (name, v, col) in enumerate(rows):
    y = Y0 + i * DY
    lab = s.label(name, X0 - 24, y, size=28, color='#cfd8dc', align='right', show=False)
    track = s.rect((X0 + X1) / 2, y, X1 - X0, 16, fill='#141a26', stroke=None, radius=8, show=False)
    bar = s.rect((X0 + lx(v)) / 2, y, lx(v) - X0, 16, fill=col, stroke=None, radius=8, show=False)
    tip = s.glow(lx(v), y, 38, col, 0.85, z=3, show=False)
    val = s.label(('%s km/s' % format(int(v), ',')) if v < 299792 else 'light speed', lx(v) + 18, y, size=24, color=col,
                  align='left', show=False)
    bars.append((lab, track, bar, tip, val))
cline = s.line(X1, Y0 - 40, X1, Y0 + 4 * DY + 40, stroke='#ff6e40', width=2, show=False)
cglow = s.glow(X1, Y0 + 2 * DY, 190, '#ff6e40', 0.30, z=0, show=False)
cl = s.label('c', X1, Y0 - 58, size=30, color='#ff6e40', show=False)
for k, (lab, track, bar, tip, val) in enumerate(bars):
    with s.together():
        lab.fade_in(0.4)
        track.fade_in(0.4)
        bar.fade_in(0.9)
        tip.fade_in(0.9)
        val.fade_in(0.9)
        if k == 0:
            cline.fade_in(0.5); cglow.fade_in(0.5); cl.fade_in(0.5)
    if k == 1:
        say('Earth: 11 kilometres a second. The Sun: 618. A white dwarf, a star crushed to the size of the Earth: nearly 7,000.')
    if k == 3:
        say('A neutron star, a sun squeezed into a city, needs more than half the speed of light.')
s.wait(0.5)
say('Squeeze further and the escape speed reaches the speed of light, the fastest anything can go. Then nothing can leave at all. That is a black hole.')
rim = s.circle(X1, Y0 + 4 * DY, 20, fill=None, stroke='#ffffff', width=2, z=4, show=False)
rim.pop(0.5)
s.wait(1.0)

# ---- how small is "small enough"?
s.chapter('How small is small enough?', clear=True)
backdrop()
say('The size where escape speed equals light speed is the Schwarzschild radius. It depends only on the mass.')
f2 = s.math(r'r_s = \frac{2GM}{c^2}', W / 2, 90, 66, color='#ffcc80', show=False)
f2.write(1.4)
ladder = [('Earth', '9 millimetres', 1.0), ('Sun', '3 kilometres', 2.2), ('Sagittarius A*  (4 million Suns)', '12 million km', 4.4),
          ('M87*  (6.5 billion Suns)', '19 billion km  (130 times Earth-Sun)', 6.8)]
objs = []
for i, (name, size_txt, rr) in enumerate(ladder):
    y = 220 + i * 105
    x = 250
    dot = s.circle(x, y, 8 + rr * 5.2, fill='#05060c', stroke='#ffb74d', width=3, z=3, show=False)
    halo = s.glow(x, y, 20 + rr * 15, '#ff9100', 0.45, z=2, show=False)
    t1 = s.label(name, 400, y - 16, size=28, color='#eceff1', align='left', show=False)
    t2 = s.label('r_s = ' + size_txt, 400, y + 20, size=26, color='#ffb74d', align='left', show=False)
    objs.append([halo, dot, t1, t2])
    with s.together():
        for o in objs[-1]:
            o.fade_in(0.7)
    if i == 1:
        say('Squash the Sun into a ball 3 kilometres across, or the Earth into the size of a grape, and each becomes a black hole.')
s.wait(0.8)
say('Real black holes are not rare curiosities: one sits in the middle of our own galaxy, and astronomers have photographed the one in M87.')
s.wait(1.0)

# ======================================================================================================================
# 2. Gravity is curved space
# ======================================================================================================================
s.chapter('Gravity is curved space', clear=True)
backdrop()
say("Einstein's picture: mass does not pull, it bends space and time. Light and everything else simply follows the straightest path through the bent space.")


def funnel(x, y):
    """the shape of space around a black hole (Flamm's paraboloid: height^2 = 8 M (r - 2M)), drawn as a funnel"""
    r = math.hypot(x, y)
    rr = max(r, 1.0)
    return min(2 * math.sqrt(max(rr - 1.0, 0.0)) - 2 * math.sqrt(3.5), 0.0)


ax3 = s.axes3d(x_range=(-4.5, 4.5), y_range=(-4.5, 4.5), z_range=(-3.8, 0.3), size=230, x=W / 2, y=CY + 30, azim=-50, elev=28,
               floor=False, labels=(None, None, None), zscale=0.85)
sf = ax3.surface(funnel, colors=('#ff5722', '#3d5afe'), n=46, wire=True)
glow2 = s.glow(W / 2, CY + 150, 200, '#ff7043', 0.25, z=0, show=False)
glow2.fade_in(1.5)
sf.create(2.5)
ax3.rotate(120, dur=9)
say('Far from the mass, space is almost flat. Closer in it curves into a funnel, steeper and steeper, until at the horizon the walls are vertical.')
s.wait(2.5)
say('Inside the neck the funnel pinches shut. That edge is the event horizon: a one-way surface. Nothing that crosses it, not even light, can come back out.')
s.wait(2.0)

# ======================================================================================================================
# 3. How light bends
# ======================================================================================================================
s.chapter('How light bends', clear=True)
backdrop()
SC = 34.0                                            # pixels per M
say('Now follow rays of light past a black hole. Each ray is calculated from the exact equation for light in curved space.')
halo3 = s.glow(CX, CY, 175, '#ff9100', 0.22, z=0, show=False)
hor = s.circle(CX, CY, RS * SC, fill='#000000', stroke='#ff8f00', width=3, z=4, show=False)
hor_g = s.glow(CX, CY, RS * SC * 1.9, '#ff6d00', 0.5, z=3, show=False)
psph = s.polyline([(CX + 3 * SC * math.cos(2 * math.pi * k / 120), CY + 3 * SC * math.sin(2 * math.pi * k / 120)) for k in range(121)],
                  stroke='#ffe0b2', width=1.6, opacity=0.5, z=3, show=False)
with s.together():
    halo3.fade_in(0.8); hor.pop(0.8); hor_g.fade_in(0.8)
l_h = tag('event horizon  r = 2M', CX + 96, CY + 118, '#ffb74d')
fade_in(l_h, 0.5)


def ray_points(b, phimax=2 * math.pi + 0.3, reach=24.0):
    """screen points of the ray with impact parameter b (b > 0 passes above the hole), coming in from the left"""
    tr, cap = trace_u(abs(b), phimax=phimax)
    sgn = 1.0 if b > 0 else -1.0
    pts = [(-reach, sgn * abs(b))]
    for i, u in enumerate(tr):
        if u < 1.0 / 60:
            continue
        if u <= 0:
            break
        phi, r = i * 0.01, 1.0 / u
        x, y = -r * math.cos(phi), sgn * r * math.sin(phi)
        if abs(x) > 19 or abs(y) > 9.3:
            if i * 0.01 > 1.5:
                break
            continue
        pts.append((x, y))
    return [(CX + x * SC, CY - y * SC) for x, y in pts], cap


rays = []
bs_list = [v for v in (0.8, 1.7, 2.6, 3.5, 4.4, 5.0, 6.0, 6.9, 7.8, 8.7) for v in (v, -v)]
for b in bs_list:
    pts, cap = ray_points(b)
    if len(pts) < 3:
        continue
    col = '#ff5252' if abs(b) < BC else ('#80d8ff' if abs(b) < 8 else '#e1f5fe')
    halo_l = s.polyline(pts, stroke=col, width=7, opacity=0.13, z=5, show=False)
    core = s.polyline(pts, stroke=col, width=2.2, opacity=0.95, z=6, show=False)
    rays.append((halo_l, core))
with s.together():
    for h_, c_ in rays:
        h_.create(2.6)
        c_.create(2.6)
say('Rays far from the hole are bent only a little. Rays that pass closer are bent more and more.')
s.wait(0.6)
say('Rays aimed too close, within 5.2 M of the centre line, are bent so hard that they spiral in and never escape (red).')
crit = []
for sg in (1, -1):
    pts, cap = ray_points(sg * (BC + 0.0004), phimax=2 * math.pi + 3.0)
    crit.append((s.polyline(pts, stroke='#fff176', width=7, opacity=0.18, z=7, show=False),
                 s.polyline(pts, stroke='#fff176', width=2.6, opacity=1, z=8, show=False)))
with s.together():
    for h_, c_ in crit:
        h_.create(2.0)
        c_.create(2.0)
psph.fade_in(0.8)
l_p = tag('photon sphere  r = 3M', CX + 130, CY - 118, '#ffe0b2')
fade_in(l_p, 0.5)
say('Exactly at the edge, a ray winds around the hole before it decides. At r = 3M light can even orbit in a circle: the photon sphere.')
s.wait(1.6)

# ======================================================================================================================
# 4. What you would see
# ======================================================================================================================
s.chapter('What it looks like', clear=True)
backdrop()
S4 = 22.0
say('So what would you actually see? Start with the sky behind the black hole: ordinary stars.')
field = stars(260, 7)
fade_in([d for d, _, _ in field], 1.2)
s.wait(0.6)

shadow = s.circle(CX, CY, BC * S4, fill='#000000', stroke=None, z=3, show=False)
ring = s.circle(CX, CY, BC * S4, fill=None, stroke='#ffe9c4', width=1.6, opacity=0.55, z=4, show=False)
ring_g = s.glow(CX, CY, BC * S4 * 1.35, '#ffcc80', 0.16, z=2, show=False)
with s.together():
    shadow.pop(1.0); ring.fade_in(1.0); ring_g.fade_in(1.0)
say('Put a black hole in front of them. Light from behind it can never get through the middle, so there is a dark shadow, 2.6 times bigger than the horizon itself.')
s.wait(0.6)

bl, gl = _lens_tables()
sec = []
with s.together():
    for d, x, y in field:
        tx, ty = (x - CX) / S4, (CY - y) / S4
        t = math.hypot(tx, ty)
        if t < 1e-6:
            continue
        al = math.atan2(ty, tx)
        bp = _invert(bl, gl, t)
        d.move_to(CX + bp * math.cos(al) * S4, CY - bp * math.sin(al) * S4, 4.0, 'smooth')
        bsec = _invert(bl, gl, -t)
        d2 = s.dot(CX - bsec * math.cos(al) * S4, CY + bsec * math.sin(al) * S4, r=1.1, fill='#cfe0ff', opacity=0.5, z=1, show=False)
        d2.fade_in(2.5)
        sec.append(d2)
say('And gravity bends the starlight, so the whole sky is pulled around the hole. Every star appears twice: once pushed outward, and once on the far side, squeezed into a thin ring around the shadow.')
s.wait(1.4)

say('Real black holes are usually surrounded by hot gas spiralling in, a glowing disk. Its light is bent too, and now we can see how.')
rings_r, imgs = disk_images(78, r_in=6.0, r_out=20.0, n_r=9, n_a=80)
quads = []
imax = 0.0
cells = []
for k in (1, 0):
    for j in range(len(rings_r) - 1):
        if k == 1 and j > 3:
            continue
        for i in range(len(imgs[k][j]) - 1):
            P = [imgs[k][j][i], imgs[k][j][i + 1], imgs[k][j + 1][i + 1], imgs[k][j + 1][i]]
            if any(p is None for p in P):
                continue
            g = sum(p[2] for p in P) / 4.0
            r = rings_r[j]
            I = g ** 4 * r ** -3
            T = g * r ** -0.75
            imax = max(imax, I)
            cells.append((k, P, I, T))
tmax = max(T for _, _, _, T in cells)
disk_objs, glows = [], []
for k, P, I, T in cells:
    In = I / imax
    a = min(1.0, In ** 0.45)
    pts = [(CX + p[0] * S4, CY - p[1] * S4) for p in P]
    q = s.polygon(pts, fill=heat(0.10 + 1.05 * (T / tmax) ** 1.25), stroke=None, fill_opacity=a, z=5 if k == 1 else 6, show=False)
    disk_objs.append(q)
    if In > 0.45 and len(glows) < 46:
        mx, my = sum(p[0] for p in pts) / 4.0, sum(p[1] for p in pts) / 4.0
        glows.append(s.glow(mx, my, 30 + 26 * In, heat(0.3 + 0.7 * T / tmax), 0.20 * In, z=7, show=False))
fade_in(disk_objs + glows, 2.2)
say('The top of the disk appears as an arch over the shadow: light from the far side of the disk is bent over the top of the hole to reach you. A fainter echo, from underneath, hugs the bottom.')
s.wait(1.2)
say('One side is far brighter. Gas races around at a large fraction of the speed of light, and light from gas moving toward you is boosted and turned bluer; from the other side it is dimmed and reddened.')
s.wait(2.0)

# ======================================================================================================================
# 5. Time slows down
# ======================================================================================================================
s.chapter('Time near a black hole', clear=True)
backdrop()
say('Gravity does something stranger than bending light: it slows time. Here are identical clocks at different distances from a black hole.')
bhx, bhy = 150, 330
bh_halo = s.glow(bhx, bhy, 150, '#ff6d00', 0.45, z=0, show=False)
bh = s.circle(bhx, bhy, 62, fill='#000000', stroke='#ff8f00', width=3, z=3, show=False)
bh_ring = s.circle(bhx, bhy, 62 * 1.5, fill=None, stroke='#ffe0b2', width=1.2, opacity=0.35, z=2, show=False)
with s.together():
    bh_halo.fade_in(0.8); bh.pop(0.8); bh_ring.fade_in(0.8)
fade_f = s.math(r'\frac{d\tau}{dt} = \sqrt{1 - \frac{r_s}{r}}', W / 2 + 90, 70, 46, show=False)
fade_f.write(1.2)
clocks = [(1.02, '1.02 r_s'), (1.1, '1.1 r_s'), (1.5, '1.5 r_s'), (3.0, '3 r_s'), (10.0, '10 r_s'), (None, 'far away')]
R = 50
hands, labels, faces = [], [], []
for i, (rr, name) in enumerate(clocks):
    x = 330 + i * 165
    rate = 1.0 if rr is None else math.sqrt(1 - 1.0 / rr)
    tint = heat(0.1 + 0.95 * rate)
    halo = s.glow(x, bhy, R * 1.9, tint, 0.38, z=1, show=False)
    face = s.circle(x, bhy, R, fill='#0b0f1a', stroke=tint, width=3, z=3, show=False)
    ticks = [s.line(x + (R - 9) * math.sin(math.radians(30 * q)), bhy - (R - 9) * math.cos(math.radians(30 * q)),
                    x + (R - 3) * math.sin(math.radians(30 * q)), bhy - (R - 3) * math.cos(math.radians(30 * q)),
                    stroke=tint, width=2, z=4, show=False) for q in range(12)]
    a_, b_ = 0.28 * R, 0.44 * R
    hand = s.polygon([(x, bhy - R * 0.85), (x + 3.5, bhy), (x + 3.5, bhy + a_), (x, bhy + b_), (x - 3.5, bhy + a_), (x - 3.5, bhy)],
                     fill='#ffffff', stroke=None, z=5, show=False)
    pct = s.label('ticks %d%%' % round(100 * rate), x, bhy + R + 34, size=22, color=tint, show=False)
    nm = s.label(name, x, bhy - R - 32, size=22, color='#cfd8dc', show=False)
    fade_in([halo, face, hand, pct, nm] + ticks, 0.6)
    hands.append((hand, rate))
s.wait(0.4)
say('Run them all for the same stretch of time. The clock far away ticks normally. The nearer a clock is to the hole, the slower it runs.')
with s.together():
    for hand, rate in hands:
        hand.rotate(360 * 4 * rate, 8.0, 'linear')
s.wait(0.4)
say('Seen from far away, a clock falling in slows down, turns redder and dimmer, and appears to freeze at the horizon. The falling clock itself notices nothing unusual: it simply crosses.')
s.wait(1.4)

# ======================================================================================================================
# 6. Inside: there is no way back
# ======================================================================================================================
s.chapter('Inside the horizon', clear=True)
backdrop()
say('What happens inside? Draw space across and time upward. At every point, a light cone shows where light can go, and so where anything can go.')
PX0, PY0 = 560, 560                                   # r = 0 at the left; the bottom of the picture


def geo(r0=2.1):
    """a free fall from rest at r0 (units of r_s), in coordinates (r, t'): t' = v - r, v the infalling light time"""
    out, r, v = [], r0, 0.0
    t0p = None
    while r > 0.02:
        sq = math.sqrt(1.0 / r)
        v += 1.0 / (sq * (1 + sq)) * 0.004                # dv = (dv/dr) dr with dr = -0.004 and dv/dr = -1/(s(1+s))
        r -= 0.004
        tp = v - r
        if t0p is None:
            t0p = tp
        out.append((r, tp - t0p))
    return out


fall = geo()
tmax = fall[-1][1]
SCL = min(150.0, 320.0 / max(tmax, 1e-6))             # pixels per r_s (the same on both axes, so light cones keep their real shape)
R0 = 2.1
hor_line = s.line(PX0 + SCL, PY0 + 6, PX0 + SCL, 150, stroke='#ff8f00', width=3, z=3, show=False)
hor_glow = s.glow(PX0 + SCL, 360, 250, '#ff6d00', 0.20, z=0, show=False)
zig = [(PX0 + 7 * math.sin(k * 0.9), PY0 - k * 5.4) for k in range(76)]
sing = s.polyline(zig, stroke='#ff1744', width=4, z=3, show=False)
sing_g = s.glow(PX0, 360, 220, '#ff1744', 0.20, z=0, show=False)
lh = s.label('event horizon', PX0 + SCL + 12, 132, size=24, color='#ffb74d', align='left', show=False)
ls = s.label('singularity  r = 0', PX0 - 12, 132, size=24, color='#ff5252', align='right', show=False)
axis_t = s.arrow(PX0 - 150, PY0, PX0 - 150, 200, stroke='#90a4ae', width=2, show=False)
lt = s.label('time', PX0 - 150, 180, size=22, color='#90a4ae', show=False)
axis_r = s.arrow(PX0 - 150, PY0, PX0 + 3.0 * SCL, PY0, stroke='#90a4ae', width=2, show=False)
lr = s.label('distance from the hole', PX0 + 1.2 * SCL, PY0 + 28, size=22, color='#90a4ae', show=False)
fade_in([hor_line, hor_glow, sing, sing_g, lh, ls, lt, axis_t, axis_r, lr], 0.9)

cones = []
for r_c in (2.1, 1.55, 1.1, 0.8, 0.5, 0.22):
    idx = min(range(len(fall)), key=lambda q: abs(fall[q][0] - r_c))
    rr, tt = fall[idx]
    ax, ay = PX0 + rr * SCL, PY0 - 28 - tt * SCL
    vout = (rr - 1.0) / (rr + 1.0)                    # outgoing light:  dr/dt' = (r - r_s)/(r + r_s);  ingoing: dr/dt' = -1
    n_in = (-0.7071, -0.7071)
    n_out = (vout, -1.0)
    ln = math.hypot(*n_out)
    n_out = (n_out[0] / ln, n_out[1] / ln)
    L = 72.0
    tri = [(ax, ay), (ax + L * n_in[0], ay + L * n_in[1]), (ax + L * n_out[0], ay + L * n_out[1])]
    gl_ = s.glow(ax + 0.35 * L * (n_in[0] + n_out[0]), ay + 0.35 * L * (n_in[1] + n_out[1]), 58, '#ffd54f', 0.30, z=2, show=False)
    cone = s.polygon(tri, fill='#ffd54f', stroke='#ffe082', width=2, fill_opacity=0.32, z=4, show=False)
    cones.append((gl_, cone))
with s.together():
    for gl_, cone in cones[:2]:
        gl_.fade_in(0.7); cone.fade_in(0.7)
say('Far from the hole the cone points straight up in time, with room to go either way. That is normal life: you can move toward the hole or away from it.')
with s.together():
    for gl_, cone in cones[2:]:
        gl_.fade_in(1.2); cone.fade_in(1.2)
say('Nearer the hole the cones tip toward it. At the horizon the outer edge of the cone points straight up: even light aimed outward can only hover.')
say('Inside, every cone has tipped over completely: every path into the future, for light, for a rocket, for anything, leads toward the centre.')
path = [(PX0 + r * SCL, PY0 - 28 - t * SCL) for r, t in fall[::5]]
walker = s.polyline(path, stroke='#80d8ff', width=3.4, z=6, show=False)
walker_g = s.polyline(path, stroke='#80d8ff', width=10, opacity=0.14, z=5, show=False)
with s.together():
    walker.create(4.0)
    walker_g.create(4.0)
say('Here is the path of someone falling in. Nothing special happens as they cross the horizon, but afterward reaching the centre is as unavoidable as tomorrow. It takes only a finite time on their own watch.')
s.wait(1.2)

# ======================================================================================================================
# 7. The singularity
# ======================================================================================================================
s.chapter('The singularity', clear=True)
backdrop()
say('At the centre the equations of general relativity give a singularity. Here is the curvature of space as you approach r = 0.')
kf = s.math(r'K = \frac{12\, r_s^{2}}{r^{6}}', W / 2, 78, 54, color='#ff8a80', show=False)
kf.write(1.3)
GX0, GX1, GY0, GY1 = 220, 1100, 545, 190
axx = s.arrow(GX0 - 20, GY0, GX1 + 20, GY0, stroke='#90a4ae', width=2, show=False)
axy = s.arrow(GX0, GY0 + 20, GX0, GY1 - 40, stroke='#90a4ae', width=2, show=False)
lx_ = s.label('distance from the centre  r / r_s  (log scale)', (GX0 + GX1) / 2, GY0 + 28, size=22, color='#90a4ae', show=False)
ly_ = s.label('curvature  K  (log scale)', GX0 + 16, GY1 - 52, size=22, color='#90a4ae', align='left', show=False)
fade_in([axx, axy, lx_, ly_], 0.7)
pts = []
n = 160
for q in range(n + 1):
    t = q / float(n)
    r = 10 ** (1 - 2.4 * t)                          # from 10 r_s inward to 0.04 r_s, drawn from right to left
    logk = math.log10(12.0) - 6 * math.log10(r)
    x = GX1 - (GX1 - GX0) * t
    y = GY0 - (logk + 5.0) / 15.0 * (GY0 - GY1)
    pts.append((x, y))
curve = s.polyline(pts, stroke='#ff5252', width=4, z=3, show=False)
curve_g = s.polyline(pts, stroke='#ff5252', width=13, opacity=0.14, z=2, show=False)
tipg = s.glow(pts[-1][0], pts[-1][1], 70, '#ff1744', 0.7, z=4, show=False)
with s.together():
    curve.create(3.5)
    curve_g.create(3.5)
say('It does not level off. Halve the distance and the curvature grows sixty-four times. At r = 0 it is infinite.')
tipg.fade_in(0.6)
inf = s.math(r'K \to \infty', pts[-1][0] - 105, pts[-1][1], 44, color='#ff8a80', show=False)
inf.write(1.0)
s.wait(1.0)
say('An infinite value does not mean something infinite exists. It means the theory has stopped working. To say what really happens at the centre we need a theory of quantum gravity, and nobody has one yet.')
s.wait(1.4)

# ======================================================================================================================
s.chapter('Recap', clear=True)
backdrop()
rec = s.math(r'r_s = \frac{2GM}{c^{2}}', W / 2, 190, 72, color='#ffcc80', show=False)
rec.write(1.4)
halo_r = s.glow(W / 2, 430, 150, '#ff9100', 0.45, z=0, show=False)
disc_r = s.circle(W / 2, 430, 56, fill='#000000', stroke='#ff8f00', width=3, z=3, show=False)
with s.together():
    halo_r.fade_in(1.0); disc_r.pop(1.0)
say('Squeeze any mass inside its Schwarzschild radius and you get a black hole: a horizon that light cannot leave, bent starlight, slowed time, and at the centre, a singularity where our best theory runs out.')
s.wait(2.5)
s.clear_stage()
s.type()
s.squiggle(lines=0, cols=(7, 11), severity=1, message="ZeroDivisionError: cannot divide by zero!")
