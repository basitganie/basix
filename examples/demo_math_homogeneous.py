# Homogeneous transformations, 2D (3x3) and 3D (4x4)  (Basix 3.47.0)
s = A.Scene(text='', name='homogeneous.py', size=(1280, 720), line_numbers=False)

# one raw 3x3 matrix: a translation is a matrix too
s.homogeneous(((1, 0, 2), (0, 1, 1), (0, 0, 1)))

# a pipeline: each step is animated and shown; at the end M = M3 . M2 . M1
s.homogeneous([('rotate', 45), ('translate', 2, 1), ('scale', 1.5)])

# perspective: the last row is no longer (0, 0, 1), so w != 1 and points are divided by w
s.homogeneous([('perspective', 0.15, 0.1)])

# 3D: 4x4
s.homogeneous([('rotate', 60, 'z'), ('translate', 1, 0, 1), ('perspective', 6)])
