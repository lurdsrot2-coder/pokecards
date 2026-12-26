# -*- coding: utf-8 -*-
"""パックごとの横長バナー（4:1）を作る。
背景と文字はすべてここで描くオリジナル。キャラ枠は右側に空けてあり、
アプリが登録済みの看板カードをそのまま重ねて表示する。

  python make_banner.py          全部作る
  python make_banner.py sv8      1つだけ作る
"""
import json, math, os, random, sys
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'docs', 'banners')
FONT = 'C:/Windows/Fonts/HGRSGU.TTC'
W, H, S = 1200, 300, 2          # 出力サイズと、描くときの倍率

# cards は看板カード（アプリが重ねる）。カード番号で、画像が切れていたら次の候補を使う
PACKS = {
    'sv8': dict(setName='拡張パック「超電ブレイカー」', title='超電ブレイカー',
                kind='拡張パック', code='SV8', cards=['132/106', '136/106', '122/106', '033/106'], motif='bolt',
                dark=(10, 12, 48), mid=(38, 44, 150), hot=(255, 214, 20), seed=8),
}


def lerp(a, b, t):
    return tuple(int(x + (y - x) * t) for x, y in zip(a, b))


def background(p):
    """左が暗く、右のキャラ枠に向かって光る下地"""
    w, h = W // 4, H // 4
    im = Image.new('RGB', (w, h))
    px = im.load()
    for y in range(h):
        for x in range(w):
            u, v = x / w, y / h
            c = lerp(p['dark'], p['mid'], min(1, max(0, u * .9 + (v - .5) * .35)))
            d = math.hypot((u - .84) * 2.1, (v - .5) * .95)
            px[x, y] = lerp(c, p['hot'], max(0, 1 - d / .62) ** 1.5)
    return im.resize((W * S, H * S), Image.BICUBIC)


def rays(im, p, rnd):
    """キャラ枠から外へ走る光の筋"""
    m = Image.new('L', im.size, 0)
    d = ImageDraw.Draw(m)
    cx, cy, far = W * S * .84, H * S * .5, W * S * 1.2
    for _ in range(46):
        a, t = rnd.uniform(0, math.tau), rnd.uniform(.004, .022)
        d.polygon([(cx, cy), (cx + far * math.cos(a), cy + far * math.sin(a)),
                   (cx + far * math.cos(a + t), cy + far * math.sin(a + t))], fill=rnd.randint(18, 60))
    m = m.filter(ImageFilter.GaussianBlur(2 * S))
    return Image.composite(Image.new('RGB', im.size, lerp(p['hot'], (255, 255, 255), .45)), im, m)


def bolt_path(a, b, rnd, rough):
    pts = [a, b]
    while math.hypot(pts[1][0] - pts[0][0], pts[1][1] - pts[0][1]) > 26 * S:
        new = [pts[0]]
        for q, r in zip(pts, pts[1:]):
            dx, dy = r[0] - q[0], r[1] - q[1]
            k = rnd.uniform(-rough, rough)
            new += [((q[0] + r[0]) / 2 - dy * k, (q[1] + r[1]) / 2 + dx * k), r]
        pts = new
    return pts


def bolts(im, p, rnd):
    core, glow = Image.new('L', im.size, 0), Image.new('L', im.size, 0)
    dc, dg = ImageDraw.Draw(core), ImageDraw.Draw(glow)

    def strike(a, b, w, depth=0):
        pts = bolt_path(a, b, rnd, .2)
        n = len(pts) - 1
        for i, (q, r) in enumerate(zip(pts, pts[1:])):
            t = max(1, int(w * S * (1 - .7 * i / n)))
            dc.line([q, r], fill=255, width=t)
            dg.line([q, r], fill=255, width=t * 4)
        if depth < 2:
            for q in rnd.sample(pts[1:-1], min(3, max(0, n - 1))):
                ang = math.atan2(b[1] - a[1], b[0] - a[0]) + rnd.choice((-1, 1)) * rnd.uniform(.4, .9)
                ln = rnd.uniform(60, 150) * S / (depth + 1)
                strike(q, (q[0] + ln * math.cos(ang), q[1] + ln * math.sin(ang)), w * .5, depth + 1)

    X, Y, o = W * S, H * S, (W * S * .84, H * S * .5)
    for end, w in (((X * .02, Y * .06), 5), ((X * .10, Y * 1.02), 4), ((X * .44, -Y * .05), 4),
                   ((X * .52, Y * 1.05), 5), ((X * 1.02, -Y * .02), 5), ((X * 1.02, Y * .95), 4)):
        strike(o, end, w)
    g = glow.filter(ImageFilter.GaussianBlur(9 * S))
    im = Image.composite(Image.new('RGB', im.size, p['hot']), im, g.point(lambda v: int(v * .75)))
    return Image.composite(Image.new('RGB', im.size, (255, 253, 225)), im, core.filter(ImageFilter.GaussianBlur(.6 * S)))


