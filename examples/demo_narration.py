# narrated demo: needs a speech engine (espeak-ng, piper, ...) for sound; subtitles work without
s = A.Scene(name='demo.py', text='x = 3\ny = x * 2\nprint(y)\n', size=(960, 540))
s.type()
delay = 3
with s.together():
    s.narrate("We assign three to x.")
    s.highlight(lines=1)
s.wait(delay)
s.clear()
with s.together():
    s.narrate("Then y becomes x times two, which is six.")
    s.highlight(lines=2)
    s.wait(1.5)
s.wait(delay)
s.clear()
with s.together():
    s.highlight(lines=3)
    s.narrate("Finally we print the result.")
s.wait(1)
s.play()
