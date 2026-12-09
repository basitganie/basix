code = """    int main(){
        char* str = "Hello, World!";
        return 0;
    }
"""
s = A.Scene('temp.c', size=(1200, 900), text=code)
s.type()
text = "Hello, World!"
arr = s.array(text, 600, 450)
with s.together():
    s.highlight(lines=(2), cols=(9, 36), color='#184054', hold=3)
    arr.appear()
    arr2 = s.array([x+i*7 for i, x in enumerate(range(100, 100+(len(text))))], 600, 600) 
    arr2.appear()
p1 = arr2.pointer('\nmemory\npointer', 0, 'red', side='below')
p2 = arr2.pointer('\nend\npointer', len(text)-1, 'blue', side='below')
arrows=[]
for i in range(len(text)):
    a = s.arrow(175+(i*70), 500, 175+(i*70), 550, stroke='yellow', show=False)
    a.create(dur=0.2)
    arrows.append(a)

s.insert(after=2, text="        char a = str[n];")
s.paint('char', 'blue')
for i in range(len(text)):
    with s.together():
        s.replace(3, "        char a = str[%d];"%i, how='fade', dur=0.1)
        s.highlight(lines=(3), cols=(9, 24), color='purple', hold=3)
        arr.pulse(i, dur=3.0)
        arr2.pulse(i, dur=1.0)
        p1.move_to(i)
        s.wait(3)

s.wait(5)
for i in arrows:
    i.fade_out(0.1)
