# demo_shapes.py - Manim-style shapes on the stage:  :anim demo_shapes.py
s = A.Scene(text=' ', name='shapes.txt', size=(1280, 720), theme=0, tail=1.0)
s.title('Shapes & objects', 1.6)
box = s.rect(260, 220, 200, 90, fill='blue', fill_opacity=0.25, stroke='blue', radius=14, show=False)
cir = s.circle(640, 220, 50, fill='purple', fill_opacity=0.25, stroke='purple', show=False)
tri = s.polygon([(980, 170), (1040, 270), (920, 270)], fill='orange', fill_opacity=0.25, stroke='orange', show=False)
t1 = s.label('rect', 260, 220, size=28, show=False)
t2 = s.label('circle', 640, 220, size=28, show=False)
t3 = s.label('polygon', 980, 232, size=24, show=False)
with s.together():
    box.create(1.0); cir.create(1.0); tri.create(1.0)
with s.together():
    t1.create(0.5); t2.create(0.5); t3.create(0.5)
a1 = s.arrow(360, 220, 580, 220, stroke='yellow', show=False)
a2 = s.arrow(700, 220, 910, 220, stroke='yellow', show=False)
with s.together():
    a1.create(0.6); a2.create(0.6)
s.wait(0.3)
g = s.group(box, t1)
with s.together():
    g.shift(0, 200, 0.8); tri.rotate(180, 1.2); cir.pulse(1.4, 0.8)
box.recolor(fill='green', stroke='green', dur=0.5)
t1.set_text('moved')
g.shift(500, 0, 1.0)
cir.move_to(640, 480, 0.9, 'bounce')
tri.scale_to(1.6, 0.7)
tri.flash('white')
s.wait(0.5)
with s.together():
    for o in (box, cir, tri, t1, t2, t3, a1, a2):
        o.fade_out(0.6)
