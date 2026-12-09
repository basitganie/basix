# -*- coding: utf-8 -*-
# Arabic / Urdu: joined letters, right-to-left order, mixed with English and formulas.
s = A.Scene(text='', name='rtl.py', size=(1280, 720), line_numbers=False)
s.label('مرحبا بالعالم', 640, 110, size=64, color='yellow')
s.label('پاکستان زندہ باد', 640, 230, size=64, color='cyan')
s.label('Hello مرحبا World 123', 640, 340, size=44, color='orange')
s.math(r'\text{مساحت} = \pi r^2', 640, 470, size=54)
s.caption('یہ ایک ذیلی عنوان ہے — this is a caption', hold=1.5)
s.play()
