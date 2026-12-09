# 3D linear algebra and maps (Basix 3.46.0)
s = A.Scene(text='', name='3d.py', size=(1280, 720), line_numbers=False)

s.transform3d(((1, 0.5, 0), (0, 1, 0.5), (0.3, 0, 1.2)))   # matrix acting on space
s.span3d([(1, 0, 0), (0, 1, 0)])                              # a plane through the origin
s.span3d([(1, 2, 0), (0, 1, 1), (1, 0, 1)])                   # all of space
s.warp3d('x + 0.5*sin(y), y + 0.5*sin(z), z + 0.5*sin(x)')    # non-linear map
