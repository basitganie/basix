#!/usr/bin/env python3
"""embed_plugin.py NAME file.py [C_FILE]  - replace the  static const char *NAME = "...";  block in basix_sdl.c with the file's text"""
import sys
name, src = sys.argv[1], sys.argv[2]
cf = sys.argv[3] if len(sys.argv) > 3 else 'basix_sdl.c'
lines = open(cf, encoding='utf-8').read().split('\n')
head = 'static const char *%s =' % name
i = next(k for k, l in enumerate(lines) if l == head)
j = next(k for k in range(i + 1, len(lines)) if lines[k] == ';')
body = open(src, encoding='utf-8').read().split('\n')
if body and body[-1] == '':
    body.pop()
esc = ['"' + l.replace('\\', '\\\\').replace('"', '\\"').replace('\t', '\\t') + '\\n"' for l in body]
open(cf, 'w', encoding='utf-8').write('\n'.join(lines[:i + 1] + esc + lines[j:]))
print('embedded %d lines into %s' % (len(esc), cf))
