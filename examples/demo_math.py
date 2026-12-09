# Mathematics: typeset formulas, equation steps that morph, derivations
s = A.Scene(text='', name='math.py', size=(1280, 720), line_numbers=False)
s.chapter('Solve an equation')
f = s.math(r'2x + 3 = 11', size=64, y=300)
s.math(r'2\hat{i} + \hat{j} + 7\hat{k}', y=600).fade_out(4)
f.write(1.0); s.wait(0.6)
f = f.to(r'2x = 11 - 3', 1.0); s.wait(0.4)
f = f.to(r'2x = 8', 0.9); s.wait(0.4)
f = f.to(r'x = \frac{8}{2}', 1.0); s.wait(0.4)
f = f.to(r'x = 4', 0.9)
bx = f.box_around(color='green'); s.wait(1.0)
with s.together():
    bx.fade_out(0.4); f.fade_out(0.5)
s.chapter('Quadratic formula')
q = s.math(r'ax^2 + bx + c = 0', y=200, size=52); q.write(1.0); s.wait(0.5)
q = q.to(r'x = \frac{-b \pm \sqrt{b^2 - 4ac}}{2a}', 1.4, y=330)
bx = q.box_around('±', color='yellow'); s.wait(1.2)
with s.together():
    bx.fade_out(0.4); q.fade_out(0.5)
s.chapter('Binomial theorem')
s.derive([r'(a+b)^2', r'= (a+b)(a+b)', r'= a^2 + 2ab + b^2', r'= \sum_{k=0}^{2} \binom{2}{k} a^k b^{2-k}'],
         notes=['write it twice', 'expand', 'binomial theorem'], size=44, hold=0.5)
s.wait(0.8)
s.play()
