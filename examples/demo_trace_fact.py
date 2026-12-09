# Recursion: every call gets its own frame card.   :anim demo_trace_fact.py
code = '''def hcf(a, b):
    if b:
        return hcf(b, a%b)
    return a
def gcd(li: list):
    res = 1
    for i in range(len(li)):
        res = hcf(res, i)
    return res
arr = [6, 9, 2, 12, 18, 24, 48, 72, 120]
gcd(arr)
'''
s = A.Scene(text=code, name='fact.py', size=(1280, 720), fps=30, font_size=26, margin=(48, 70))
s.type(cps=80)
s.array(arr).create()
s.trace(step=0.6)
