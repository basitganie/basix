#!/usr/bin/env python3
"""explain.py - turn a concept into a Basix animation script, using the tools built into anim.py.

    python explain.py "eigenvectors"                    pick a ready-made explanation  -> eigenvectors_anim.py
    python explain.py --list                            every concept that is built in
    python explain.py --outline notes.txt               your own outline -> animation (see OUTLINE below)
    python explain.py --code mycode.py                  explain a program: typed in, then traced line by line
    python explain.py "how does a hash table work" --llm      let Claude write a new script (needs ANTHROPIC_API_KEY)

Then play it:   basix --anim eigenvectors_anim.py            (or  :anim  inside the editor)
Export video:   python explain.py "eigenvectors" --export out.mp4        (needs `basix` on PATH, and ffmpeg for mp4)

Options
    -o FILE        output script (default: <concept>_anim.py)
    --voice        speak the text (s.narrate) instead of silent subtitles (s.say)
    --size 1280x720
    --anim PATH    anim.py, used to check the generated script (default: next to this file, or the current folder)
    --no-check     skip the dry run
    --model NAME   model for --llm (default: env EXPLAIN_MODEL or claude-sonnet-5-5)
    --tries N      how many times --llm may repair its own script after an error (default 3)

OUTLINE (plain text, one item per line)
    # Title of the film
    ## A chapter name                 starts a new chapter (the stage is cleared)
    some sentence                     shown as a subtitle (spoken with --voice)
    $ e^{i\\pi} + 1 = 0                a formula, typeset in the middle of the screen
    @ s.warp('z^2/6')                 a raw anim.py line, copied as it is (any s.* call, or ordinary Python)
    -- a comment: ignored
"""
import ast
import difflib
import json
import os
import re
import subprocess
import sys
import textwrap
import traceback
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))

# ----------------------------------------------------------------------------------------------------------------------
# 1. The built-in concepts.  A concept is a list of beats:
#      ('chapter', name)   ('say', text)   ('do', code)   ('math', tex)
#    `code` is plain anim.py code (it may span several lines).  `s` is the scene.
# ----------------------------------------------------------------------------------------------------------------------
C = {}


def concept(cid, title, keys, beats):
    C[cid] = dict(id=cid, title=title, keys=keys, beats=beats)


def _binary_search_beats():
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


