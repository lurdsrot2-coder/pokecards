# -*- coding: utf-8 -*-
"""カードラッシュ・トレカキャンプ・トレトク・福福トレカの在庫を取り直して、買い得リストを作る。

やっていること:
  1. カードラッシュ（状態B/C/Dの検索）とトレカキャンプ（コレクション別のJSON）から商品を集める
  2. カード番号＋セット記号＋カード名で手元のDB（data.json＋delta.json）に突き合わせる
  3. 売り切れを落とし、同じカード・同じ状態の出品はいちばん安いものだけ残す
  4. docs/buylist-rush-bc.json に書き出して push する（ページはこれを読む）

前回のJSONと比べて、消えた商品（＝売れた）と新しく出た商品を数える。
新着には印を付けるので、ページ側で「新着だけ」を見られる。

手動実行:  python buylist_rush.py                （全部取り直す）
           python buylist_rush.py --light        （動きの速い7店だけ。短時間）
           python buylist_rush.py --sync         （お店には行かず、相場と所持だけ合わせる。数秒）
           python buylist_rush.py --only TT      （店を選ぶ）
           python buylist_rush.py --no-push      （pushせず手元だけ更新）
"""
import urllib.request, urllib.parse, re, io, json, sys, os, time, subprocess
import unicodedata, statistics, datetime, collections, base64, math
import concurrent.futures as futures
from html import unescape as html_unescape

OWNER, REPO = 'lurdsrot2-coder', 'pokecards'
# 1回の巡回にかけてよい時間。超えたら残りの店は諦めて、取れたぶんで書き出す。
# 店が1つ不調なだけで「一覧が丸一日古いまま」になるのを防ぐ。
# 100分では15店を回りきれず、後ろの7店が毎回飛ばされていた。
# タスク側の上限が3時間なので、その手前の160分までにする
BUDGET_MIN = 160
_started = None          # 巡回を始めた時刻（scrape で入れる）
HERE = os.path.dirname(os.path.abspath(__file__))
# 外部コマンド（curl・git・PowerShell）を呼ぶたびに黒い窓が前面に出て
# 操作が中断されるので、窓を作らないようにする（Windowsのみ）
NOWIN = 0x08000000 if os.name == 'nt' else 0
OUT = os.path.join(HERE, 'docs', 'buylist-rush-bc.json')
UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36')
# ブラウザのふりをせず、ツールとして名乗る（トレコロは古いChromeの名乗りを
# メンテナンス中ページで弾くが、正直に名乗れば普通に読める）
UA_TOOL = 'pokecards-buylist/1.0'

ITEM = re.compile(r'<li class="list_item_cell list_item_(\d+)\s*".*?(?=<li class="list_item_cell|</ul>)', re.S)
ALT_IMG = re.compile(r'<img[^>]+alt="([^"]*)"')
MODEL = re.compile(r'model_number_value">([^<]*)<')
PRICE = re.compile(r'class="figure">([\d,]+)円')
STOCK = re.compile(r'class="stock([^"]*)">([^<]*)<')     # 売切れは class="stock soldout"
ALT = re.compile(r'^〔([^〕]*)〕(.*?)【([^】]*)】\{([^}]*)\}\s*$')
PAREN = re.compile(r'[(（]([^)）]*)[)）]')
LV = re.compile(r'\s*LV\.?\s*\d+\s*$')     # 旧裏は「ワニノコ LV.13」と書かれる


LOG = os.path.join(HERE, 'buylist_rush.log')


def log(msg):
    line = '%s  %s' % (datetime.datetime.now().strftime('%m-%d %H:%M:%S'), msg)
    # 自動実行は pythonw（黒い窓なし）で動かすので、画面が無いことがある
    try:
        sys.stderr.write(line + '\n')
        sys.stderr.flush()
    except Exception:
        pass
    # 様子が画面に出ないので、ファイルにも残す
    try:
        with io.open(LOG, 'a', encoding='utf-8') as f:
            f.write(line + '\n')
    except Exception:
        pass


def notify(title, message):
    """自動実行（毎朝5時）で失敗したときに気づけるように通知を出す"""
    try:
        subprocess.run(
            ['powershell', '-ExecutionPolicy', 'Bypass', '-File', os.path.join(HERE, 'notify.ps1'),
             '-Title', title, '-Message', message],
            timeout=60, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NOWIN)
    except Exception:
        pass


def _trim_log():
    try:
        if os.path.getsize(LOG) > 2 * 1024 * 1024:
            tail = io.open(LOG, encoding='utf-8').read()[-500000:]
            io.open(LOG, 'w', encoding='utf-8', newline='').write(tail)
    except Exception:
        pass


# ── 1. 収集 ───────────────────────────────────────────
def fetch(url, tries=4, enc='utf-8', cookie='', ua=None):
    """enc: 文字コード。makeshopの店は EUC-JP で返すものがある
    cookie: 門番ページを通すために付ける（ホビーステーション）
    ua: 名乗り。ブラウザのふりをすると弾く店があるので、そこはツール名をそのまま名乗る"""
    for i in range(tries):
        try:
            hd = {'User-Agent': ua or UA, 'Accept': 'text/html', 'Accept-Language': 'ja,en;q=0.8'}
            if cookie:
                hd['Cookie'] = cookie
            r = urllib.request.Request(url, headers=hd)
            return urllib.request.urlopen(r, timeout=90).read().decode(enc, 'replace')
        except Exception as e:
            log('  retry %d: %s' % (i + 1, e))
            _backoff(e, i)
    return ''


def page_url(kw, order, page):
    return 'https://www.cardrush-pokemon.jp/product-list?' + urllib.parse.urlencode(
        {'num': 100, 'img': 160, 'order': order, 'keyword': kw, 'Submit': '検索', 'page': page})


def parse_page(html):
    out = []
    for m in ITEM.finditer(html):
        seg = m.group(0)
        alt = ALT_IMG.search(seg)
        if not alt:
            continue
        p, s, mo = PRICE.search(seg), STOCK.search(seg), MODEL.search(seg)
        out.append({'pid': m.group(1), 'alt': alt.group(1),
                    'model': mo.group(1).strip() if mo else '',
                    'price': int(p.group(1).replace(',', '')) if p else 0,
                    'stock': s.group(2).strip() if s else '',
                    'soldout': bool(s and 'soldout' in s.group(1))})
    return out


def cr_scrape():
    """カードラッシュ。1ページ100件・最大100ページ（=1万件）で頭打ちになるので、
    価格の安い順と高い順の両方から取って重複を消す。

    短時間に叩きすぎると 403 で弾かれる。連続で失敗したら早めに諦めて、
    前回ぶんを使い回す（失敗を「全部売り切れた」と誤解しないため）"""
    items = {}
    miss = 0
    for kw in ('状態B', '状態C', '状態D'):
        # 状態Bは2万件を超えていて、安い順・高い順の1万件ずつでは真ん中の値段帯
        # （¥190〜¥380 あたり）が抜ける。両方とも100ページまで行ったら、
        # 並べ方を変えてもう2回取って穴を埋める（価格で絞る検索は無い）
        orders = ['asc', 'desc']
        full = 0
        while orders:
            order = orders.pop(0)
            for page in range(1, 101):
                h = fetch(page_url(kw, order, page))
                if not h:
                    miss += 1
                    log('%s %s p%d 取得失敗（%d回目）' % (kw, order, page, miss))
                    if miss >= 3:
                        log('  カードラッシュに繋がらないので今回は見送ります')
                        return []
                    continue
                miss = 0
                got = parse_page(h)
                for it in got:
                    items.setdefault(it['pid'], it)
                last = max([int(x) for x in re.findall(r'page=(\d+)"', h)] or [page])
                if page % 20 == 0 or page >= last:
                    log('  %s %s p%d/%d 累計%d' % (kw, order, page, last, len(items)))
                if page >= last or not got:
                    break
                time.sleep(.5)
            if order in ('asc', 'desc') and page >= 100:
                full += 1
        if full == 2:
            # 両方とも上限まで行った＝真ん中が抜けている。
            # キーワードを重ねるとAND検索になるので「状態B 190」のようにカード番号の分母
            # （{173/190} の 190、{DPBP#311} の DPBP、{旧裏}）で分けて、
            # 1万件の上限に当たらない大きさにしてから全部読む。
            # レアリティ（【-】【★】）で分けるのは、記号が検索に効かず全件が返るので使えない
            rars = collections.Counter()
            for it in items.values():
                if kw in it['alt']:
                    for r in re.findall(r'\{([^}]+)\}', it['alt'])[-1:]:
                        r = r.split('/')[-1] if '/' in r else re.split(r'[#\d]', r)[0]
                        r = r.strip()
                        if len(r) >= 2:
                            rars[r] += 1
            before = len(items)
            for rar in [r for r, _ in rars.most_common()]:
                sub = '%s %s' % (kw, rar)
                for order in ('asc', 'desc'):
                    for page in range(1, 101):
                        h = fetch(page_url(sub, order, page))
                        if not h:
                            miss += 1
                            if miss >= 3:
                                log('  カードラッシュに繋がらないので今回は見送ります')
                                return []
                            continue
                        miss = 0
                        got = parse_page(h)
                        for it in got:
                            items.setdefault(it['pid'], it)
                        last = max([int(x) for x in re.findall(r'page=(\d+)"', h)] or [page])
                        if page >= last or not got:
                            break
                        time.sleep(.5)
                    if page < 100:
                        break           # 1回で全部読めた。逆順は要らない
            log('  %s をカード番号の分母%d種に分けて取り直し +%d件（累計%d）'
                % (kw, len(rars), len(items) - before, len(items)))
    out = []
    for it in items.values():
        m = ALT.match(it['alt'])
        if not m:
            continue
        cond = m.group(1)
        if cond not in ('状態B', '状態C', '状態D'):
            continue
        out.append({
            'shop': 'CR', 'pid': it['pid'], 'cond': cond[-1],
            'url': 'https://www.cardrush-pokemon.jp/product/' + it['pid'],
            'name': m.group(2), 'rarity': m.group(3),
            'num': m.group(4).strip().upper(), 'setcode': it.get('model') or '',
            'settitle': '', 'price': it['price'],
            'stock': int(re.sub(r'\D', '', it['stock']) or 0), 'soldout': it['soldout']})
    log('  カードラッシュ 状態B/C/D %d件' % len(out))
    seen = {it['pid'] for it in out}
    out += [it for it in cr_daily() if it['pid'] not in seen]
    return out


CR_DAILY = 'https://www.cardrush-pokemon.jp/page/84'
CR_NAME = re.compile(r'^(?:〔([^〕]*)〕)?(.*?)【([^】]*)】\{([^}]*)\}\s*$')


def cr_daily():
    """「本日の入荷・値下カード」（page/84）。状態B/C/Dの検索では見えない
    状態A・A-の新着と値下げがここに出る。ページの中に
    [商品番号, 名前, 画像, 値段, 在庫, 値下げ前の値段, 新着か] の並びで全部入っている。
    ここにしか出ない状態A・A-の行は、ページから消えても「売れた」にはしない（build側）"""
    h = fetch(CR_DAILY, tries=2)
    k = h.find('const products=')
    if k < 0:
        log('  カードラッシュ 本日の入荷・値下: 読めませんでした')
        return []
    try:
        arr, _ = json.JSONDecoder().raw_decode(h[k + len('const products='):])
    except Exception:
        log('  カードラッシュ 本日の入荷・値下: 中身を読めませんでした')
        return []
    out, nnew, ndown = [], 0, 0
    for x in arr:
        try:
            pid, name, img, price, stock, old, arrival = x[:7]
        except ValueError:
            continue
        m = CR_NAME.match(str(name))
        if not m:
            continue
        if any(w in str(name) for w in ('PSA', '鑑定', '状態難', 'ARS', 'BGS')):
            continue
        cond = (m.group(1) or '').strip()
        if cond in ('状態B', '状態C', '状態D'):
            letter, cnd = cond[-1], ''
        elif cond in ('', '状態A', '状態A-'):
            letter, cnd = 'A', (cond[2:] if cond else 'A')
        else:
            continue
        nnew += 1 if arrival else 0
        ndown += 1 if old and old > price else 0
        out.append({
            'shop': 'CR', 'pid': str(pid), 'cond': letter, 'cnd': cnd,
            'url': 'https://www.cardrush-pokemon.jp/product/%s' % pid,
            'name': m.group(2), 'rarity': m.group(3),
            'num': m.group(4).strip().upper(), 'setcode': '',
            'settitle': '', 'price': int(price or 0),
            'stock': int(stock or 0), 'soldout': not stock})
    log('  カードラッシュ 本日の入荷・値下 %d件（新着%d・値下げ%d）' % (len(out), nnew, ndown))
    return out


# ── トレカキャンプ（Shopify） ─────────────────────────
TC = 'https://torecacamp-pokemon.com'
# 「094/106」だけでなく、DP期の「DPBP#161」も番号として扱う（DB側も同じ書き方）
TC_NUM = re.compile(r'(?<![0-9A-Za-z/#])(?:[0-9A-Za-z]{1,4}/[0-9A-Za-z\-]{1,6}|[A-Za-z]{2,6}#\d{1,4})(?![0-9A-Za-z/])')
TC_SKIP = ('海外版', '英語版', '鑑定品', 'PSA', 'ARS', '韓国版', '北米版', '中国語')
TC_SKIP_TITLE = ('未開封', 'BOX', 'ボックス', 'デッキケース', 'スリーブ', 'プレイマット')
TC_CODE = re.compile(r'^[0-9A-Za-z][0-9A-Za-z\-_]{0,9}$')
# 商品名のうしろに付くレアリティ表記（「キテルグマ R」「ねがいのバトン UR (K)」）
TC_RARITY = {'C', 'U', 'R', 'RR', 'RRR', 'SR', 'HR', 'UR', 'AR', 'SAR', 'CHR', 'CSR',
             'K', 'PR', 'TR', 'ACE', 'SP', 'SSR', 'S', 'H', 'P', 'A', 'LEGEND', 'PROMO',
             # 新しい弾の特別なレアリティ（ブラックボルト/ホワイトフレアのBWR、
             # MEGAのMUR・MA、151/RGBなど）。抜けていると名前が「ゼクロムex BWR」になって当たらない
             'BWR', 'MUR', 'FUR', 'MA', 'RGB', 'CP', 'D',
             '●', '◆', '★', '☆', '-'}


def _backoff(e, i):
    """429（叩きすぎ）は数十秒あける。短い間隔で粘ると余計に閉じられる"""
    code = getattr(e, 'code', 0)
    if code in (429, 403, 503):
        wait = 0
        try:
            wait = int((e.headers or {}).get('Retry-After') or 0)
        except Exception:
            wait = 0
        # Retry-After をそのまま信じると、503のときに1時間寝てしまう。
        # 4回で4時間止まり、巡回が終わらずリストが何日も古いままになっていた。
        # 待つのは2分まで。それでも駄目な店は諦めて、前回のぶんを残す
        time.sleep(min(120, max(wait, 20 * (i + 1))))
        return True
    time.sleep(2 + i * 3)
    return False


def tc_json(path, tries=4):
    """トレカキャンプは curl で取る。

    PythonのurllibだとTLSの指紋で弾かれるらしく、同じURL・同じヘッダでも
    curlは200、urllibは429を返し続ける（時間をあけても変わらない）。
    Windows標準の curl.exe を使えば普通に取れる。
    """
    global TC_LAST
    url = TC + path
    TC_LAST = ''
    for i in range(tries):
        try:
            r = subprocess.run(
                ['curl', '-sS', '--compressed', '-m', '90', '-w', '\n%{http_code}',
                 # 晴れる屋2と同じShopify。ブラウザのふりは403で門前払いになる
                 '-A', UA_TOOL, '-H', 'Accept: application/json', url],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120, creationflags=NOWIN)
            out = r.stdout.decode('utf-8', 'replace')
            code = out.rsplit('\n', 1)[-1].strip()
            body = out.rsplit('\n', 1)[0]
            TC_LAST = code
            if code == '200' and body.strip():
                return json.loads(body)
            log('  retry %d: HTTP %s' % (i + 1, code or '?'))
            if i + 1 >= tries:
                break
            time.sleep(max(20 * (i + 1), 20) if code in ('429', '403', '503') else 3)
        except Exception as e:
            log('  retry %d: %s' % (i + 1, e))
            time.sleep(3 + i * 3)
    return {}


def tc_parse(p, settitle):
    """「ニドラン♀ ● 1st2 002/048 【アンリミ】」のような商品名をほどく"""
    title = p.get('title') or ''
    tags = p.get('tags') or []
    if 'ポケモンカードシングル' not in tags and not settitle:
        return None
    # 海外版などはタグにも出るので両方見る。「BOX」は収録弾名（エクストラ
    # レギュレーションBOX）にも入っているので、商品名だけで判定する
    if any(w in title + ' ' + ' '.join(tags) for w in TC_SKIP):
        return None
    if any(w in title for w in TC_SKIP_TITLE):
        return None
    notes = re.findall(r'【([^】]*)】', title)
    core = re.sub(r'【[^】]*】', '', title).strip()
    ms = list(TC_NUM.finditer(core))
    if ms:
        m = ms[-1]
        num = m.group(0).upper()
        toks = core[:m.start()].split()
    else:
        # 番号が無い商品（「パチリス DP4」など）。セット記号＋名前で引く
        num = ''
        toks = core.split()
        if len(toks) < 2 or not TC_CODE.match(toks[-1]):
            return None
    if len(toks) < 2:
        return None
    setcode = toks[-1]
    head = toks[:-1]
    # 名前そのものがレアリティ表記と同じカード（トレーナーの「N」など）を
    # 消さないよう、2つ以上あるときだけ落とす
    while len(head) > 1 and head[-1].strip('()') in TC_RARITY:
        head = head[:-1]
    name = ' '.join(head)
    if not name:
        return None
    cond = 'A'
    for nt in notes:
        if nt.startswith('状態') and len(nt) > 2:
            cond = nt[2:].strip()          # 「A-」「B+」まで含めて持つ
    if not cond or cond[0] not in ('A', 'B', 'C', 'D'):
        cond = 'A'
    disp = name + (' (' + '/'.join(n for n in notes if not n.startswith('状態')) + ')' if
                   [n for n in notes if not n.startswith('状態')] else '')
    vs = p.get('variants') or []
    out = []
    for v in vs:
        try:
            price = int(float(v.get('price') or 0))
        except Exception:
            price = 0
        if not price:
            continue
        # 状態ごとにvariantが分かれている商品は、variant名から状態を取る。
        # 店は A / A- / B+ / B / B- / C / D の7段階なので、そのまま拾う
        mc = re.search(r'状態\s*([A-D][+\-]?)', v.get('title') or '')
        vfull = mc.group(1) if mc else cond
        vcond = vfull[0]
        # variantが1つだけの商品（古い形）は、これまでと同じ番号のままにする
        pid = 'tc' + str(p.get('id')) + ('-' + str(v.get('id')) if len(vs) > 1 else '')
        # 店が出した日。状態別に分かれている商品は variant のほうが実態に近い
        listed = (v.get('created_at') or p.get('published_at')
                  or p.get('created_at') or '')[:10]
        out.append({
            'shop': 'TC', 'pid': pid, 'cond': vcond, 'vid': str(v.get('id') or ''),
            'url': TC + '/products/' + (p.get('handle') or ''),
            'name': disp,
            'rarity': '', 'num': num, 'setcode': setcode,
            'settitle': settitle, 'price': price, 'listed': listed,
            'cnd': vfull,
            'stock': 0, 'soldout': not v.get('available')})
    return out or None


TC_LAST = ''
TC_CACHE = os.path.join(HERE, '_tc_cache.json')
# 読まなくていいコレクション。カードは収録弾のコレクションに全部入っているので、
# 「All」（5.7万件・229ページ）や「新入荷」を読むのは丸ごと二度手間だった。
# 海外版・サプライ・グッズ・鑑定品はそもそも対象外
TC_COL_SKIP = ('英語版', '海外版', '多言語', '中国', '韓国', '鑑定', 'PSA',
               'デッキシールド', 'デッキケース', 'プレイマット', 'スリーブ', 'ダメカン',
               '汎用', 'サプライ', 'アパレル', 'フィギュア', 'ぬいぐるみ', 'グッズ', '雑貨',
               'ファイル', 'リフィル', 'ディスプレイ', 'ストレージ', 'カードボックス',
               '新品', '未開封', '絶版パック', 'ブースターパック', 'マスターキット')
TC_COL_DUP = ('all', '新入荷', '新着商品', '最新弾', 'sale', 'ピカチュウ')
# 1回の巡回で読むページ数の上限と間隔。以前は1回で約870ページを1秒おきに読み、
# 12/23から何日も締め出された。何回かに分けて全体を回す
TC_BUDGET_FULL, TC_BUDGET_LIGHT = 220, 90
TC_GAP = 2.5
TC_KEEP_DAYS = 5          # これより長く読めていないコレクションは出さない（売り切れが残るので）