def shade_left(im, p):
    """文字の後ろだけ落として読みやすくする"""
    m = Image.new('L', (W, 1))
    for x in range(W):
        m.putpixel((x, 0), int(205 * max(0, min(1, (W * .74 - x) / (W * .22)))))
    return Image.composite(Image.new('RGB', im.size, p['dark']), im, m.resize(im.size))


def title(im, p):
    f = ImageFont.truetype(FONT, 116 * S)
    x0, yb, maxw = 46 * S, 196 * S, int(W * S * .665)
    probe = Image.new('L', (W * S * 2, H * S), 0)
    ImageDraw.Draw(probe).text((x0, yb), p['title'], font=f, fill=255, anchor='ls')
    l, t, r, b = probe.getbbox()
    glyph = probe.crop((l, t, r, b))
    if glyph.width > maxw:                                 # 長い名前は横に詰める
        glyph = glyph.resize((maxw, glyph.height), Image.LANCZOS)
    k = .2                                                 # 斜体の傾き
    base = Image.new('L', im.size, 0)
    base.paste(glyph, (x0, t))
    base = base.transform(im.size, Image.AFFINE, (1, k, -k * yb, 0, 1, 0), Image.BICUBIC)

    def grow(m, r):
        for _ in range(r):
            m = m.filter(ImageFilter.MaxFilter(3))
        return m
    edge1, edge2 = grow(base, 5 * S), grow(base, 9 * S)
    im = Image.composite(Image.new('RGB', im.size, (0, 0, 0)), im,
                         ImageChops.offset(edge2, 5 * S, 6 * S).filter(ImageFilter.GaussianBlur(5 * S)))
    im = Image.composite(Image.new('RGB', im.size, p['hot']), im, edge2)
    im = Image.composite(Image.new('RGB', im.size, p['dark']), im, edge1)
    ramp = Image.new('RGB', (1, H * S))
    for y in range(H * S):
        u = max(0, min(1, (y - t) / max(1, b - t)))
        ramp.putpixel((0, y), lerp((255, 255, 255), lerp(p['hot'], (255, 255, 255), .3), u) if u < .52
                      else lerp(p['hot'], lerp(p['hot'], (255, 90, 0), .55), (u - .52) / .48))
    im.paste(ramp.resize(im.size), (0, 0), base)

    d = ImageDraw.Draw(im)                                 # 上の小見出し
    fs = ImageFont.truetype(FONT, 27 * S)
    x, y, cw = 62 * S, 34 * S, int(d.textlength(p['code'], font=fs))
    d.polygon([(x + 8 * S, y), (x + cw + 34 * S, y), (x + cw + 26 * S, y + 38 * S), (x, y + 38 * S)], fill=p['hot'])
    d.text((x + 17 * S, y + 19 * S), p['code'], font=fs, fill=p['dark'], anchor='lm')
    d.text((x + cw + 50 * S, y + 19 * S), p['kind'], font=fs, fill=(255, 255, 255), anchor='lm')
    return im


def make(sid):
    p = PACKS[sid]
    rnd = random.Random(p['seed'])
    im = shade_left(bolts(rays(background(p), p, rnd), p, rnd), p)
    im = title(im, p).resize((W, H), Image.LANCZOS)
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, sid + '.webp')
    im.save(path, quality=88, method=6)
    print(sid, os.path.getsize(path) // 1024, 'KB')
    return im


if __name__ == '__main__':
    for sid in (sys.argv[1:] or PACKS):
        make(sid)
    with open(os.path.join(OUT, 'index.json'), 'w', encoding='utf-8') as fp:
        json.dump({k: {'setName': v['setName'], 'title': v['title'], 'cards': v['cards']}
                   for k, v in PACKS.items()}, fp, ensure_ascii=False, indent=1)
