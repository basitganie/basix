# Recorded by Basix on 2026-10-29 21:06 from hello.c.
# Plain Python: edit it, add callouts / highlights / camera moves, then  :anim  or  :animexport out.mp4

INITIAL = '''
'''

s = A.Scene(text=INITIAL, name='hello.c', size=(1280, 720), fps=30, font_size=28, theme=0, visible=True)
s.wait(0.8)

# --- step 1 (0.1s of real time, 3 chars typed) ---
s.insert(0, '# ', cps=8, dur=0.25)
s.delete(3, dur=0.3)
s.wait(0.78)

# --- step 2 (0.0s of real time, 2 chars typed) ---
s.extend(1, 'in', cps=8)
s.wait(0.64)

# --- step 3 (1.4s of real time, 6 chars typed) ---
s.extend(1, 'clude ', cps=8)
s.wait(1.00)

# --- step 4 (0.0s of real time, 0 chars typed) ---
s.replace(1, '#include ', how='fade', dur=0.3)
s.wait(1.00)

# --- step 5 (0.2s of real time, 2 chars typed) ---
s.extend(1, '<>', cps=8)
s.wait(1.00)

# --- step 6 (0.3s of real time, 0 chars typed) ---
s.replace(1, '#include <std>', how='fade', dur=0.3)
s.wait(0.86)

# --- step 7 (0.7s of real time, 0 chars typed) ---
s.replace(1, '#include <stdio.h>', how='fade', dur=0.3)
s.wait(1.00)

# --- step 8 (0.0s of real time, 1 chars typed) ---
s.extend(1, ' ', cps=8)
s.wait(0.69)

# --- step 9 (2.1s of real time, 10 chars typed) ---
s.extend(1, '// Header ', cps=8)
s.wait(0.65)

# --- step 10 (1.1s of real time, 7 chars typed) ---
s.extend(1, 'file fo', cps=8)
s.wait(0.79)

# --- step 11 (0.1s of real time, 2 chars typed) ---
s.extend(1, 'r ', cps=8)
s.wait(1.00)

# --- step 12 (0.7s of real time, 4 chars typed) ---
s.extend(1, 'std ', cps=8)
s.wait(0.88)

# --- step 13 (0.0s of real time, 1 chars typed) ---
s.extend(1, 'i', cps=8)
s.wait(0.77)

# --- step 14 (0.2s of real time, 2 chars typed) ---
s.extend(1, '/o', cps=8)
s.wait(0.63)

# --- step 15 (0.2s of real time, 2 chars typed) ---
s.insert(2, '\n', cps=8, dur=0.25)
s.wait(1.00)

# --- step 16 (0.2s of real time, 3 chars typed) ---
s.insert(2, '//', cps=8, dur=0.25)
s.delete(5, dur=0.3)
s.wait(0.63)

# --- step 17 (0.2s of real time, 1 chars typed) ---
s.delete(3, dur=0.3)
s.insert(3, '', cps=8, dur=0.25)
s.wait(1.00)

# --- step 18 (0.7s of real time, 4 chars typed) ---
s.insert(2, 'int', cps=8, dur=0.25)
s.delete(5, dur=0.3)
s.wait(0.97)

# --- step 19 (0.5s of real time, 5 chars typed) ---
s.extend(3, ' main', cps=9)
s.wait(0.81)

# --- step 20 (0.0s of real time, 2 chars typed) ---
s.extend(3, '()', cps=8)
s.wait(1.00)

# --- step 21 (0.0s of real time, 2 chars typed) ---
s.extend(3, '{}', cps=8)
s.wait(0.80)

# --- step 22 (0.0s of real time, 7 chars typed) ---
s.replace(3, 'int main(){', how='fade', dur=0.3)
s.insert(3, '    \n}', cps=14, dur=0.25)
s.wait(1.00)

# --- step 23 (1.2s of real time, 8 chars typed) ---
s.extend(4, '// main ', cps=8)
s.wait(0.70)

# --- step 24 (1.6s of real time, 9 chars typed) ---
s.extend(4, 'function ', cps=8)
s.wait(1.00)

# --- step 25 (1.1s of real time, 6 chars typed) ---
s.extend(4, 'entry ', cps=8)
s.wait(1.00)

# --- step 26 (0.8s of real time, 6 chars typed) ---
s.extend(4, 'point ', cps=8)
s.wait(0.65)

# --- step 27 (3.0s of real time, 13 chars typed) ---
s.extend(4, 'of the progrm', cps=8)
s.wait(0.74)

# --- step 28 (0.0s of real time, 5 chars typed) ---
s.insert(4, '    ', cps=10, dur=0.25)
s.wait(1.00)

# --- step 29 (1.3s of real time, 3 chars typed) ---
s.extend(5, 'pri', cps=8)
s.wait(0.67)

