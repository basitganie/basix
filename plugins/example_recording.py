# Recorded by Basix on 2026-10-29 06:02 from hello.py.
# Plain Python: edit it, add callouts / highlights / camera moves, then  :anim  or  :animexport out.mp4

INITIAL = '''def greet(name):
    return "hi " + name
'''

s = A.Scene(text=INITIAL, name='hello.py', size=(1280, 720), fps=30, font_size=28, theme=0, visible=True)
s.wait(0.8)

# --- step 1 (0.8s of real time, 51 chars typed) ---
s.insert(2, '    \n    def main():\n        println(greet("Basix"))', cps=63, dur=0.25)
s.wait(0.91)

# --- step 2 (0.0s of real time, 0 chars typed) ---
s.replace(2, '    return "hello, " + name', how='fade', dur=0.3)
s.wait(0.91)

# --- step 3 (0.0s of real time, 0 chars typed) ---
s.delete(1, dur=0.3)

s.wait(1.5)
