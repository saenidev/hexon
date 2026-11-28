"""Draws the Hexon icon's layer (app/AppIcon.icon/Assets/Image.png).

Hexon's icon is one hexagon with a hot pink glow fading into the dark, the way
Phonon draws its mark, and at its centre a dark hexagon turned 30 degrees
(flat-topped inside the pointed outer one). The script can also
keep parts of Hex's original layer art, or draw Phonon's tilde instead of the
centre hexagon; the current icon uses neither. Hex's white art, taken from
upstream's app/AppIcon.icon/Assets/Image.png, is the first argument and sets
the canvas size. The current icon was made with:

  uv run --with pillow python -I hexon/icon/synth.py hex-art.png Image.png \
    "0:#000000,1:#000000" \
    "0:#FF2D6B,0.25:#D8164F,0.47:#850A32,0.66:#360614,1:#1C040C" \
    5000 800 "hex:0.34:#1F0811:#14050A:30"

and the background in icon.json runs from #2A0A14 to #0C0306."""
import math, sys
from PIL import Image, ImageDraw, ImageFilter
SS = 2  # supersampling
def hexrgb(h): h = h.lstrip('#'); return tuple(int(h[i:i+2], 16) for i in (0, 2, 4))
def lerp(c0, c1, u): return tuple(round(c0[k] + (c1[k] - c0[k]) * u) for k in range(3))
def ramp(stops, t):
    t = min(1, max(0, t))
    for (p0, c0), (p1, c1) in zip(stops, stops[1:]):
        if p0 <= t <= p1: return lerp(c0, c1, (t - p0) / (p1 - p0) if p1 > p0 else 0)
    return stops[-1][1]
def vgrad(size, stops, y0, y1):
    w, h = size; col = Image.new('RGB', (1, h))
    for y in range(h): col.putpixel((0, y), ramp(stops, (y - y0) / (y1 - y0)))
    return col.resize((w, h))
def rounded_hex(size, cx, cy, R, corner, rot=0):
    """Hexagon mask with rounded corners (offset of a smaller hexagon); pointy-top, turned by rot degrees."""
    m = Image.new('L', size, 0); d = ImageDraw.Draw(m)
    r = R - corner / math.sin(math.radians(60))
    pts = [(cx + r * math.cos(math.radians(a)), cy + r * math.sin(math.radians(a))) for a in range(-90 + rot, 270 + rot, 60)]
    d.polygon(pts, fill=255)
    for p in pts: d.ellipse([p[0] - corner, p[1] - corner, p[0] + corner, p[1] + corner], fill=255)
    for p, q in zip(pts, pts[1:] + pts[:1]): d.line([p, q], fill=255, width=int(corner * 2))
    return m
def main(src, out, ring_stops, inner_stops, clear_r, core_r, tilde_hex):
    art = Image.open(src).convert('RGBA'); W, H = art.size
    cx, cy = W / 2, H / 2
    # Outer ring only: Hex's art outside the gap between the outer ring and the middle ring.
    a = art.getchannel('A')
    keep = Image.new('L', (W, H), 255)
    keep.paste(0, mask=rounded_hex((W, H), cx, cy, clear_r, 30))  # clears what lies inside clear_r (middle ring's inner edge is ~446 out)
    ring_a = Image.composite(a, Image.new('L', (W, H), 0), keep)
    ring = vgrad((W, H), ring_stops, 0, H).convert('RGBA'); ring.putalpha(ring_a)
    # Phonon hexagon, drawn at SS x.
    S = (W * SS, H * SS); R = core_r * SS
    mask = rounded_hex(S, cx * SS, cy * SS, R, R * 0.12)
    top, bot = cy * SS - R, cy * SS + R
    fill = vgrad(S, inner_stops, top, bot).convert('RGBA'); fill.putalpha(mask)
    # The tilde: one sine period whose ends rise, as in Phonon's mark, with round caps.
    tl = Image.new('RGBA', S, (0, 0, 0, 0))
    if tilde_hex.startswith('hex:'):
        # A smaller hexagon in the middle: hex:<ratio of R>:<top colour>:<bottom colour>[:<turn in degrees>]
        _, ratio, c0, c1, *turn = tilde_hex.split(':')
        r2 = R * float(ratio)
        m2 = rounded_hex(S, cx * SS, cy * SS, r2, r2 * 0.12, int(turn[0]) if turn else 0)
        g = vgrad(S, [(0, hexrgb(c0)), (1, hexrgb(c1))], cy * SS - r2, cy * SS + r2).convert('RGBA'); g.putalpha(m2)
        tl.alpha_composite(g)
    else:
        flat = R * math.sqrt(3) / 2
        half = 0.62 * flat; amp = 0.19 * flat; stroke = 0.21 * flat
        ox, oy = cx * SS, cy * SS - 0.03 * R
        d = ImageDraw.Draw(tl); cream = hexrgb(tilde_hex) + (255,)
        n = 3000; r = stroke / 2
        for i in range(n + 1):   # a chain of discs: smooth edge and round caps
            t = -1 + 2 * i / n
            x, y = ox + half * t, oy + amp * math.sin(math.pi * t)
            d.ellipse([x - r, y - r, x + r, y + r], fill=cream)
    fill.alpha_composite(tl)
    inner = fill.resize((W, H), Image.LANCZOS)
    layer = Image.new('RGBA', (W, H), (0, 0, 0, 0)); layer.alpha_composite(ring); layer.alpha_composite(inner)
    layer.save(out)
if __name__ == '__main__':
    def stops(s): return [(float(x.split(':')[0]), hexrgb(x.split(':')[1])) for x in s.split(',')]
    main(sys.argv[1], sys.argv[2], stops(sys.argv[3]), stops(sys.argv[4]), float(sys.argv[5]), float(sys.argv[6]), sys.argv[7])
