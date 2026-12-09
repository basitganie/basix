# Binary search with a visualised array:   :anim demo_arrays.py      (keep binary_search.py next to it)
#   headless:  basix --anim demo_arrays.py --export demo.mp4
# Code on the left, the data on the right: pointers lo / mid / hi move while the matching line lights up.

s = A.Scene('binary_search.py', size=(1280, 720), fps=30, font_size=22, margin=(48, 70), theme=0)
data = [2, 3, 5, 8, 12, 16, 23, 38, 56, 72, 91, 101, 234, 300]
target = 12

s.title('Binary search\nwatch the window shrink', 2.5)
s.type(lines=(1, 11), cps=70)

heading = s.label('find %d in a sorted list' % target, 900, 150, size=30, color='white', show=False)
heading.fade_in(0.5)
arr = s.array(data, 800, 330, cell=52, gap=4)
arr.appear()
window = arr.range(0, len(data) - 1, 'green')
lo, hi = 0, len(data) - 1
p_lo = arr.pointer('lo', lo, 'cyan', side='below')
p_hi = arr.pointer('hi', hi, 'pink', side='below', lane=0)
status = s.label('', 900, 520, size=26, color='gray', show=False)
status.show()
s.wait(1.0)

p_mid = None
while lo <= hi:
    mid = (lo + hi) // 2
    s.highlight(lines=4, color='cyan', dur=0.3, hold=1.0)
    if p_mid is None:
        p_mid = arr.pointer('mid', mid, 'yellow', side='above')
    else:
        p_mid.move_to(mid, 0.7)
    arr.mark(mid, 'yellow')
    v = data[mid]
    status.set_text('items[%d] = %d' % (mid, v), 'cut')
    s.wait(1)
    if v == target:
        s.highlight(lines=(5, 6), color='green', dur=0.3, hold=1.5)
        arr.mark(mid, 'green')
        arr.pulse(mid)
        status.set_text('found %d at index %d' % (target, mid), 'fade')
        break
    elif v < target:
        s.highlight(lines=(7, 8), color='yellow', dur=0.3, hold=1.2)
        status.set_text('%d < %d: drop the left half' % (v, target), 'fade')
        arr.unmark(mid)
        lo = mid + 1
        with s.together():
            p_lo.move_to(lo, 0.8)
            window.set(lo, hi, 0.8)
            arr.dim(lo, hi, 0.2, 0.8)
    else:
        s.highlight(lines=(9, 10), color='red', dur=0.3, hold=1.2)
        status.set_text('%d > %d: drop the right half' % (v, target), 'fade')
        arr.unmark(mid)
        hi = mid - 1
        with s.together():
            p_hi.move_to(hi, 0.8)
            window.set(lo, hi, 0.8)
            arr.dim(lo, hi, 0.2, 0.8)
    s.wait(1)
s.wait(1.5)

