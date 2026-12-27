"""Original vector artwork for the OpenMIB setup window. No extracted graphics."""
import math
import random
import tkinter as tk

INK = '#0a1019'
PANEL = '#101924'
TILE = '#192532'
EDGE = '#2b3c4e'
MUTED = '#a2b4c8'
WHITE = '#edf5ff'
ICE = '#9de8fa'
BLUE = '#183650'
AMBER = '#f1c783'
FONT = 'Segoe UI'
BOLD = 'Segoe UI Semibold'
MONO = 'Consolas'


def mark(size):
    """A small version of the lapel emblem shared by Tk and the Windows packager."""
    rows = []
    for j in range(size):
        line = []
        for i in range(size):
            x = abs((2*i+1)/size-1)
            y = (2*j+1)/size-1
            radius = math.hypot(x, y)
            if radius > 1:
                color = None
            elif radius > .92:
                color = ICE
            elif radius > .83:
                color = INK
            elif -.56 < y and x < (.72 - y)*.40:
                tie = -.42 < y < -.16 and x < .14 or -.12 <= y and x < .09+.11*y
                color = INK if tie else WHITE
            elif -.55 < y and x < (.68 - y)*.70:
                color = INK
            else:
                color = '#255373'
            line.append(color)
        rows.append(line)
    return rows


def window_icon(parent):
    icon = tk.PhotoImage(master=parent, width=32, height=32)
    for j, row in enumerate(mark(32)):
        for i, color in enumerate(row):
            if color:
                icon.put(color, to=(i,j))
    parent.iconphoto(True, icon)
    return icon


def insignia(c, center, radius):
    x, y = center
    r = radius
    ring = lambda size, **kw: c.create_oval(x-size, y-size, x+size, y+size, **kw)
    ring(r+6, outline='#39556c')
    ring(r, outline=ICE, width=2, fill=INK)
    ring(.90*r, outline='#253f56', fill='#112334')
    # Two lapels, the light of a projector and a tie.
    def shape(points, color):
        c.create_polygon([(x+r*i, y+r*j) for i, j in points], fill=color)
    shape([(-.48, -.59), (.48, -.59), (0, .76)], WHITE)
    for direction in (-1, 1):
        shape([(direction*i, j) for i, j in
               ((.57, -.57), (.76, -.14), (.52, -.05), (.65, .09), (0, .84))], '#06101a')
        shape([(direction*i, j) for i, j in ((0, -.49), (.53, -.59), (.26, -.16))], '#acc7d7')
    shape([(-.15, -.39), (0, -.51), (.15, -.39), (.08, -.19), (-.08, -.19)], INK)
    shape([(-.066, -.16), (.066, -.16), (.15, .33), (0, .75), (-.15, .33)], INK)


def rail(parent):
    """Plot a star chart over a small Manhattan skyline in logical pixels."""
    w, h = 282, 646
    c = tk.Canvas(parent, width=w, height=h, highlightthickness=0, bg=INK)
    rand = random.Random(1997)
    center = (141, 273)
    for y in range(h):
        q = max(0, 1-abs(y-472)/350)
        color = '#%02x%02x%02x' % (8+int(11*q), 15+int(35*q), 25+int(49*q))
        c.create_line(0, y, w, y, fill=color)
    for i in range(170):
        x, y = rand.randint(4, w-4), rand.randint(6, 493)
        if y < 112 and x < 234:
            continue
        r = rand.choice([.32, .46, .62, 1.02])
        c.create_oval(x-r, y-r, x+r, y+r, outline='', fill=rand.choice(['#426b84','#3a566b','#7db4cb']))
    for r in (96, 113, 142):
        c.create_oval(141-r, 273-r, 141+r, 273+r, outline='#25455d')
    for deg in range(0, 360, 5):
        t = math.radians(deg)
        x, y = math.cos(t), math.sin(t)
        d = 105 if deg % 30 == 0 else 110
        c.create_line(141+113*x, 273+113*y, 141+d*x, 273+d*y,
                      fill=ICE if deg % 90 == 0 else '#49647b')
    def orbit(a, b):
        points = []
        for i in range(a, b+1):
            x = math.cos(i*math.pi/180) * 143
            y = math.sin(i*math.pi/180) * 47
            points.extend((141+.91*x+.415*y, 273-.415*x+.91*y))
        return points
    c.create_line(orbit(180, 360), fill='#6089a2', smooth=True)
    insignia(c, center, 69)
    c.create_line(orbit(0, 180), fill='#87bfd3', smooth=True)
    x, y = orbit(44, 44)
    for r, color in ((6, '#235776'), (3, WHITE)):
        c.create_oval(x-r, y-r, x+r, y+r, outline='', fill=color)
    for layer,(color, floor) in enumerate([('#182f43',510), ('#101f2e',529), ('#08111c',554)]):
        x = -6
        while x < w:
            a = rand.randint(13,29)
            top = floor-rand.randint(35,94)
            if layer == 1 and 120 <= x < 145:
                top = floor-134
                for k in range(4):
                    c.create_rectangle(x+3*k, top-10*k, x+a-3*k, top+4, fill=color, outline='')
                c.create_line(x+a/2, top-56, x+a/2, top, fill=color, width=2)
            c.create_rectangle(x, top, x+a, 565, fill=color, outline='')
            for u in range(x+3,x+a-2,5):
                for v in range(top+5, floor-8, 7):
                    if rand.random() < .44:
                        tint = rand.choice(('#69909d','#244760','#2f5266','#ba9662'))
                        c.create_rectangle(u,v,u+2,v+2,fill=tint,outline='')
            x += a+rand.randint(1,4)
    c.create_rectangle(0, 546, w, h, fill='#08111c', outline='')
    def label(x, y, text, face, size, color, **kw):
        return c.create_text(x, y, anchor='nw', text=text, font=(face, -size), fill=color, **kw)
    label(24, 17, 'OPEN', BOLD, 34, WHITE)
    label(115, 17, 'MIB', BOLD, 34, ICE)
    label(26, 70, 'P C   A R C H I V E    /    1 9 9 7', MONO, 11, MUTED)
    c.create_line(26, 97, 255, 97, fill=EDGE)
    label(26, 557, 'LOCAL OPERATIONS', MONO, 13, ICE)
    label(26, 581, 'Your disc stays on this computer.\nNo game files leave the device.', FONT, 13, MUTED)
    return c
