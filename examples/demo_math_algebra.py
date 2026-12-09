# Algebra: live-parameter explorer, balance-scale solving, graphical solving, systems, sequences.

with open(__file__, 'r') as f:
    code = f.read()

s = A.Scene(text=code, name='algebra.py', size=(1280, 720), line_numbers=True)
s.chapter('Parabola explorer')
ex = s.function_explorer('a*x^2 + b*x + c', params={'a': 1, 'b': 0, 'c': 0}, y_range=(-6, 6, 2), tex=r'y = {a}x^2 + {b}x + {c}')
with s.together():
    ex.create()
    s.type();
s.camera(home=True)
ex.sweep('a', -1.5, dur=2)
ex.set(b=2, c=1, dur=1.2)
ex.mark_roots(); ex.mark_vertex()
s.wait(0.8)
s.chapter('Balance the equation', clear=True)
s.solve_linear('3x + 2 = x + 10')
s.chapter('Solve by graphing', clear=True)
s.solve_graph('x^2 - 2', 'x')
s.chapter('System of equations', clear=True)
s.system(['2x + y = 5', 'x - y = 1'])
s.chapter('Sequences', clear=True)
s.sequence('arith', first=3, step=4)
s.sequence('geo', first=2, step=3, n=6)
s.sequence('fib', n=9)
s.play()
