# 3D surface that you can rotate:   :anim demo_graph3d.py
s = A.Scene(text=' ', name='graph3d.txt', size=(1280, 720), fps=30, font_size=28, tail=1.0)
s.title('A surface in 3D', 1.4)
a = s.axes3d(x_range=(-10, 10), y_range=(-10, 10), z_range=(-10, 10), size=240, azim=-55, elev=26)
a.create(1.0)
f_xy = "sin(sqrt(sin(x**2)+cos(y**2)))**3"
sf = a.surface(f_xy, colors=('red', 'green', 'blue'), n=76)          # shaded, lit, coloured by height (shaded=False for a wireframe)
sf.create(2.0)
s.caption(f"z = {f_xy.replace('**', '^')}", hold=1.0)
a.rotate(180, dur=4)
p = a.point(0, 0, 1, color='blue')

p.fade_in(0.3)
c = a.curve('2*cos(t)', '2*sin(t)', '0.9*sin(3*t)', (0, 6.2832), color='purple')
c.create(1.5)
a.rotate_to(azim=-55, elev=60, dur=2.5)
s.wait(0.5)
s.camera(zoom=6, dur=1)
