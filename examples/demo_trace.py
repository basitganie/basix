# Auto-trace: no hand-written steps. Basix runs binary_search.py and animates the run.
#   :anim demo_trace.py        (keep binary_search.py next to it)

code = """from PIL import Image
from math import hypot
W, H = 1080, 2160

D = int(hypot(W, H))
img = Image.new('RGB', (W, H))
pxs = img.load()

for a in range(0, D, 2):
    for i in range(W):
        for j in range(H):
            if (((i+a)//135)+((j+a)//270))%2 == 0:
                pxs[i, j] = (255, 255, 255)
            else:
                pxs[i, j] = (0, 0, 0)
    img.save(f"frames/frame_{(a//2):04d}.png")
print("Done...")
"""

s = A.Scene(text=code, size=(1280, 720), fps=30, font_size=22, margin=(48, 70))
s.title('Auto-trace\nBasix runs the code and shows what happens', 2.2)
s.type(cps=80)
s.trace(step=0.55)
