# Recursion as a call tree:   :anim demo_trace_tree.py
code = '''def fib(n):
    if n < 2:
        return n
    return fib(n - 1) + fib(n - 2)

print(fib(4))
'''
s = A.Scene(text=code, name='fib.py', size=(1280, 720), fps=30, font_size=26, margin=(48, 70), line_numbers=True)
s.type(cps=80)
s.trace(mode='tree', step=0.45)