concept('linear-transformation', 'Linear transformations', ['linear transformation', 'matrix', 'matrices', 'linear map', 'shear'], [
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
concept('determinant', 'The determinant', ['determinant', 'det', 'area scaling', 'singular'], [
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
concept('eigenvectors', 'Eigenvalues and eigenvectors', ['eigenvector', 'eigenvectors', 'eigenvalue', 'eigenvalues', 'eigen'], [
    ('chapter', 'Directions that survive'),
    ('say', 'Most vectors are knocked off their line by a matrix. Eigenvectors are the special ones that are only stretched.'),
    ('do', "s.transform(((2, 1), (1, 2)), eigen=True)"),
    ('say', 'The stretch factor along each of those lines is the eigenvalue: here 3 and 1.'),
    ('math', r'A v = \lambda v'),
    ('chapter', 'No real eigenvectors'),
    ('do', "s.transform(((0, -1), (1, 0)), eigen=True)"),
    ('say', 'A pure rotation turns every direction, so it has no real eigenvectors.'),
])
concept('span', 'Span and linear independence', ['span', 'linear independence', 'basis', 'linearly independent', 'linear combination'], [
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
concept('vectors', 'Vectors, dot product and projection', ['vector', 'vectors', 'dot product', 'projection', 'vector addition'], [
    ('chapter', 'Adding vectors'),
    ('say', 'To add vectors, place them tip to tail. The order does not matter.'),
    ('do', "s.vector_add((3, 1), (1, 2))"),
    ('chapter', 'Projection and the dot product'),
    ('say', 'The projection of u onto v is the shadow of u on the line of v. The dot product measures that shadow times the length of v.'),
    ('do', "s.projection((3, 2), (4, 1))"),
])
concept('3d-transformation', 'Matrices in 3D', ['3d', 'three dimensions', 'transform3d', 'space transformation', '3x3'], [
    ('chapter', 'A 3 by 3 matrix moves space'),
    ('say', 'In three dimensions the grid becomes planes, and the unit cube becomes a parallelepiped.'),
    ('do', "s.transform3d(((1, 0.5, 0), (0, 1, 0.5), (0.3, 0, 1.2)))"),
    ('say', 'Its volume is the determinant. The camera orbits so you can see the shape from all sides.'),
])
concept('nonlinear-maps', 'Non-linear maps', ['nonlinear', 'non-linear', 'warp', 'bend the grid', 'bend', '1/z', 'z^2', 'conformal map', 'conformal', 'complex function', 'complex map'], [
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
concept('homogeneous', 'Homogeneous coordinates', ['homogeneous', 'homogeneous coordinates', 'translation matrix', 'affine', 'perspective projection', 'perspective', 'camera projection', '4x4'], [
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
concept('complex-numbers', 'Complex numbers', ['complex', 'complex numbers', 'imaginary', 'euler formula', 'roots of unity', "euler's formula"], [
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
concept('trigonometry', 'Sine, cosine and the unit circle', ['trigonometry', 'trig', 'sine', 'cosine', 'unit circle', 'sin', 'cos'], [
    ('chapter', 'The unit circle'),
    ('say', 'Sine and cosine are the height and width of a point that travels around a circle of radius one.'),
    ('do', "s.unit_circle()"),
])
concept('fourier', 'Fourier series', ['fourier', 'fourier series', 'epicycles', 'harmonics', 'waves'], [
    ('chapter', 'Waves from circles'),
    ('say', 'Any repeating wave is a sum of simple circles spinning at multiples of one frequency.'),
    ('do', "s.fourier('square', terms=5)"),
    ('say', 'More circles give a sharper square wave.'),
    ('chapter', 'A different wave'),
    ('do', "s.fourier('sawtooth', terms=6)"),
])
concept('derivative', 'The derivative', ['derivative', 'derivatives', 'slope', 'tangent', 'differentiation', 'rate of change'], [
    ('chapter', 'Slope as a limit'),
    ('say', 'The derivative is the slope of the tangent: shrink the secant line until it touches the curve at one point.'),
    ('do', "s.derivative('x^2', x0=1)"),
    ('chapter', 'Limits'),
    ('say', 'Squeezing in from both sides shows what a function approaches even where it is undefined.'),
    ('do', "s.limit('(x^2 - 1)/(x - 1)', a=1)"),
])
concept('integral', 'The integral', ['integral', 'integrals', 'integration', 'area under curve', 'riemann'], [
    ('chapter', 'Area as a limit of sums'),
    ('say', 'Cut the area under the curve into thin rectangles. More rectangles, better answer.'),
    ('do', "s.integral('x^2', 0, 3)"),
    ('chapter', 'Between two curves'),
    ('do', "s.area_between('x^2', 'x + 2')"),
    ('say', 'The area between two curves is the integral of their difference.'),
])
concept('taylor', 'Taylor series', ['taylor', 'taylor series', 'maclaurin', 'polynomial approximation', 'power series'], [
    ('chapter', 'Polynomials that hug a curve'),
    ('say', 'Every extra term makes the polynomial match the function over a wider stretch.'),
    ('do', "s.taylor('sin')"),
    ('chapter', 'The exponential'),
    ('do', "s.taylor('exp', degrees=(1, 2, 3, 4, 5))"),
])
concept('newton', "Newton's method and bisection", ['newton', "newton's method", 'root finding', 'bisection', 'find roots', 'square root'], [
    ('chapter', 'Slide down the tangent'),
    ('say', 'Start with a guess, follow the tangent to the x axis, and repeat. The guesses close in on the root very fast.'),
    ('do', "s.newton('x^2 - 2', 2)"),
    ('chapter', 'Bisection'),
    ('say', 'Slower but safer: if the function changes sign on an interval, a root is inside. Halve the interval again and again.'),
    ('do', "s.bisection('x^2 - 2', 1, 2)"),
])
concept('gradient-descent', 'Gradient descent', ['gradient descent', 'optimization', 'optimisation', 'minimize', 'machine learning', 'learning rate'], [
    ('chapter', 'Rolling downhill'),
    ('say', 'To find a minimum, step opposite to the slope. The learning rate sets the step size.'),
    ('do', "s.gradient_descent('x^2 + 2*sin(2*x)', 3, lr=0.1)"),
])
concept('differential-equations', 'Differential equations', ['differential equation', 'ode', 'euler method', "euler's method", 'slope field', 'differential equations'], [
    ('chapter', 'Slope fields'),
    ('say', 'A differential equation gives a slope at every point. Solutions are curves that follow those slopes.'),
    ('do', "s.slope_field('x - y')"),
    ('chapter', "Euler's method"),
    ('say', 'To compute a solution, take small straight steps along the slope. Smaller steps get closer to the true curve.'),
    ('do', "s.euler_ode('x - y', 0, 1, h=0.4)"),
])
concept('vector-fields', 'Vector fields', ['vector field', 'vector fields', 'flow', 'curl', 'divergence', 'swirl'], [
    ('chapter', 'A vector at every point'),
    ('say', 'A vector field attaches an arrow to every point. Particles dropped in it are carried along the arrows.'),
    ('do', "s.vector_field('-y', 'x')"),
])
concept('probability', 'Probability and statistics', ['probability', 'statistics', 'normal distribution', 'bell curve', 'binomial', 'bayes', 'central limit theorem', 'law of large numbers'], [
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
concept('pythagoras', 'The Pythagorean theorem', ['pythagoras', 'pythagorean', 'right triangle', 'hypotenuse'], [
    ('chapter', 'Rearranging squares'),
    ('say', 'Four copies of a right triangle fit in a big square in two ways. What is left over shows that a squared plus b squared equals c squared.'),
    ('do', "s.pythagoras(3, 4)"),
])
concept('algebra', 'Solving equations', ['algebra', 'solve', 'equation', 'equations', 'linear equation', 'system of equations', 'simultaneous'], [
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
concept('arithmetic', 'Arithmetic by hand', ['arithmetic', 'multiplication', 'division', 'long division', 'fractions', 'place value'], [
    ('chapter', 'Multiplication as area'),
    ('say', 'Split each number by place value and the product becomes the area of four rectangles.'),
    ('do', "s.area_model(23, 14)"),
    ('chapter', 'Long division'),
    ('do', "s.long_division(7258, 6)"),
    ('say', 'Long division is the same step repeated digit by digit: divide, multiply, subtract, bring down.'),
])
concept('sequences', 'Sequences and sums', ['sequence', 'sequences', 'series', 'arithmetic sequence', 'geometric sequence', 'fibonacci', 'summation', 'sigma'], [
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
concept('sorting', 'Sorting algorithms', ['sort', 'sorting', 'bubble sort', 'quick sort', 'quicksort', 'merge sort', 'sorting algorithm'], [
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
concept('binary-search', 'Binary search', ['binary search', 'search', 'logarithm', 'divide and conquer'], _binary_search_beats())
concept('recursion', 'Recursion', ['recursion', 'recursive', 'fibonacci recursion', 'call stack', 'call tree'], [
    ('chapter', 'A function that calls itself'),
    ('say', 'Fibonacci is defined by itself: each number is the sum of the two before. Every call spawns two smaller calls.'),
    ('do', "def fib(n):\n    return n if n < 2 else fib(n - 1) + fib(n - 2)\n\ns.call_tree(fib, 5)"),
    ('say', 'Notice how the same small calls repeat again and again. That waste is why recursion can be slow.'),
])
concept('complexity', 'Big-O and time complexity', ['complexity', 'big o', 'big-o', 'time complexity', 'running time', 'growth rate'], [
    ('chapter', 'Measuring growth'),
    ('say', 'We time real code on bigger and bigger inputs and see how the running time grows.'),
    ('do', "def bubble(a):\n    a = list(a)\n    for i in range(len(a)):\n        for j in range(len(a) - 1 - i):\n            if a[j] > a[j + 1]:\n                a[j], a[j + 1] = a[j + 1], a[j]\n    return a\n\ns.complexity({'bubble sort': bubble, 'built-in sorted': sorted})"),
    ('say', 'Bubble sort curves upward like n squared; the built-in sort grows like n log n.'),
])
concept('stack-queue', 'Stacks and queues', ['stack', 'queue', 'stacks', 'queues', 'lifo', 'fifo', 'data structure'], [
    ('chapter', 'Stack: last in, first out'),
    ('do', "st = s.stack(400, 560)\nst.appear()\nfor v in (1, 2, 3):\n    st.push(v)"),
    ('say', 'A stack is like a pile of plates: you add and remove at the top.'),
    ('do', "st.pop()\nst.pop()"),
    ('chapter', 'Queue: first in, first out'),
    ('do', "q = s.queue(840, 360)\nq.appear()\nfor v in (1, 2, 3):\n    q.enqueue(v)"),
    ('say', 'A queue is a line at a shop: the first to arrive is served first.'),
    ('do', "q.dequeue()\nq.dequeue()"),
])
concept('linked-list', 'Linked lists', ['linked list', 'linked lists', 'pointer', 'pointers'], [
    ('chapter', 'Nodes that point to the next'),
    ('do', "ll = s.linked_list([3, 7, 9], 420, 360)\nll.appear()"),
    ('say', 'Each node stores a value and a pointer to the next node.'),
    ('do', "ll.append(12)\nll.insert(1, 5)"),
    ('say', 'Inserting only rewires two pointers; nothing has to shift.'),
    ('do', "ll.remove(2)"),
])
concept('binary-search-tree', 'Binary search trees', ['bst', 'binary search tree', 'tree', 'binary tree'], [
    ('chapter', 'Smaller left, bigger right'),
    ('do', "t = s.bst()\nfor v in (8, 3, 10, 1, 6, 14, 4):\n    t.insert(v)"),
    ('say', 'Every value goes left if it is smaller and right if it is bigger, so searching halves the candidates each step.'),
    ('do', "t.find(6)"),
    ('do', "t.traverse('inorder')"),
    ('say', 'Visiting left, node, right in order lists the values sorted.'),
])
concept('functions', 'Transforming functions', ['function', 'functions', 'parabola', 'quadratic', 'graph transformation', 'parameters'], [
    ('chapter', 'What do the parameters do?'),
    ('say', 'Change a, b and c and watch the parabola move.'),
    ('do', "s.function_explorer('a*x^2 + b*x + c', params={'a': 1, 'b': 0, 'c': 0}, tex=r'y = {a}x^2 + {b}x + {c}')"),
])


# ----------------------------------------------------------------------------------------------------------------------
# 2. Turning beats into a script
# ----------------------------------------------------------------------------------------------------------------------
def slug(text):
    t = re.sub(r'[^a-z0-9]+', '-', text.lower()).strip('-')
    return (t or 'concept')[:48]


def hold_for(text):
    return round(max(1.8, 0.058 * len(text) + 0.6), 1)


def emit_script(title, beats, size=(1280, 720), voice=False, note='', header=True):
    W, H = size
    out = ['# %s' % title, '# generated by explain.py%s' % ((' - ' + note) if note else ''),
           '# play:  basix --anim <this file>   (or :anim in the editor)']
    if header:
        out += ["s = A.Scene(text='', name=%r, size=(%d, %d), line_numbers=False)" % (slug(title) + '.py', W, H),
                's.title(%r, 2.0)' % title]
    for kind, val in beats:
        if kind == 'chapter':
            out.append('s.chapter(%r, clear=True)' % val)
        elif kind == 'say':
            out.append(('s.narrate(%r)' % val) if voice else ('s.say(%r, hold=%s)' % (val, hold_for(val))))
        elif kind == 'math':
            out.append('_m = s.math(%r, %d, %d, 54, show=False)' % (val, W // 2, H // 2 - 20))
            out.append('_m.write(1.2)')
            out.append('s.wait(1.5)')
            out.append('_m.fade_out(0.4)')
        elif kind == 'do':
            out.extend(val.split('\n'))
        elif kind == 'raw':
            out.append(val)
    out.append("s.chapter('Recap', clear=True)")
    out.append('s.say(%r, hold=2.5)' % ('That was: ' + title + '.'))
    return '\n'.join(out) + '\n'


def parse_outline(text):
    beats, title = [], 'Explanation'
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith('--'):
            continue
        if line.startswith('## '):
            beats.append(('chapter', line[3:].strip()))
        elif line.startswith('# '):
            title = line[2:].strip()
        elif line.startswith('$'):
            beats.append(('math', line[1:].strip()))
        elif line.startswith('@'):
            beats.append(('raw', line[1:].strip()))
        else:
            beats.append(('say', line))
    return title, beats


def code_beats(path, call=None):
    code = open(path, encoding='utf-8').read()
    name = os.path.basename(path)
    return name, [('raw', 'code = %r' % code),
                  ('raw', 's = A.Scene(text=code, name=%r, size=(1280, 720), font_size=24)' % name),
                  ('raw', "s.type(cps=45)"),
                  ('say', 'Here is the program. Now we run it and follow every line.'),
                  ('raw', ("s.trace(call=%r)" % call) if call else 's.trace()')]


# ----------------------------------------------------------------------------------------------------------------------
# 3. Picking a concept
# ----------------------------------------------------------------------------------------------------------------------
def _stem(text):
    return ' '.join(re.sub(r"(?<=[a-z0-9])s$", '', w) for w in re.findall(r"[a-z0-9^/+\-]+", text.lower()))


def match(query, n=3):
    q = ' ' + _stem(query) + ' '
    toks = set(q.split())
    scored = []
    for cid, c in C.items():
        sc = 0.0
        for k in c['keys'] + [c['title'].lower(), cid.replace('-', ' ')]:
            ks = _stem(k)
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


# ----------------------------------------------------------------------------------------------------------------------
# 4. Checking a script (dry run with a stand-in for the window)
# ----------------------------------------------------------------------------------------------------------------------
def find_anim(explicit=None):
    for p in ([explicit] if explicit else []) + [os.path.join(HERE, 'anim.py'), os.path.join(os.getcwd(), 'anim.py')]:
        if p and os.path.isfile(p):
            return p
    return None


def _dry_main(script_path, anim_path):
    import importlib.util
    import types

    class _B(types.ModuleType):
        def __getattr__(self, n):
            if n.startswith('__'):
                raise AttributeError(n)
            return lambda *a, **k: None
    sys.modules['basix'] = _B('basix')
    spec = importlib.util.spec_from_file_location('anim_dry', anim_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    src = open(script_path, encoding='utf-8').read()
    g = {'A': mod, 'basix': sys.modules['basix'], '__name__': '__dry__'}
    exec(compile(src, script_path, 'exec'), g)
    s = g.get('s')
    print('OK objects=%s' % (len(getattr(s, 'objs', [])) if s is not None else '?'))


def dry_run(script_text, anim_path, timeout=120):
    """(ok, message).  Runs the script in a child process so an infinite loop cannot hang us."""
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, 'script.py')
        open(p, 'w', encoding='utf-8').write(script_text)
        try:
            r = subprocess.run([sys.executable, os.path.abspath(__file__), '--_dry', p, anim_path], capture_output=True,
                               text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            return False, 'the script ran for more than %d s in the dry run (an endless loop?)' % timeout
        if r.returncode == 0 and 'OK' in r.stdout:
            return True, r.stdout.strip().splitlines()[-1]
        err = (r.stderr or r.stdout).strip().splitlines()
        return False, '\n'.join(err[-14:])


# ----------------------------------------------------------------------------------------------------------------------
# 5. Optional: let Claude write a new script
# ----------------------------------------------------------------------------------------------------------------------
RULES = r'''
You write Python scripts for the Basix animation engine (anim.py, a Manim-like library). A script starts with the scene:

    s = A.Scene(text='', name='x.py', size=(1280, 720), line_numbers=False)     # A is predefined; never import anything for it

Rules
- Everything runs on one timeline: each call starts when the previous one ends; `with s.together():` starts several at once.
- Use s.title('Name', 2.0), s.chapter('Name', clear=True), s.say('subtitle', hold=2.5) (or s.narrate(text)), s.wait(sec).
- Positions are pixels on a 1280x720 canvas; (x, y) is the centre, y grows DOWNWARD.
- Shapes: s.rect(x,y,w,h,fill=,stroke=,radius=,show=False), s.circle(x,y,r,...), s.line(x1,y1,x2,y2,...), s.arrow(...), s.polygon(points,...),
  s.polyline(points,...), s.label('text', x, y, size=28, color='white'), s.math(r'\frac{a}{b}', x, y, size=40, show=False) (a Formula: .write(dur)).
  Create hidden with show=False, then .create() / .fade_in() / .pop() / .write().
- Object actions: create uncreate fade_in fade_out pop shift(dx,dy,dur) move_to(x,y,dur) scale_to rotate recolor(fill=,stroke=) set_text pulse flash.
- Colours: names ('white','yellow','red','green','blue','cyan','orange') or '#rrggbb'.
- Data structures: a = s.array(values, x, y, cell=64); a.appear(); a.pointer('i', idx, 'cyan', side='below'); a.mark(i,'yellow'); a.swap(i,j); a.set(i,v);
  s.stack(x,y) .push(v)/.pop(); s.queue(x,y) .enqueue(v)/.dequeue(); s.linked_list(vals,x,y); s.bst() .insert(v)/.find(v)/.traverse().
- Plots: ax = s.axes(x_range=(-5,5,1), y_range=(-3,3,1)) and ready-made lessons below. Prefer the ready-made lessons when one fits.
- Before a new scene call s.clear_stage() (the ready-made lessons do it themselves) so old objects do not pile up.
- Never read files or the network, never use input(). Keep the whole film under about 90 seconds.
- Reply with ONE python code block and nothing else.
'''


def api_cheatsheet(anim_path):
    """one line per Scene method: its signature and the first line of its docstring"""
    code = ('import sys,types,inspect,importlib.util\n'
            'class B(types.ModuleType):\n'
            '    def __getattr__(s,n):\n'
            '        if n.startswith("__"): raise AttributeError(n)\n'
            '        return lambda *a,**k: None\n'
            'sys.modules["basix"]=B("basix")\n'
            'sp=importlib.util.spec_from_file_location("a",sys.argv[1]); m=importlib.util.module_from_spec(sp); sp.loader.exec_module(m)\n'
            'skip=set("add_watermark clear_output show_diagnostics describe diff export extend git_diff load output paint replace run show type edit insert delete squiggle uncolor unfocus focus camera callout highlight tag tagged tagging tags untag clear_tag voice color group hide".split())\n'
            'for n in sorted(dir(m.Scene)):\n'
            '    if n.startswith("_") or n in skip: continue\n'
            '    f=getattr(m.Scene,n)\n'
            '    try: g=str(inspect.signature(f)).replace("(self, ","(").replace("(self)","()")\n'
            '    except Exception: g="()"\n'
            '    d=(inspect.getdoc(f) or "").split("\\n")[0][:140]\n'
            '    print("s."+n+g[:170]+("   # "+d if d else ""))\n')
    try:
        r = subprocess.run([sys.executable, '-c', code, anim_path], capture_output=True, text=True, timeout=60)
        return r.stdout
    except Exception:
        return ''


def ask_claude(system, messages, model, key):
    body = json.dumps({'model': model, 'max_tokens': 8000, 'system': system, 'messages': messages}).encode()
    req = urllib.request.Request('https://api.anthropic.com/v1/messages', data=body, method='POST',
                                 headers={'x-api-key': key, 'anthropic-version': '2023-06-01', 'content-type': 'application/json'})
    with urllib.request.urlopen(req, timeout=180) as r:
        data = json.loads(r.read().decode())
    return ''.join(b.get('text', '') for b in data.get('content', []) if b.get('type') == 'text')


def extract_code(text):
    m = re.findall(r'```(?:python|py)?\s*\n(.*?)```', text, re.S)
    return (max(m, key=len) if m else text).strip() + '\n'


def llm_script(concept_text, anim_path, model, tries, check, voice):
    key = os.environ.get('ANTHROPIC_API_KEY')
    if not key:
        sys.exit('--llm needs the environment variable ANTHROPIC_API_KEY (get one at console.anthropic.com)')
    sheet = api_cheatsheet(anim_path) if anim_path else ''
    system = RULES + ('\nReady-made lessons and tools (signature   # what it does):\n' + sheet if sheet else '') + \
        ('\nUse s.narrate(...) for the spoken text.' if voice else '')
    msgs = [{'role': 'user', 'content': 'Write an animation script that explains: %s\n'
             'Start from the intuition, use pictures rather than walls of text, and finish with a one-line takeaway.' % concept_text}]
    code = ''
    for attempt in range(tries + 1):
        print('asking %s ... (attempt %d)' % (model, attempt + 1))
        try:
            reply = ask_claude(system, msgs, model, key)
        except Exception as e:                                   # noqa
            sys.exit('API error: %s' % e)
        code = extract_code(reply)
        try:
            ast.parse(code)
        except SyntaxError as e:
            ok, msg = False, 'SyntaxError: %s (line %s)' % (e.msg, e.lineno)
        else:
            ok, msg = (True, 'not checked') if not check else dry_run(code, anim_path)
        if ok:
            print('check:', msg)
            return code
        print('the script failed:\n' + textwrap.indent(msg, '   '))
        msgs += [{'role': 'assistant', 'content': reply},
                 {'role': 'user', 'content': 'Running your script failed with:\n%s\nFix it and send the whole script again, in one python block.' % msg}]
    print('giving up after %d tries - saving the last version anyway' % (tries + 1))
    return code


# ----------------------------------------------------------------------------------------------------------------------
def main(argv):
    import argparse
    ap = argparse.ArgumentParser(description='Turn a concept into a Basix animation script.', add_help=True)
    ap.add_argument('concept', nargs='*', help='the concept, e.g. "eigenvectors"')
    ap.add_argument('--list', action='store_true')
    ap.add_argument('--outline', metavar='FILE')
    ap.add_argument('--code', metavar='FILE')
    ap.add_argument('--call', metavar='EXPR', help='with --code: an extra call to run, e.g. "fib(6)"')
    ap.add_argument('--llm', action='store_true')
    ap.add_argument('--model', default=os.environ.get('EXPLAIN_MODEL', 'claude-sonnet-5-5'))
    ap.add_argument('--tries', type=int, default=3)
    ap.add_argument('--voice', action='store_true')
    ap.add_argument('--size', default='1280x720')
    ap.add_argument('--anim', metavar='PATH')
    ap.add_argument('--no-check', action='store_true')
    ap.add_argument('-o', '--out')
    ap.add_argument('--export', metavar='FILE', help='also render a video / gif / png folder with `basix --anim`')
    a = ap.parse_args(argv)
    size = tuple(int(v) for v in a.size.lower().split('x'))
    query = ' '.join(a.concept).strip()

    if a.list:
        for cid, c in sorted(C.items()):
            print('%-24s %s' % (cid, c['title']))
        return 0

    anim_path = find_anim(a.anim)
    note = ''
    if a.code:
        title, beats = code_beats(a.code, a.call)
        title = 'Walking through ' + title
        text = emit_script(title, beats, size, a.voice, 'code walk-through', header=False)
        name = slug(os.path.basename(a.code))
    elif a.outline:
        src = sys.stdin.read() if a.outline == '-' else open(a.outline, encoding='utf-8').read()
        title, beats = parse_outline(src)
        text, name = emit_script(title, beats, size, a.voice, 'from an outline'), slug(title)
    elif not query:
        ap.print_help()
        return 1
    elif a.llm:
        text, name = llm_script(query, anim_path, a.model, a.tries, not a.no_check and bool(anim_path), a.voice), slug(query)
        text = '# %s\n# written by Claude through explain.py\n' % query + text
    else:
        best = match(query)
        top, cid = best[0]
        if top < 2.0:
            print('No built-in explanation fits "%s".' % query)
            print('Closest:', ', '.join('%s (%s)' % (C[c]['title'], c) for s_, c in best))
            print('Options:  --llm (Claude writes a new one)   --outline notes.txt (you write the outline)   --list')
            return 2
        c = C[cid]
        print('concept: %s  (%s)' % (c['title'], cid))
        text, name = emit_script(c['title'], c['beats'], size, a.voice), cid

    out = a.out or (name + '_anim.py')
    if not a.llm and not a.no_check and anim_path:
        ok, msg = dry_run(text, anim_path)
        print('check:', msg if ok else 'FAILED\n' + textwrap.indent(msg, '   '))
    elif not a.llm and not anim_path:
        print('check skipped: anim.py not found (use --anim PATH)')
    with open(out, 'w', encoding='utf-8') as f:
        f.write(text)
    print('wrote', out)
    print('play it:  basix --anim %s' % out)
    if a.export:
        cmd = ['basix', '--anim', out, '--export', a.export]
        print('running:', ' '.join(cmd))
        try:
            return subprocess.call(cmd)
        except FileNotFoundError:
            print('`basix` is not on PATH - export from the editor with :animexport %s' % a.export)
    return 0


if __name__ == '__main__':
    if len(sys.argv) >= 4 and sys.argv[1] == '--_dry':
        try:
            _dry_main(sys.argv[2], sys.argv[3])
        except BaseException:
            traceback.print_exc()
            sys.exit(1)
        sys.exit(0)
    sys.exit(main(sys.argv[1:]))
