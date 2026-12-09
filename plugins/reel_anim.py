# Basix reel demo (1080x1920, ~2.5 min): recursion, the call stack, and memoization.
#
#   In Basix:  open this file, then  :anim     |   Export:  :animexport reel.mp4
#   Headless:  basix --anim reel_animation.py --export reel.mp4
#   Keep fib.py in the same folder.  Needs the Python build of Basix (+ ffmpeg for mp4).
#
# The terminal panel at the bottom is used as a whiteboard: call trees, the call stack
# and the memo table are drawn there with output() / clear_output().

s = A.Scene('fib.py', size=(1080, 1920), fps=30, font_size=44, theme=0, margin=(56, 220), tail=2.0)

def board(text, cps=400):
    """replace what the bottom panel shows"""
    s.clear_output()
    s.output(text, cps=cps)

# ---- 0. hook -----------------------------------------------------------------
s.title('Why is this\nfunction SO slow?', 3.5)
s.title('Recursion,\nthe call stack\n& memoization', 4.0)

# ---- 1. the recursive function ---------------------------------------------------
s.type(lines=(1, 3), cps=16)
s.highlight(lines=2, color='cyan', hold=3.0)
s.callout('base case: the recursion\nstops here', line=2, col=5, hold=3.5)
s.wait(4.0)
s.type(lines=4, cps=16)
s.clear()
s.highlight(lines=4, cols=(12, 21), color='green')
s.callout('call #1: fib(n - 1)', line=4, col=12, hold=3.0)
s.wait(3.2)
s.clear()
s.highlight(lines=4, cols=(25, 34), color='orange')
s.callout('call #2: fib(n - 2)', line=4, col=12, hold=3.0)
s.wait(3.5)
s.clear()
s.callout('one call turns into TWO calls!\nlet us watch fib(4)', line=4, col=5, hold=3.5)
s.wait(4.0)

# ---- 2. the call tree ----------------------------------------------------------
with s.together():
    s.focus(lines=(1, 4))
    s.camera(line=3, col=18, zoom=1.15, dur=1.0)
board('fib(4)', cps=30)
s.wait(0.6)
tree = [
    'fib(4)\n',
    'fib(4)\n├─ fib(3)\n',
    'fib(4)\n├─ fib(3)\n│  ├─ fib(2)\n',
    'fib(4)\n├─ fib(3)\n│  ├─ fib(2)\n│  │  ├─ fib(1) = 1\n',
    'fib(4)\n├─ fib(3)\n│  ├─ fib(2)\n│  │  ├─ fib(1) = 1\n│  │  └─ fib(0) = 0\n',
    'fib(4)\n├─ fib(3)\n│  ├─ fib(2) = 1\n│  │  ├─ fib(1) = 1\n│  │  └─ fib(0) = 0\n│  └─ fib(1) = 1\n',
    'fib(4)\n├─ fib(3) = 2\n│  ├─ fib(2) = 1\n│  │  ├─ fib(1) = 1\n│  │  └─ fib(0) = 0\n│  └─ fib(1) = 1\n└─ fib(2)\n',
    'fib(4)\n├─ fib(3) = 2\n│  ├─ fib(2) = 1\n│  │  ├─ fib(1) = 1\n│  │  └─ fib(0) = 0\n│  └─ fib(1) = 1\n└─ fib(2)\n   ├─ fib(1) = 1\n   └─ fib(0) = 0\n',
]
for i, t in enumerate(tree):
    board(t, cps=400)
    s.wait(1.8 if i < 2 else 1.3)
s.callout('the tree grows fast', line=4, col=5, hold=2.5)
s.wait(1.5)

# ---- 3. the call stack ------------------------------------------------------------
s.unfocus()
s.camera(home=True, dur=0.8)
s.title('Behind the scenes:\nthe call stack', 3.0)
with s.together():
    s.focus(lines=(1, 4))
    s.highlight(lines=4, color='purple')
s.callout('each call is pushed on a stack\nand removed when it returns', line=4, col=3, hold=4.5)
stacks = [
    ('fib(4) called', ['fib(4)']),
    ('fib(4) calls fib(3)', ['fib(3)', 'fib(4)']),
    ('... which calls fib(2)', ['fib(2)', 'fib(3)', 'fib(4)']),
    ('... which calls fib(1)', ['fib(1)', 'fib(2)', 'fib(3)', 'fib(4)']),
    ('fib(1) returns 1: popped!', ['fib(2)', 'fib(3)', 'fib(4)']),
]
for note, st in stacks:
    body = '  CALL STACK   (top = running)\n' + ''.join('  | %-8s|\n' % f for f in st) + '  +----------+\n  ' + note + '\n'
    board(body)
    s.wait(2.6)
