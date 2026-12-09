code = '''def total(items, tax):
    t = 0
    for i in items:
        t = t + i
    t = t * (1 + tax)
    return t

rate = 0.1
print(total([1, 2, 3], rate))
'''
s = A.Scene(text=code, name='flow.py', size=(1100, 560), line_numbers=True)
s.show()
s.wait(0.6)
s.caption("where does t come from?", hold=1.0, wait=False)
s.flow('t', hold=1.5)
s.flow()          # every variable, one colour each
