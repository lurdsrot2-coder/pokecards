# -*- coding: utf-8 -*-
"""晴れる屋2で画像が差し替わったカードの「今の画像URL」の表を作る。

晴れる屋2はときどき商品画像をまとめて付け替える（新しい弾がランダムな
ファイル名になった、出品し直して商品番号が変わった、など）。そうなると
カードデータに残っている古いURLは404になり、アプリと買い得リストで画像が
真っ黒になる。

  1. 晴れる屋2の商品一覧（/collections/all/products.json）を全部読む
  2. 商品がまだあるカード      → その商品の今の画像
     商品が無くなったカード    → 古い画像が本当に404のときだけ、
                                  同じ「名前〈番号〉[弾]」の商品の画像
  3. docs/fix-images.json に書く（カードid → 今の画像URL）

使い方: python make_fix_images.py [商品一覧の控え.json]
控えを渡すと読み直さずにそれを使う（無ければ読んで、そこに保存する）。
"""
import io, json, os, re, sys, time, datetime, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/131.0 Safari/537.36')
TITLE = re.compile(r'^(.+?)\(([^()]*)\)\{[^{}]*\}〈([^〈〉]+)〉\[([^\[\]]+)\]')


def log(s):
    print(s, flush=True)


def get(u):
    for a in range(4):
        try:
            return urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': UA}),
                                          timeout=60).read().decode('utf-8')
        except Exception as e:
            log('  もう一度読みます（%s）' % e)
            time.sleep(30 * (a + 1))        # 晴れる屋2は混むと弾いてくるので長めに休む
    raise SystemExit('晴れる屋2のサイトマップを読めませんでした: ' + u)


SM_URL = re.compile(r'<url>(.*?)</url>', re.S)


def crawl():
    """商品のサイトマップから、商品番号・名前・画像を全部読む。

    /collections/all/products.json は100ページ（25,000件）で打ち切られるので使わない。
    サイトマップは70ファイルほどで全商品が載っている
    """
    top = get('https://www.hareruya2.com/sitemap.xml')
    # /en/ は同じ商品の英語ページなので読まない
    files = [u.replace('&amp;', '&') for u in re.findall(r'<loc>([^<]+)</loc>', top)
             if 'sitemap_products_' in u and '/en/' not in u]
    out = {}
    for n, f in enumerate(files, 1):
        for seg in SM_URL.findall(get(f)):
            m = re.search(r'/products/([^<\s]+)</loc>', seg)
            im = re.search(r'<image:loc>([^<]+)</image:loc>', seg)
            # 名前は <![CDATA[ … ]]> で包まれている
            t = re.search(r'<image:title>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</image:title>', seg, re.S)
            if m and m.group(1) not in out:
                out[m.group(1)] = [(t.group(1).strip() if t else '').replace('&amp;', '&'),
                                   im.group(1).replace('&amp;', '&') if im else '', m.group(1)]
        if n % 10 == 0:
            log('  サイトマップ %d/%d 累計%d件' % (n, len(files), len(out)))
        time.sleep(1.5)
    return out


def load_cards():
    full = json.load(io.open(os.path.join(HERE, 'data.json'), encoding='utf-8'))
    cards = {c['id']: c for c in full.get('cards', [])}
    try:
        delta = json.load(io.open(os.path.join(HERE, 'delta.json'), encoding='utf-8'))
    except Exception:
        delta = {}
    for cid, c in (delta.get('ops') or {}).items():
        if c is None:
            cards.pop(cid, None)
        else:
            cards[cid] = c
    return cards


def path_of(u):
    u = (u or '').split('?')[0]
    return u[u.find('/files/'):] if '/files/' in u else u.rsplit('/', 1)[-1]


def is_dead(u):
    try:
        urllib.request.urlopen(urllib.request.Request(u, method='HEAD', headers={'User-Agent': UA}),
                               timeout=20)
        return False
    except urllib.error.HTTPError as e:
        return e.code == 404
    except Exception:
        return False                 # 通信エラーは「死んでいる」とは決めない


def main():
    cache = sys.argv[1] if len(sys.argv) > 1 else ''
    if cache and os.path.exists(cache):
        cat = json.load(io.open(cache, encoding='utf-8'))
        log('商品一覧は控えを使います（%d件）' % len(cat))
    else:
        log('晴れる屋2の商品一覧を読みます')
        cat = crawl()
        if cache:
            json.dump(cat, io.open(cache, 'w', encoding='utf-8'), ensure_ascii=False)
    log('商品 %d件' % len(cat))

    # 「名前〈番号〉[弾]」→ 画像。鑑定品（【PSA10】など）は外す。
    # 同じ鍵で画像が2つ以上あるものは、どれか分からないので使わない
    bykey = {}
    for pid, (title, im, _) in cat.items():
        if not im or title.startswith('【'):
            continue
        m = TITLE.match(title)
        if not m:
            continue
        k = (m.group(1).strip(), m.group(3).strip().upper(), m.group(4).strip().upper())
        bykey.setdefault(k, set()).add(im)

    cards = load_cards()
    fix, alive, gone, dead = {}, 0, 0, 0
    for cid, c in cards.items():
        if not cid.startswith('hareruya2-') or c.get('customImage'):
            continue
        now = c.get('image') or ''
        p = cat.get(cid[len('hareruya2-'):])
        if p:
            if p[1] and path_of(p[1]) != path_of(now):
                fix[cid] = p[1]
                alive += 1
            continue
        # 商品が無くなったカード。古い画像がまだ見られるなら触らない
        if not now:
            continue
        k = ((c.get('name') or '').strip(), (c.get('cardNumber') or '').strip().upper(),
             (c.get('setId') or '').strip().upper())
        ims = bykey.get(k)
        if not ims or len(ims) != 1:
            continue
        im = next(iter(ims))
        if path_of(im) == path_of(now):
            continue
        gone += 1
        if is_dead(now):
            fix[cid] = im
            dead += 1
        time.sleep(0.05)
    log('商品がまだあって画像が変わっていたもの %d / 商品が無くなり古い画像が404だったもの %d（候補 %d）'
        % (alive, dead, gone))
    out = {'updatedAt': datetime.datetime.now().astimezone().isoformat(timespec='seconds'),
           'note': '晴れる屋2で画像が差し替わったカードの、今の画像URL（make_fix_images.py で作成）',
           'map': fix}
    json.dump(out, io.open(os.path.join(HERE, 'docs', 'fix-images.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=0)
    log('docs/fix-images.json に %d件を書きました' % len(fix))


if __name__ == '__main__':
    main()
