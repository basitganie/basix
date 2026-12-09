# Orbits and Kepler's laws - a physics lesson written with the Basix animation engine.
# Play:  :anim   (in the editor)   or   basix --anim explain_orbits.py   |  export:  basix --anim explain_orbits.py --export orbits.mp4
# Set VOICE = True to have it spoken instead of silent subtitles.
import math

VOICE = False
W, H = 1280, 720
CX, CY = 640, 330                      # the stage centre (the sun sits here in part 1)

s = A.Scene(text='', name='orbits.py', size=(W, H), line_numbers=False)


def say(text):
    if VOICE:
        s.narrate(text)
    else:
        s.say(text, hold=round(max(1.6, 0.046 * len(text) + 0.6), 1))


def sun(x, y, r=22):
    glow = s.circle(x, y, r + 12, fill='#ffb300', fill_opacity=0.18, stroke=None, show=False)
    body = s.circle(x, y, r, fill='#ffca28', stroke='#ff8f00', width=3, show=False)
    return glow, body


# ----------------------------------------------------------------------------------------------------------------------
s.title('Why do planets orbit?', 2.2)

# ======================================================================================================================
# 1. Gravity bends a straight path
# ======================================================================================================================
s.chapter('Gravity bends the path', clear=True)
say('Gravity pulls every planet toward the Sun. A planet that was not moving sideways would simply fall in.')
g1, sun1 = sun(CX, CY)
planet = s.dot(CX + 150, CY, r=9, fill='#4fc3f7', show=False)
with s.together():
    g1.fade_in(0.6); sun1.pop(0.6)
    planet.pop(0.6)
lab_sun = s.label('Sun', CX, CY + 46, size=22, color='#ffca28', show=False)
lab_sun.fade_in(0.4)

g_arrow = s.arrow(CX + 150, CY, CX + 150 - 70, CY, stroke='#ef5350', width=4, show=False)
g_lab = s.label('gravity', CX + 112, CY - 28, size=22, color='#ef5350', show=False)
v_arrow = s.arrow(CX + 150, CY, CX + 150, CY - 95, stroke='#ffee58', width=4, show=False)
v_lab = s.label('sideways speed v', CX + 255, CY - 70, size=22, color='#ffee58', show=False)
g_arrow.create(0.7); g_lab.fade_in(0.4)
say('But the planet is also moving sideways. Gravity keeps turning that motion toward the Sun, a little at every instant.')
v_arrow.create(0.7); v_lab.fade_in(0.4)
s.wait(0.8)


def simulate(v0, r0=1.0, dt=0.003, T=14.0, ds=0.06):
    """leapfrog integration of a planet that starts at (r0, 0) moving up with speed v0 (GM = 1);
    returns points about ds apart along the path, until it has gone once around (or leaves the screen)"""
    x, y, vx, vy = r0, 0.0, 0.0, v0
    out, t, run, angle = [(x, y)], 0.0, 0.0, 0.0
    ax, ay = -x / (x * x + y * y) ** 1.5, -y / (x * x + y * y) ** 1.5
    px, py, pa = x, y, 0.0
    while t < T:
        vx += 0.5 * dt * ax; vy += 0.5 * dt * ay
        x += dt * vx; y += dt * vy
        r3 = (x * x + y * y) ** 1.5
        ax, ay = -x / r3, -y / r3
        vx += 0.5 * dt * ax; vy += 0.5 * dt * ay
        t += dt
        run += math.hypot(x - px, y - py)
        px, py = x, y
        a = math.atan2(y, x)
        d = a - pa
        d -= 2 * math.pi * round(d / (2 * math.pi))
        angle += d
        pa = a
        if run >= ds:
            run = 0.0
            out.append((x, y))
            if abs(x) > 4.1 or abs(y) > 2.1 or angle > 2 * math.pi * 1.02:   # left the screen / one full turn
                break
    return out


SC = 150.0                                                      # pixels per unit (r0 = 150 px)


