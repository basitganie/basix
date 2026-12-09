old = '''def total(items):
    t = 0
    for i in items:
        t = t + i
    return t

print(total([1, 2, 3]))
'''
new = '''def total(items, tax=0.0):
    t = sum(items)
    t += t * tax
    return round(t, 2)

print(total([1, 2, 3], 0.1))
print("done")
'''
s = A.Scene(text=old, name='total.py', size=(1100, 620), line_numbers=True)
s.show()
s.wait(0.8)
s.caption("a refactor", hold=0.8, wait=False)
s.diff(new)
