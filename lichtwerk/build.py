#!/usr/bin/env python3
"""Baut lichtwerk/index.html aus src/ (eine einzige Datei, die der NUC lädt)."""
import os, re
os.chdir(os.path.dirname(os.path.abspath(__file__)))
kern = re.sub(r'^export ', '', open('src/lampe.js', encoding='utf-8').read(), flags=re.M)
html = open('src/app.html', encoding='utf-8').read().replace('/*LAMPE*/', kern)
zeilen = [z.strip() for z in html.split('\n')]
html = '\n'.join(z for z in zeilen if z and not z.startswith('//')) + '\n'
open('index.html', 'w', encoding='utf-8').write(html)
print(len(html), 'Bytes')