# --- step 30 (0.6s of real time, 3 chars typed) ---
s.extend(5, 'ntf', cps=8)
s.wait(1.00)

# --- step 31 (0.0s of real time, 2 chars typed) ---
s.extend(5, '()', cps=8)
s.wait(0.82)

# --- step 32 (0.0s of real time, 1 chars typed) ---
s.extend(5, ';', cps=8)
s.wait(1.00)

# --- step 33 (0.0s of real time, 0 chars typed) ---
s.replace(5, '    printf("");', how='fade', dur=0.3)
s.wait(1.00)

# --- step 34 (2.1s of real time, 0 chars typed) ---
s.replace(5, '    printf("Hello, World");', how='fade', dur=0.3)
s.wait(1.00)

# --- step 35 (0.0s of real time, 0 chars typed) ---
s.replace(5, '    printf("Hello, World!");', how='fade', dur=0.3)
s.wait(1.00)

# --- step 36 (0.0s of real time, 1 chars typed) ---
s.extend(5, ' ', cps=8)
s.wait(0.93)

# --- step 37 (0.1s of real time, 2 chars typed) ---
s.extend(5, '//', cps=8)
s.wait(1.00)

# --- step 38 (0.7s of real time, 6 chars typed) ---
s.extend(5, ' print', cps=9)
s.wait(1.00)

# --- step 39 (6.1s of real time, 28 chars typed) ---
s.extend(5, 'f function prints to the std', cps=8)
s.wait(1.00)

# --- step 40 (0.6s of real time, 4 chars typed) ---
s.extend(5, ' out', cps=8)
s.wait(1.00)

# --- step 41 (1.3s of real time, 6 chars typed) ---
s.extend(5, ' i.e r', cps=8)
s.wait(0.94)

# --- step 42 (0.0s of real time, 0 chars typed) ---
s.replace(5, '    printf("Hello, World!"); // printlnf function printlns to the std out i.e ', how='fade', dur=0.3)
s.wait(0.89)

# --- step 43 (1.4s of real time, 9 chars typed) ---
s.extend(5, 'terminal ', cps=8)
s.wait(1.00)

# --- step 44 (0.8s of real time, 4 chars typed) ---
s.extend(5, 'retr', cps=8)
s.wait(0.85)

# --- step 45 (0.0s of real time, 0 chars typed) ---
s.replace(5, '    printf("Hello, World!"); // printlnf function printlns to the std out i.e terminal ret', how='fade', dur=0.3)
s.wait(0.81)

# --- step 46 (1.4s of real time, 2 chars typed) ---
s.extend(5, 'ur', cps=8)
s.wait(0.67)

# --- step 47 (0.6s of real time, 5 chars typed) ---
s.extend(5, 'nign ', cps=8)
s.wait(0.84)

# --- step 48 (0.3s of real time, 0 chars typed) ---
s.replace(5, '    printf("Hello, World!"); // printlnf function printlns to the std out i.e terminal returni', how='fade', dur=0.3)
s.wait(0.71)

# --- step 49 (0.7s of real time, 7 chars typed) ---
s.extend(5, 'ng the ', cps=9)
s.wait(0.83)

# --- step 50 (0.4s of real time, 3 chars typed) ---
s.extend(5, 'no.', cps=8)
s.wait(1.00)

# --- step 51 (3.1s of real time, 10 chars typed) ---
s.extend(5, ' og bytes ', cps=8)
s.wait(0.81)

# --- step 52 (1.2s of real time, 8 chars typed) ---
s.extend(5, 'printed ', cps=8)
s.wait(1.00)

# --- step 53 (0.0s of real time, 5 chars typed) ---
s.insert(5, '    ', cps=10, dur=0.25)
s.wait(1.00)

# --- step 54 (1.5s of real time, 8 chars typed) ---
s.extend(6, 'return 0', cps=8)
s.wait(0.83)

# --- step 55 (0.5s of real time, 2 chars typed) ---
s.extend(6, '; ', cps=8)
s.wait(1.00)

# --- step 56 (0.4s of real time, 3 chars typed) ---
s.extend(6, '// ', cps=8)
s.wait(0.79)

# --- step 57 (1.7s of real time, 6 chars typed) ---
s.extend(6, 'return', cps=8)
s.wait(0.63)

# --- step 58 (0.4s of real time, 4 chars typed) ---
s.extend(6, 'ing ', cps=8)
s.wait(0.80)

# --- step 59 (0.8s of real time, 5 chars typed) ---
s.extend(6, '0 on ', cps=8)
s.wait(0.91)

# --- step 60 (1.0s of real time, 7 chars typed) ---
s.extend(6, 'exit fo', cps=8)
s.wait(0.60)

# --- step 61 (3.2s of real time, 14 chars typed) ---
s.extend(6, 'r Success.....', cps=8)

s.wait(1.5)
