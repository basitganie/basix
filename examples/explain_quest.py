s = A.scene()
s.chapter("solving")
with s.together():
    eq = s.math(r"\sin(\theta) + \cos(\theta) = \sqrt{2}")
    s.say("This is the given equation.")
    eq.write();s.wait(1)
s.wait(1)
with s.together():
    eq = eq.to(r"\sin^{2}(\theta) + \cos^{2}(\theta) + 2*\sin(\theta)*\cos(\theta) = 2"); s.wait(1)
    s.say("Squaring both the RHS and LHS of the equation.")
    bx = eq.box_around(); s.wait(0.5)
s.wait(1)
with s.together():
    s.say("Using the Trigonometric identities.")
    id = s.math(r"\sin^{2}(\theta) + \cos^{2}(\theta) = 1\,\,And\,\,2*\sin(\theta)*\cos(\theta) = \sin(2*\theta)", y=500)
    eq = eq.to(r"1 + \sin(2*\theta) = 2"); s.wait(1)
id.fade_out(1)
s.wait(1)
with s.together():
    s.say("Subtracting 1 from both sides of the equation.")
    eq = eq.to(r"\sin(2*\theta) = 1"); s.wait(1)
s.wait(1)
with s.together():
    s.say("Applying arcsin on both sides of the equation.")
    eq = eq.to(r"2*\theta = \frac{\pi}{2}"); s.wait(1)
s.wait(1)
with s.together():
    s.say("Dividing both sides by 2.")
    eq = eq.to(r"\theta = \frac{\pi}{4}"); s.wait(1)
s.wait(1)
with s.together():
    s.say("Applying tan on both sides.")
    eq = eq.to(r"\tan(\frac{\pi}{4}) = 1"); s.wait(1)
s.wait(1)
s.chapter("solution")
s.say("So the solution to the question is 1")
s.wait(1)
s.play()
