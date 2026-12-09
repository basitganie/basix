code = '''stack = []
for ch in "(a[b])":
    if ch in "([":
        stack.append(ch)
    elif ch in ")]":
        stack.pop()

from collections import deque
q = deque()
for n in [1, 2, 3]:
    q.append(n)
while q:
    x = q.popleft()
'''
s = A.Scene(text=code, name='structs.py', size=(1280, 720), line_numbers=True)
s.type()
s.trace(step=0.35)
