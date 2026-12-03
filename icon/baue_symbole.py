#!/usr/bin/env python3
"""Baut das App-Symbol der Zyklus-App: Phasenring (28 Tage) + Mitte.

Aufruf: python3 icon/baue_symbole.py tropfen static/icons   (Variante „mond“ = Mondsichel statt Tropfen)
Erzeugt icon.svg, icon-192.png, icon-512.png, icon-maskable-512.png, apple-touch-icon.png, favicon-32.png.
Farben = PHASE_COLORS aus static/app.js.
"""
import math, subprocess, sys, pathlib

PHASEN = [  # (Tage, Farbe) — Tag 1 oben, im Uhrzeigersinn
    (5, "#e0526e"),   # Menstruation
    (4, "#4ade80"),   # Follikelphase
    (4, "#2dd4bf"),   # fruchtbar
    (1, "#fbbf24"),   # Eisprung (als Punkt)
    (10, "#8b5cf6"),  # Lutealphase
    (4, "#6366f1"),   # PMS
]
TAGE = sum(t for t, _ in PHASEN)
R, BREITE, LUECKE = 150, 30, 17.0  # Radius, Strichbreite, Winkel zwischen Abschnitten (inkl. runder Enden)


def punkt(winkel):
    w = math.radians(winkel - 90)
    return 256 + R * math.cos(w), 256 + R * math.sin(w)


def ring():
    teile, tag = [], 0
    for tage, farbe in PHASEN:
        a0, a1 = tag * 360 / TAGE, (tag + tage) * 360 / TAGE
        tag += tage
        if tage == 1:
            x, y = punkt((a0 + a1) / 2)
            teile.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="21" fill="{farbe}" stroke="#1a1029" stroke-width="7"/>')
            continue
        s, e = a0 + LUECKE / 2, a1 - LUECKE / 2
        (x0, y0), (x1, y1) = punkt(s), punkt(e)
        gross = 1 if e - s > 180 else 0
        teile.append(f'<path d="M{x0:.1f} {y0:.1f} A{R} {R} 0 {gross} 1 {x1:.1f} {y1:.1f}" fill="none" '
                     f'stroke="{farbe}" stroke-width="{BREITE}" stroke-linecap="round"/>')
    return "\n    ".join(teile)


MITTE = {
    "tropfen": '''<path d="M256 168 C256 168 196 238 196 280 A60 60 0 0 0 316 280 C316 238 256 168 256 168 Z" fill="url(#rose)"/>
    <path d="M226 284 A32 32 0 0 0 246 314" fill="none" stroke="#fff" stroke-opacity=".55" stroke-width="9" stroke-linecap="round"/>''',
    "mond": '''<path d="M286 182 A78 78 0 1 0 330 300 A62 62 0 1 1 286 182 Z" fill="url(#rose)"/>''',
}


def svg(mitte, massstab):
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#2b1a40"/><stop offset="1" stop-color="#0d0916"/></linearGradient>
    <linearGradient id="rose" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#ff8fb2"/><stop offset="1" stop-color="#e0526e"/></linearGradient>
  </defs>
  <rect width="512" height="512" fill="url(#bg)"/>
  <g transform="translate(256 256) scale({massstab}) translate(-256 -256)">
    <circle cx="256" cy="256" r="{R}" fill="none" stroke="#fff" stroke-opacity=".05" stroke-width="{BREITE + 14}"/>
    {ring()}
    {MITTE[mitte]}
  </g>
</svg>
'''


def main():
    mitte, ziel = sys.argv[1], pathlib.Path(sys.argv[2])
    ziel.mkdir(parents=True, exist_ok=True)
    # "any": Ring füllt mehr der Fläche; "maskable": alles innerhalb der Schutzzone (Radius 40 % = 205 px)
    (ziel / "icon.svg").write_text(svg(mitte, 1.22))
    (ziel / "icon-maskable.svg").write_text(svg(mitte, 1.1))
    for quelle, name, px in [("icon.svg", "icon-192.png", 192), ("icon.svg", "icon-512.png", 512),
                             ("icon-maskable.svg", "icon-maskable-512.png", 512),
                             ("icon-maskable.svg", "apple-touch-icon.png", 180),
                             ("icon.svg", "favicon-32.png", 32)]:
        subprocess.run(["rsvg-convert", "-w", str(px), "-h", str(px), str(ziel / quelle), "-o", str(ziel / name)], check=True)
    (ziel / "icon-maskable.svg").unlink()


if __name__ == "__main__":
    main()