def fly(path, color, n_dots=70):
    """move the planet along a simulated path and leave a trail of dots"""
    stride = max(1, len(path) // n_dots)
    step_dur = min(0.05, 3.4 / max(len(path), 1))
    for i in range(1, len(path)):
        px, py = CX + SC * path[i][0], CY - SC * path[i][1]
        if not (20 < px < W - 20 and 20 < py < 600):
            break
        with s.together():
            planet.move_to(px, py, step_dur, 'linear')
            if i % stride == 0:
                d = s.dot(px, py, r=3.5, fill=color, show=False)
                d.fade_in(step_dur)


# remove the helper arrows before flying
with s.together():
    g_arrow.fade_out(0.4); g_lab.fade_out(0.4); v_arrow.fade_out(0.4); v_lab.fade_out(0.4)

runs = [
    (0.55, '#ef5350', 'Too slow: the planet falls toward the Sun and swings around it.'),
    (1.00, '#66bb6a', 'Exactly the right speed: gravity bends the path into a perfect circle.'),
    (1.22, '#4fc3f7', 'A little faster: the path stretches into an ellipse.'),
    (1.50, '#ffa726', 'Too fast: gravity cannot hold it. The planet escapes and never returns.'),
]
speed_lab = s.label('', CX, 52, size=30, color='white', show=False)
speed_lab.fade_in(0.2)
for v0, col, text in runs:
    planet.move_to(CX + SC, CY, 0.4)
    speed_lab.set_text('v = %.2f' % v0)
    say(text)
    fly(simulate(v0), col)
    s.wait(0.4)

s.wait(0.5)
say('Speed decides the orbit. The shapes in between, from circle to ellipse, are what Kepler studied.')

# ======================================================================================================================
# 2. Kepler I: ellipses with the Sun at a focus
# ======================================================================================================================
s.chapter("Kepler's first law: ellipses", clear=True)
a_px, e = 270.0, 0.6
b_px = a_px * math.sqrt(1 - e * e)
c_px = a_px * e
ECX, ECY = 640, 330
F1 = (ECX + c_px, ECY)                                           # the Sun
F2 = (ECX - c_px, ECY)                                           # the empty focus


def ell(E):
    return (ECX + a_px * math.cos(E), ECY - b_px * math.sin(E))


orbit = s.polyline([ell(2 * math.pi * k / 160) for k in range(161)], stroke='#4fc3f7', width=3, show=False)
orbit.create(1.6)
say("Kepler found that every planet's path is an ellipse, with the Sun at one of its two foci.")
g2, sun2 = sun(F1[0], F1[1], 18)
f2 = s.dot(F2[0], F2[1], r=6, fill='white', show=False)
f2l = s.label('empty focus', F2[0], F2[1] + 28, size=20, color='#b0bec5', show=False)
s.wait(0.2)
with s.together():
    g2.fade_in(0.5); sun2.pop(0.5); f2.pop(0.5); f2l.fade_in(0.5)

p = s.dot(*ell(math.radians(60)), r=9, fill='#4fc3f7', show=False)
l1 = s.line(F1[0], F1[1], *ell(math.radians(60)), stroke='#ffca28', width=3, show=False)
l2 = s.line(F2[0], F2[1], *ell(math.radians(60)), stroke='#ab47bc', width=3, show=False)
txt = s.label('', ECX, 570, size=30, color='white', show=False)
with s.together():
    p.pop(0.5); l1.create(0.6); l2.create(0.6)
say('Pick any point on the ellipse and measure its distance to each focus. Add the two distances together.')
txt.fade_in(0.3)


def dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


for deg in (60, 130, 200, 290, 20):
    q = ell(math.radians(deg))
    with s.together():
        p.move_to(q[0], q[1], 1.1)
        l1.aim(q[0], q[1], 1.1)
        l2.aim(q[0], q[1], 1.1)
    txt.set_text('%d + %d = %d' % (round(dist(F1, q)), round(dist(F2, q)), round(dist(F1, q) + dist(F2, q))))
    s.wait(0.9)
say('The sum never changes: it equals the long width of the ellipse, 2a. That is what defines an ellipse.')
m1 = s.math(r'r_1 + r_2 = 2a', ECX, 625, 44, show=False)
m1.write(1.0)
s.wait(1.2)

# ======================================================================================================================
# 3. Kepler II: equal areas in equal times
# ======================================================================================================================
s.chapter("Kepler's second law: equal areas", clear=True)
orbit = s.polyline([ell(2 * math.pi * k / 160) for k in range(161)], stroke='#4fc3f7', width=3, show=False)
g3, sun3 = sun(F1[0], F1[1], 18)
with s.together():
    orbit.fade_in(0.6); g3.fade_in(0.6); sun3.pop(0.6)
say('Now the clock. Watch the planet cover the orbit in twelve equal time intervals.')
N = 12


def kepler_E(M):
    E = M if e < 0.8 else math.pi
    for _ in range(40):
        E -= (E - e * math.sin(E) - M) / (1 - e * math.cos(E))
    return E


p = s.dot(*ell(0.0), r=9, fill='#4fc3f7', show=False)
p.pop(0.4)
say('Near the Sun the planet races along; far away it crawls. Yet the sweeping line always covers the same area.')
SUB = 6
cols = ['#ef5350', '#ffa726', '#ffee58', '#66bb6a', '#26c6da', '#5c6bc0', '#ab47bc', '#ec407a', '#ef5350', '#ffa726', '#ffee58', '#66bb6a']
areas = []
for k in range(N):
    M0, M1 = 2 * math.pi * k / N, 2 * math.pi * (k + 1) / N
    pts = [F1] + [ell(kepler_E(M0 + (M1 - M0) * j / 24.0)) for j in range(25)]
    wedge = s.polygon(pts, fill=cols[k], fill_opacity=0.45, stroke=cols[k], width=1.5, show=False)
    for j in range(1, SUB + 1):
        q = ell(kepler_E(M0 + (M1 - M0) * j / SUB))
        with s.together():
            p.move_to(q[0], q[1], 0.95 / SUB, 'linear')
            if j == SUB:
                wedge.fade_in(0.2)
    # the area is (1/2) a b (E - e sin E) differences, i.e. proportional to the time interval
s.wait(0.6)
say('Twelve slices, twelve very different shapes, and every one has exactly the same area.')
m2 = s.math(r'\text{area swept} \;\propto\; \text{time}', ECX, 600, 42, show=False)
m2.write(1.0)
s.wait(1.5)

# ======================================================================================================================
# 4. Kepler III: T^2 = a^3
# ======================================================================================================================
s.chapter("Kepler's third law: T² = a³", clear=True)
say('Bigger orbits take longer. Kepler measured the real planets: orbit size a in Earth-distances, period T in years.')
planets = [('Mercury', 0.387, 0.241), ('Venus', 0.723, 0.615), ('Earth', 1.0, 1.0), ('Mars', 1.524, 1.881),
           ('Jupiter', 5.203, 11.862), ('Saturn', 9.537, 29.457)]
X0, Y0, S = 380, 560, 120                                       # origin of the plot (bottom-left) and pixels per decade
LO = -1.5


def pos(xv, yv):
    return (X0 + (xv - LO) * S, Y0 - (yv - LO) * S)


ax_x = s.arrow(X0 - 20, Y0, X0 + 4.1 * S + 20, Y0, stroke='white', width=2, show=False)
ax_y = s.arrow(X0, Y0 + 20, X0, Y0 - 4.1 * S - 20, stroke='white', width=2, show=False)
with s.together():
    ax_x.create(0.8); ax_y.create(0.8)
xl = s.math(r'a^3', X0 + 4.1 * S + 50, Y0 + 5, 30, show=False)
yl = s.math(r'T^2', X0, Y0 - 4.1 * S - 40, 30, show=False)
with s.together():
    xl.write(0.6); yl.write(0.6)
for dec in (-1, 0, 1, 2):
    px, _ = pos(dec, LO)
    _, py = pos(LO, dec)
    tx = s.label('10^%d' % dec if dec not in (0, 1) else str(10 ** dec), px, Y0 + 24, size=16, color='#90a4ae', show=False)
    ty = s.label('10^%d' % dec if dec not in (0, 1) else str(10 ** dec), X0 - 38, py, size=16, color='#90a4ae', show=False)
    with s.together():
        tx.fade_in(0.2); ty.fade_in(0.2)
say('On this scale each planet is a dot, with its a cubed along the bottom and its T squared up the side.')
dots = []
for name, a, T in planets:
    x, y = pos(math.log10(a ** 3), math.log10(T ** 2))
    d = s.dot(x, y, r=8, fill='#4fc3f7', show=False)
    nm = s.label(name, x + 12, y + 18, size=18, color='#cfd8dc', align='left', show=False)
    with s.together():
        d.pop(0.35); nm.fade_in(0.35)
    dots.append((d, nm))
s.wait(0.5)
say('They line up perfectly on a straight diagonal. So T squared is the same as a cubed, for every planet.')
x1, y1 = pos(-1.4, -1.4)
x2, y2 = pos(2.9, 2.9)
diag = s.line(x1, y1, x2, y2, stroke='#ffee58', width=3, show=False)
diag.create(1.2)
m3 = s.math(r'T^2 = a^3', X0 + 3.1 * S, Y0 - 1.0 * S, 54, color='yellow', show=False)
m3.write(1.0)
s.wait(1.6)

# ======================================================================================================================
# 5. Why? Newton's law
# ======================================================================================================================
s.chapter("Why it works: Newton's gravity", clear=True)
say("Newton showed that one simple force explains all three of Kepler's laws.")
f = s.math(r'F = G\,\frac{M\,m}{r^{2}}', CX, 250, 80, show=False)
f.write(1.4)
say('Gravity gets weaker with the square of the distance. From that, the ellipses, the equal areas and the period law all follow.')
f2_ = s.math(r'T^{2} = \frac{4\pi^{2}}{G\,M}\;a^{3}', CX, 450, 64, color='yellow', show=False)
f2_.write(1.6)
say("The same law that makes an apple fall keeps the Moon, the planets and every satellite in orbit.")
s.wait(2.0)
s.chapter('Recap', clear=True)
say('Speed shapes the orbit. Orbits are ellipses. Equal areas in equal times. And the period squared equals the size cubed.')