def _tc_target(col):
    t = col.get('title') or ''
    if not col.get('products_count'):
        return False
    if t.strip().lower() in TC_COL_DUP:
        return False
    if any(w in t for w in TC_COL_SKIP):
        return False
    # 「XY / BOX」「サン&ムーン / BOX」は未開封品の棚。
    # 「MMB / メガマスターデッキビルドBOX …」はシングルの収録弾なので残す
    if re.search(r'/\s*BOX\s*$', t):
        return False
    return True


def tc_scrape():
    """コレクション（収録弾）ごとに読み、結果を _tc_cache.json に覚えておく。

    1回の巡回では上限ページまでしか読まない。店側で中身が変わったコレクション
    （updated_at・件数が前回と違う）を先に、そのあと読んでから古い順に読む。
    429が1回でも返ったら、そこでやめる（粘ると締め出しが長引く）"""
    try:
        cache = json.load(io.open(TC_CACHE, encoding='utf-8'))
    except Exception:
        cache = {}
    cols = []
    for page in range(1, 6):
        d = tc_json('/collections.json?limit=250&page=%d' % page, tries=2)
        c = d.get('collections') or []
        if not c:
            break
        cols += c
        time.sleep(TC_GAP)
    if not cols:
        log('  トレカキャンプの一覧が取れないので今回は見送ります（HTTP %s）' % (TC_LAST or '?'))
        return []
    targets = [c for c in cols if _tc_target(c)]
    alive = {c.get('handle') for c in targets}
    for h in list(cache):
        if h not in alive:
            del cache[h]                  # 店がなくしたコレクション
    now = time.time()

    def changed(c):
        e = cache.get(c.get('handle'))
        return (not e or e.get('u') != c.get('updated_at')
                or e.get('n') != c.get('products_count'))
    def order(c):
        e = cache.get(c.get('handle'))
        if not e:
            return (1, -_ts(c.get('updated_at')))
        # 2日以上読んでいないものを最優先。毎晩ほとんどのコレクションが「変わった」に
        # なるので、そうしないと変わらない弾がいつまでも読まれず古くなる
        if now - e.get('t', 0) > 2 * 86400:
            return (0, e.get('t', 0))
        if changed(c):
            return (2, -_ts(c.get('updated_at')))
        return (3, e.get('t', 0))
    targets.sort(key=order)
    budget = TC_BUDGET_LIGHT if '--light' in sys.argv else TC_BUDGET_FULL
    nchg = sum(1 for c in targets if changed(c))
    log('  トレカキャンプ コレクション %d件（読む対象 %d・変わったもの %d）／今回は最大%dページ'
        % (len(cols), len(targets), nchg, budget))
    used, ncol, stopped = 0, 0, False
    for col in targets:
        h = col.get('handle') or ''
        need = max(1, (int(col.get('products_count') or 0) + 249) // 250)
        if used + need > budget and ncol:
            break
        # 「#neo1_金、銀、新世界へ…」のような弾名。旧裏の絞り込みに使う
        settitle = (col.get('title') or '').split('/')[0].strip()
        got_items, ok = [], True
        for page in range(1, 21):
            d = tc_json('/collections/%s/products.json?limit=250&page=%d'
                        % (urllib.parse.quote(h, safe=''), page), tries=1)
            used += 1
            if not d:
                ok = False
                break
            ps = d.get('products') or []
            for p in ps:
                got = tc_parse(p, settitle)
                if got:
                    got_items += got      # 状態ごとに複数入ることがある
            if len(ps) < 250:
                break
            time.sleep(TC_GAP)
        if not ok:
            if TC_LAST in ('429', '403', '503'):
                log('  トレカキャンプに「アクセスが多すぎる」と言われたので、ここでやめます'
                    '（HTTP %s・%dページ目）' % (TC_LAST, used))
                stopped = True
                break
            continue                      # そのコレクションだけ次回にまわす
        cache[h] = {'u': col.get('updated_at'), 'n': col.get('products_count'),
                    't': now, 'items': got_items}
        ncol += 1
        time.sleep(TC_GAP)
    if ncol:
        tmp = TC_CACHE + '.tmp'
        with io.open(tmp, 'w', encoding='utf-8') as f:
            json.dump(cache, f, ensure_ascii=False)
        os.replace(tmp, TC_CACHE)
    fresh = [h for h in alive if h in cache and now - cache[h].get('t', 0) < TC_KEEP_DAYS * 86400]
    log('  トレカキャンプ 今回 %dコレクション・%dページ読みました%s／覚えている %d/%d'
        % (ncol, used, '（途中でやめた）' if stopped else '', len(fresh), len(alive)))
    if not ncol:
        return []                         # 何も新しく読めていない。前回のぶんを残す
    # 覚えているのが全体の9割に満たないうちは出さない（出すと読めていない弾のカードが
    # リストから消える）。最初の数回はここで貯めるだけになる
    if len(fresh) < len(alive) * 0.9:
        log('  トレカキャンプはまだ全体の%d%%しか読めていないので、今回は前回のぶんを残します'
            % (100 * len(fresh) // max(1, len(alive))))
        return []
    items = {}
    # 同じ商品が複数のコレクションに入っているので、新しく読んだほうを残す
    for h in sorted(fresh, key=lambda h: cache[h].get('t', 0)):
        for it in cache[h]['items']:
            items[it['pid']] = it
    out = list(items.values())
    log('  トレカキャンプ %d件（状態ごと）' % len(out))
    return out


def _ts(s):
    try:
        return datetime.datetime.fromisoformat(s or '').timestamp()
    except Exception:
        return 0


# ── トレトク ─────────────────────────────────────────
TT = 'https://www.toretoku.jp'
TT_LIST = re.compile(r'<ul class="resultList[^"]*">(.*?)</ul>', re.S)
TT_ITEM = re.compile(r'<li class="list">.*?(?=<li class="list">|\Z)', re.S)
TT_MODEL = re.compile(r'^(\S+)\s+(\d[0-9A-Za-z\-]*/[0-9A-Za-z\-]+)$')


def tt_get(url, tries=4):
    for i in range(tries):
        try:
            r = urllib.request.Request(url, headers={
                'User-Agent': UA, 'Accept': 'text/html', 'Accept-Language': 'ja'})
            return urllib.request.urlopen(r, timeout=90).read().decode('utf-8', 'replace')
        except Exception as e:
            log('  retry %d: %s' % (i + 1, e))
            _backoff(e, i)
    return ''


def tt_parse(seg, cattitle):
    def g(pat):
        m = re.search(pat, seg, re.S)
        return m.group(1) if m else ''
    def clean(x):
        return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', '', x)).strip()
    pid = g(r'/item/details/(\d+)')
    name = clean(g(r'<p class="name">(.*?)</p>'))
    if not pid or not name:
        return None
    if '日本語' not in clean(g(r'<p class="language">(.*?)</p>')):
        return None                      # 日本語版だけ
    model = clean(g(r'<p class="modelNumber">(.*?)</p>'))
    setcode, num = '', ''
    m = TT_MODEL.match(model)
    if m:
        setcode, num = m.group(1), m.group(2).upper()
    elif model:
        setcode = model.split()[0]       # 「旧1 No.025」= 旧裏。番号は使えない
    try:
        price = int(clean(g(r'<div class="price.*?</span>\s*([\d,]+)\s*<small>')).replace(',', ''))
    except Exception:
        price = 0
    if not price:
        return None
    stock = 0
    ms = re.search(r'在庫数[：:]\s*(\d+)', clean(g(r'<div class="number[^"]*">(.*?)</div>')))
    if ms:
        stock = int(ms.group(1))
    img = g(r'<img src="([^"]+)"')
    if img.startswith('/'):
        img = TT + img
    rank = g(r'rankIcon rank([A-Z])') or 'A'
    return {'shop': 'TT', 'pid': 'tt' + pid, 'cond': rank if rank in 'ABCD' else 'A',
            'url': TT + '/item/details/' + pid, 'name': name, 'rarity': '',
            'num': num, 'setcode': setcode, 'settitle': cattitle,
            'price': price, 'stock': stock, 'soldout': stock <= 0, 'img': img}


def tt_scrape():
    """トレトク。ポケモンのカテゴリを1つずつ、1ページ250件でたどる"""
    top = tt_get(TT + '/pokemon')
    cats, seen = [], set()
    for m in re.finditer(r'<a[^>]+href="(https://www\.toretoku\.jp/category/40/\d+/\d+)"[^>]*>(.*?)</a>',
                         top, re.S):
        url = m.group(1)
        title = re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', '', m.group(2))).strip()
        if url in seen or not title:
            continue
        seen.add(url)
        cats.append((url, title))
    log('  トレトク カテゴリ %d件' % len(cats))
    if not cats:
        return []
    items, miss = {}, 0
    for i, (url, title) in enumerate(cats):
        for page in range(1, 21):
            h = tt_get('%s?number=250&page=%d' % (url, page))
            if not h:
                miss += 1
                if miss >= 3:
                    log('  トレトクに繋がらないので今回は見送ります')
                    return []
                break
            miss = 0
            body = TT_LIST.search(h)
            if not body:
                break
            got = TT_ITEM.findall(body.group(1))
            for seg in got:
                it = tt_parse(seg, title)
                if it and it['pid'] not in items:
                    items[it['pid']] = it
            if len(got) < 250:
                break
            time.sleep(.3)
        if (i + 1) % 50 == 0:
            log('  トレトク %d/%d カテゴリ 累計%d件' % (i + 1, len(cats), len(items)))
        time.sleep(.25)
    log('  トレトク %d件' % len(items))
    return list(items.values())


# ── 福福トレカ（カラーミーショップ） ──────────────────
FF = 'https://pokemon.fukufukutoreka.com'
FF_ITEM = re.compile(r'<li class="product-list__item">.*?(?=<li class="product-list__item">|</ul>)', re.S)
# 「いちげきウーラオスV(075/070)[SA]【S5I】」…名前・番号・レアリティ・収録弾が全部入っている
FF_TITLE = re.compile(r'^(.*?)[(（]([^)）]*)[)）]\s*[\[［]([^\]］]*)[\]］]\s*【([^】]*)】')
FF_SKIP = ('PSA', '鑑定', 'ARS', '未開封', 'BOX', '英語版', '海外版', '韓国版')


def ff_scrape():
    """福福トレカ。カテゴリ（収録弾）ごとに1回ずつ、1ページ210件で全部取れる。
    状態の区分は無いので、すべて通常品(A)として扱う"""
    top = fetch(FF + '/')
    if not top:
        log('  福福トレカに繋がりません')
        return []
    cats = sorted({int(x) for x in re.findall(r'/products/list\?category_id=(\d+)', top)})
    log('  福福トレカ カテゴリ %d件' % len(cats))
    items, miss = {}, 0
    for i, cid in enumerate(cats):
        h = fetch('%s/products/list?category_id=%d&disp_number=5' % (FF, cid))
        if not h:
            miss += 1
            if miss >= 3:
                log('  福福トレカに繋がらないので今回は見送ります')
                return []
            continue
        miss = 0
        for seg in FF_ITEM.findall(h):
            m = re.search(r'/products/detail/(\d+)', seg)
            t = re.search(r'title--name text-link"[^>]*>([^<]+)<', seg)
            if not m or not t:
                continue
            pid = m.group(1)
            if pid in items:
                continue
            title = t.group(1).strip()
            if any(w in title for w in FF_SKIP):
                continue
            mt = FF_TITLE.match(title)
            if not mt:
                continue
            p = re.search(r'--price">[￥¥]?([\d,]+)', seg)
            if not p:
                continue
            st = re.search(r'<span>/(\d+)</span>', seg)
            items[pid] = {
                'shop': 'FF', 'pid': 'ff' + pid, 'cond': 'A',
                'url': FF + '/products/detail/' + pid,
                'name': mt.group(1).strip(), 'rarity': mt.group(3).strip(),
                'num': mt.group(2).strip().upper(), 'setcode': mt.group(4).strip(),
                'settitle': '', 'price': int(p.group(1).replace(',', '')),
                'stock': int(st.group(1)) if st else 0,
                'soldout': 'add_cart' not in seg}
        if (i + 1) % 40 == 0:
            log('  福福トレカ %d/%d カテゴリ 累計%d件' % (i + 1, len(cats), len(items)))
        time.sleep(.4)
    log('  福福トレカ %d件' % len(items))
    return list(items.values())


# ── ここから下は追加の店 ──────────────────────────────
# どの店も、返すのは同じ形の辞書:
#   shop / pid / cond / url / name / rarity / num / setcode / settitle /
#   price / stock / soldout
# 画像は手元のDBのものを使うので、店から取る必要はない。

# カード以外（未開封・オリパ・鑑定品・海外版）は買い得リストの対象外。
# 「パック」は収録弾の名前にも出るので入れない
SKIP_WORDS = ('PSA', '鑑定', 'ARS', '未開封', 'BOX', 'ボックス', '英語版', '海外版',
              '韓国版', '中国語', '北米版', '福袋', 'オリパ', 'くじ',
              'スリーブ', 'デッキケース', 'プレイマット', 'サプライ')


def curl_text(url, accept='text/html', data=None, tries=4):
    """外の店は curl に任せる。

    Pythonのurllibだと店によってはTLSの指紋で弾かれる（トレカキャンプで実際にあった）。
    data を渡すと JSON の POST になる（オルタのGraphQL用）。
    """
    args = ['curl', '-sS', '-L', '--compressed', '-m', '90', '-w', '\n%{http_code}',
            '-A', UA, '-H', 'Accept: ' + accept, '-H', 'Accept-Language: ja,en;q=0.8']
    tmp = ''
    if data is not None:
        # 日本語を含むので、コマンドラインに直接書かずファイル経由で渡す
        tmp = os.path.join(HERE, '_post_%d.json' % os.getpid())
        with io.open(tmp, 'w', encoding='utf-8') as f:
            f.write(json.dumps(data, ensure_ascii=False))
        args += ['-H', 'Content-Type: application/json', '--data-binary', '@' + tmp]
    args.append(url)
    try:
        for i in range(tries):
            try:
                r = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   timeout=120, creationflags=NOWIN)
                out = r.stdout.decode('utf-8', 'replace')
                code = out.rsplit('\n', 1)[-1].strip()
                body = out.rsplit('\n', 1)[0]
                if code == '200' and body.strip():
                    return body
                if code == '404':
                    return ''        # 存在しないページ。待っても現れない
                log('  retry %d: HTTP %s %s' % (i + 1, code or '?', url[:70]))
                time.sleep(max(20 * (i + 1), 20) if code in ('429', '403', '503') else 3)
            except Exception as e:
                log('  retry %d: %s' % (i + 1, e))
                time.sleep(3 + i * 3)
    finally:
        if tmp and os.path.exists(tmp):
            try:
                os.remove(tmp)
            except Exception:
                pass
    return ''


def curl_json(url, data=None, tries=4):
    body = curl_text(url, 'application/json', data, tries)
    if not body:
        return {}
    try:
        return json.loads(body)
    except Exception:
        log('  JSONとして読めません: %s' % url[:70])
        return {}


def zero_strip(code):
    """店によって収録弾の記号がゼロ埋めされている（m06a）。
    手元のDBは公式表記（M6a）なので、英字の直後のゼロだけを落とす。
    『SPROMO-100』のような数字は触らない"""
    return re.sub(r'(?<=[A-Z])0+(?=\d)', '', (code or '').upper())


# ── BIGWEB（公開APIをそのまま読む） ───────────────────
BW_API = 'https://api.bigweb.co.jp/products'
BW_VIEW = 'https://www.bigweb.co.jp/ja/products/pokemon/cardViewer/'
BW_GAME = 170                     # ポケモンカードゲーム
BW_SET = re.compile(r'^【([^】]+)】\s*(.*)$')
BW_NUM = re.compile(r'[(（]\s*([0-9A-Za-z]{1,4}/[0-9A-Za-z\-]{1,8})\s*[)）]')
BW_STATE = re.compile(r'【状態\s*([A-D])')
JP_CHAR = re.compile(r'[ぁ-んァ-ヶ一-龥]')


def bw_cond(it):
    """『プレイ用』＝そのまま使える、『特価[傷含む]』＝キズあり。
    旧裏の高額品だけは【状態B+】のように別途書かれるので、そちらを優先する"""
    txt = ' '.join(str(it.get(k) or '') for k in ('name', 'comment', 'sale_words', 'description'))
    m = BW_STATE.search(txt)
    if m:
        return m.group(1)
    w = ((it.get('condition') or {}).get('web') or '')
    return 'C' if ('傷' in w or '特価' in w) else 'A'


def bw_scrape():
    """BIGWEB。1ページ100件のJSONを最後まで読むだけ。
    旧裏・e・ADV まで在庫があり、収録弾の記号が商品側に入っているのが強み"""
    first = curl_json('%s?game_id=%d&page=1' % (BW_API, BW_GAME))
    pg = first.get('pagenate') or {}
    pages = pg.get('pageCount') or 0
    if not pages:
        log('  BIGWEBのAPIが読めません')
        return []
    log('  BIGWEB %dページ（在庫切れ含め%d件）' % (pages, pg.get('count') or 0))
    items = {}
    for p in range(1, pages + 1):
        d = first if p == 1 else curl_json('%s?game_id=%d&page=%d' % (BW_API, BW_GAME, p))
        got = d.get('items') or []
        if not got and p > 1:
            log('  BIGWEB %dページ目が空。ここで打ち切ります' % p)
            break
        for it in got:
            if it.get('is_sold_out') or (it.get('stock_count') or 0) <= 0:
                continue
            if it.get('is_box') or it.get('is_supply') or it.get('is_preorder_item'):
                continue
            price = int(it.get('price') or 0)
            if price <= 0:
                continue
            name = (it.get('name') or '').strip()
            if not name or any(w in name for w in SKIP_WORDS):
                continue
            # 日本語版のコレクションなので、英語名だけの商品（海外版）は入れない
            if not JP_CHAR.search(name):
                continue
            slip = ((it.get('cardset') or {}).get('slip') or '').strip()
            if any(w in slip for w in SKIP_WORDS):
                continue
            m = BW_SET.match(slip)
            code, title = (m.group(1), m.group(2)) if m else ('', slip)
            mn = BW_NUM.search(it.get('comment') or '') or BW_NUM.search(name)
            pid = 'bw%s' % it.get('id')
            items[pid] = {
                'shop': 'BW', 'pid': pid, 'cond': bw_cond(it),
                'url': BW_VIEW + str(it.get('id')),
                'name': BW_NUM.sub('', name).strip(),
                'rarity': ((it.get('rarity') or {}).get('web') or '').strip(),
                'num': mn.group(1).upper() if mn else '',
                # 【MBG/MBD】のように2弾ぶん書かれることがあるので先頭だけ見る
                'setcode': zero_strip(code.split('/')[0].strip()),
                'settitle': title, 'price': price,
                'stock': int(it.get('stock_count') or 0), 'soldout': False,
                # 店の商品画像。晴れる屋2から商品が消えて画像が404になったカードの代わりに出す
                'simg': (it.get('image') or '').strip()}
        if p % 50 == 0:
            log('  BIGWEB %d/%dページ 在庫あり%d件' % (p, pages, len(items)))
        time.sleep(.2)
    log('  BIGWEB %d件' % len(items))
    return list(items.values())


# ── 遊々亭（収録弾ごとの静的ページ） ───────────────────
YY = 'https://yuyu-tei.jp'
YY_VERS = re.compile(r'name="vers\[\]"[^>]*value="([a-z0-9_\-]+)"')
YY_BLOCK = re.compile(r'<div\s+class="(card-product[^"]*)"(.*?)'
                      r'(?=<div\s+class="card-product|<footer|</body)', re.S)
YY_IMG = re.compile(r'<img\s+src="https://card\.yuyu-tei\.jp/[^"]*"\s+alt="([^"]*)"')
YY_PRICE = re.compile(r'([\d,]+)\s*円')
YY_HID = re.compile(r'value="([^"]*)"\s+class="cart_(cid|ver|kizu)"')
# 在庫は「◯」（潤沢）か「2 点」（残りわずか）か「×」（売切）の3通り
YY_ZAIKO = re.compile(r'在庫\s*:\s*([^<]*)<')
# alt は「134/103 FUR ミュウツーex」の形（番号・レアリティ・カード名）
YY_ALT = re.compile(r'^(\S+/\S+)\s+(\S+)\s+(.+)$')


def yy_scrape():
    """遊々亭。収録弾ごとに1ページで全部載っているので、弾の数だけ取る。
    キズありは cart_kizu=1 で区別されている"""
    top = fetch(YY + '/sell/poc/s/m06a')
    if not top:
        log('  遊々亭に繋がりません')
        return []
    vers = []
    for v in YY_VERS.findall(top):
        if v not in vers:
            vers.append(v)
    if not vers:
        log('  遊々亭の収録弾リストが読めません')
        return []
    # キズあり品は弾のページには出ず、この一覧にだけ載る
    vers.append('damage')
    log('  遊々亭 収録弾 %d件（＋キズあり一覧）' % (len(vers) - 1))
    items, miss = {}, 0
    for i, v in enumerate(vers):
        h = top if v == 'm06a' else fetch('%s/sell/poc/s/%s' % (YY, v))
        if not h:
            miss += 1
            if miss >= 5:
                log('  遊々亭に繋がらないので今回は見送ります')
                return []
            continue
        miss = 0
        code = zero_strip(v)
        for cls, seg in YY_BLOCK.findall(h):
            if 'sold-out' in cls:
                continue
            alt = YY_IMG.search(seg)
            if not alt:
                continue
            ma = YY_ALT.match(alt.group(1).strip())
            if not ma:
                continue
            hid = dict((k, val) for val, k in YY_HID.findall(seg))
            cid = hid.get('cid') or ''
            if not cid:
                continue
            p = YY_PRICE.search(seg)
            if not p:
                continue
            z = YY_ZAIKO.search(seg)
            zt = (z.group(1).strip() if z else '')
            if not zt or zt[0] in '×xX':
                continue
            digits = re.sub(r'\D', '', zt)
            kizu = (hid.get('kizu') or '0') != '0'
            # キズありの一覧（/s/damage）は弾がばらばらなので、
            # ページではなく商品じたいが持っている弾を見る
            ver = hid.get('ver') or v
            pid = 'yy%s-%s%s' % (ver, cid, 'k' if kizu else '')
            name = ma.group(3).strip()
            if any(w in name for w in SKIP_WORDS):
                continue
            items[pid] = {
                'shop': 'YY', 'pid': pid, 'cond': 'C' if kizu else 'A',
                # キズありは …/damage が商品ページ（通常品のページでは買えない）
                'url': '%s/sell/poc/card/%s/%s%s' % (YY, ver, cid, '/damage' if kizu else ''),
                'name': name, 'rarity': ma.group(2).strip(),
                'num': ma.group(1).strip().upper(), 'setcode': zero_strip(ver) or code,
                'settitle': '', 'price': int(p.group(1).replace(',', '')),
                'stock': int(digits) if digits else 9, 'soldout': False}
        if (i + 1) % 50 == 0:
            log('  遊々亭 %d/%d弾 累計%d件' % (i + 1, len(vers), len(items)))
        if over_budget():
            log('  遊々亭 時間切れ。%d/%d弾で切り上げます' % (i + 1, len(vers)))
            break
        time.sleep(.8)      # 429を出されるようになったので間隔を広げた
    log('  遊々亭 %d件' % len(items))
    return list(items.values())


# ── トレコロ（カードボックス／ecbeing） ───────────────
TR = 'https://www.torecolo.jp'
TR_MENU = TR + '/side_menu/pc_side_menu.html'
TR_CAT = re.compile(r'/shop/c/(c1074\d{2,6})/')
TR_CODE = re.compile(r'/shop/g/g([^/"]+)/')
TR_NAME = re.compile(r'js-enhanced-ecommerce-goods-name"[^>]*>([^<]+)<')
TR_TITLE = re.compile(r'data-category="([^"(]*)')
TR_RAR = re.compile(r'goods-category ellipsis line\d">([^<]*)<')
TR_PRICE = re.compile(r'goods-price">\s*([\d,]+)\s*円')
TR_STOCK = re.compile(r'product-stock">在庫\s*<span>(\d+)</span>')
TR_VAR = re.compile(r'variation-name[^>]*>([^<]*)<')
# 商品コードは「135-103-M6A-B-K-SALE」＝ 番号・分母・収録弾・おまけの記号。
# 収録弾は「S8A-P」のようにハイフンを含むことがあるので、
# うしろから記号を落とすのではなく、前から記号に当たるまでを弾として読む
TR_FLAG = re.compile(r'^(?:B|K|N|A|C|D|KIZU|SALE\d*)$')


def tr_code(code):
    parts = (code or '').split('-')
    if len(parts) < 2:
        return '', ''
    if parts[1].isdigit():
        num, rest = '%s/%s' % (parts[0], parts[1]), parts[2:]
    else:
        num, rest = '', parts[1:]
    ver = []
    for seg in rest:
        if TR_FLAG.match(seg):
            break
        ver.append(seg)
    return num.upper(), zero_strip('-'.join(ver))


def tr_cond(var):
    """状態は「（商品状態・中古良品）」の形で書かれている"""
    if 'キズ' in var or '傷' in var or 'プレイ用' in var:
        return 'C'
    if '良品' in var:
        return 'B'
    return 'A'


def tr_category(cat):
    """1カテゴリぶんをめくる。取れなかったら False を返して呼び元に知らせる"""
    out = {}
    for page in range(1, 41):        # 1カテゴリ2000件で頭打ち
        url = '%s/shop/c/%s/%s' % (TR, cat, '?page=%d' % page if page > 1 else '')
        h = fetch(url, tries=2, ua=UA_TOOL)
        if not h:
            return out, False
        if 'メンテナンス中' in h[:3000] and 'block-thumbnail-t--goods' not in h:
            return out, False        # 門前払いのページ。0件を「最後まで来た」と取り違えない
        shown = 0                    # そのページに商品が並んでいたか（ページ送りの判断用）
        for seg in h.split('<dl class="block-thumbnail-t--goods')[1:]:
            mc = TR_CODE.search(seg)
            mn = TR_NAME.search(seg)
            mp = TR_PRICE.search(seg)
            if not (mc and mn and mp):
                continue
            code = mc.group(1)
            var = (TR_VAR.search(seg).group(1) if TR_VAR.search(seg) else '')
            pid = 'tr' + code
            if pid in out:
                continue
            shown += 1
            name = unicodedata.normalize('NFKC', mn.group(1)).strip()
            if not name or any(w in name for w in SKIP_WORDS):
                continue
            # 売り切れも「在庫 0」で一覧に出てくるのでここで落とす。
            # 数が書かれていないのは作りが変わったときなので、そのときも出さない
            ms = TR_STOCK.search(seg)
            stock = int(ms.group(1)) if ms else 0
            if stock <= 0:
                continue
            # キズあり在庫は一覧に「有／無」としか出ず、値段が分からないので扱わない
            num, setcode = tr_code(code)
            mr = TR_RAR.search(seg)
            mtt = TR_TITLE.search(seg)
            out[pid] = {
                'shop': 'TR', 'pid': pid, 'cond': tr_cond(var),
                'url': '%s/shop/g/g%s/' % (TR, code),
                'name': name,
                'rarity': unicodedata.normalize('NFKC', mr.group(1)).strip() if mr else '',
                'num': num.upper(), 'setcode': setcode,
                'settitle': (mtt.group(1).strip() if mtt else ''),
                'price': int(mp.group(1).replace(',', '')),
                'stock': stock, 'soldout': False}
        if shown == 0:
            break
        time.sleep(.2)
    return out, True


def tr_scrape():
    """トレコロ。収録弾ごとのカテゴリを1ページ50件でめくる。
    収録弾の記号が商品コードに入っているので、弾の取り違えが起きにくい。
    カテゴリが400近くあるので、何本か並行して読む"""
    menu = fetch(TR_MENU, ua=UA_TOOL)
    cats = sorted(set(TR_CAT.findall(menu or '')))
    if not cats:
        log('  トレコロのカテゴリ一覧が読めません')
        return []
    log('  トレコロ カテゴリ %d件' % len(cats))
    items, bad, done = {}, 0, 0
    with futures.ThreadPoolExecutor(max_workers=5) as ex:
        for f in futures.as_completed([ex.submit(tr_category, c) for c in cats]):
            try:
                got, ok = f.result()
            except Exception:
                got, ok = {}, False
            done += 1
            items.update(got)
            if not ok:
                bad += 1
            if done % 100 == 0:
                log('  トレコロ %d/%dカテゴリ 累計%d件' % (done, len(cats), len(items)))
    if bad:
        log('  トレコロ %dカテゴリは取れませんでした' % bad)
    log('  トレコロ %d件' % len(items))
    return list(items.values())


# ── PRICE BASE（futureshop） ──────────────────────────
PB = 'https://shop.price-base.com'
PB_CAT = re.compile(r'href="(/c/pokemon/[a-z0-9\-]+)"')
PB_LINK = re.compile(r'href="(/c/pokemon/[a-z0-9\-]+/[a-z0-9\-]+)"')
PB_NAME = re.compile(r'fs-c-productName__name">([^<]{1,90})<')
PB_PRICE = re.compile(r'fs-c-price__value">([\d,]+)<')
# 「ドガース（001/055）［C］【ADVシリーズ】」＝ 名前・番号・レアリティ・シリーズ
PB_TITLE = re.compile(r'^(.*?)[（(]([0-9A-Za-z]{1,4}/[0-9A-Za-z\-]{1,8})[）)]\s*'
                      r'[［\[]([^］\]]*)[］\]]\s*(?:【([^】]*)】)?')


PB_LD = re.compile(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', re.S)
PB_COND = re.compile(r'状態\s*([A-D])')


def pb_product(url):
    """商品ページの構造化データから、状態ごとの値段と在庫を読む。
    一覧の値段は売り切れの状態まで含めた最安値なので当てにならない"""
    h = fetch(url, tries=2)
    if not h:
        return None
    for blk in PB_LD.findall(h):
        try:
            d = json.loads(blk)
        except Exception:
            continue
        if d.get('@type') != 'ProductGroup':
            continue
        out = []
        for v in (d.get('hasVariant') or []):
            of = v.get('offers') or {}
            if 'InStock' not in str(of.get('availability') or ''):
                continue          # 売り切れの状態は出さない
            price = int(float(of.get('price') or 0))
            if price <= 0:
                continue
            mc = PB_COND.search(v.get('name') or '')
            out.append((mc.group(1) if mc else 'A', price))
        return out
    return None


def pb_links():
    """一覧をめくって、商品の場所（URL）と商品名だけを集める"""
    top = fetch(PB + '/c/pokemon')
    cats = sorted({c for c in PB_CAT.findall(top or '') if c.count('/') == 3})
    if not cats:
        log('  PRICE BASE のカテゴリ一覧が読めません')
        return {}
    log('  PRICE BASE カテゴリ %d件' % len(cats))
    found, miss = {}, 0
    for i, c in enumerate(cats):
        for page in range(1, 21):
            url = PB + c + ('?page=%d' % page if page > 1 else '')
            h = fetch(url)
            if not h:
                miss += 1
                if miss >= 5:
                    log('  PRICE BASE に繋がらないので今回は見送ります')
                    return {}
                break
            miss = 0
            added = 0
            for seg in h.split('fs-c-productListItem__image')[1:]:
                mn = PB_NAME.search(seg)
                ml = PB_LINK.search(seg)
                if not (mn and ml):
                    continue
                slug = ml.group(1)
                if slug in found:
                    continue
                added += 1
                # 一覧の「在庫切れ」は商品ごと。付いていれば状態A〜Dすべて在庫なし
                if '在庫切れ' in seg:
                    continue
                title = unicodedata.normalize('NFKC', mn.group(1)).strip()
                title = re.sub(r'^【[^】]*】\s*', '', title)
                if any(w in title for w in SKIP_WORDS):
                    continue
                mt = PB_TITLE.match(title)
                if not mt:
                    continue      # 番号が書かれていない商品は当てられないので捨てる
                found[slug] = (mt.group(1).strip(), mt.group(2).upper(),
                               (mt.group(3) or '').strip(), (mt.group(4) or '').strip())
            if added == 0:
                break
            time.sleep(.25)
        if (i + 1) % 50 == 0:
            log('  PRICE BASE %d/%dカテゴリ 商品%d件' % (i + 1, len(cats), len(found)))
    return found


def pb_scrape():
    """PRICE BASE。1商品に状態A〜Dがぶら下がっていて、一覧に出ている値段は
    売り切れの状態まで含めた最安値なので当てにならない。
    商品ページを見て、在庫のある状態だけを出す"""
    found = pb_links()
    if not found:
        return []
    log('  PRICE BASE 商品 %d件。状態ごとの在庫を見にいきます' % len(found))
    items, done = {}, 0
    with futures.ThreadPoolExecutor(max_workers=5) as ex:
        jobs = {ex.submit(pb_product, PB + slug): slug for slug in found}
        for f in futures.as_completed(jobs):
            slug = jobs[f]
            done += 1
            try:
                conds = f.result()
            except Exception:
                conds = None
            if not conds:
                continue          # 全部売り切れ、または読めなかった
            name, num, rar, settitle = found[slug]
            for cond, price in conds:
                pid = 'pb' + slug.rsplit('/', 1)[-1] + '-' + cond.lower()
                items[pid] = {
                    'shop': 'PB', 'pid': pid, 'cond': cond,
                    'url': PB + slug,
                    'name': name, 'rarity': rar, 'num': num,
                    'setcode': '', 'settitle': settitle,
                    # 一覧に残り枚数が出ないので「分からない」扱い（0）
                    'price': price, 'stock': 0, 'soldout': False}
            if done % 500 == 0:
                log('  PRICE BASE %d/%d商品 累計%d件' % (done, len(found), len(items)))
    log('  PRICE BASE %d件' % len(items))
    return list(items.values())


# ── カードショップオルタ（GraphQL） ───────────────────
OL = 'https://olta-tcg.com'
OL_Q = """query F($page:Int,$perPage:Int,$where:ProductFaceWhereInput){
  productFaces(page:$page,perPage:$perPage,where:$where){
    count pageCount
    items{ name code
      productSkus{ skuCode price stock }
      productTags{ name }
    }
  }
}"""
# 商品名は「ナゾノクサ[タネばくだん][M2/001/080]」＝ 最後の[]に 弾/番号/総数
# プロモは「カナザワのピカチュウ[147/S-P]」のように弾が無く 番号/プロモ記号 だけ。
# これを読めずにプロモが丸ごと捨てられていたので、弾は省略可にする
OL_NAME = re.compile(r'^(.*?)\s*\[(?:([0-9A-Za-z\-]{1,10})/)?([0-9A-Za-z]{1,4})/([0-9A-Za-z\-]{1,6})\]\s*$')
OL_SKU = re.compile(r'^condition-([a-e])-')
# オルタの状態は A+ / A- / B+ / B- / C の5段階。他店のA〜Dに寄せる
OL_COND = {'a': 'A', 'b': 'A', 'c': 'B', 'd': 'B', 'e': 'C'}
# 店の表記そのまま。これを残さないと A+ と A- が同じ「A」になって、
# 同じカード・同じ状態として片方が消える（値段は倍ちがうのに選べない）
OL_LABEL = {'a': 'A+', 'b': 'A-', 'c': 'B+', 'd': 'B-', 'e': 'C'}


def ol_scrape():
    """カードショップオルタ。状態A〜Eが1商品にぶら下がっていて、
    それぞれ別の値段が付いている。安い状態だけを拾える"""
    items = {}
    page, pages = 1, 1
    while page <= pages:
        d = curl_json(OL + '/api', {'query': OL_Q, 'variables': {
            'page': page, 'perPage': 100,
            'where': {'cardTitle': {'is': {'code': {'equals': 'pokemon'}}}}}})
        pf = ((d.get('data') or {}).get('productFaces') or {})
        got = pf.get('items') or []
        if page == 1:
            pages = pf.get('pageCount') or 0
            if not pages:
                log('  オルタのAPIが読めません')
                return []
            log('  オルタ %dページ（在庫切れ含め%d件）' % (pages, pf.get('count') or 0))
        if not got:
            break
        for it in got:
            mt = OL_NAME.match((it.get('name') or '').strip())
            if not mt:
                continue
            # 商品名の [ ] には、わざ名のほかに [モンスターボールミラー] のような
            # 版の印が入る。これを捨てると通常版と見分けが付かなくなり、
            # 同じカード・同じ状態として後で片方が消えていた
            # （ブラックボルトのミラーが1件も出てこなかった原因）。
            # 照合は丸かっこの中を版の手がかりに使うので、そちらへ移し替える
            marks = re.findall(r'\[([^\]]*)\]', mt.group(1))
            name = re.sub(r'\[[^\]]*\]', '', mt.group(1)).strip()
            if not name or any(w in name for w in SKIP_WORDS):
                continue
            if marks:
                name += ''.join('（%s）' % m for m in marks if m.strip())
            tags = [(t.get('name') or '').strip() for t in (it.get('productTags') or [])]
            rar = next((t for t in tags if t in TC_RARITY), '')
            for sk in (it.get('productSkus') or []):
                if (sk.get('stock') or 0) <= 0 or (sk.get('price') or 0) <= 0:
                    continue
                ms = OL_SKU.match(sk.get('skuCode') or '')
                if not ms:
                    continue
                pid = 'ol%s-%s' % (it.get('code'), ms.group(1))
                items[pid] = {
                    'shop': 'OL', 'pid': pid, 'cond': OL_COND[ms.group(1)],
                    'cnd': OL_LABEL[ms.group(1)],
                    'url': '%s/pokemon/product/detail/%s' % (OL, it.get('code')),
                    'name': name, 'rarity': rar,
                    'num': '%s/%s' % (mt.group(3), mt.group(4)),
                    'setcode': zero_strip(mt.group(2) or ''), 'settitle': '',
                    'price': int(sk['price']), 'stock': int(sk['stock']), 'soldout': False}
        if page % 30 == 0:
            log('  オルタ %d/%dページ 累計%d件' % (page, pages, len(items)))
        page += 1
        time.sleep(.25)
    ol_verify(items)
    log('  オルタ %d件' % len(items))
    return list(items.values())


def ol_verify(items):
    """一覧（productFaces）の在庫は古いことがある（売れた状態が「在庫1」のまま残る）。
    商品ページと同じ productFront で在庫を確かめ直し、0のものは外す。
    1回の問い合わせに50商品ずつまとめるので、70回ほどで終わる"""
    codes = sorted({it['url'].rsplit('/', 1)[-1] for it in items.values()})
    live, asked = {}, set()
    for i in range(0, len(codes), 50):
        part = codes[i:i + 50]
        q = '{' + ' '.join('p%d: productFront(code:%s){ code productSkus{ skuCode stock price } }'
                           % (n, json.dumps(c)) for n, c in enumerate(part)) + '}'
        d = curl_json(OL + '/api', {'query': q}) or {}
        got = d.get('data') or {}
        if not got:
            continue                       # 読めなかった分は一覧のまま残す
        for v in got.values():
            if not v:
                continue
            asked.add(v['code'])
            for sk in v.get('productSkus') or []:
                ms = OL_SKU.match(sk.get('skuCode') or '')
                if ms:
                    live['ol%s-%s' % (v['code'], ms.group(1))] = (sk.get('stock') or 0,
                                                                  sk.get('price') or 0)
        time.sleep(.3)
    gone = 0
    for pid in list(items):
        code = items[pid]['url'].rsplit('/', 1)[-1]
        if code not in asked:
            continue
        stock, price = live.get(pid, (0, 0))
        if stock <= 0 or price <= 0:
            del items[pid]
            gone += 1
        else:
            items[pid]['stock'], items[pid]['price'] = int(stock), int(price)
    log('  オルタ 商品ページの在庫で確かめ直し %d/%d商品・売り切れだった %d件を外しました'
        % (len(asked), len(codes), gone))


# ── DMMマイカ（全国の店が集まるモール） ───────────────
MY = 'https://myca.dmm.com'
MY_LIST = MY + '/pokemon-trading-card-game/list'
MY_SPLIT = 'href="/pokemon-trading-card-game/items/single-card/'
MY_ID = re.compile(r'^(\d+)[?"]')
MY_ANCHOR = re.compile(r'^\d+[^>]*>(.*?)</a>', re.S)
MY_COND = re.compile(r'状態([A-Z])')
MY_YEN = re.compile(r'¥(?:<!--\s*-->)?([\d,]+)')
MY_META = re.compile(r'text-muted-foreground[^>]*>([^<]{1,24})<')
MY_NUM = re.compile(r'([0-9A-Za-z]{1,4}/[0-9A-Za-z\-]{1,8})\s*$')
MY_SHOP = re.compile(r'/other/shops/([A-Za-z0-9]+)"[^>]*>([^<]{1,40})')
MY_SEND = re.compile(r'送料について\s*(.{0,60})', re.S)


def my_shops():
    """店の一覧（番号と名前）。
    2026年12月から一覧ページに店のリンクが無くなり、/api/ec/store から読むようになった"""
    try:
        j = json.loads(curl_text('%s/api/ec/store' % MY) or '{}')
    except Exception:
        j = {}
    out = {}
    for s in j.get('stores') or []:
        num = str(s.get('id') or '')
        if num.isdigit():
            b = base64.b64encode(num.encode()).decode().rstrip('=')
            out[num] = (b, (s.get('display_name') or '').strip() or '店' + num)
    if out:
        return out
    # 以前の作り（一覧ページに全店のリンクがあった）
    h = curl_text('%s/pokemon-trading-card-game/list' % MY)
    ids = sorted(set(re.findall(r'/other/shops/([A-Za-z0-9]+)', h or '')))
    if not ids:
        return {}
    names = {}
    for m in MY_SHOP.finditer(h):
        names.setdefault(m.group(1), m.group(2).strip())
    out = {}
    for b in ids:
        try:
            num = base64.b64decode(b + '=' * (-len(b) % 4)).decode()
        except Exception:
            continue
        if num.isdigit():
            out[num] = (b, names.get(b, '店' + num))
    return out


def my_shop_page(b64):
    """店のページから、店名と送料を取る。
    一覧の下に並ぶリンクからは名前が取れない店があるので、ここで拾い直す"""
    h = curl_text('%s/other/shops/%s' % (MY, b64), tries=2)
    if not h:
        return '', ''
    mt = re.search(r'<title>([^<|]+)', h)
    name = mt.group(1).strip() if mt else ''
    t = re.sub(r'<[^>]+>', ' ', h)
    m = MY_SEND.search(t)
    ship = re.sub(r'\s+', ' ', m.group(1)).strip() if m else ''
    # ページの中に埋め込まれたJSONを拾ってしまうことがあるので、その時は書き直す
    if '\"' in ship or '":"' in ship:
        m2 = re.search(r'shippingPolicy\\?":\\?"([^"\\]{4,60})', h)
        ship = re.sub(r'\\s+', ' ', m2.group(1)).strip() if m2 else ''
    return name, ship.split('■')[0].strip()[:40]   # キャンセルポリシー以降は要らない


def my_parse(h, shop, num):
    """一覧のHTMLから商品を取り出す。
    商品ページはカード単位で、店を指定しないと別の店の値段が開く（?storeIds=）"""
    out = {}
    for seg in h.split(MY_SPLIT)[1:]:
        mi = MY_ID.match(seg)
        ma = MY_ANCHOR.match(seg)
        if not (mi and ma):
            continue
        pid = 'my' + mi.group(1)
        head = re.sub(r'<!--.*?-->', '', ma.group(1))
        text = unicodedata.normalize('NFKC', re.sub(r'<[^>]+>', ' ', head)).strip()
        mn = MY_NUM.search(text)
        name = (text[:mn.start()] if mn else text).strip()
        if not name or any(w in name for w in SKIP_WORDS):
            continue
        body = seg[:3000]
        mp = MY_YEN.search(body)
        if not mp:
            continue
        mc = MY_COND.search(body[:mp.start()])
        # 「プレイ用」は状態の印が出ない。状態Cとして扱う
        play = 'プレイ用' in body[:mp.start()]
        rar, code = '', ''
        # 「AR/M6a」のようにレアリティと収録弾が並ぶ。弾だけのこともある
        for v in MY_META.findall(body):
            if '/' in v:
                rar, code = v.split('/', 1)
                break
            if not code:
                code = v
        out[pid] = {
            'shop': 'MY', 'pid': pid,
            'cond': 'C' if play else (mc.group(1) if mc and mc.group(1) in 'ABCD' else 'A'),
            # プレイ用は状態を指定して開かないと、別の状態の出品が先に並ぶ
            'url': '%s/pokemon-trading-card-game/items/single-card/%s%s'
                   % (MY, mi.group(1), '?conditionOption=O3_FOR_PLAY' if play else ''),
            'name': name, 'rarity': rar.strip(),
            'num': mn.group(1).upper() if mn else '',
            'setcode': zero_strip(code.strip()), 'settitle': '',
            'price': int(mp.group(1).replace(',', '')),
            # 一覧に残り枚数が出ないので「分からない」扱い（0）
            'stock': 0, 'soldout': False, 'mall': shop}
    return out


def my_one(num, b64, shop):
    """1店ぶん。店名と送料も一緒に持ち帰る。
    ここで取れるのはその店の在庫の一部だけ（マイカの作り）なので、
    値段と店名の対応表を作るために使う"""
    page_name, ship = my_shop_page(b64)
    if page_name:
        shop = page_name
    got, blank = {}, 0
    for page in range(1, 121):
        h = curl_text('%s?storeIds=%s&page=%d' % (MY_LIST, num, page), tries=2)
        if not h:
            blank += 1
            if blank >= 3:
                break
            continue
        add = my_parse(h, shop, num)
        new = {k: v for k, v in add.items() if k not in got}
        if not new:
            blank += 1
            if blank >= 3:
                break
        else:
            blank = 0
            got.update(new)
        time.sleep(.2)
    return got, shop, ship


MY_SHIP = {}          # 店名 → 送料の書き方（ページに出す）


MY_PLAY = 'O3_FOR_PLAY'


def my_all(opt=''):
    """全体の一覧。カードごとの最安値が並ぶ（店は書かれていない）。
    opt に状態を渡すと、その状態だけの一覧になる（プレイ用は指定しないと出てこない）"""
    items, blank = {}, 0
    for page in range(1, 401):
        h = curl_text('%s?%spage=%d' % (MY_LIST, ('conditionOption=%s&' % opt) if opt else '', page))
        if not h:
            blank += 1
            if blank >= 5:
                break
            continue
        add = my_parse(h, '', '')
        new = {k: v for k, v in add.items() if k not in items}
        if not new:
            blank += 1
            if blank >= 8:
                log('  DMMマイカ（全体%s） %dページ目で終わり' % (opt, page))
                break
        else:
            blank = 0
            items.update(new)
        if page % 50 == 0:
            log('  DMMマイカ（全体） %dページ 累計%d件' % (page, len(items)))
        time.sleep(.5)
    return items


def my_scrape():
    """DMMマイカ。全体の一覧（最安値）を本体にして、
    店ごとの一覧から「どの店がいくらで出しているか」を拾って店名を付ける。
    モールなので店が違えば送料が別にかかる"""
    shops = my_shops()
    if not shops:
        log('  DMMマイカの店一覧が読めません')
        return []
    log('  DMMマイカ 店 %d件' % len(shops))
    MY_SHIP.clear()
    price_shop, per_shop, done = {}, {}, 0   # (商品id, 値段) → (店名, 店番号)
    with futures.ThreadPoolExecutor(max_workers=5) as ex:
        jobs = {ex.submit(my_one, num, b64, name): num
                for num, (b64, name) in shops.items()}
        for f in futures.as_completed(jobs):
            num = jobs[f]
            done += 1
            try:
                got, name, ship = f.result()
            except Exception:
                got, name, ship = {}, '', ''
            if ship and name:
                MY_SHIP[name] = ship
            per_shop[num] = got
            for it in got.values():
                price_shop.setdefault((it['pid'], it['price']), (it['mall'], num))
            if done % 40 == 0:
                log('  DMMマイカ %d/%d店 対応表%d件' % (done, len(shops), len(price_shop)))
    log('  DMMマイカ 店ごとの出品 %d件。全体の一覧を取りにいきます'
        % sum(len(g) for g in per_shop.values()))

    items = my_all()
    named, owner = 0, {}
    for pid, it in items.items():
        hit = price_shop.get((pid, it['price']))
        if hit:
            it['mall'], named = hit[0], named + 1
            it['url'] += ('&' if '?' in it['url'] else '?') + 'storeIds=%s' % hit[1]   # その店の値段が開くように
            owner[pid] = hit[1]                       # この行はどの店のものか
    # 店ごとの出品も1行ずつ出す。モールは店が違えば送料が別にかかるので、
    # 「その店に何があるか」が見えないと、まとめ買いの判断ができない。
    # 最安の行と同じ店のものは重ねない
    out, extra = dict(items), 0
    # プレイ用。全体の一覧はカードごとに最安の1件しか出さないので、プレイ用は
    # 状態を指定した一覧からでないと見えない。状態Cとして別の行にする
    nplay, play_owner = 0, {}
    for pid, it in my_all(MY_PLAY).items():
        base = items.get(pid)
        if base and base['cond'] == 'C' and base['price'] <= it['price']:
            continue                                  # 最安の行がもうプレイ用
        x = dict(it)
        x['pid'] = pid + 'p'
        x['cond'] = 'C'
        x['url'] = it['url'] if '?' in it['url'] else it['url'] + '?conditionOption=' + MY_PLAY
        # どの店の出品かを当てて店名を付ける。当たった店の行は下で重ねない
        # （同じ出品が「店名なし」と「店名あり」の2枚に見えていた）
        for num, got in per_shop.items():
            g = got.get(pid)
            if g and g['cond'] == 'C' and g['price'] == it['price']:
                x['mall'] = g['mall']
                x['url'] += '&storeIds=%s' % num
                play_owner[pid] = num
                break
        out[x['pid']] = x
        nplay += 1
    log('  DMMマイカ プレイ用 %d件' % nplay)
    for num, got in per_shop.items():
        for it in got.values():
            if owner.get(it['pid']) == num:
                continue
            if play_owner.get(it['pid']) == num and it['cond'] == 'C':
                continue
            x = dict(it)
            x['pid'] = '%s-%s' % (it['pid'], num)     # 店ごとに別の行にする
            x['url'] = it['url'] + ('&' if '?' in it['url'] else '?') + 'storeIds=%s' % num
            out[x['pid']] = x
            extra += 1
    log('  DMMマイカ %d件（全体の最安%d件＋店ごと%d件・店が分かったもの%d件・%d店）'
        % (len(out), len(items), extra, named, len(MY_SHIP)))
    return list(out.values())


# ── 駿河屋 ───────────────────────────────────────────
SG = 'https://www.suruga-ya.jp'
# シングルカードの一覧。旧裏面は別カテゴリになっている。
# 現行は7.7万件（3,227ページ）あるうえ、在庫があるのは1ページに1〜3件しかない。
# しかも現行は他の10店でほぼ拾えるので、新着順で上の方だけ見る。
# 旧裏面は2,205件（92ページ）と小さく、ここにしか無い在庫なので全部見る。
SG_CATS = [('501080047', '旧裏面', 92, ''),
           ('501080033', '現行', 300, '&rankBy=modificationTime%3Adescending')]
SG_LIST = (SG + '/search?category=%s&search_word=&boxpacksingle='
           '%%E3%%82%%B7%%E3%%83%%B3%%E3%%82%%B0%%E3%%83%%AB&inStock=On&page=%d%s')
SG_ITEM = re.compile(r'<div class="item_box.*?(?=<div class="item_box|<div class="pagination|</body)', re.S)
SG_URL = re.compile(r'href="(/product/detail/[^"?]+)')
SG_NAME = re.compile(r'<h3 class="product-name">([^<]+)</h3>')
# 在庫があるときは「中古：￥1,580 税込」、無いときは「品切れ」。
# 店舗によって値段が違うと「￥470 ～ ￥780」と幅で出るので、安いほうを採る
SG_PRICE = re.compile(r'<p class="price[^"]*"[^>]*>(.{0,400}?)</p>', re.S)
SG_YEN = re.compile(r'￥\s*([\d,]+)')
SG_SET = re.compile(r'class="condition background-kishu"[^>]*>\s*([^<]+?)\s*</p>', re.S)
# 「129/103[SAR]：(キラ)ミュウex」＝ 番号・レアリティ・名前
SG_TITLE = re.compile(r'^([0-9A-Za-z][0-9A-Za-z\-#]*(?:/[0-9A-Za-z\-]+)?)'
                      r'(?:\[([^\]]*)\])?\s*[:：]\s*(.+)$')
SG_HURT = ('キズ', '傷', '状態難', 'ジャンク', 'プレイ用')
# 駿河屋は「(Bランク)」のように状態を名前に書いてくる。そのまま状態として使える
SG_RANK = re.compile(r'[(（]\s*([A-D])\s*ランク[^)）]*[)）]')


def sg_page(cat, page, extra=''):
    h = fetch(SG_LIST % (cat, page, extra), tries=2)
    if not h:
        return None
    out = {}
    pos = list(SG_NAME.finditer(h))
    for i, m in enumerate(pos):
        before = h[(pos[i - 1].end() if i else 0):m.start()]
        after = h[m.end():(pos[i + 1].start() if i + 1 < len(pos) else len(h))]
        us = SG_URL.findall(before)
        mp = SG_PRICE.search(after)
        if not (us and mp):
            continue
        if '品切' in mp.group(1):
            continue                   # 売り切れは出さない
        yens = SG_YEN.findall(mp.group(1))
        if not yens:
            continue
        price = min(int(y.replace(',', '')) for y in yens)
        title = unicodedata.normalize('NFKC', m.group(1)).strip()
        head, sep, rest = title.partition(':')
        if not sep:
            continue                   # 番号とカード名が分かれていないものは捨てる
        mrank = SG_RANK.search(rest)
        name = SG_RANK.sub('', rest)
        name = re.sub(r'^\([^)]*\)', '', name).strip()
        if not name or any(w in title for w in SKIP_WORDS):
            continue
        mnum = re.search(r'([0-9A-Za-z][0-9A-Za-z\-]*/[0-9A-Za-z\-]+)', head)
        mrar = re.search(r'\[([^\]]*)\]', head)
        ms = SG_SET.search(after)
        settitle = unicodedata.normalize('NFKC', ms.group(1)).strip() if ms else ''
        # 旧裏は番号が振られていないので、名前で引く印を立てる（DB側も番号を持っていない）
        num = mnum.group(1).upper() if mnum else ('旧裏' if '旧裏' in settitle else '')
        pid = 'sg' + us[-1].rsplit('/', 1)[-1]
        out[pid] = {
            'shop': 'SG', 'pid': pid,
            'cond': (mrank.group(1) if mrank else
                     ('C' if any(w in title for w in SG_HURT) else 'A')),
            'url': SG + us[-1],
            'name': name, 'rarity': (mrar.group(1) if mrar else '').strip(),
            'num': num,
            'setcode': '',
            'settitle': settitle,
            # 一覧に残り枚数が出ないので「分からない」扱い（0）
            'price': price, 'stock': 0, 'soldout': False}
    return out


def sg_scrape():
    """駿河屋。1ページ24件と細かいので、何本か並行してめくる。
    旧弾・旧裏面の在庫が厚いのがここの強み"""
    items, bad = {}, 0
    for cat, label, cap, extra in SG_CATS:
        h = fetch(SG_LIST % (cat, 1, extra))
        if not h:
            log('  駿河屋（%s）に繋がりません' % label)
            continue
        m = re.search(r'([\d,]{2,12})\s*件', h)
        total = int(m.group(1).replace(',', '')) if m else 0
        pages = min((total + 23) // 24, cap) if total else min(40, cap)
        log('  駿河屋（%s） %s件 → %dページ見ます' % (label, format(total, ','), pages))
        # 駿河屋は同時に叩くと中身の無いページを返してくる（4本並行で取りこぼした）。
        # 1本ずつ、少し間を置いて読む
        for n in range(1, pages + 1):
            got = sg_page(cat, n, extra)
            if got is None:
                bad += 1
                continue
            items.update(got)
            if n % 100 == 0:
                log('  駿河屋（%s） %d/%dページ 累計%d件' % (label, n, pages, len(items)))
            time.sleep(.3)
    if bad:
        log('  駿河屋 %dページは取れませんでした' % bad)
    log('  駿河屋 %d件' % len(items))
    return list(items.values())


# ── 晴れる屋2の傷有り（グレード 状態A〜D の商品） ─────────
# 晴れる屋2は傷有りを、通常の商品とは別に「同じ名前で、グレード（状態A/B/C/D）の
# 選択肢がある商品」として出している。シリーズの一覧（products.json）を全部読み、
# グレードがある商品の在庫ありの状態だけを拾う。同じ名前の通常商品の id が
# そのままアプリのカード id（hareruya2-<id>）なので、名前で探さず直接当てる
H2 = 'https://www.hareruya2.com'
H2_PROD = H2 + '/products/'
H2_COLS = ('mega', 'sv', 'ss', 'sm', 'xy', 'bw', 'legend', 'dpt', 'dp', 'pcg', 'adv',
           'e', 'web', 'vs', 'neo', 'pmcg')
H2_TITLE = re.compile(r'^(.+?)\(([^()]*)\)\{[^{}]*\}〈([^〈〉]+)〉\[([^\[\]]+)\]')


H2_CACHE = os.path.join(HERE, '_h2_cache.json')
H2_KEEP_DAYS = 4          # 読めなかったシリーズは、この日数までは前に読んだぶんを使う
H2_PAGE_WAIT = 3          # ページの間で休む秒数（強く叩かない）


def _h2_items(prods):
    """products.json の商品から、在庫のある 状態B〜D を拾う。
    2026年12月から晴れる屋2は通常品と傷有りを1つの商品にまとめ、
    グレード（状態A〜D）の選択肢で出している。状態A＝通常品で、その商品 id が
    そのままアプリのカード id（hareruya2-<id>）。以前の「傷有りだけ別商品」の形にも対応する"""
    grade = lambda p: any(o.get('name') == 'グレード' for o in (p.get('options') or []))
    has_a = lambda p: any(re.search(r'状態\s*A', v.get('title') or '')
                          for v in (p.get('variants') or []))
    # 以前の形：同じ名前の通常商品（＝アプリのカード）
    normal = {}
    for p in prods.values():
        if not grade(p):
            normal.setdefault(p['title'].strip(), []).append(p['id'])
    items, direct = [], 0
    for p in prods.values():
        if not grade(p):
            continue
        title = p['title'].strip()
        sib = [p['id']] if has_a(p) else (normal.get(title) or [])
        m = H2_TITLE.match(title)
        img = ((p.get('images') or [{}])[0] or {}).get('src') or ''
        for v in p.get('variants') or []:
            if not v.get('available'):
                continue
            g = re.search(r'状態\s*([A-D])', v.get('title') or '')
            price = int(float(v.get('price') or 0))
            if not g or price <= 0:
                continue
            if g.group(1) == 'A' and has_a(p):
                continue              # 状態A は通常品。アプリの値段そのものなので載せない
            it = {'shop': 'H2', 'pid': 'h2%s' % v['id'], 'vid': str(v['id']),
                  'url': '%s%s?variant=%s' % (H2_PROD, p['id'], v['id']),
                  'cond': g.group(1), 'cnd': '状態' + g.group(1),
                  'name': m.group(1) if m else title,
                  'rarity': m.group(2) if m else '',
                  'num': (m.group(3) if m else '').upper(),
                  'setcode': zero_strip(m.group(4)) if m else '',
                  'settitle': '', 'price': price, 'stock': 1, 'soldout': False,
                  'simg': img}
            # 通常商品が1つに決まるときだけ直接当てる。決まらなければ番号と名前で探す
            if len(sib) == 1:
                it['cid'] = 'hareruya2-%s' % sib[0]
                direct += 1
            items.append(it)
    return items, direct


def h2_get(url):
    """晴れる屋2を1回だけ読む。やり直さない（断られたら呼び元がその日はやめる）。
    Pythonのurllibは名乗りに関係なく429になる。curlでツール名を名乗れば普通に返る"""
    r = subprocess.run(['curl', '-sS', '--compressed', '-m', '60', '-w', '\n%{http_code}',
                        '-A', UA_TOOL, '-H', 'Accept: application/json', url],
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=90,
                       creationflags=NOWIN)
    out = r.stdout.decode('utf-8', 'replace')
    code = out.rsplit('\n', 1)[-1].strip()
    if code != '200':
        raise RuntimeError('HTTP %s' % (code or '?'))
    return json.loads(out.rsplit('\n', 1)[0])


def h2_scrape():
    """晴れる屋2はCloudflareで、続けて読むと長く止められる（12月は9日以上）。
    ・1日1回（朝の全体巡回だけ。軽い巡回では読まない）
    ・ページの間は3秒休む。断られたらやり直さず、その場でやめる
    ・前回いちばん古いシリーズから読む。読めなかったシリーズは前に読んだぶん
      （H2_KEEP_DAYS 日以内）を使う。途中まででも読めたぶんは捨てない"""
    try:
        cache = json.load(io.open(H2_CACHE, encoding='utf-8'))
    except Exception:
        cache = {}
    now = time.time()
    order = sorted(H2_COLS, key=lambda h: (cache.get(h) or {}).get('at', 0))
    blocked, fresh = False, []
    for h in order:
        prods, n, ok = {}, 0, True
        for pg in range(1, 101):          # 1コレクション100ページ（25,000件）まで
            u = '%s/collections/%s/products.json?limit=250&page=%d' % (H2, h, pg)
            try:
                d = h2_get(u)
            except Exception as e:
                log('  晴れる屋2 %s %dページ目で断られました（%s）。今回はここまでにします' % (h, pg, e))
                blocked, ok = True, False
                break
            ps = d.get('products') or []
            if not ps:
                break
            for p in ps:
                prods[p['id']] = p
            n += len(ps)
            time.sleep(H2_PAGE_WAIT)
            if over_budget():
                ok = False
                break
        if ok:
            its, direct = _h2_items(prods)
            cache[h] = {'at': now, 'items': its}
            fresh.append(h)
            log('  晴れる屋2 %s %d商品 → 傷有り %d件（直接当てた %d件）' % (h, n, len(its), direct))
        if blocked or over_budget():
            break
    try:
        io.open(H2_CACHE, 'w', encoding='utf-8').write(json.dumps(cache, ensure_ascii=False))
    except Exception as e:
        log('  晴れる屋2 の控えを書けません: %s' % e)
    if not fresh:
        log('  晴れる屋2に繋がらないので今回は見送ります（前回のぶんを残します）')
        return []
    items, old, lack = [], [], []
    for h in H2_COLS:
        c = cache.get(h)
        if c and now - c.get('at', 0) <= H2_KEEP_DAYS * 86400:
            items += c.get('items') or []
            if h not in fresh:
                old.append(h)
        else:
            lack.append(h)
    if lack:
        # 1シリーズでも手元に無いまま出すと、そのシリーズが全部「売れた」に見えてしまう。
        # そろうまでは前回の一覧を残す（読めたぶんは控えに貯めて、次の回に続きを読む）
        log('  晴れる屋2 まだ読めていないシリーズ %s。そろうまで前回のぶんを残します'
            % '/'.join(lack))
        return []
    log('  晴れる屋2 傷有り %d件（今回読んだ %d／%dシリーズ%s）'
        % (len(items), len(fresh), len(H2_COLS),
           '・前に読んだぶんを使った: ' + '/'.join(old) if old else ''))
    return items


ONLY_OVERRIDE = None     # --watch で「この店だけ」を指定するときに入る
SHOP_JA = {'CR': 'ラッシュ', 'TC': 'キャンプ', 'TT': 'トレトク', 'FF': '福福',
           'BW': 'BIGWEB', 'YY': '遊々亭', 'TR': 'トレコロ', 'PB': 'プライスベース',
           'OL': 'オルタ', 'MY': 'マイカ', 'SG': '駿河屋', 'BE': 'Bee本舗',
           'FA': 'フルアヘッド', 'HB': 'ホビステ', 'CL': 'カードラボ', 'H2': '晴れる屋2',
           'TZ': 'トレカ侍', 'MZ': 'まんぞく屋'}


def over_budget():
    """時間を使い切ったか"""
    return _started is not None and (time.time() - _started) / 60 > BUDGET_MIN


def scrape(on_shop=None):
    """店ごとに集めて、ちゃんと取れた店の集合も返す。
    取れなかった店のぶんは前回の内容をそのまま残す（売り切れ扱いにしない）

    on_shop: 1店ぶん取り終わるたびに呼ぶ。そこまでを公開するために使う"""
    only = ONLY_OVERRIDE
    if only:
        log('  %s だけ取り直します（買い得リストからの依頼）' % '／'.join(sorted(only)))
    elif '--only' in sys.argv:
        only = {x.upper() for x in sys.argv[sys.argv.index('--only') + 1].split(',')}
    elif '--light' in sys.argv:
        # 在庫の動きが速い店だけ。重い4店（遊々亭・トレコロ・プライスベース・駿河屋）は
        # 1日1回の全体巡回にまかせる
        # 晴れる屋2は続けて読むと長く止められるので、朝の全体巡回の1日1回だけ
        only = {'CR', 'TC', 'TT', 'FF', 'BW', 'OL', 'MY', 'MZ', 'TZ'}
        log('  軽い巡回（動きの速い9店だけ）')
    global _started
    _started = time.time()
    items, ok = [], set()
    # 軽い店から順に。重い2店（プライスベース・駿河屋）は最後に回す。
    # 1商品ずつ在庫を見にいくので45分以上かかり、先に置くと
    # 後ろの店が毎回まるごと時間切れになっていた
    for shop, fn, least in (('CR', cr_scrape, 500), ('OL', ol_scrape, 200),
                            ('FF', ff_scrape, 300), ('YY', yy_scrape, 300),
                            ('BE', be_scrape, 300), ('FA', fa_scrape, 300),
                            ('HB', hb_scrape, 300), ('CL', cl_scrape, 300),
                            ('TT', tt_scrape, 500), ('BW', bw_scrape, 300),
                            ('H2', h2_scrape, 100),
                            ('TR', tr_scrape, 300),
                            ('MZ', mz_scrape, 100), ('TZ', tz_scrape, 300),
                            ('TC', tc_scrape, 500), ('MY', my_scrape, 300),
                            ('PB', pb_scrape, 200),
                            ('SG', sg_scrape, 150)):   # 駿河屋は在庫のある物が少ない
        if only and shop not in only:
            log('  %s は今回スキップ（前回のぶんを残します）' % shop)
            continue
        if over_budget():
            log('  時間切れ。%s から先は次回にまわします（前回のぶんを残します）' % shop)
            break
        try:
            got = fn()
        except Exception as e:
            log('%s の取得に失敗: %s' % (shop, e))
            got = []
        if len(got) >= least:
            items += got
            ok.add(shop)
            if on_shop:
                try:
                    on_shop(shop, items, ok)
                except Exception as e:
                    log('  %s までの公開に失敗: %s' % (shop, e))
        else:
            log('※ %s は %d件しか取れませんでした。前回のぶんをそのまま残します' % (shop, len(got)))
    return items, ok


# ── 2. 突き合わせ ─────────────────────────────────────
def norm(s):
    # ＆と&、全角英数と半角などの表記ゆれを吸収してから比べる
    return re.sub(r'[\s　]+', '', unicodedata.normalize('NFKC', s or ''))


def variant_of(text):
    """商品名から「どの版か」を読む。DBの名前の「:○○」と突き合わせるため"""
    v = set()
    if 'マスターボール' in text: v.add('master')
    elif 'モンスターボール' in text: v.add('monster')
    elif 'ミラー' in text:
        v.add('mirror')
        # MEGAドリームexには「エネルギーミラー」と「ボール・R団ミラー」があり、
        # どちらも ただの「ミラー」 で見ると同点になって判断がつかなくなる
        if 'エネルギー' in text: v.add('energy')
        elif 'ボール' in text or 'ロケット団' in text or 'R団' in text: v.add('ball')
    if '1ED' in text or '初版' in text: v.add('1ed')
    # BIGWEBはレアリティ欄に「- (キラ無表記)」と書く。これはキラ版ではない。
    # 「TD(キラ)」はデッキ収録カードのレアリティ名で、別の版があるわけではない
    if 'キラ' in re.sub(r'TD[(（]キラ[)）]', '', text) and not re.search(r'ノンキラ|キラ無|キラな', text):
        v.add('kira')
    if 'マーク無' in text or 'マークな' in text: v.add('nomark')
    # DBには「:エラー版」が別に入っているカードがある。店が書いていなければ通常版
    if 'エラー' in text: v.add('error')
    return v


def db_variant(suffix):
    v = set()
    if 'マスターボールミラー' in suffix: v.add('master')
    elif 'モンスターボールミラー' in suffix: v.add('monster')
    elif 'ミラー' in suffix:
        v.add('mirror')
        if 'エネルギー' in suffix: v.add('energy')
        elif 'ボール' in suffix or 'ロケット団' in suffix: v.add('ball')
    if '1ED' in suffix or '初版' in suffix: v.add('1ed')
    if 'キラ' in suffix and 'ノンキラ' not in suffix: v.add('kira')
    if 'マーク無' in suffix: v.add('nomark')
    if 'エラー' in suffix: v.add('error')
    return v


def _gh_json(url, timeout=180):
    """GitHubからJSONを読む。Pythonのurllibはこの端末でときどき証明書エラー
    （CERTIFICATE_VERIFY_FAILED）になるので、何度かやり直し、だめなら curl
    （Windowsの証明書ストアを使う）で読む"""
    err = None
    for a in range(3):
        try:
            r = urllib.request.Request(url, headers={'User-Agent': UA})
            return json.loads(urllib.request.urlopen(r, timeout=timeout).read())
        except Exception as e:
            err = e
            time.sleep(2 * (a + 1))
    d = curl_json(url, tries=3)
    if d:
        return d
    raise RuntimeError('%s（curlでも読めませんでした）' % err)


def _fetch_raw(sha, name):
    return _gh_json('https://raw.githubusercontent.com/%s/%s/%s/%s' % (OWNER, REPO, sha, name))


# 最後にGitHubから読めたDBの控え。読めなかったときはこれを使う。
# 作業ツリーの data.json は git pull したときしか新しくならず、何週間も前の
# 中身のことがある。それで所持枚数を上書きすると、＋1したカードが
# 「未所持」に戻って見える（12/10 フシギバナex で起きた）
DB_CACHE = os.path.join(HERE, '_db_cache.json')


def load_db():
    """data.json に delta.json を重ねた、アプリに出ているのと同じ状態。

    GitHub から取る。手元の作業ツリーのファイルは git pull したときしか
    新しくならないので、そこを見ていると時価更新や＋1が何日も反映されない
    （相場が古いままだったのはこれが原因）。取れないときだけ手元を使う。
    """
    full = delta = None
    try:
        ref = _gh_json('https://api.github.com/repos/%s/%s/git/ref/heads/main' % (OWNER, REPO),
                       timeout=60)
        sha = ref['object']['sha']
        full = _fetch_raw(sha, 'data.json')
        # delta.json が読めないまま data.json だけで進むと、最近の＋1が消える。
        # 読めなければ控えに回す
        delta = _fetch_raw(sha, 'delta.json')
        log('  DBはGitHubの %s から読みました' % sha[:7])
        try:
            tmp = DB_CACHE + '.tmp'
            with io.open(tmp, 'w', encoding='utf-8') as f:
                json.dump({'sha': sha, 'data': full, 'delta': delta}, f, ensure_ascii=False)
            os.replace(tmp, DB_CACHE)
        except Exception as e:
            log('  DBの控えを書けませんでした: %s' % e)
    except Exception as e:
        full = delta = None
        try:
            c = json.load(io.open(DB_CACHE, encoding='utf-8'))
            full, delta = c['data'], c.get('delta')
            log('  GitHubからDBを取れませんでした。前回読めた %s の控えを使います: %s'
                % (str(c.get('sha'))[:7], e))
        except Exception:
            log('  GitHubからDBを取れませんでした（控えも無いので手元のファイルを使います）: %s' % e)
    if full is None:
        full = json.load(io.open(os.path.join(HERE, 'data.json'), encoding='utf-8'))
        try:
            delta = json.load(io.open(os.path.join(HERE, 'delta.json'), encoding='utf-8'))
        except Exception as e:
            log('delta.json を読めませんでした（data.json だけで続けます）: %s' % e)
            delta = None
    cards = {c['id']: c for c in full.get('cards', [])}
    for cid, card in ((delta or {}).get('ops') or {}).items():
        if card is None:
            cards.pop(cid, None)
        else:
            cards[cid] = card
    _overlay_illustrators(cards)
    _overlay_images(cards)
    return cards


def _overlay_images(cards):
    """晴れる屋2が画像を差し替えて、古いURLが404になったカードを今の画像にする。

    docs/fix-images.json（カードid → 今の画像URL）を当てる。表は
    make_fix_images.py で晴れる屋2の商品一覧から作る。
    """
    try:
        m = (json.load(io.open(os.path.join(HERE, 'docs', 'fix-images.json'),
                               encoding='utf-8')).get('map') or {})
    except Exception:
        return
    n = 0
    for cid, url in m.items():
        c = cards.get(cid)
        if c is not None and url and not c.get('customImage') and c.get('image') != url:
            c['image'] = url
            n += 1
    if n:
        log('  画像が差し替わっていたカード %d枚を今の画像にしました' % n)


def _overlay_illustrators(cards):
    """公式のカード検索から作った表で、イラストレーターを埋める。

    アプリ側でも同じ表を当てているが、そちらが同期されるのを待たずに
    買い得リストで絞れるようにするため、ここでも当てる。
    """
    try:
        m = (json.load(io.open(os.path.join(HERE, 'docs', 'illustrators.json'),
                               encoding='utf-8')).get('map') or {})
    except Exception:
        return
    n = 0
    for cid, name in m.items():
        c = cards.get(cid)
        if c is not None and not (c.get('illustrator') or '').strip():
            c['illustrator'] = name
            n += 1
    if n:
        log('  イラストレーターを %d件に当てました' % n)


# 店が「旧裏」と言っているかどうか。カードラッシュは番号が {旧裏}、
# キャンプは 1st2 / neo1 / 1stGYM1、トレトクは 旧1 のような記号を使う
OLD_CODE = re.compile(r'^(1st|neo|旧|gym|opg|pmcg|vending)', re.I)


# 「PROMO」「その他」のように、どの弾か分からない書き方。収録弾の照合には使えない
GENERIC_CODE = {'promo', 'pr', 'p', 'その他', 'other', 'sp', 'etc', ''}


def _code_usable(code, num):
    code = (code or '').strip().lower()
    if code in GENERIC_CODE:
        return False
    # 「112/BW-P」のように番号の分母が弾名そのものなら、番号だけで十分決まる
    tail = (num or '').split('/')[-1]
    return tail.isdigit()


def _code_ok(code, setid):
    """店の収録記号とDBのsetIdが同じ弾を指していそうか。
    ADV1↔ad1 のように書き方が違うだけのことが多いので、頭2文字まで見る"""
    a = re.sub(r'[^a-z0-9]', '', (code or '').lower())
    b = re.sub(r'[^a-z0-9]', '', (setid or '').lower())
    if not a or not b:
        return True
    if b == a or b.startswith(a) or a.startswith(b):
        return True
    n = 0
    for x, y in zip(a, b):
        if x != y:
            break
        n += 1
    return n >= 2


def set_key(title):
    """店が書いている弾名から、突き合わせに使える芯を取り出す。
    「…「プレミアムファイル3」」のようにカギ括弧で弾名が書かれているものだけを信じる"""
    m = re.search(r'[「『]([^」』]{2,})[」』]', title or '')
    return norm(m.group(1)).replace('…', '').rstrip('.') if m else ''


def _is_old_back(it):
    if it.get('num') == '旧裏':
        return True
    if OLD_CODE.match((it.get('setcode') or '').strip()):
        return True
    t = it.get('settitle') or ''
    return ('旧裏' in t) or bool(OLD_CODE.match(t.strip()))


def _soft_key(s):
    """店のカテゴリ名とDBの弾名を比べるための形。書き方の違いを吸収する
    （「シャイニスターV」と「シャイニースターV」、「ポケモンGO」と「Pokemon GO」）"""
    return norm(s).lower().replace('ー', '').replace('ポケモン', 'pokemon').replace('é', 'e')


def match(items, cards):
    """迷ったら捨てる。間違った紐付けを1件出すほうが、取りこぼすより害が大きい"""
    by_num = collections.defaultdict(list)
    by_old = collections.defaultdict(list)     # 旧裏はDBに番号が無いので名前で引く
    by_set = collections.defaultdict(list)     # 番号が書かれていない商品は 収録記号＋名前 で引く
    for c in cards.values():
        n = (c.get('cardNumber') or '').strip().upper()
        if n and n != '-':
            by_num[n].append(c)
        if '旧裏' in (c.get('quickTags') or []):
            by_old[norm((c.get('name') or '').split(':')[0])].append(c)
        sid = (c.get('setId') or '').lower()
        if sid:
            by_set[(sid, norm((c.get('name') or '').split(':')[0]))].append(c)

    # 「113」のように総数が付かない番号で出す店がある（フルアヘッド）。
    # 同じ弾で「113/…」が1枚しか無ければ、その番号のことだと分かる
    by_left = collections.defaultdict(list)
    for c in cards.values():
        n = (c.get('cardNumber') or '').strip().upper()
        sid = (c.get('setId') or '').lower().split('-')[0]
        if '/' in n and sid:
            by_left[(sid, n.split('/')[0])].append(c)

    # 「スイクン」と「スイクンプレミアムファイル3」のように、同じ名前で始まる
    # 別の旧裏カード。どちらか分からないときの判断に使う
    old_longer = collections.defaultdict(list)
    _old_names = list(by_old.keys())
    for nm in _old_names:
        for nm2 in _old_names:
            if nm2 != nm and nm2.startswith(nm):
                old_longer[nm] += by_old[nm2]

    out, stat = [], collections.Counter()
    for it in items:
        # 晴れる屋2の傷有りは、同じ店の通常商品＝DBのカードが分かっているので直接当てる
        if it.get('cid'):
            c = cards.get(it['cid'])
            if not c:
                stat['DBに無い'] += 1
                continue
            stat['照合できた(' + it['shop'] + ')'] += 1
            out.append(_out_row(it, c, (c.get('cardNumber') or '').strip().upper(), 1))
            continue
        raw, num = it['name'], it['num']
        if num == '/':
            num = ''
        # 一覧で名前を途中で切る店がある（「メガレックウザ…」）。
        # そのときは前方一致で見ないと、番号が合っていても捨ててしまう
        trunc = bool(re.search(r'(?:…|\.\.\.)\s*$', raw))
        base = norm(LV.sub('', PAREN.sub('', re.sub(r'(?:…|\.\.\.)\s*$', '', raw))))
        def _same(c):
            n = norm((c.get('name') or '').split(':')[0])
            return n.startswith(base) if trunc else n == base
        cand = []
        setok = False
        if not num:
            # 番号が書かれていない商品。収録記号（DP4 等）と名前が両方合う
            # ものが1枚だけのときに限って採用する
            mo = (it.get('setcode') or '').strip().lower()
            cand = list(by_set.get((mo, base), [])) if mo else []
            if not cand:
                stat['番号なし'] += 1
                continue
        elif num != '旧裏':
            if '/' not in num:
                # 総数が付かない番号を、弾と名前からDBの番号に直す
                mo0 = (it.get('setcode') or '').strip().lower().split('-')[0]
                h = by_left.get((mo0, num), [])
                if len(h) > 1:
                    h = [c for c in h if _same(c)] or h
                if len(h) == 1:
                    num = (h[0].get('cardNumber') or '').strip().upper()
                else:
                    stat['番号を直せない'] += 1
                    continue
            cand = by_num.get(num, [])
            # セット記号（S8b 等）で絞る。DBのsetIdは s8b / s8b-m のように派生を持つ
            mo = (it.get('setcode') or '').strip().lower()
            if mo and mo != 'その他':
                nar = [c for c in cand if (c.get('setId') or '').lower() == mo
                       or (c.get('setId') or '').lower().startswith(mo + '-')]
                if nar:
                    cand = nar
            same = [c for c in cand if _same(c)]
            # 店が名前の後ろを省いていることがある（「パルキア」→ DBは「パルキアLV.X」、
            # 「メタグロス」→「メタグロスδ-デルタ種」）。弾の記号と番号で1枚に決まっていて、
            # その名前が店の名前で始まるときだけ同じカードとみなす
            if (not same and mo and mo != 'その他' and len(cand) == 1 and len(base) >= 2
                    and (cand[0].get('setId') or '').lower().split('-')[0] == mo.split('-')[0]
                    and norm((cand[0].get('name') or '').split(':')[0]).startswith(base)):
                same = cand
            cand = same
            # 商品名には弾が無く、どのカテゴリに置かれていたかで弾が分かる店
            # （トレカ侍・まんぞく屋）。DBの弾名にカテゴリ名が入っているものに絞る。
            # 1枚も合わなければ、同じ番号・名前の別の弾に化けるおそれがあるので捨てる
            soft = it.get('setsoft') or ''
            # 「176/S-P」のように番号の分母が弾名なら、番号だけで弾は決まっている
            if not (num or '').split('/')[-1].isdigit():
                soft = ''
            if cand and soft:
                parts = [p for p in (_soft_key(x) for x in re.split(r'[/／]', soft)) if len(p) >= 2]
                nar = [c for c in cand
                       if any(p in _soft_key(c.get('setName') or '') for p in parts)]
                if nar:
                    cand = nar
                    setok = True
                elif not (it.get('setcode') or '').strip():
                    stat['収録弾が合わない'] += 1
                    continue
                # 弾の記号（M6A 等）も書いてあれば、カテゴリ名の書き方違い
                # （「30thセレブレーション」と「30th CELEBRATION」）は記号のほうで確かめる
            # 店が弾を名乗っているのに、DB側がまるで別の弾しか持っていないときは捨てる。
            # 番号と名前だけで当てると、同じ番号を使う別の弾のカードに化ける
            # （エンテイ PRE2 002/009 が「ポケパーク」の5万円に化けるたぐい）
            if cand and _code_usable(mo, num) and not _is_old_back(it):
                keep = [c for c in cand if _code_ok(mo, c.get('setId'))]
                if not keep:
                    stat['収録弾が合わない'] += 1
                    continue
                cand = keep
        old_hit = False
        if not cand and _is_old_back(it):
            old_hit = True
            # 旧裏はDB側に番号が無い（店は {旧裏} や「1st2 002/048」と書く）ので名前で引く。
            # 旧裏だと分かっている商品にだけ使う。番号が合わなかっただけの現行カードに
            # これを使うと、同名の旧裏カードに化ける（エンテイ PRE2 002/009 が
            # 「めざめる伝説」の4万円に紐づいていた）
            # 同じ名前が複数の弾にあるとき（リザードンLV.76は40万と65万）は
            # 取り違えの害が大きいので、下の同点判定で捨てる
            cand = by_old.get(base, [])
            # 店がカギ括弧付きで弾名を書いているなら、それで絞る。
            # 同じ名前のカードが別の弾にもあるので（ホウオウはプレミアムファイル3にも
            # めざめる伝説にもいる）、ここで合わせないと値段が桁違いに化ける
            key = set_key(it.get('settitle') or '')
            if cand and key and len(key) >= 2:
                nar = [c for c in cand if key in norm(c.get('setName') or '')]
                if not nar:
                    stat['旧裏で弾が合わない'] += 1
                    continue
                cand = nar
            else:
                # カギ括弧が無い店は今までどおり。合う弾があれば寄せるだけ
                st = norm(re.sub(r'[（(].*', '', it.get('settitle') or '')).replace('…', '')
                if cand and st and len(st) >= 3:
                    nar = [c for c in cand if st in norm(c.get('setName') or '')]
                    if nar:
                        cand = nar
            if not cand:
                stat['旧裏でDBに無い'] += 1
                continue
        if not cand:
            stat['DBに無い'] += 1
            continue
        # 版（ミラー・1ED・キラ等）の判定は、かっこ書きとレアリティだけを見る。
        # カード名まで見ると「ドーミラー」の“ミラー”を拾って、ミラー版に化ける
        want = variant_of(' '.join(PAREN.findall(raw)) + ' ' + it.get('rarity', ''))
        # 「アンリミ」と書かれた商品を1ED版に当ててはいけない（値段が桁違いになる）
        notes = ' '.join(PAREN.findall(raw))
        unlim = 'アンリミ' in notes
        marked = 'マークあり' in notes or 'マーク有' in notes
        scored = []
        for c in cand:
            nm = c.get('name') or ''
            have = db_variant(nm.split(':', 1)[1] if ':' in nm else '')
            if unlim and '1ed' in have:
                continue
            if marked and 'nomark' in have:
                continue
            scored.append((3 * len(want & have) - 2 * len(want ^ have), c))
        scored.sort(key=lambda x: -x[0])
        if not scored or scored[0][0] < 0:
            stat['版が合わない'] += 1
            continue
        if len(scored) > 1 and scored[0][0] == scored[1][0]:
            stat['版の判断がつかない'] += 1
            continue
        c = scored[0][1]
        stat['照合できた(' + it['shop'] + ')'] += 1
        # 店が収録弾を書いていない商品（カードラッシュの「その他」）は、
        # 同じ番号・同じ名前の別の弾かもしれない。あとで印を出すために残す
        code = (it.get('setcode') or '').strip()
        # 番号の分母が弾名（112/BW-P）なら、記号が無くても弾は確定している
        sure = 1 if ((_code_usable(code, num) and _code_ok(code, c.get('setId')))
                     or not (num or '').split('/')[-1].isdigit() or setok) else 0
        # 旧裏は番号が無く名前で当てているので、1ED・マークなし等の版まではわからない。
        # 値段が桁違いに見えるのはたいていこれなので、確実でない印を付けておく
        if old_hit:
            sure = 0
            # 名前だけで当てているので、手元に無いカードを売られると
            # 同じ名前の高いカードに化ける。値段で見て無理があるものは捨てる
            ref = c.get('price') or 0
            if ref:
                ratio = it['price'] / ref
                if ratio < OLD_FLOOR.get(it['cond'], 0.40):
                    stat['旧裏で値段が合わない'] += 1
                    continue
                # 同じ名前で始まる別のカードのほうが値段的に近いなら、
                # どちらか分からないので出さない
                near = [x.get('price') or 0 for x in old_longer.get(base, [])]
                if any(q and abs(math.log(it['price'] / q)) < abs(math.log(ratio))
                       for q in near):
                    stat['旧裏で別の版かもしれない'] += 1
                    continue
        out.append(_out_row(it, c, num, sure))
    return out, stat


def _out_row(it, c, num, sure):
    return {'shop': it['shop'], 'pid': it['pid'], 'url': it['url'], 'sure': sure,
            'vid': it.get('vid', ''), 'mall': it.get('mall', ''),
            'cond': it['cond'], 'crPrice': it['price'],
            'stock': it['stock'], 'soldout': it['soldout'], 'num': num,
            'id': c['id'], 'name': c.get('name') or '',
            'setName': c.get('setName') or '', 'series': c.get('series') or '',
            'code': (c.get('setCode') or c.get('setId') or '').upper(),
            'rar': c.get('rarityLabel') or c.get('rarity') or '',
            'tags': '|'.join(c.get('quickTags') or []),
            'image': c.get('customImage') or c.get('image') or '',
            'price': c.get('price') or 0, 'owned': c.get('owned') or 0,
            'fav': 1 if c.get('favorite') else 0,
            'ill': c.get('illustrator') or '',
            'lst': it.get('listed', ''),
            'cnd': it.get('cnd', ''),
            'simg': it.get('simg') or it.get('img') or ''}


# ── 3. まとめてJSONに ─────────────────────────────────
COLS = ['pid', 'cond', 'name', 'set', 'num', 'ser', 'img',
        'price', 'cr', 'stock', 'owned', 'cheap', 'new', 'sold', 'soldAt', 'hr', 'id',
        'shop', 'url', 'vid', 'sure', 'code', 'rar', 'tags', 'fst',
        'mall',       # マイカだけ。モールの中のどの店か（送料が店ごとにかかる）
        'fav',        # アプリで★を付けたカードか
        'ill',        # イラストレーター（公式のカード検索から）
        'lst',        # 店が出品した日。取れるのはキャンプだけ（fstは「見つけた日」）
        'cnd',        # 店の表記そのままの状態（A- / B+ など）。キャンプとオルタで取れる
        'simg']       # 店の商品画像（BIGWEB・トレトク）。カードの画像が出ないときの代わり
# 画像URLと商品URLは同じ頭が延々と続くので、共通部分を外に出して行から削る
# （スマホで毎回落とすファイルなので、数MB減るのは効く）
IMG_BASE = 'https://cdn.shopify.com/s/files/1/0763/0536/7360/'
TC_PROD = TC + '/products/'
CR_PROD = 'https://www.cardrush-pokemon.jp/product/'
TT_PROD = TT + '/item/details/'
FF_PROD = FF + '/products/detail/'
BW_PROD = BW_VIEW
YY_PROD = YY + '/sell/poc/card/'
TR_PROD = TR + '/shop/g/g'
PB_PROD = PB
OL_PROD = OL + '/pokemon/product/detail/'
SG_PROD = SG + '/product/detail/'
MY_PROD = MY + '/pokemon-trading-card-game/items/single-card/'
# 店ごとの「商品URLの頭」。行からはこの部分を削って、ページ側で戻す
CL = 'https://www.c-labo-online.jp'
CL_PROD = CL + '/product/'
HB = 'https://www.hobbystation-single.jp'
HB_PROD = HB + '/pk/product/detail/'
FA = 'https://pokemon-card-fullahead.com'
FA_PROD = FA + '/shopdetail/'
BE = 'https://www.bee-honpo.com'
BE_PROD = BE + '/view/item/'

PROD_BASE = [('tc', TC_PROD), ('tt', TT_PROD), ('ff', FF_PROD), ('bw', BW_PROD),
             ('be', BE_PROD), ('fa', FA_PROD), ('hb', HB_PROD), ('cl', CL_PROD),
             ('yy', YY_PROD), ('tr', TR_PROD), ('pb', PB_PROD), ('ol', OL_PROD),
             ('my', MY_PROD), ('sg', SG_PROD), ('h2', H2_PROD),
             ('tz', 'https://www.torezamunet.com/product/'),
             ('mz', 'https://shopmanzokuya.com/products/detail/')]


def shrink(row):
    i = COLS.index
    img = row[i('img')] or ''
    if img.startswith(IMG_BASE):
        row[i('img')] = img[len(IMG_BASE):]
    url = row[i('url')] or ''
    if url.startswith(CR_PROD):
        row[i('url')] = ''            # カードラッシュは商品番号から組み立て直せる
    else:
        for _, b in PROD_BASE:
            if url.startswith(b):
                row[i('url')] = url[len(b):]
                break
    cid, hr = row[i('id')] or '', row[i('hr')] or ''
    if hr and cid == 'hareruya2-' + hr:
        row[i('id')] = ''
    return row
KEEP_SOLD_DAYS = 14        # 売れたものを何日ぶん残して見せるか
MAX_RATIO = 1.3            # 相場よりこれ以上高いものは買い得リストに載せない
# 旧裏を名前だけで当てたとき、状態に対してこれより安いものは別カードとみなす。
# 傷んでいても相場のこれ以下にはならない、という線
OLD_FLOOR = {'A': 0.40, 'B': 0.30, 'C': 0.20, 'D': 0.15}


def watch_from(rowsout):
    """店ごとの、いちばん古い「見つけた日」"""
    i_s, i_f = COLS.index('shop'), COLS.index('fst')
    out = {}
    for a in rowsout:
        sh = a[i_s] if i_s < len(a) else ''
        fs = a[i_f] if i_f < len(a) else ''
        if not sh or not fs:
            continue
        if sh not in out or fs < out[sh]:
            out[sh] = fs
    return out


# ── カードラボ ────────────────────────────────────
CL_LI = re.compile(r'list_item_cell[^>]*list_item_(\d+)">(.*?)</li>', re.S)
CL_NAME = re.compile(r'<span class="goods_name">(.*?)</span>\s*</p>', re.S)
CL_PRICE = re.compile(r'class="selling_price">.*?([\d,]+)<span class="currency_label', re.S)
CL_STOCK = re.compile(r'class="stock">在庫数(\d+)')
# 「【ポケカ】ガイ【ミラー】MF 036/040」
CL_PARSE = re.compile(r'^【ポケカ】(.+?)【([^】]*)】\s*([0-9A-Za-z\-]+)\s+'
                      r'([0-9A-Za-z]{1,4}/[0-9A-Za-z\-]{1,8})$')
CL_SKIP = ('オリパ', 'くじ', 'BOX', '未開封', 'PSA', 'BGS', 'サプライ', 'スリーブ',
           'デッキケース', '詰め合わせ', '福袋')
# 「※プレイ用特価品※」「※キズ大※」のような印。状態として読む
CL_MARK = re.compile(r'※([^※]{1,12})※')
CL_COND = (('キズ大', 'C'), ('キズ', 'B'), ('特価', 'B'), ('プレイ用', 'B'))


def cl_parse(pid, seg):
    mn = CL_NAME.search(seg)
    mp = CL_PRICE.search(seg)
    if not (mn and mp):
        return None
    title = re.sub(r'<[^>]+>', '', mn.group(1))
    title = re.sub(r'\s+', ' ', title).strip()
    if any(w in title for w in CL_SKIP):
        return None
    # 「(ゲッコウガマーク)」のような押し印つきは別物なので扱わない
    if re.search(r'[（(][^）)]*マーク[）)]\s*$', title):
        return None
    # 末尾の（EX）などは付録なので落としてから形を見る
    body = re.sub(r'[（(][^）)]{1,6}[）)]\s*$', '', title).strip()
    # 「※プレイ用特価品※」は状態の話。名前からは外して状態に回す
    cond = 'A'
    for mk in CL_MARK.findall(body):
        for w, c in CL_COND:
            if w in mk:
                cond = c
                break
    body = CL_MARK.sub('', body).strip()
    m = CL_PARSE.match(body)
    if not m:
        return None
    name, var, setcode, num = (m.group(1).strip(), m.group(2).strip(),
                               m.group(3).strip(), m.group(4).strip().upper())
    if not name:
        return None
    # 2つ目の【】は「ミラー」のこともレアリティ（U/RR など）のこともある。
    # ミラーは別のカードとして登録されているので名前に付けて見分けさせ、
    # それ以外はレアリティとして扱う
    rar = ''
    if 'ミラー' in var:
        name = '%s（%s）' % (name, var)
    elif var and var != '-':
        rar = var
    # 「PROMO」は弾の記号ではなく、番号のほうに本当の弾が入っている
    if setcode.upper() in ('PROMO', 'PR'):
        setcode = ''
    ms = CL_STOCK.search(seg)
    stock = int(ms.group(1)) if ms else 0
    return {'shop': 'CL', 'pid': 'cl' + pid, 'cond': cond,
            'url': CL_PROD + pid,
            'name': name, 'rarity': rar, 'num': num,
            'setcode': setcode, 'settitle': '',
            'price': int(mp.group(1).replace(',', '')),
            'stock': stock, 'soldout': stock <= 0}


def cl_scrape():
    """カードラボ。カテゴリを辿れないのでキーワード検索から。1ページ120件"""
    items, miss, first = {}, 0, None
    page = 1
    while page <= 200:
        h = fetch('%s/product-list?keyword=%s&available=1&num=120&page=%d'
                  % (CL, urllib.parse.quote('ポケカ'), page))
        if not h:
            miss += 1
            if miss >= 3:
                log('  カードラボに繋がらないので今回は見送ります')
                return []
            page += 1
            continue
        miss = 0
        segs = CL_LI.findall(h)
        if not segs:
            break
        # 最後まで来ると1ページ目を返してくるので、それで打ち切る
        if page > 1 and segs[0][0] == first:
            log('  カードラボ %dページで一巡しました' % (page - 1))
            break
        if page == 1:
            first = segs[0][0]
        for pid, seg in segs:
            it = cl_parse(pid, seg)
            if it and not it['soldout']:
                items.setdefault(it['pid'], it)
        page += 1
        if page % 20 == 0:
            log('  カードラボ %dページ 累計%d件' % (page, len(items)))
        if over_budget():
            log('  カードラボ 時間切れでここまで（%dページ）' % page)
            break
    log('  カードラボ %d件' % len(items))
    return list(items.values())


# ── ホビーステーション ────────────────────────────
# 門番ページのJavaScriptが入れているCookie。これが無いと一覧を返さない
HB_COOKIE = 'eccube_bot_check=v3rified_hbst_key'
HB_LI = re.compile(r'<li>(.*?)</li>', re.S)
HB_CODE = re.compile(r'background-color: lightcyan;">\s*([^<\s]+)\s*</div>')
HB_ID = re.compile(r'/pk/product/detail/(\d+)')
HB_NAME = re.compile(r'list_product_Name_sp">.*?alt=""/>\s*([^<]+)</a>', re.S)
HB_PRICE = re.compile(r'class="packageDetail">\s*([\d,]+)円')
# 「PK-SM-P-397P」「PK-XY2-023SR」「PK-SM1M066SR」（区切りが無い型もある）。
# 番号の後ろはレアリティの記号
HB_PARSE = re.compile(r'^(.*?)-?(\d{3,4})([A-Za-z]*)$')
# 「0TK-」「0TKB-」で始まるのはキズあり特価
HB_DMG = re.compile(r'^0TKB?-')
HB_SKIP = ('PSA', 'BGS', '未開封', 'BOX', 'サプライ')


def hb_parse(seg):
    mc = HB_CODE.search(seg)
    mi = HB_ID.search(seg)
    mn = HB_NAME.search(seg)
    mp = HB_PRICE.search(seg)
    if not (mc and mi and mn and mp):
        return None
    if 'icon_soldout' in seg:
        return None
    code = mc.group(1).strip()
    name = re.sub(r'\s+', ' ', mn.group(1)).strip()
    if any(w in name + code for w in HB_SKIP):
        return None
    body = re.sub(r'^PK-', '', code).rstrip('-')
    cond = 'A'
    if HB_DMG.match(body):              # キズあり特価は状態Bとして扱う
        cond = 'B'
        body = HB_DMG.sub('', body)
    m = HB_PARSE.match(body)
    if not m or not m.group(1):
        return None                     # 番号が読めないもの（記念カード等）は当てられない
    # 名前の頭にある【キズあり特価】などを落とす
    name = re.sub(r'^(?:【[^】]*】|\s)+', '', name)
    if not name:
        return None
    pid = mi.group(1)
    return {'shop': 'HB', 'pid': 'hb' + pid, 'cond': cond,
            'url': HB_PROD + pid,
            'name': name, 'rarity': m.group(3).upper(),
            'num': m.group(2), 'setcode': m.group(1).strip(),
            'settitle': '', 'price': int(mp.group(1).replace(',', '')),
            'stock': 0, 'soldout': False}


def hb_scrape():
    """ホビーステーション。在庫ありだけに絞って1ページ60件"""
    items, miss = {}, 0
    page = 1
    while page <= 400:
        h = fetch('%s/pk/product/list?pageno=%d&stock_available=1' % (HB, page),
                  cookie=HB_COOKIE)
        if not h:
            miss += 1
            if miss >= 3:
                log('  ホビーステーションに繋がらないので今回は見送ります')
                return []
            page += 1
            continue
        miss = 0
        n = 0
        for seg in HB_LI.findall(h):
            if '/pk/product/detail/' not in seg:
                continue
            n += 1
            it = hb_parse(seg)
            if it:
                items.setdefault(it['pid'], it)
        if not n:
            break                       # 商品が無くなったら終わり
        page += 1
        if page % 40 == 0:
            log('  ホビーステーション %dページ 累計%d件' % (page, len(items)))
        if over_budget():
            log('  ホビーステーション 時間切れでここまで（%dページ）' % page)
            break
    log('  ホビーステーション %d件' % len(items))
    return list(items.values())


# ── フルアヘッド ──────────────────────────────────
# 「PK-M6-113 メガレックウザex MUR」。弾の記号に - が入る（SV-P など）ので
# 番号の直前の - で切る
FA_NAME = re.compile(r'^PK-(.+)-(\d{1,4}[A-Za-z]?)\s+(.+)$')
FA_BLOCK = re.compile(r'<a href="(/shopdetail/\d+/[^"]*)">(.*?)</span>\s*</a>(.*?)'
                      r'(?=<a href="/shopdetail/|$)', re.S)
FA_ITEMNAME = re.compile(r'class="itemName">([^<]+)')
FA_PRICE = re.compile(r'class="itemPrice">\s*<strong>([\d,]+)円')
FA_SMALL = re.compile(r'残りあと(\d+)個')
FA_SOLD = re.compile(r'売り切れ|SOLD\s*OUT', re.I)
FA_RAR = re.compile(r'\s+([A-Z]{1,4}|★)$')
FA_SKIP = ('PSA', 'BGS', 'ARS', '未開封', 'BOX', 'パック', 'サプライ', 'スリーブ')
# 頭に付く【キズ格安】などの印。状態として読む
FA_MARK = re.compile(r'^(?:【([^】]*)】\s*)+')
FA_COND = (('キズ大', 'C'), ('キズ', 'C'), ('傷', 'C'), ('格安', 'C'), ('プレイ用', 'B'))


def fa_parse(url, seg, title):
    title = re.sub(r'\s+', ' ', title).strip()
    if any(w in title for w in FA_SKIP):
        return None
    # 「【キズ格安】PK-…」のように頭に印が付くことがある。外して状態に回す
    cond = 'A'
    mk = FA_MARK.match(title)
    if mk:
        head = title[:mk.end()]
        for w, c in FA_COND:
            if w in head:
                cond = c
                break
        title = title[mk.end():].strip()
    m = FA_NAME.match(title)
    if not m:
        return None
    setcode, num, rest = m.group(1).strip(), m.group(2).strip(), m.group(3).strip()
    mr = FA_RAR.search(rest)
    rar = mr.group(1) if mr else ''
    name = FA_RAR.sub('', rest).strip()
    if not name:
        return None
    mp = FA_PRICE.search(seg)
    if not mp:
        return None
    ms = FA_SMALL.search(seg)
    pid = re.search(r'/shopdetail/(\d+)', url).group(1)
    return {'shop': 'FA', 'pid': 'fa' + pid, 'cond': cond,
            'url': FA_PROD + pid + '/',
            'name': name, 'rarity': rar, 'num': num.upper(),
            'setcode': setcode, 'settitle': '',
            'price': int(mp.group(1).replace(',', '')),
            'stock': int(ms.group(1)) if ms else 0,
            'soldout': bool(FA_SOLD.search(seg))}


def fa_cats():
    """弾ごとのカテゴリ（/shopbrand/m06/ など）"""
    h = fetch(FA + '/', enc='euc-jp')
    if not h:
        return []
    cats = set(re.findall(r'href="(/shopbrand/[0-9a-z\-]+/)"', h))
    # rarity-/kind-/type- は弾別と同じ商品を別の切り口で並べ直しただけ。
    # 全部見ると同じものを何度も取りに行くことになる
    return sorted(c for c in cats
                  if not re.match(r'/shopbrand/(rarity|kind|type)-', c))


def fa_scrape():
    """フルアヘッド。弾ごとのカテゴリを1つずつ、ページ送りで最後まで"""
    cats = fa_cats()
    if not cats:
        log('  フルアヘッドに繋がりません')
        return []
    log('  フルアヘッド カテゴリ %d件' % len(cats))
    items, miss = {}, 0
    for i, cat in enumerate(cats, 1):
        page = 1
        while page <= 60:
            u = '%s%spage%d/' % (FA, cat, page) if page > 1 else FA + cat
            h = fetch(u, enc='euc-jp')
            if not h:
                miss += 1
                if miss >= 5:
                    log('  フルアヘッドに繋がらないので今回は見送ります')
                    return []
                break
            miss = 0
            n = 0
            for url, head, seg in FA_BLOCK.findall(h):
                mt = FA_ITEMNAME.search(head) or FA_ITEMNAME.search(seg)
                if not mt:
                    continue
                n += 1
                it = fa_parse(url, seg, mt.group(1))
                if it and not it['soldout']:
                    items.setdefault(it['pid'], it)
            if not n:
                break
            page += 1
        if i % 40 == 0:
            log('  フルアヘッド %d/%dカテゴリ 累計%d件' % (i, len(cats), len(items)))
        if over_budget():
            log('  フルアヘッド 時間切れでここまで（%d/%dカテゴリ）' % (i, len(cats)))
            break
    log('  フルアヘッド %d件' % len(items))
    return list(items.values())


# ── Bee本舗 ────────────────────────────────────────
# シングル／高額シングル／特価。鑑定品・海外・未開封・サプライのカテゴリは見ない
BE_CATS = ('ct105', 'ct2407', 'ct1236')
BE_LI = re.compile(r'<li>(.*?)</li>', re.S)
BE_ID = re.compile(r'/view/item/(\d+)')
BE_NAME = re.compile(r'<span class="value">([^<]{2,200})</span>')
BE_PRICE = re.compile(r'tax-included.*?<span class="price">.*?([\d,]+)\s*<span class="tax', re.S)
BE_STOCK = re.compile(r'在庫数</span>\s*<span>\s*(\d+)\s*</span>', re.S)
# 「(SV3-113/108)」「(021/052)」の両方。弾の記号に - が入る（SM-P など）ので
# 番号の直前の - で切る
BE_CODE = re.compile(r'[(（]\s*(?:(.+)-)?(\d{1,3}[A-Za-z]?/[0-9A-Za-z\-]{1,8})\s*[)）]\s*$')
BE_RAR = re.compile(r'\[([^\]]*)\]\s*[(（][^)）]*[)）]\s*$')
BE_COND = re.compile(r'【状態\s*([A-D])')
# 鑑定品と海外は集める対象ではない
BE_SKIP = ('PSA', 'BGS', 'ARS', '英語', '中国語', '韓国語', '海外',
           '未開封', 'BOX', 'パック', 'サプライ', 'スリーブ', 'デッキケース')


def be_parse(seg):
    """商品1件ぶんのHTMLをほどく"""
    mi = BE_ID.search(seg)
    mn = BE_NAME.search(seg)
    if not mi or not mn:
        return None
    title = re.sub(r'\s+', ' ', mn.group(1)).strip()
    if any(w in title for w in BE_SKIP):
        return None
    mc = BE_CODE.search(title)
    if not mc:
        return None                     # 番号が書かれていないものは当てられない
    setcode = (mc.group(1) or '').strip()
    num = mc.group(2).strip().upper()
    mr = BE_RAR.search(title)
    rar = (mr.group(1) or '').strip() if mr else ''
    md = BE_COND.search(title)
    cond = md.group(1) if md else 'A'
    # 名前は、前の【】《》と、後ろの[レアリティ](番号) を落とした残り
    name = BE_CODE.sub('', title)
    name = BE_RAR.sub('', name) if mr else name
    name = re.sub(r'\[[^\]]*\]\s*$', '', name)
    name = re.sub(r'^(?:【[^】]*】|《[^》]*》|\s)+', '', name)
    name = re.sub(r'《[^》]*》', '', name).strip()
    if not name:
        return None
    mp = BE_PRICE.search(seg)
    if not mp:
        return None
    price = int(mp.group(1).replace(',', ''))
    ms = BE_STOCK.search(seg)
    stock = int(ms.group(1)) if ms else 0
    pid = mi.group(1)
    return {'shop': 'BE', 'pid': 'be' + pid, 'cond': cond,
            'url': BE_PROD + pid,
            'name': name, 'rarity': rar, 'num': num,
            'setcode': setcode, 'settitle': '',
            'price': price, 'stock': stock, 'soldout': stock <= 0}


def be_scrape():
    """Bee本舗。カテゴリごとに1ページ50件。最後のページまで進める"""
    items, miss = {}, 0
    for cat in BE_CATS:
        page, got, dry = 1, 0, 0
        while page <= 600:
            h = fetch('%s/view/category/%s?page=%d' % (BE, cat, page))
            if not h:
                miss += 1
                if miss >= 3:
                    log('  Bee本舗に繋がらないので今回は見送ります')
                    return []
                break
            miss = 0
            segs = BE_LI.findall(h)
            n = live = 0
            for seg in segs:
                if '/view/item/' not in seg:
                    continue
                n += 1
                it = be_parse(seg)
                if it and not it['soldout']:
                    live += 1
                    items.setdefault(it['pid'], it)
            if not n:
                break                   # 商品が1つも無い＝最後まで来た
            # 在庫ありが先に並び、売り切れが後ろに何百ページも続く。
            # 在庫が尽きたら、そこから先を見ても買えるものは無い
            dry = 0 if live else dry + 1
            if dry >= 2:
                log('  Bee本舗 %s は%dページで在庫が尽きました' % (cat, page))
                break
            got += n
            page += 1
            if page % 50 == 0:
                log('  Bee本舗 %s %dページ 累計%d件' % (cat, page, len(items)))
            if over_budget():
                log('  Bee本舗 時間切れでここまで（%s %dページ）' % (cat, page))
                break
        log('  Bee本舗 %s %dページ・%d件' % (cat, page - 1, got))
    log('  Bee本舗 %d件' % len(items))
    return list(items.values())


# ── トレカ侍 ───────────────────────────────────────
# カードラボと同じ「おちゃのこネット」。一覧の作りも同じなので CL_LI 等を使う。
# 商品名に弾の記号が無い（「マキシの熱血(SAR)(113/078)」）ので、
# 弾ごとのカテゴリから読んで、カテゴリ名を収録弾として持たせる
TZ = 'https://www.torezamunet.com'
TZ_PROD = TZ + '/product/'
TZ_TOP = TZ + '/sub-category/352'          # ポケモンカードの弾一覧
TZ_CAT = re.compile(r'href="https://www\.torezamunet\.com/product-list/(\d+)"[^>]*>(.*?)</a>', re.S)
# 「(113/078)」「(119/086 AR)」
TZ_NUM = re.compile(r'^\s*(\d{1,3}[A-Za-z]?/[0-9A-Za-z\-]{1,8})(?:\s+([A-Za-z★]{1,5}))?\s*$')
TZ_RAR = re.compile(r'^[A-Za-z★]{1,5}$')
TZ_BARE = re.compile(r'^(.+?)\s+(\d{1,3}[A-Za-z]?/[0-9A-Za-z\-]{1,8})(?:\s+([A-Za-z★]{1,5}))?$')
TZ_SKIP = ('PSA', 'BGS', 'ARS', '未開封', 'BOX', 'パック', 'サプライ', 'スリーブ', 'オリパ',
           'くじ', '福袋', '謎袋', '海外', '英語', '中国語', '韓国語', 'デッキ販売')


def tz_parse(pid, seg, cat):
    mn = CL_NAME.search(seg)
    mp = CL_PRICE.search(seg)
    if not (mn and mp):
        return None
    title = re.sub(r'\s+', ' ', html_unescape(re.sub(r'<[^>]+>', '', mn.group(1)))).strip()
    title = re.sub(r'^(?:☆[^☆]{1,10}☆\s*)+', '', title)      # 「☆SALE☆」
    if any(w in title for w in TZ_SKIP):
        return None
    # 後ろの「[2号店併売中]」「【…併売中】」「★」、[s12a] のような記号は名前ではない
    setcode = ''
    while True:
        m = re.search(r'\s*(?:\[([^\]]*)\]|【([^】]*)】|★)\s*$', title)
        if not m:
            break
        tag = (m.group(1) or '').strip()
        if re.fullmatch(r'[a-z]{1,4}\d{1,2}[a-z]?', tag):
            setcode = tag
        title = title[:m.start()].strip()
    # 頭の「【状態B】」は状態
    cond = 'A'
    while True:
        m = re.match(r'\s*【([^】]*)】\s*', title)
        if not m:
            break
        mc = re.search(r'状態\s*([A-D])', m.group(1))
        if mc:
            cond = mc.group(1)
        title = title[m.end():]
    groups = PAREN.findall(title)
    num = rar = ''
    extra = []
    for g in groups:
        mm = TZ_NUM.match(g)
        if mm and not num:
            num = mm.group(1).upper()
            rar = rar or (mm.group(2) or '')
        elif TZ_RAR.match(g.strip()) and not rar:
            rar = g.strip()
        elif 'ミラー' in g or 'ボール' in g:
            extra.append(g.strip())
    name = re.split(r'[(（]', title, 1)[0].strip()
    if not num:
        # かっこを使わず「ユキノオー 006/071 R」と書く弾もある
        mb = TZ_BARE.match(name)
        if mb:
            name, num = mb.group(1).strip(), mb.group(2).upper()
            rar = rar or (mb.group(3) or '')
    if not num:
        return None                 # 番号の無いもの（コモンを技名で書いたもの等）は当てられない
    if not name:
        return None
    # ミラーは別のカードとして登録されているので、かっこ書きで名前に付けて見分けさせる
    for g in extra:
        name += '（%s）' % g
    return {'shop': 'TZ', 'pid': 'tz' + pid, 'cond': cond,
            'url': TZ_PROD + pid,
            'name': name, 'rarity': rar, 'num': num,
            'setcode': setcode, 'settitle': '', 'setsoft': cat,
            'price': int(mp.group(1).replace(',', '')),
            'stock': 0, 'soldout': False}


def tz_cats():
    h = fetch(TZ_TOP, ua=UA_TOOL)
    out, seen = [], set()
    for cid, t in TZ_CAT.findall(h or ''):
        t = re.sub(r'<[^>]+>|\s+', ' ', t).strip()
        if cid in seen or cid == '352' or len(t) < 2:
            continue
        seen.add(cid)
        out.append((cid, t))
    return out


def tz_scrape():
    """トレカ侍。弾ごとのカテゴリを1ページ120件で。売り切れは一覧に出ない"""
    cats = tz_cats()
    if not cats:
        log('  トレカ侍に繋がりません')
        return []
    log('  トレカ侍 カテゴリ %d件' % len(cats))
    items, miss = {}, 0
    for i, (cid, cat) in enumerate(cats, 1):
        first = None
        for page in range(1, 80):
            h = fetch('%s/product-list/%s?num=120&page=%d' % (TZ, cid, page), ua=UA_TOOL)
            time.sleep(1)
            if not h:
                miss += 1
                if miss >= 3:
                    log('  トレカ侍に繋がらないので今回は見送ります')
                    return []
                break
            miss = 0
            segs = CL_LI.findall(h)
            if not segs:
                break
            # 最後のページを越えると1ページ目を返してくる
            if page > 1 and segs[0][0] == first:
                break
            if page == 1:
                first = segs[0][0]
            for pid, seg in segs:
                it = tz_parse(pid, seg, cat)
                if it:
                    items.setdefault(it['pid'], it)
            if len(segs) < 120:
                break
        if i % 15 == 0:
            log('  トレカ侍 %d/%dカテゴリ 累計%d件' % (i, len(cats), len(items)))
        if over_budget():
            log('  トレカ侍 時間切れでここまで（%d/%dカテゴリ）' % (i, len(cats)))
            break
    log('  トレカ侍 %d件' % len(items))
    return list(items.values())


# ── まんぞく屋 ─────────────────────────────────────
# EC-CUBE。商品名が「[RR]〈M4 003/083〉《スピアーex》」と、レアリティ・弾・番号・名前に
# 分かれている。弾の記号が抜けている商品（〈100/078〉）があるので、弾ごとのカテゴリから読み、
# カテゴリ名を収録弾として持たせる
MZ = 'https://shopmanzokuya.com'
MZ_PROD = MZ + '/products/detail/'
MZ_ROOT = '999'                            # ◆ポケカ◆ ポケモンカード
MZ_LI = re.compile(r'<li class="ec-shelfGrid__item">(.*?)</li>', re.S)
MZ_ID = re.compile(r'/products/detail/(\d+)')
MZ_TITLE = re.compile(r'class="ec-shelfGrid__item-text mzk" title="([^"]*)"')
MZ_PRICE = re.compile(r'price02-default">\s*￥([\d,]+)')
MZ_STOCK = re.compile(r'rd-pstock">([^<]*)')
MZ_KIZU = re.compile(r'rd-kizu"[^>]*>\s*状態\s*([A-D][+\-]?)')   # 画像の左上の「状態A-」「状態C」
MZ_PARSE = re.compile(r'^\s*[\[【]([^\]】]*)[\]】]\s*〈([^〉]*)〉\s*《([^》]*)》\s*$')
MZ_SKIP = ('PSA', 'BGS', 'ARS', '未開封', 'BOX', 'パック', 'サプライ', 'スリーブ', 'オリパ',
           '福袋', '予約', '海外', '英語', '中国語', '韓国語')


def mz_parse(seg, cat):
    mi, mt, mp = MZ_ID.search(seg), MZ_TITLE.search(seg), MZ_PRICE.search(seg)
    if not (mi and mt and mp):
        return None
    title = html_unescape(mt.group(1)).strip()
    if any(w in title for w in MZ_SKIP):
        return None
    m = MZ_PARSE.match(title)
    if not m:
        return None
    rar, mid, name = m.group(1).strip(), m.group(2).strip(), m.group(3).strip()
    mm = re.match(r'^(?:(\S+)\s+)?(\d{1,3}[A-Za-z]?/[0-9A-Za-z\-]{1,8})$', mid)
    if not mm or not name:
        return None
    ms = MZ_STOCK.search(seg)
    st = (ms.group(1) if ms else '').strip()
    if '×' in st or '売' in st or '切' in st:
        return None
    sn = re.search(r'(\d+)', st)
    pid = mi.group(1)
    # 傷ありは同じ商品名のまま別の商品になっていて、画像に「状態B」などの札が付いている。
    # 札が無いものが美品（状態A）
    mk = MZ_KIZU.search(seg)
    cnd = mk.group(1) if mk else 'A'
    return {'shop': 'MZ', 'pid': 'mz' + pid, 'cond': cnd[0], 'cnd': cnd,
            'url': MZ_PROD + pid,
            'name': name, 'rarity': '' if rar == '-' else rar,
            'num': mm.group(2).upper(), 'setcode': (mm.group(1) or '').strip(),
            'settitle': '', 'setsoft': cat,
            'price': int(mp.group(1).replace(',', '')),
            'stock': int(sn.group(1)) if sn else 0, 'soldout': False}


def mz_cats():
    """ポケカの下にある弾ごとのカテゴリ（絞り込みの選択肢から読む）"""
    h = fetch(MZ + '/products/list?category_id=' + MZ_ROOT, ua=UA_TOOL)
    # 開いているカテゴリは selected が付くので、属性はゆるく見る。
    # 同じ番号の選択肢がタイトル一覧の側にもある。弾が下に並ぶのは「◆ポケカ◆」の側
    m = re.search(r'<option value="%s"[^>]*>◆' % MZ_ROOT, h or '')
    if not m:
        return []
    out = []
    for cid, t in re.findall(r'<option value="(\d+)"[^>]*>([^<]*)</option>', h[m.start():])[1:]:
        if not t.startswith('\u3000'):
            break                       # 次のタイトル（デジカ等）に入った
        t = html_unescape(t).strip()
        if '未開封' in t or 'BOX' in t:
            continue
        # 「【J-M7】ハドウシーカー」→ 弾名だけ。プロモや高額品のまとめは弾を名乗っていない
        t = re.sub(r'^【[^】]*】\s*', '', t)
        if 'その他' in t or '高額' in t or '鑑定' in t:
            t = ''
        out.append((cid, t))
    return out


def mz_scrape():
    """まんぞく屋。弾ごとのカテゴリを1ページ100件で"""
    cats = mz_cats()
    if not cats:
        log('  まんぞく屋に繋がりません')
        return []
    items, miss = {}, 0
    # 弾の棚に入っていない商品がある（M2A のキチキギスexなど、少し前の弾）。
    # 最後に「ポケカ」全体の棚も読む。弾の棚で見つけたものは、そちらの弾名を残す
    for cid, cat in cats + [(MZ_ROOT, '')]:
        for page in range(1, 40):
            h = fetch('%s/products/list?category_id=%s&disp_number=100&pageno=%d'
                      % (MZ, cid, page), ua=UA_TOOL)
            time.sleep(1)
            if not h:
                miss += 1
                if miss >= 3:
                    log('  まんぞく屋に繋がらないので今回は見送ります')
                    return []
                break
            miss = 0
            segs = MZ_LI.findall(h)
            for seg in segs:
                it = mz_parse(seg, cat)
                if it:
                    items.setdefault(it['pid'], it)
            if len(segs) < 100:
                break
    log('  まんぞく屋 %d件' % len(items))
    return list(items.values())


def build(rows, prev, ok_shops=None):
    ok_shops = ok_shops if ok_shops is not None else {'CR', 'TC'}
    live = [r for r in rows if not r['soldout'] and r['price'] > 0 and r['crPrice'] > 0]

    # 「安い」の基準は店と状態ごとに決める。
    # 状態B/Cはそもそも相場より安いので、店をまたいだ一律の線では意味がない
    th, small = {}, []
    for key in sorted({r['shop'] + r['cond'] for r in live}):
        rr = sorted(r['crPrice'] / r['price'] for r in live
                    if r['shop'] + r['cond'] == key)
        if len(rr) < 30:
            small.append(key)          # 母数が足りないものは後で同じ店の代表値を借りる
            continue
        th[key] = {'med': round(statistics.median(rr), 4),
                   'q25': round(rr[int(len(rr) * .25)], 4)}
    for key in (prev.get('th') or {}):
        if key[:2] not in ok_shops and key not in th:
            th[key] = prev['th'][key]
    for key in small:
        shop = key[:2]
        src = th.get(shop + 'C') or th.get(shop + 'A') or th.get(shop + 'B')
        if src:
            th[key] = dict(src, borrowed=1)
        else:
            th[key] = {'med': 1, 'q25': 0, 'borrowed': 1}

    # 同じカード・同じ店・同じ状態の出品は、いちばん安いものだけ残す。
    # 相場より明らかに高いものは買う対象にならないので載せない（ファイルも軽くなる）
    best = {}
    for r in live:
        if r['crPrice'] > r['price'] * MAX_RATIO:
            continue
        # 段まで分けて残す。これをしないと B+ / B / B- のうち1件しか出ず、
        # どの状態を買っているのか選べない
        # マイカは店ごとに送料がかかるので、店まで分けて残す
        k = (r['id'], r['shop'], r.get('cnd') or r['cond'], r.get('mall') or '')
        if k not in best or r['crPrice'] < best[k]['crPrice']:
            best[k] = r
    items = sorted(best.values(), key=lambda r: -(r['price'] - r['crPrice']))

    # 前回の一覧を、列名で引ける形に戻す（列が増えても読めるように名前で対応づける）
    pcol = {c: i for i, c in enumerate(prev.get('cols') or [])}
    def pget(a, key, dflt=''):
        i = pcol.get(key)
        return a[i] if i is not None and i < len(a) else dflt
    prev_live, prev_sold = {}, []
    for a in (prev.get('items') or []):
        if pget(a, 'sold', 0):
            prev_sold.append(a)
        else:
            prev_live[pget(a, 'pid')] = a

    # その商品を初めて見かけた日。新着順に並べるために持っておく
    first_seen = {}
    for a in (prev.get('items') or []):
        v = pget(a, 'fst', '')
        if v:
            first_seen[pget(a, 'pid')] = v
    today_s = datetime.date.today().isoformat()

    live_pids = {r['pid'] for r in live}
    # 新着の印を残してよい期限（これより前に見つけたものは外す）
    new_limit = (datetime.date.today() - datetime.timedelta(days=2)).isoformat()
    # 取得できなかった店のぶんは、前回の行をそのまま残す。
    # ここで落とすと「まとめて売り切れた」ように見えてしまう
    carried = []
    for pid, a in list(prev_live.items()):
        shop = pget(a, 'shop', '') or ('TC' if str(pid).startswith('tc') else 'CR')
        if shop not in ok_shops:
            row = [pget(a, c, 0 if c in ('price', 'cr', 'stock', 'owned', 'cheap', 'new', 'sold')
                        else '') for c in COLS]
            # 取り直していない店の新着印は、消さずにそのまま残す。
            # ここで0にすると、1店だけ取り直したときに他店の新着が全部消える。
            # ただし古い印が居座らないよう、見つけてから2日以内のものだけ
            if row[COLS.index('new')] and pget(a, 'fst', '') < new_limit:
                row[COLS.index('new')] = 0
            row[COLS.index('shop')] = shop
            carried.append(row)
            live_pids.add(pid)
            del prev_live[pid]
    if carried:
        log('  取得できなかった店の %d件は前回のまま残しました' % len(carried))
    today = datetime.date.today().isoformat()
    # 前回そもそも扱っていなかった店は、全部「新着」になってしまうので印を付けない
    def _shop_of(a):
        return pget(a, 'shop', '') or ({'tc': 'TC', 'tt': 'TT', 'ff': 'FF'}
                                       .get(str(pget(a, 'pid', ''))[:2], 'CR'))
    prev_shops = {_shop_of(a) for a in list(prev_live.values()) + prev_sold}
    had_prev = bool(prev_shops)
    prev_pids = set(prev.get('pids') or [])
    fresh = {r['pid'] for r in items
             if r['shop'] in prev_shops and r['pid'] not in prev_live
             and r['pid'] not in prev_pids}

    rowsout = list(carried)
    for r in items:
        handle = r['id'].split('-', 1)[1] if r['id'].startswith('hareruya2-') else ''
        key = r['shop'] + r['cond']
        rowsout.append([
            r['pid'], r['cond'], r['name'], r['setName'], r['num'], r['series'],
            r['image'], r['price'], r['crPrice'], r['stock'], r['owned'],
            1 if r['crPrice'] / r['price'] <= th[key]['q25'] else 0,
            1 if r['pid'] in fresh else 0, 0, '', handle, r['id'],
            r['shop'], r['url'], r.get('vid', ''), r.get('sure', 1),
            r.get('code', ''), r.get('rar', ''), r.get('tags', ''),
            first_seen.get(r['pid'], today_s if had_prev else ''),
            r.get('mall', ''), r.get('fav', 0), r.get('ill', ''),
            r.get('lst', ''), r.get('cnd', ''), r.get('simg', ''),
        ])
        shrink(rowsout[-1])

    # 売れて消えたものは、前回の行をそのまま持ち越して「売れた」印を付ける。
    # 買おうとしていたものが無くなったのは見えたほうがいい
    limit = (datetime.date.today() - datetime.timedelta(days=KEEP_SOLD_DAYS)).isoformat()
    sold_now = 0
    blank = lambda c: (1 if c == 'sure' else
                       0 if c in ('price', 'cr', 'stock', 'owned', 'cheap', 'new', 'sold') else '')
    for pid, a in prev_live.items():
        if pid in live_pids:
            continue
        # カードラッシュの状態A・A-は「本日の入荷・値下」にしか出ない。
        # ページから外れただけで売れたとは限らないので、印を付けずに消す
        if _shop_of(a) == 'CR' and str(pget(a, 'cnd', '')) in ('A', 'A-'):
            continue
        row = [pget(a, c, blank(c)) for c in COLS]
        row[COLS.index('new')] = 0
        row[COLS.index('stock')] = 0
        row[COLS.index('sold')] = 1
        row[COLS.index('soldAt')] = today
        if not row[COLS.index('shop')]:
            row[COLS.index('shop')] = 'TC' if str(pid).startswith('tc') else 'CR'
        if not row[COLS.index('url')]:
            row[COLS.index('url')] = 'https://www.cardrush-pokemon.jp/product/' + str(pid)
        rowsout.append(row)
        sold_now += 1
    sold_seen = set()
    for a in prev_sold:
        when = pget(a, 'soldAt', '')
        # 売れたあとにまた出てきた出品は、売れた行を持ち越さない（同じ出品が2枚並ぶ）
        sp = pget(a, 'pid', '')
        if sp in live_pids or sp in prev_live or sp in sold_seen:
            continue
        sold_seen.add(sp)
        if when and when >= limit:
            rowsout.append([pget(a, c, blank(c)) for c in COLS])

    byshop = collections.Counter(r['shop'] for r in items)
    for a in carried:
        byshop[a[COLS.index('shop')]] += 1
    return {
        'createdAt': datetime.datetime.now().astimezone().isoformat(timespec='seconds'),
        'cols': COLS,
        'base': dict(PROD_BASE, img=IMG_BASE, cr=CR_PROD,
                     id='hareruya2-', cart=TC + '/cart/'),
        # マイカの店ごとの送料。店をまたぐと送料が別にかかるので、選ぶときの材料になる
        'ships': dict(MY_SHIP) or (prev.get('ships') or {}),
        # 店ごとに、この一覧がいつから見ているか。
        # fst がこの日と同じ行は「それ以前から出ていたかもしれない」と分かる
        'watch': watch_from(rowsout),
        'th': th,
        'stats': {'listings': len(live), 'cards': len(items) + len(carried),
                  'sold': sold_now, 'added': len(fresh),
                  'soldKept': sum(1 for a in rowsout if a[COLS.index('sold')]),
                  'byShop': dict(byshop)},
        'pids': sorted(live_pids),
        'items': rowsout,
    }


# 扱っている店。どれかが0件のファイルは、作りかけか事故なので公開しない
ALL_SHOPS = ('CR', 'TC', 'TT', 'FF', 'BW', 'YY', 'TR', 'PB', 'OL', 'MY', 'SG',
             'BE', 'FA', 'HB', 'CL')


def missing_shops(data):
    """行が1件も無い店を返す"""
    cols = data.get('cols') or []
    if 'shop' not in cols:
        return []
    i = cols.index('shop')
    have = {(a[i] if i < len(a) else '') for a in (data.get('items') or [])}
    return [x for x in ALL_SHOPS if x not in have]


def safe_to_push(data):
    """公開してよいファイルか。店がまるごと欠けていたら止める"""
    lost = missing_shops(data)
    if not lost:
        return True
    log('※ %s の行が1件もありません。作りかけの可能性があるので公開しません'
        % '／'.join(lost))
    log('  取り直すか、それでも公開するなら --force を付けてください')
    try:
        notify('買い得リスト', '%s が欠けているので公開を止めました' % '／'.join(lost))
    except Exception:
        pass
    return False


def push(path, rel='docs/buylist-rush-bc.json', msg='chore: 買い得リストのデータ更新'):
    """本体の作業ツリーは触らずに、このファイルだけを別クローンから push する
    （バックアップの状態ファイルと同じやり方。編集中の内容を壊さないため）"""
    work = os.path.join(os.environ.get('LOCALAPPDATA', os.path.expanduser('~')), 'PokecardStatus')

    def git(args, cwd=work, timeout=300):
        return subprocess.run(['git'] + args, cwd=cwd, timeout=timeout,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=NOWIN)

    if not os.path.isdir(os.path.join(work, '.git')):
        os.makedirs(work, exist_ok=True)
        r = git(['clone', '--depth', '1', '--filter=blob:none', '--sparse',
                 'https://github.com/%s/%s.git' % (OWNER, REPO), '.'], work, 600)
        if r.returncode != 0:
            raise RuntimeError(r.stderr.decode('utf-8', 'replace')[:200])
    # cone方式なので指定するのはディレクトリ。ルート直下のファイルは常に入る。
    # ファイル名を渡すと docs/ が展開されず、git add が黙って何もしない
    git(['sparse-checkout', 'set', 'docs'])
    # グローバル設定が無い環境だと、これが無いと commit が黙って失敗する
    if not git(['config', 'user.name']).stdout.strip():
        for key, val in (('user.name', OWNER), ('user.email', 'lurdsrot2-coder@users.noreply.github.com')):
            src = git(['config', key], HERE).stdout.decode('utf-8', 'replace').strip()
            git(['config', key, src or val])

    for attempt in range(5):
        git(['fetch', '-q', '--depth', '1', 'origin', 'main'])
        git(['reset', '--hard', '-q', 'FETCH_HEAD'])
        dst = os.path.join(work, *rel.split('/'))
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        io.open(dst, 'w', encoding='utf-8', newline='').write(
            io.open(path, encoding='utf-8').read())
        git(['add', rel])
        # sparse-checkout の外だと git add が黙って素通りする。
        # 「変更なし」と区別がつかず気づけないので、中身のハッシュで確かめる
        out = lambda r: r.stdout.decode('utf-8', 'replace').strip()
        want = out(git(['hash-object', dst]))
        if want != out(git(['rev-parse', ':' + rel])):
            raise RuntimeError('%s を index に入れられませんでした'
                               '（sparse-checkout の設定を確認）' % rel)
        head = git(['rev-parse', 'HEAD:' + rel])
        if head.returncode == 0 and out(head) == want:
            log('変更なし（pushしません）')
            return True
        c = git(['commit', '-q', '-m', msg])
        if c.returncode != 0:
            # commit できていないのに push は「送るものが無い」で成功してしまう
            raise RuntimeError('commit失敗: ' + c.stderr.decode('utf-8', 'replace')[:160])
        if git(['push', '-q', 'origin', 'HEAD:main']).returncode == 0:
            return True
        log('push 失敗（%d回目）。取り直して再試行' % (attempt + 1))
    return False


def sync_only():
    """お店には行かず、手元のDB（data.json＋delta.json）の相場と所持枚数だけを
    いまの一覧に反映し直す。数秒で終わるので短い間隔で回せる。
    （お店の在庫の増減は1日1回の全体取得の担当）"""
    if not os.path.exists(OUT):
        log('一覧がまだありません。先に通常の取得を実行してください')
        return 1
    data = json.load(io.open(OUT, encoding='utf-8'))
    cols = data.get('cols') or []
    for extra in ('code', 'rar', 'tags', 'fst', 'mall', 'fav', 'ill', 'lst', 'cnd', 'simg'):
        if extra not in cols:
            cols.append(extra)
    data['cols'] = cols
    ix = {c: i for i, c in enumerate(cols)}
    if 'id' not in ix:
        log('列の形が古いので同期できません')
        return 1
    cards = load_db()
    base_id = (data.get('base') or {}).get('id') or 'hareruya2-'
    padded = any(len(a) < len(cols) for a in (data.get('items') or []))
    changed_p = changed_o = 0
    for a in data.get('items') or []:
        while len(a) < len(cols):      # 列が増えたぶんを埋める
            a.append('')
        cid = a[ix['id']] or ((base_id + a[ix['hr']]) if a[ix['hr']] else '')
        c = cards.get(cid)
        if not c:
            continue
        # パック記号・レアリティ・タグは、取り直さなくてもDBから埋められる
        for key, val in (('code', (c.get('setCode') or c.get('setId') or '').upper()),
                         ('rar', c.get('rarityLabel') or c.get('rarity') or ''),
                         ('fav', 1 if c.get('favorite') else 0),
                         ('ill', c.get('illustrator') or ''),
                         ('tags', '|'.join(c.get('quickTags') or []))):
            i = ix.get(key)
            if i is None:
                continue
            if a[i] != val:
                a[i] = val
                changed_o += 1
        pr, ow = c.get('price') or 0, c.get('owned') or 0
        if pr and a[ix['price']] != pr:
            a[ix['price']] = pr
            changed_p += 1
        if a[ix['owned']] != ow:
            a[ix['owned']] = ow
            changed_o += 1
    # 相場が動いたので「割安」の線も引き直す
    groups = collections.defaultdict(list)
    for a in data['items']:
        if a[ix['sold']] or not a[ix['price']] or not a[ix['cr']]:
            continue
        groups[(a[ix['shop']] or 'CR') + a[ix['cond']]].append(a[ix['cr']] / a[ix['price']])
    th, small = {}, []
    for k, v in groups.items():
        v.sort()
        if len(v) < 30:
            small.append(k)
            continue
        th[k] = {'med': round(statistics.median(v), 4), 'q25': round(v[int(len(v) * .25)], 4)}
    for k in small:
        src = th.get(k[:2] + 'C') or th.get(k[:2] + 'A') or th.get(k[:2] + 'B')
        th[k] = dict(src, borrowed=1) if src else {'med': 1, 'q25': 0, 'borrowed': 1}
    cheap = 0
    for a in data['items']:
        if a[ix['sold']] or not a[ix['price']] or not a[ix['cr']]:
            continue
        t = th.get((a[ix['shop']] or 'CR') + a[ix['cond']])
        a[ix['cheap']] = 1 if (t and a[ix['cr']] / a[ix['price']] <= t['q25']) else 0
        cheap += a[ix['cheap']]
    if not (changed_p or changed_o) and not padded:
        log('DB同期: 変わりなし（割安%d件）' % cheap)
        return 0
    data['th'] = th
    data['syncedAt'] = datetime.datetime.now().astimezone().isoformat(timespec='seconds')
    io.open(OUT, 'w', encoding='utf-8', newline='').write(
        json.dumps(data, ensure_ascii=False, separators=(',', ':')))
    log('DB同期: 相場%d件・所持%d件を更新／割安%d件' % (changed_p, changed_o, cheap))
    if '--no-push' not in sys.argv:
        if safe_to_push(data) or '--force' in sys.argv:
            log('push: ' + ('OK' if push(OUT) else '失敗'))
    return 0


LOCK = os.path.join(HERE, 'buylist_rush.lock')
LOCK_STALE = 6 * 3600      # これより古い鍵は、前回が落ちた残骸とみなす


def _alive(who):
    """鍵を作ったプロセスがまだ生きているか。落ちた残骸で止まらないように"""
    m = re.search(r'pid (\d+)', who or '')
    if not m:
        return True
    try:
        r = subprocess.run(['tasklist', '/FI', 'PID eq ' + m.group(1)],
                           stdout=subprocess.PIPE, timeout=20, creationflags=NOWIN)
        return m.group(1) in r.stdout.decode('utf-8', 'replace')
    except Exception:
        return True


def _lock():
    """同時に2つ走らせない。走っているなら False"""
    try:
        if os.path.exists(LOCK):
            age = time.time() - os.path.getmtime(LOCK)
            who = ''
            try:
                who = io.open(LOCK, encoding='utf-8').read().strip()
            except Exception:
                pass
            if age < LOCK_STALE and _alive(who):
                log('別の取得が動いています（%s・%d分前に開始）。今回は何もしません'
                    % (who or '?', age / 60))
                return False
            log('前の取得はもういないので鍵を外します（%s・%.1f時間前）' % (who or '?', age / 3600))
            log('古い鍵が残っていたので外します（%.1f時間前）' % (age / 3600))
        io.open(LOCK, 'w', encoding='utf-8').write('pid %d %s' % (
            os.getpid(), datetime.datetime.now().strftime('%m-%d %H:%M')))
        return True
    except Exception:
        return True            # 鍵が作れないくらいで止めない


def _unlock():
    try:
        os.remove(LOCK)
    except Exception:
        pass


REQ_REL = 'docs/refresh-request.json'
ST_REL = 'docs/refresh-status.json'
DONE_MARK = os.path.join(HERE, 'refresh-done.txt')
# だいたいの所要時間（分）。ページの確認ポップアップにも同じ数字を出す
SHOP_MIN = {'CR': 8, 'TC': 25, 'TT': 15, 'FF': 2, 'BW': 10, 'YY': 7, 'TR': 10,
            'PB': 70, 'OL': 2, 'MY': 15, 'SG': 9, 'BE': 2, 'FA': 21, 'HB': 12,
            'CL': 1, 'H2': 8}


def _raw(rel):
    url = 'https://raw.githubusercontent.com/%s/%s/main/%s?t=%d' % (
        OWNER, REPO, rel, int(time.time()))
    r = urllib.request.Request(url, headers={'User-Agent': UA})
    return urllib.request.urlopen(r, timeout=60).read().decode('utf-8')


def _say_status(shop, at, state, note=''):
    """進み具合をページに見せる。小さいファイルなので何度出しても軽い"""
    try:
        p = os.path.join(HERE, 'refresh-status.json')
        io.open(p, 'w', encoding='utf-8', newline='').write(json.dumps(
            {'shop': shop, 'name': SHOP_JA.get(shop, shop), 'at': at,
             'state': state, 'note': note,
             'updatedAt': datetime.datetime.now().astimezone().isoformat(timespec='seconds')},
            ensure_ascii=False))
        push(p, ST_REL, 'chore: 取り直しの進み具合')
    except Exception as e:
        log('  進み具合を出せません: %s' % e)


def watch_once():
    """買い得リストから届いた「この店を取り直して」を1件こなす"""
    try:
        req = json.loads(_raw(REQ_REL))
    except Exception:
        return 0                      # 依頼がまだ無いのが普通
    at = str(req.get('at') or '')
    shop = str(req.get('shop') or '').upper()
    if not at or shop not in SHOP_JA:
        return 0
    last = ''
    try:
        last = io.open(DONE_MARK, encoding='utf-8').read().strip()
    except Exception:
        pass
    if at == last:
        return 0                      # もう済ませた依頼
    # 先に印を付ける。失敗しても同じ依頼を延々と繰り返さないため
    io.open(DONE_MARK, 'w', encoding='utf-8').write(at)
    log('依頼を受けました: %s（%s）' % (SHOP_JA[shop], at))
    _say_status(shop, at, '実行中')
    global ONLY_OVERRIDE
    ONLY_OVERRIDE = {shop}
    try:
        _run()
        _say_status(shop, at, '完了')
    except Exception as e:
        log('依頼の取得に失敗: %s' % e)
        _say_status(shop, at, '失敗', str(e)[:120])
    finally:
        ONLY_OVERRIDE = None
    return 0


def main():
    _trim_log()
    if '--sync' in sys.argv:
        return sync_only()
    if '--watch' in sys.argv:
        # 取得中なら何もしない（鍵が空くまで待たない）
        if os.path.exists(LOCK):
            return 0
        if not _lock():
            return 0
        try:
            return watch_once()
        finally:
            _unlock()
    # 2分おきの見回り（--watch）が一瞬だけ鍵を持っていることがある。
    # そこにぶつかって定期の取得まるごと見送らないよう、少し待ってから入り直す
    t0 = time.time()
    while os.path.exists(LOCK) and time.time() - t0 < 20 * 60:
        try:
            if not _alive(io.open(LOCK, encoding='utf-8').read().strip()):
                break                  # 落ちた残骸なら待たない（_lock が外す）
        except Exception:
            pass
        time.sleep(20)
    if not _lock():
        return 0
    try:
        return _run()
    finally:
        _unlock()


def _run():
    prev = {}
    if os.path.exists(OUT):
        try:
            prev = json.load(io.open(OUT, encoding='utf-8'))
        except Exception:
            pass
    log('お店の在庫を取得中…')
    box = {'cards': None, 'last': ''}

    def publish(items, ok_shops, tag):
        """そこまでに取れたぶんで、一覧を作って出す"""
        if not ok_shops:
            return
        if box['cards'] is None:
            box['cards'] = load_db()
            log('DB %d件' % len(box['cards']))
        rows, stat = match(items, box['cards'])
        if tag == '仕上げ':
            for k, v in stat.most_common():
                log('  %-14s %d' % (k, v))
        data = build(rows, prev, ok_shops)
        os.makedirs(os.path.dirname(OUT), exist_ok=True)
        io.open(OUT, 'w', encoding='utf-8', newline='').write(
            json.dumps(data, ensure_ascii=False, separators=(',', ':')))
        s = data['stats']
        log('[%s まで] 在庫あり %d件 → カード %d件 ／ 売れた %d件 ・ 新着 %d件 ／ %.1fMB'
            % (tag, s['listings'], s['cards'], s['sold'], s['added'],
               os.path.getsize(OUT) / 1048576))
        if '--no-push' not in sys.argv:
            if safe_to_push(data) or '--force' in sys.argv:
                log('[%s まで] push: %s' % (tag, 'OK' if push(OUT) else '失敗'))
            else:
                log('[%s まで] 中身がおかしいので出しません' % tag)
        box['last'] = tag

    items, ok_shops = scrape(on_shop=lambda sh, it, ok: publish(it, ok, SHOP_JA.get(sh, sh)))
    log('取得 %d件（%s）' % (len(items), '／'.join(sorted(ok_shops)) or 'なし'))
    if not ok_shops:
        raise RuntimeError('どの店からも取得できませんでした')
    # 最後にもう一度。ここで照合の内訳も出す
    publish(items, ok_shops, '仕上げ')
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception as e:
        log('失敗: %s' % e)
        notify('ポケカ 買い得リストの更新に失敗', str(e)[:200])
        sys.exit(1)
