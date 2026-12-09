# non-linear maps

s = A.Scene(text="# non-linear maps\n", visible=False)
s.chapter('A ripple')
s.warp('x + 0.4*sin(y), y + 0.4*cos(x)**2')
s.chapter('Complex squaring')
s.warp('z^2/6')
s.chapter('Exponential')
s.warp('exp(z/3)')
s.chapter("lambdas")