s.clear()
s.unfocus()
s.wait(0.5)

# ---- 4. the problem: repeated work ------------------------------------------------
s.type(lines=(5, 5), cps=16)
board('fib(4)\n├─ fib(3)\n│  ├─ fib(2)  ◄─ computed\n│  │  ├─ fib(1)\n│  │  └─ fib(0)\n│  └─ fib(1)\n└─ fib(2)  ◄─ AGAIN!\n   ├─ fib(1)\n   └─ fib(0)\n')
s.callout('fib(2) is computed twice.\nthe same work, over and over', line=4, col=5, hold=4.5)
s.highlight(lines=4, color='red', hold=4.5)
s.wait(5.0)
board('  calls needed\n\n  fib(5)  ->            15\n  fib(10) ->           177\n  fib(30) ->     2,692,537\n  fib(40) ->   331,160,281\n')
s.callout('it explodes exponentially', line=4, col=5, hold=4.0)
s.wait(25.0)
s.clear()
s.clear_output()

# ---- 5. the fix: memoization --------------------------------------------------------
s.title('The fix:\nremember answers', 3.0)
s.type(lines=(6, 7), cps=16)
s.highlight(lines=6, color='cyan')
s.callout('memo = a notebook\nkey: n   value: fib(n)', line=6, col=5, hold=4.5)
s.wait(5.0)
s.clear()
s.type(lines=(8, 10), cps=18)
s.highlight(lines=(9, 10), color='green')
s.callout('already known?\nreturn it, skip the work', line=10, col=5, hold=4.0)
s.wait(4.6)
s.clear()
s.type(lines=(11, 12), cps=18)
s.wait(0.8)
s.type(lines=(13, 14), cps=18)
s.highlight(lines=(13, 14), color='yellow')
s.callout('same two recursive calls...', line=14, col=5, hold=3.5)
s.wait(4.0)
s.clear()
s.type(lines=(15, 16), cps=18)
s.highlight(lines=15, color='orange')
s.callout('...but now we SAVE the result\nbefore returning it', line=15, col=5, hold=4.5)
s.wait(5.0)
s.clear()

# ---- 6. watch the memo fill up -------------------------------------------------------
with s.together():
    s.focus(lines=(8, 16))
    s.camera(line=12, col=18, zoom=1.1, dur=0.8)
memo_steps = [
    ('fast_fib(5): memo is empty', '{ }'),
    ('fast_fib(2) finished: save it', '{ 2: 1 }'),
    ('fast_fib(3) finished: save it', '{ 2: 1,  3: 2 }'),
    ('fast_fib(2) again?  HIT!  no work', '{ 2: 1,  3: 2 }'),
    ('fast_fib(4) finished: save it', '{ 2: 1,  3: 2,  4: 3 }'),
    ('fast_fib(3) again?  HIT!  no work', '{ 2: 1,  3: 2,  4: 3 }'),
    ('fast_fib(5) finished: save it', '{ 2: 1,  3: 2,  4: 3,  5: 5 }'),
]
for k, (note, memo_txt) in enumerate(memo_steps):
    board('  MEMO TABLE\n\n  ' + memo_txt + '\n\n  ' + note + '\n')
    if k in (3, 5):
        s.highlight(lines=(9, 10), color='green', hold=1.8)
    s.wait(3.0)
s.clear()
s.unfocus()
s.camera(home=True, dur=0.8)

# ---- 7. the result ------------------------------------------------------------------------
board('  fast_fib(5)\n    fib:       15 calls\n    fast_fib:   9 calls\n\n  n = 30\n    fib:      2,692,537 calls\n    fast_fib:        59 calls\n', cps=300)
s.callout('exponential  ->  linear', line=16, col=5, hold=5.0)
s.wait(7.0)
s.clear_output()
s.type(lines=(18, 19), cps=14)
s.run('python3 fib.py', cps=30)            # the real program, real output
s.callout('same answer. a tiny dict made\nit millions of times faster', line=19, col=1, hold=5.0)
s.wait(6.0)

# ---- 8. outro ----------------------------------------------------------------------------
s.clear_output()
s.hide(lines=(1, 19), dur=1.2)
s.title('Recursion +\nmemoization =\ndynamic programming', 4.0)
s.title('Made with Basix', 0.5)

