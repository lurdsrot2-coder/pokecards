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
def pack(name, card, motif, dark, mid, hot, kind='拡張パック', **kw):
    """also はミラー版など、同じバナーを出す収録タイトル"""
    return {**dict(setName=f'{kind}「{name}」', title=name, kind=kind, cards=[card],
                   motif=motif, dark=dark, mid=mid, hot=hot), **kw}


KYO, HI = '強化拡張パック', 'ハイクラスパック'
PACKS = {
    'sv1s': pack('スカーレットex', '103/078', 'wind', (44, 6, 14), (170, 24, 34), (255, 150, 70)),
    'sv1v': pack('バイオレットex', '102/078', 'tech', (24, 8, 54), (92, 40, 168), (206, 150, 255)),
    'sv1a': pack('トリプレットビート', '096/073', 'leaf', (6, 36, 26), (24, 120, 70), (190, 245, 90), KYO),
    'sv2p': pack('スノーハザード', '093/071', 'snow', (8, 26, 62), (40, 110, 190), (190, 240, 255)),
    'sv2d': pack('クレイバースト', '096/071', 'rock', (40, 20, 12), (140, 74, 36), (255, 190, 90)),
    'sv2a': pack('ポケモンカード151', '201/165', 'star', (14, 20, 60), (150, 26, 50), (255, 205, 80), KYO,
                 also=['ポケモンカード151 (マスターボールミラー)', 'ポケモンカード151 (モンスターボールミラー)']),
    'sv3': pack('黒炎の支配者', '134/108', 'flame', (12, 8, 16), (84, 18, 30), (255, 140, 40)),
    'sv3a': pack('レイジングサーフ', '085/062', 'wave', (4, 32, 60), (10, 120, 160), (120, 245, 235), KYO),
    'sv4k': pack('古代の咆哮', '090/066', 'rock', (36, 8, 12), (128, 34, 24), (255, 160, 70)),
    'sv4m': pack('未来の一閃', '089/066', 'tech', (6, 20, 48), (22, 84, 170), (110, 235, 255)),
    'sv4a': pack('シャイニートレジャーex', '349/190', 'star', (36, 8, 50), (150, 40, 120), (255, 222, 110), HI,
                 also=['ハイクラスパック「シャイニートレジャーex」(ミラー仕様)']),
    'sv5k': pack('ワイルドフォース', '095/071', 'wind', (34, 22, 6), (150, 84, 14), (255, 214, 80)),
    'sv5m': pack('サイバージャッジ', '094/071', 'tech', (30, 6, 44), (150, 26, 130), (120, 240, 255)),
    'sv5a': pack('クリムゾンヘイズ', '090/066', 'swirl', (38, 4, 18), (150, 18, 52), (255, 140, 130), KYO),
    'sv6': pack('変幻の仮面', '130/101', 'leaf', (6, 40, 44), (20, 126, 112), (170, 255, 190)),
    'sv6a': pack('ナイトワンダラー', '090/064', 'swirl', (14, 8, 42), (76, 40, 140), (230, 140, 255), KYO),
    'sv7': pack('ステラミラクル', '130/102', 'crystal', (8, 24, 66), (50, 90, 200), (160, 240, 255)),
    'sv7a': pack('楽園ドラゴーナ', '091/064', 'wave', (30, 14, 66), (210, 70, 130), (255, 214, 130), KYO),
    'sv8': pack('超電ブレイカー', '132/106', 'bolt', (10, 12, 48), (38, 44, 150), (255, 214, 20),
                seed=8, low=(255, 145, 9)),
    'sv8a': pack('テラスタルフェスex', '217/187', 'crystal', (18, 12, 44), (96, 60, 170), (255, 226, 130), HI,
                 also=['ハイクラスパック「テラスタルフェスex」(マスターボールミラー)',
                       'ハイクラスパック「テラスタルフェスex」(モンスターボールミラー)']),
    'sv9': pack('バトルパートナーズ', '126/100', 'star', (50, 12, 46), (206, 70, 130), (255, 205, 225)),
    'sv9a': pack('熱風のアリーナ', '086/063', 'flame', (50, 14, 6), (190, 60, 16), (255, 214, 90), KYO),
    'sv10': pack('ロケット団の栄光', '125/098', 'bolt', (12, 8, 20), (74, 26, 96), (255, 90, 110)),
    'sv11b': pack('ブラックボルト', '169/086', 'bolt', (4, 6, 14), (18, 44, 92), (100, 210, 255),
                  also=['ブラックボルト (マスターボールミラー)', 'ブラックボルト (モンスターボールミラー)']),
    'sv11w': pack('ホワイトフレア', '168/086', 'flame', (58, 34, 40), (200, 150, 140), (255, 246, 214), low=(255, 150, 90),
                  also=['ホワイトフレア (マスターボールミラー)', 'ホワイトフレア (モンスターボールミラー)']),
    'm1l': pack('メガブレイブ', '088/063', 'wave', (6, 16, 52), (26, 78, 176), (120, 215, 255)),
    'm1s': pack('メガシンフォニア', '087/063', 'swirl', (32, 10, 48), (150, 56, 140), (255, 190, 225)),
    'm2': pack('インフェルノX', '110/080', 'flame', (6, 10, 30), (24, 54, 130), (110, 205, 255), low=(60, 130, 255)),
    'm2a': pack('MEGAドリームex', '246/193', 'star', (20, 14, 62), (196, 96, 60), (255, 220, 120), HI,
                also=[f'ハイクラスパック「MEGAドリームex」：{x}ミラー' for x in ('ボール・R団', 'エネルギー', '')]),
    'm3': pack('ムニキスゼロ', '113/080', 'crystal', (6, 26, 22), (20, 104, 78), (170, 255, 120)),
    'm4': pack('ニンジャスピナー', '114/083', 'swirl', (6, 14, 46), (24, 70, 150), (255, 120, 150)),
    'm5': pack('アビスアイ', '114/081', 'swirl', (6, 4, 14), (54, 20, 78), (255, 80, 100)),
    'm6': pack('ストームエメラルダ', '110/076', 'wind', (4, 34, 24), (12, 124, 82), (255, 226, 110)),
    'm6a': pack('30th CELEBRATION', '135/103', 'star', (40, 26, 8), (160, 104, 24), (255, 232, 150)),
    'm7': pack('ハドウシーカー', '110/078', 'tech', (10, 14, 40), (44, 60, 160), (255, 196, 70)),
    'mc': pack('スタートデッキ100', '764/742', 'bolt', (44, 10, 12), (180, 36, 36), (255, 220, 60), 'バトルコレクション',
               setName='スタートデッキ100 バトルコレクション', also=['スタートデッキ100 バトルコレクション（ミラー）']),
}
# ソード&シールド。SVより前に並べるので別に書いて先頭に足す（seed は 200 番台で、既存の絵は変わらない）
SWSH = {
    's1w': pack('ソード', '073/060', 'wind', (6, 20, 54), (24, 84, 180), (130, 225, 255)),
    's1h': pack('シールド', '068/060', 'star', (46, 6, 30), (176, 28, 84), (255, 170, 190)),
    's1a': pack('VMAXライジング', '080/070', 'flame', (40, 6, 34), (160, 24, 80), (255, 150, 90), KYO),
    's2': pack('反逆クラッシュ', '108/096', 'swirl', (10, 26, 34), (30, 96, 104), (255, 130, 150)),
    's2a': pack('爆炎ウォーカー', '081/070', 'flame', (44, 8, 6), (176, 40, 14), (255, 200, 70), KYO),
    's3': pack('ムゲンゾーン', '112/100', 'swirl', (22, 4, 36), (96, 16, 110), (255, 70, 130)),
    's3a': pack('伝説の鼓動', '056/076', 'crystal', (6, 34, 30), (16, 120, 96), (180, 255, 140), KYO),
    's4': pack('仰天のボルテッカー', '114/100', 'bolt', (44, 20, 4), (190, 96, 10), (255, 232, 60)),
    's4a': pack('シャイニースターV', '308/190', 'star', (10, 10, 30), (60, 56, 110), (255, 226, 130), HI,
                also=['ハイクラスパック「シャイニースターV」(ミラー仕様)']),
    's5i': pack('一撃マスター', '085/070', 'rock', (36, 6, 6), (158, 26, 20), (255, 150, 60)),
    's5r': pack('連撃マスター', '084/070', 'wave', (4, 22, 52), (14, 88, 168), (110, 230, 255)),
    's5a': pack('双璧のファイター', '086/070', 'flame', (30, 8, 40), (150, 34, 60), (255, 180, 80), KYO),
    's6h': pack('白銀のランス', '085/070', 'snow', (16, 34, 66), (90, 140, 200), (225, 245, 255)),
    's6k': pack('漆黒のガイスト', '086/070', 'swirl', (8, 6, 20), (56, 34, 110), (180, 150, 255)),
    's6a': pack('イーブイヒーローズ', '085/069', 'star', (12, 16, 50), (110, 70, 160), (255, 214, 120), KYO),
    's7d': pack('摩天パーフェクト', '083/067', 'tech', (16, 18, 26), (84, 92, 112), (255, 206, 120)),
    's7r': pack('蒼空ストリーム', '076/067', 'wind', (4, 30, 54), (16, 122, 170), (150, 255, 210)),
    's8': pack('フュージョンアーツ', '119/100', 'crystal', (40, 8, 46), (190, 50, 140), (255, 200, 235)),
    's8a': pack('25th ANNIVERSARY COLLECTION', '022/028', 'wave', (10, 24, 66), (30, 100, 190), (255, 226, 90),
                also=['拡張パック「25th ANNIVERSARY COLLECTION」(ミラー仕様)']),
    's8b': pack('VMAXクライマックス', '223/184', 'bolt', (34, 8, 44), (150, 36, 120), (255, 222, 80), HI,
                also=['VMAXクライマックス (ミラー仕様)']),
    's9': pack('スターバース', '112/100', 'star', (16, 18, 52), (70, 84, 170), (255, 236, 170)),
    's9a': pack('バトルリージョン', '083/067', 'leaf', (10, 30, 50), (40, 110, 130), (255, 206, 130), KYO,
                also=['強化拡張パック「バトルリージョン」(ミラー仕様)']),
    's10d': pack('タイムゲイザー', '075/067', 'tech', (6, 16, 50), (28, 66, 168), (140, 220, 255)),
    's10p': pack('スペースジャグラー', '071/067', 'swirl', (36, 10, 46), (156, 60, 150), (255, 190, 240)),
    's10a': pack('ダークファンタズマ', '092/071', 'swirl', (14, 8, 16), (84, 24, 50), (255, 110, 120), KYO,
                 also=['強化拡張パック「ダークファンタズマ」(ミラー仕様)']),
    's10b': pack('Pokemon GO', '074/071', 'wind', (6, 26, 60), (20, 104, 170), (255, 214, 90), KYO),
    's11': pack('ロストアビス', '111/100', 'crystal', (10, 8, 32), (70, 44, 130), (255, 170, 90)),
    's11a': pack('白熱のアルカナ', '081/068', 'flame', (50, 16, 20), (206, 84, 60), (255, 240, 190), KYO,
                 also=['強化拡張パック「白熱のアルカナ」(ミラー仕様)']),
    's12': pack('パラダイムトリガー', '110/098', 'wind', (14, 26, 56), (80, 120, 180), (235, 245, 255)),
    's12a': pack('VSTARユニバース', '205/172', 'star', (8, 10, 40), (50, 40, 130), (255, 232, 120), HI,
                 setName='ハイクラスパック 「VSTARユニバース」', also=['VSTARユニバース (ミラー仕様)']),
}
# サン&ムーン。絵の seed は 300 番台
# img は、晴れる屋2から画像が消えた看板カードの表示用（公式カード検索の画像。番号まで照合済み）
OFFICIAL = 'https://www.pokemon-card.com/assets/images/card_images/large/'
SM = {
    'sm1s': pack('コレクション サン', '069/060', 'star', (54, 20, 4), (206, 96, 14), (255, 232, 110)),
    'sm1m': pack('コレクション ムーン', '068/060', 'star', (14, 8, 48), (66, 44, 150), (200, 180, 255)),
    'sm1p': pack('サン＆ムーン', '064/051', 'swirl', (44, 14, 46), (190, 70, 120), (255, 214, 150), KYO),
    'sm2k': pack('キミを待つ島々', '058/050', 'bolt', (8, 34, 40), (22, 122, 116), (255, 228, 80)),
    'sm2l': pack('アローラの月光', '057/050', 'wave', (24, 10, 52), (116, 50, 150), (255, 190, 235)),
    'sm2p': pack('新たなる試練の向こう', '063/049', 'swirl', (6, 8, 22), (34, 40, 92), (120, 220, 255), KYO),
    'sm3h': pack('闘う虹を見たか', '059/051', 'flame', (50, 10, 10), (190, 50, 24), (255, 222, 90)),
    'sm3n': pack('光を喰らう闇', '059/051', 'crystal', (6, 6, 16), (40, 34, 74), (255, 214, 120)),
    'sm3p': pack('ひかる伝説', '080/072', 'star', (22, 12, 50), (120, 70, 170), (255, 236, 160), KYO),
    'sm4s': pack('覚醒の勇者', '059/050', 'tech', (12, 22, 48), (60, 90, 150), (255, 206, 90)),
    'sm4a': pack('超次元の暴獣', '058/050', 'swirl', (8, 14, 30), (30, 60, 110), (130, 255, 170)),
    'sm4p': pack('GXバトルブースト', '125/114', 'tech', (40, 16, 6), (170, 76, 14), (255, 226, 110), HI),
    'sm5s': pack('ウルトラサン', '074/066', 'flame', (52, 18, 4), (200, 86, 10), (255, 220, 90)),
    'sm5m': pack('ウルトラムーン', '074/066', 'crystal', (10, 10, 50), (50, 56, 160), (180, 200, 255)),
    'sm5p': pack('ウルトラフォース', '059/050', 'wind', (10, 22, 56), (40, 86, 180), (255, 200, 100), KYO),
    'sm6': pack('禁断の光', '107/094', 'crystal', (18, 16, 8), (120, 96, 24), (255, 244, 170)),
    'sm6a': pack('ドラゴンストーム', '062/053', 'wind', (40, 20, 6), (166, 92, 20), (150, 240, 220), KYO),
    'sm6b': pack('チャンピオンロード', '078/066', 'snow', (10, 30, 60), (40, 110, 180), (200, 244, 255), KYO),
    'sm7': pack('裂空のカリスマ', '109/096', 'wind', (4, 34, 24), (14, 126, 80), (255, 224, 90)),
    'sm7a': pack('迅雷スパーク', '069/060', 'bolt', (6, 18, 46), (20, 74, 150), (255, 236, 70), KYO),
    'sm7b': pack('フェアリーライズ', '054/050', 'star', (50, 14, 44), (208, 80, 146), (255, 214, 236), KYO),
    'sm8': pack('超爆インパクト', '108/095', 'rock', (12, 20, 46), (60, 90, 150), (220, 240, 255)),
    'sm8a': pack('ダークオーダー', '061/052', 'flame', (12, 6, 12), (92, 16, 24), (255, 120, 60), KYO),
    'sm8b': pack('GXウルトラシャイニー', '229/150', 'star', (8, 8, 26), (60, 50, 100), (255, 232, 130), HI,
                 also=['ハイクラスパック「GXウルトラシャイニー」(ミラー仕様)']),
    'sm9': pack('タッグボルト', '101/095', 'bolt', (16, 14, 20), (92, 76, 20), (255, 232, 50),
                img='SM9/036206_P_PIKACHUUZEKUROMUGX.jpg'),
    'sm9a': pack('ナイトユニゾン', '059/055', 'swirl', (8, 10, 40), (44, 54, 140), (255, 160, 210), KYO),
    'sm9b': pack('フルメタルウォール', '059/054', 'tech', (18, 22, 30), (84, 100, 124), (190, 230, 255), KYO),
    'sm10': pack('ダブルブレイズ', '097/095', 'flame', (46, 8, 8), (188, 42, 16), (255, 206, 80),
                 img='SM10/036645_P_RESHIRAMURIZADONGX.jpg'),
    'smp2': pack('名探偵ピカチュウ', '014/024', 'bolt', (32, 18, 8), (140, 84, 24), (255, 224, 80), 'ムービースペシャルパック'),
    'sm10a': pack('ジージーエンド', '057/054', 'bolt', (40, 12, 30), (176, 60, 60), (255, 226, 90), KYO),
    'sm10b': pack('スカイレジェンド', '060/054', 'crystal', (10, 26, 60), (40, 110, 190), (255, 210, 110), KYO,
                  img='SM10b/036878_P_FAIYASANDAFURIZAGX.jpg'),
    'sm11': pack('ミラクルツイン', '098/094', 'swirl', (26, 10, 54), (120, 56, 170), (255, 190, 240),
                 img='SM11/036978_P_MYUUTSUMYUUGX.jpg'),
    'sm11a': pack('リミックスバウト', '068/064', 'flame', (46, 12, 20), (190, 62, 40), (255, 220, 100), KYO),
    'sm11b': pack('ドリームリーグ', '063/049', 'star', (30, 12, 58), (150, 70, 160), (255, 226, 150), KYO),
    'sm12': pack('オルタージェネシス', '100/095', 'crystal', (14, 18, 44), (70, 80, 160), (255, 240, 180)),
    'sm12a': pack('タッグオールスターズ', '192/173', 'wave', (6, 34, 56), (20, 130, 160), (255, 222, 120), HI,
                  setName='ハイクラスパック「TAG TEAM GX タッグオールスターズ」', also=['TAG TEAM GX タッグオールスターズ (ミラー仕様)'],
                  img='SM12a/037460_T_KANKOUKYAKU.jpg'),
}
# XY。絵の seed は 400 番台。img は SM と同じく公式の画像
CON = 'コンセプトパック'
XY = {
    'xy1x': pack('コレクションX', '063/060', 'star', (6, 14, 48), (26, 76, 170), (150, 240, 255), code='XY1'),
    'xy1y': pack('コレクションY', '063/060', 'wind', (30, 4, 12), (150, 18, 36), (255, 130, 120), code='XY1'),
    'xy2': pack('ワイルドブレイズ', '081/080', 'flame', (40, 10, 6), (186, 54, 14), (255, 204, 70),
                img='XY2/035764_P_RIZADONEX.jpg'),
    'xy3': pack('ライジングフィスト', '099/096', 'rock', (16, 14, 34), (120, 56, 40), (255, 190, 90),
                img='XY3/035773_P_RUKARIOEX.jpg'),
    'xy4': pack('ファントムゲート', '090/088', 'swirl', (18, 6, 36), (92, 30, 140), (230, 140, 255)),
    'xy5g': pack('ガイアボルケーノ', '074/070', 'rock', (42, 8, 6), (176, 40, 18), (255, 180, 70), code='XY5'),
    'xy5t': pack('タイダルストーム', '073/070', 'wave', (4, 18, 56), (14, 80, 176), (120, 230, 255), code='XY5'),
    'cp1': pack('ダブルクライシス', '015/034', 'flame', (34, 6, 20), (150, 26, 50), (110, 200, 255), CON,
                setName='コンセプトパック「マグマ団VSアクア団 ダブルクライシス」'),
    'xy6': pack('エメラルドブレイク', '086/078', 'wind', (2, 34, 26), (10, 128, 84), (200, 255, 110)),
    'xy7': pack('バンデットリング', '092/081', 'swirl', (22, 12, 40), (110, 50, 120), (255, 214, 110)),
    'cp2': pack('伝説キラコレクション', '008/027', 'star', (36, 20, 6), (170, 104, 20), (255, 240, 140), CON,
                img='CP2/031099_P_PIKACHUUEX.jpg'),
    'xy8b': pack('青い衝撃', '063/059', 'bolt', (6, 14, 50), (28, 74, 180), (140, 220, 255), code='XY8'),
    'xy8r': pack('赤い閃光', '063/059', 'bolt', (44, 6, 18), (184, 24, 50), (255, 170, 150), code='XY8'),
    'xy9': pack('破天の怒り', '082/080', 'wave', (14, 10, 34), (60, 50, 140), (255, 150, 90)),
    'cp3': pack('ポケキュンコレクション', '010/032', 'star', (56, 18, 44), (222, 96, 150), (255, 236, 170), CON),
    'xy10': pack('めざめる超王', '082/078', 'crystal', (14, 8, 36), (76, 44, 140), (255, 220, 110),
                 img='XY10-B/035844_P_BURAKKIEX.jpg'),
    'cp4': pack('EX×M×BREAK', '049/131', 'tech', (24, 10, 40), (112, 40, 140), (255, 214, 120), 'プレミアムチャンピオンパック',
                img='CP4/031914_P_MGENGAEX.jpg'),
    'xy11b': pack('爆熱の闘士', '055/054', 'flame', (30, 8, 10), (170, 40, 20), (255, 170, 70), code='XY11'),
    'xy11r': pack('冷酷の反逆者', '057/054', 'crystal', (10, 16, 40), (70, 70, 150), (190, 240, 255), code='XY11'),
    'cp5': pack('幻・伝説ドリームキラコレクション', '017/036', 'star', (40, 14, 50), (180, 80, 150), (190, 250, 230), CON,
                setName='コンセプトパック 「幻・伝説ドリームキラコレクション 」'),
    'cp6': pack('20th Anniversary', '091/087', 'flame', (12, 20, 56), (180, 60, 30), (255, 220, 90),
                img='CP6/035863_P_MRIZADONEX.jpg'),
    'xy171': pack('THE BEST OF XY', '180/171', 'star', (12, 12, 30), (70, 60, 130), (255, 226, 130), HI, code='XY',
                  also=['THE BEST OF XY (ミラー仕様)']),
}
# BW。絵の seed は 500 番台
BW = {
    'bw1b': pack('ブラックコレクション', '055/053', 'flame', (8, 8, 14), (70, 66, 84), (255, 190, 130), code='BW1'),
    'bw1w': pack('ホワイトコレクション', '055/053', 'bolt', (30, 38, 58), (120, 140, 176), (235, 248, 255), code='BW1'),
    'bw2': pack('レッドコレクション', '070/066', 'flame', (48, 6, 8), (196, 34, 22), (255, 210, 90)),
    'bw3p': pack('サイコドライブ', '028/052', 'swirl', (22, 6, 44), (110, 36, 150), (255, 160, 240), code='BW3'),
    'bw3h': pack('ヘイルブリザード', '053/052', 'snow', (6, 20, 56), (30, 96, 180), (190, 244, 255), code='BW3'),
    'bw4': pack('ダークラッシュ', '072/069', 'crystal', (8, 6, 18), (54, 28, 72), (255, 110, 120)),
    'bw5z': pack('リューズブラスト', '051/050', 'star', (40, 8, 44), (176, 50, 130), (255, 200, 235), code='BW5'),
    'bw5n': pack('リューノブレード', '051/050', 'wind', (30, 14, 6), (170, 60, 20), (170, 255, 140), code='BW5'),
    'bw6f': pack('フリーズボルト', '062/059', 'bolt', (4, 12, 34), (20, 64, 130), (150, 240, 255), code='BW6'),
    'bw6c': pack('コールドフレア', '062/059', 'flame', (20, 16, 40), (150, 60, 60), (255, 226, 200), code='BW6'),
    'bw7': pack('プラズマゲイル', '074/070', 'wind', (8, 14, 48), (44, 66, 160), (170, 210, 255)),
    'bw8f': pack('ラセンフォース', '053/051', 'swirl', (6, 18, 40), (30, 80, 140), (255, 150, 110), code='BW8'),
    'bw8n': pack('ライデンナックル', '053/051', 'bolt', (36, 8, 30), (160, 36, 90), (255, 214, 130), code='BW8'),
    'bw9': pack('メガロキャノン', '080/076', 'tech', (8, 20, 48), (30, 84, 170), (150, 230, 255)),
    'ds': pack('ドラゴンセレクション', '011/020', 'wind', (6, 30, 22), (24, 120, 70), (255, 214, 90)),
    'sc': pack('シャイニーコレクション', '007/020', 'star', (54, 12, 40), (214, 70, 130), (255, 236, 150), CON,
               img='SC/028622_P_PIKACHUU.jpg'),
    'ebb': pack('EXバトルブースト', '086/093', 'tech', (10, 10, 36), (56, 60, 150), (200, 220, 255), CON,
                also=['コンセプトパック「EXバトルブースト」（ミラー）']),
}
# LEGEND。絵の seed は 600 番台。看板カードは番号が無いので名前で指す
LEGEND = {
    'l1h': pack('ハートゴールドコレクション', 'ホウオウLEGEND:初版', 'flame', (44, 12, 6), (190, 80, 16), (255, 226, 120), code='L1',
                also=['ハートゴールドコレクション (ミラー仕様)']),
    'l1s': pack('ソウルシルバーコレクション', 'ルギアLEGEND:初版', 'wave', (10, 18, 44), (70, 100, 150), (225, 240, 255), code='L1',
                also=['ソウルシルバーコレクション (ミラー仕様)']),
    'l2': pack('よみがえる伝説', 'ライコウ&スイクンLEGEND:初版', 'bolt', (22, 12, 54), (90, 60, 170), (170, 240, 255),
               also=['よみがえる伝説 (ミラー仕様)']),
    'll': pack('ロストリンク', 'ミュウ', 'swirl', (30, 6, 36), (130, 34, 120), (255, 180, 230), '強化パック'),
    'l3': pack('頂上大激突', 'レックウザ&デオキシスLEGEND:初版', 'rock', (6, 28, 30), (24, 116, 90), (255, 200, 90),
               also=['頂上大激突 (ミラー仕様)']),
}
# DPt。絵の seed は 600 番台
DPT = {
    'pt1': pack('ギンガの覇道', '052/096', 'swirl', (10, 6, 30), (70, 34, 120), (255, 200, 90)),
    'pt2': pack('時の果ての絆', '089/090', 'wave', (6, 30, 66), (20, 120, 190), (255, 230, 110)),
    'pt3': pack('フロンティアの鼓動', '079/100', 'wind', (4, 34, 26), (16, 122, 84), (255, 170, 190)),
    'pt4': pack('アルセウス光臨', '077/090', 'star', (24, 24, 34), (110, 106, 124), (255, 244, 190)),
}
# DP。絵の seed は 700 番台。DP1〜DP5はカード番号が無いので名前で指す。DP4とDP5は2つのパックで1つのタイトル
DP = {
    'dp1': pack('時空の創造', 'ディアルガ', 'crystal', (6, 14, 44), (30, 84, 170), (190, 220, 255),
                setName='拡張パック「時空の創造 ダイヤモンド・パールコレクション」'),
    'dp2': pack('湖の秘密', 'ルカリオLV.X:1ED', 'wave', (6, 26, 54), (24, 100, 160), (255, 190, 110)),
    'dp3': pack('ひかる闇', 'ダークライLV.X:1ED', 'swirl', (8, 6, 18), (60, 20, 72), (255, 120, 140)),
    'dp4': pack('夜明けの疾走・月光の追跡', 'リーフィアLV.X:1ED', 'leaf', (14, 22, 50), (60, 110, 90), (255, 224, 140),
                setName='拡張パック「夜明けの疾走」「月光の追跡」', tw=.6),
    'dp5': pack('怒りの神殿・秘境の叫び', 'アグノムLV.X:1ED', 'rock', (32, 12, 26), (120, 50, 74), (150, 210, 255),
                setName='拡張パック「怒りの神殿」「秘境の叫び」', tw=.6),
    'dp6': pack('破空の激闘', '092/092', 'flame', (30, 6, 10), (140, 34, 24), (255, 186, 80)),
}
# PCG。絵の seed は 800 番台
PCG = {
    'p1': pack('伝説の飛翔', '043/082', 'bolt', (14, 22, 44), (60, 96, 150), (255, 224, 90)),
    'p2': pack('蒼空の激突', '046/082', 'wind', (30, 8, 26), (130, 30, 80), (120, 230, 240)),
    'p3': pack('ロケット団の逆襲', '064/084', 'tech', (12, 6, 10), (70, 12, 24), (255, 90, 90)),
    'p4': pack('金の空、銀の海', '090/106', 'wave', (12, 24, 48), (70, 104, 150), (255, 226, 150)),
    'p5': pack('まぼろしの森', '041/086', 'leaf', (6, 32, 22), (20, 104, 66), (255, 176, 214)),
    'p6': pack('ホロンの研究塔', '019/086', 'crystal', (32, 6, 12), (130, 24, 40), (255, 176, 130)),
    'p7': pack('ホロンの幻影', '015/052', 'swirl', (4, 26, 46), (14, 100, 140), (150, 255, 190)),
    'p8': pack('きせきの結晶', '032/075', 'crystal', (10, 22, 52), (40, 90, 170), (255, 170, 80)),
    'p9': pack('さいはての攻防', '014/068', 'flame', (34, 8, 10), (140, 34, 30), (130, 210, 255)),
    'pwcp': pack('ワールドチャンピオンズパック', '006/108', 'star', (38, 22, 4), (160, 96, 14), (255, 232, 130),
                 kind='ポケモンカードゲーム', setName='ワールドチャンピオンズパック', code='WCP', tw=.6),
}
# ADV。絵の seed は 900 番台
ADV = {
    'ad1': pack('第1弾 拡張パック', '026/055', 'star', (20, 12, 40), (92, 56, 140), (255, 196, 120),
                kind='ポケモンカードゲームADV', setName='第1弾 拡張パック'),
    'ad2': pack('砂漠のきせき', '028/053', 'wind', (40, 26, 8), (150, 104, 40), (190, 255, 170),
                kind='第2弾 拡張パック', setName='第2弾 拡張パック「砂漠のきせき」'),
    'ad3': pack('天空の覇者', '047/054', 'wind', (6, 24, 50), (30, 110, 150), (150, 255, 150),
                kind='第3弾 拡張パック', setName='第3弾 拡張パック「天空の覇者」'),
    'adex': pack('マグマVSアクア ふたつの野望', '018/080', 'flame', (30, 8, 14), (120, 34, 40), (120, 200, 255),
                 kind='強化拡張パックex1', setName='強化拡張パックex1「マグマVSアクア ふたつの野望」', tw=.62),
    'ad4': pack('とかれた封印', '056/083', 'rock', (30, 14, 10), (120, 54, 34), (255, 196, 90),
                kind='第4弾 拡張パック', setName='第4弾 拡張パック「とかれた封印」'),
}
# e・VS・web。絵の seed は 1000 番台
E_VS_WEB = {
    'e1': pack('第1弾 基本拡張パック', '103/128', 'flame', (36, 12, 8), (150, 60, 24), (255, 214, 90),
               kind='ポケモンカードe', setName='第1弾 基本拡張パック'),
    'e2': pack('地図にない町', '046/092', 'star', (26, 14, 48), (104, 62, 150), (255, 200, 240),
               kind='拡張パック第2弾', setName='拡張パック第2弾「地図にない町」'),
    'e3': pack('海からの風', '027/087', 'wave', (6, 28, 54), (24, 104, 150), (255, 176, 110),
               kind='拡張パック第3弾', setName='拡張パック第3弾「海からの風」'),
    'e4': pack('裂けた大地', '072/088', 'rock', (14, 14, 26), (66, 60, 96), (255, 226, 110),
               kind='拡張パック第4弾', setName='拡張パック第4弾「裂けた大地」'),
    'e5': pack('神秘なる山', '028/088', 'crystal', (6, 26, 40), (28, 98, 124), (190, 240, 255),
               kind='拡張パック第5弾', setName='拡張パック第5弾「神秘なる山」'),
    'vs': pack('ポケモンカード★VS', '097/141', 'flame', (10, 18, 48), (150, 36, 30), (255, 220, 100),
               kind='リーダーズポケモン', setName='ポケモンカード★VS'),
    'web': pack('ポケモンカード★web', '042/048', 'tech', (30, 8, 14), (124, 30, 36), (255, 200, 90),
                kind='ポケモンカードゲーム', setName='ポケモンカード★web'),
}
# neo・PMCG。絵の seed は 1100 番台。この時代はカード番号が無いので名前で指す
NEO_PMCG = {
    'neo1': pack('金、銀、新世界へ...', 'ピチュー', 'star', (30, 24, 8), (140, 112, 40), (255, 240, 160),
                 kind='拡張パック第1弾', setName='拡張パック第1弾「金、銀、新世界へ...」'),
    'neo2': pack('遺跡をこえて...', 'ブラッキー', 'rock', (10, 14, 30), (48, 60, 96), (255, 220, 110),
                 kind='拡張パック第2弾', setName='拡張パック第2弾「遺跡をこえて...」'),
    'neo3': pack('めざめる伝説', 'ホウオウ', 'flame', (36, 10, 10), (156, 46, 30), (150, 240, 190),
                 kind='拡張パック第3弾', setName='拡張パック第3弾「めざめる伝説」'),
    'neo4': pack('闇、そして光へ...', 'やさしいカイリュー', 'swirl', (14, 10, 30), (70, 56, 120), (255, 236, 190),
                 kind='拡張パック第4弾', setName='拡張パック第4弾「闇、そして光へ...」'),
    'op00': pack('第1弾（初版）', 'ピカチュウ:初版', 'bolt', (36, 24, 6), (150, 104, 20), (255, 240, 130),
                 kind='拡張パック', setName='拡張パック第1弾（初版）'),
    'op1': pack('第1弾（再販）', 'カメックス', 'wave', (6, 22, 50), (26, 92, 160), (190, 236, 255),
                kind='拡張パック', setName='拡張パック第1弾（再販）'),
    'op2': pack('ポケモンジャングル', 'サンダース', 'leaf', (8, 34, 14), (34, 110, 44), (255, 236, 110),
                kind='拡張パック第2弾', setName='拡張パック第2弾「ポケモンジャングル」'),
    'op3': pack('化石の秘密', 'ゲンガー', 'rock', (24, 12, 34), (90, 52, 112), (230, 180, 255),
                kind='拡張パック第3弾', setName='拡張パック第3弾「化石の秘密」'),
    'op4': pack('ロケット団', 'わるいリザードン', 'flame', (16, 6, 8), (96, 18, 22), (255, 130, 90),
                kind='拡張パック第4弾', setName='拡張パック第4弾「ロケット団」'),
    'opg1': pack('リーダーズスタジアム', 'カスミのギャラドス', 'wave', (8, 26, 46), (30, 100, 140), (255, 214, 120),
                 kind='ジム拡張第1弾', setName='ジム拡張第1弾「リーダーズスタジアム」'),
    'opg2': pack('闇からの挑戦', 'カツラのリザードン', 'tech', (18, 8, 28), (84, 28, 70), (255, 170, 90),
                 kind='ジム拡張第2弾', setName='ジム拡張第2弾「闇からの挑戦」'),
}
for _v in [*SM.values(), *XY.values(), *BW.values()]:
    if 'img' in _v:
        _v['img'] = OFFICIAL + _v['img']
for _i, (_k, _v) in [*enumerate(PACKS.items()), *enumerate(SWSH.items(), 100), *enumerate(SM.items(), 200),
                    *enumerate(XY.items(), 300), *enumerate(BW.items(), 400), *enumerate(LEGEND.items(), 500),
                    *enumerate(DPT.items(), 600), *enumerate(DP.items(), 700),
                    *enumerate(PCG.items(), 800), *enumerate(ADV.items(), 900),
                    *enumerate(E_VS_WEB.items(), 1000), *enumerate(NEO_PMCG.items(), 1100)]:
    _v.setdefault('code', _k.upper())
    _v.setdefault('seed', 100 + _i)
    _v.setdefault('low', tuple(int(a * .55 + b * .45) for a, b in zip(_v['hot'], _v['mid'])))
PACKS = {**NEO_PMCG, **E_VS_WEB, **ADV, **PCG, **DP, **DPT, **LEGEND, **BW, **XY, **SM, **SWSH, **PACKS}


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


def glow(im, p, core, r=9, power=.75, white=.8):
    """線や面を、弾の色でにじませながら光らせて重ねる"""
    g = core.filter(ImageFilter.GaussianBlur(r * S)).point(lambda v: min(255, int(v * power * 1.6)))
    im = Image.composite(Image.new('RGB', im.size, p['hot']), im, g)
    return Image.composite(Image.new('RGB', im.size, lerp(p['hot'], (255, 255, 255), white)), im, core)


def dots(d, rnd, n, lo, hi):
    for _ in range(n):
        x, y, r = rnd.uniform(.3, 1) * W * S, rnd.uniform(0, 1) * H * S, rnd.uniform(lo, hi) * S
        d.ellipse([x - r, y - r, x + r, y + r], fill=rnd.randint(110, 240))


def layer(im):
    m = Image.new('L', im.size, 0)
    return m, ImageDraw.Draw(m)


def flame(im, p, rnd):
    for row in range(3):                                   # 奥から手前へ、下から立ちのぼる炎
        m, d = layer(im)
        for _ in range(17):
            x, w, h = rnd.uniform(.34, 1.04) * W * S, rnd.uniform(26, 60) * S, rnd.uniform(110, 290 - row * 60) * S
            ph, sway = rnd.uniform(0, 6), rnd.uniform(12, 34) * S
            lft, rgt = [], []
            for i in range(25):
                t = i / 24
                cx = x + math.sin(ph + t * 4) * sway * t
                hw = w * (1 - t) ** .8 * (.72 + .28 * math.sin(ph + t * 7))
                y = H * S + 12 * S - h * t
                lft.append((cx - hw, y)); rgt.append((cx + hw, y))
            d.polygon(lft + rgt[::-1], fill=rnd.randint(70, 130))
        m = m.filter(ImageFilter.GaussianBlur((7 - row * 2) * S))
        im = Image.composite(Image.new('RGB', im.size, lerp(p['mid'], p['hot'], .45 + row * .27)), im, m)
    m, d = layer(im)
    dots(d, rnd, 60, .7, 2.6)
    return glow(im, p, m, 4)


def wave(im, p, rnd):
    for row in range(5):
        m, d = layer(im)
        base, amp, ln, ph = (.42 + row * .13) * H * S, (34 - row * 4) * S, rnd.uniform(230, 340) * S, rnd.uniform(0, 6)
        top = []
        for x in range(0, W * S + 8, 8):
            a = x / ln * math.tau + ph
            top.append((x, base - amp * (math.sin(a) + .35 * math.sin(2 * a + 1)) * min(1, x / (W * S * .6))))
        d.polygon(top + [(W * S, H * S), (0, H * S)], fill=95)
        im = Image.composite(Image.new('RGB', im.size, lerp(p['mid'], p['hot'], .2 + row * .1)), im, m)
        m, d = layer(im)
        d.line(top, fill=210, width=3 * S)
        im = glow(im, p, m, 5, .5)
    m, d = layer(im)
    dots(d, rnd, 60, 1, 4)
    return glow(im, p, m, 4, .4)


def snow(im, p, rnd):
    m, d = layer(im)
    for _ in range(15):
        x, y, r, a0 = rnd.uniform(.4, 1) * W * S, rnd.uniform(0, 1) * H * S, rnd.uniform(14, 48) * S, rnd.uniform(0, 1)
        for k in range(6):
            a = a0 + k * math.tau / 6
            d.line([(x, y), (x + r * math.cos(a), y + r * math.sin(a))], fill=225, width=int(2.4 * S))
            for t in (.45, .7):
                q = (x + r * t * math.cos(a), y + r * t * math.sin(a))
                for sg in (-1, 1):
                    d.line([q, (q[0] + r * .28 * math.cos(a + sg * .95), q[1] + r * .28 * math.sin(a + sg * .95))],
                           fill=225, width=int(1.8 * S))
    dots(d, rnd, 90, .8, 3)
    return glow(im, p, m, 6, .55)


def leaf(im, p, rnd):
    for row in range(2):
        m, d = layer(im)
        for _ in range(24):
            a, dist = rnd.uniform(0, math.tau), rnd.uniform(50, 560) * S
            x, y = W * S * .84 + dist * math.cos(a), H * S * .5 + dist * .42 * math.sin(a)
            r, th = rnd.uniform(16, 44) * S, a + rnd.uniform(.9, 1.7)
            pts = []
            for i in range(41):                            # 両端のとがった葉の形
                t = i / 20
                u, v = (1 - 2 * t, math.sin(t * math.pi) * .34) if t <= 1 else (2 * t - 3, -math.sin((t - 1) * math.pi) * .34)
                pts.append((x + r * (u * math.cos(th) - v * math.sin(th)), y + r * (u * math.sin(th) + v * math.cos(th))))
            d.polygon(pts, fill=rnd.randint(90, 215))
        im = glow(im, p, m.filter(ImageFilter.GaussianBlur((3 - row * 2.4) * S)), 8, .35, .1 + row * .3)
    return im


def shards(rnd, n, lo, hi):
    """中心から飛び散る、とがったかけら"""
    for _ in range(n):
        a, dist, r = rnd.uniform(0, math.tau), rnd.uniform(60, 620) * S, rnd.uniform(lo, hi) * S
        x, y = W * S * .84 + dist * math.cos(a), H * S * .5 + dist * .5 * math.sin(a)
        yield [(x + r * rnd.uniform(.5, 1) * math.cos(a + k * math.tau / 5) * (1.7 if k == 0 else 1),
                y + r * rnd.uniform(.5, 1) * math.sin(a + k * math.tau / 5)) for k in range(5)]


def rock(im, p, rnd):
    for q in shards(rnd, 60, 10, 46):
        cx, cy = sum(x for x, _ in q) / 5, sum(y for _, y in q) / 5
        d = ImageDraw.Draw(im)
        for k in range(5):                                 # 面ごとに明るさを変えて立体に見せる
            d.polygon([q[k], q[(k + 1) % 5], (cx, cy)], fill=lerp(p['dark'], lerp(p['mid'], p['hot'], .5), .15 + .2 * k))
    m, d = layer(im)
    for k in range(9):                                     # 地割れの光
        a = k * math.tau / 9 + rnd.uniform(-.2, .2)
        o = (W * S * .84, H * S * .5)
        d.line(bolt_path(o, (o[0] + 520 * S * math.cos(a), o[1] + 520 * S * math.sin(a)), rnd, .12), fill=200, width=2 * S)
    dots(d, rnd, 70, .8, 3)
    return glow(im, p, m, 7, .6)


def star(im, p, rnd):
    m, d = layer(im)
    for _ in range(26):
        x, y, r = rnd.uniform(.36, 1) * W * S, rnd.uniform(0, 1) * H * S, rnd.uniform(9, 52) * S
        q = []
        for k in range(8):
            a, rr = k * math.tau / 8, r if k % 2 == 0 else r * .13
            q.append((x + rr * math.cos(a), y + rr * math.sin(a)))
        d.polygon(q, fill=rnd.randint(150, 250))
    dots(d, rnd, 130, .6, 2.6)
    return glow(im, p, m, 8, .6)


def crystal(im, p, rnd):
    cols, rows, g = 15, 5, {}
    for i in range(cols + 1):
        for k in range(rows + 1):
            g[i, k] = ((.34 + .7 * i / cols + rnd.uniform(-.018, .018)) * W * S,
                       ((k / rows) * 1.2 - .1 + rnd.uniform(-.07, .07)) * H * S)
    tints = [p['hot'], (255, 170, 215), (165, 215, 255), (190, 255, 220), (255, 255, 255)]
    over = im.copy()
    d = ImageDraw.Draw(over)
    m, dl = layer(im)
    for i in range(cols):
        for k in range(rows):
            a, b, c, e = g[i, k], g[i + 1, k], g[i, k + 1], g[i + 1, k + 1]
            for t in ((a, b, c), (b, e, c)):
                d.polygon(t, fill=lerp(p['mid'], rnd.choice(tints), rnd.uniform(.05, .85) * (.35 + .65 * i / cols)))
                dl.line(list(t) + [t[0]], fill=int(40 + 130 * i / cols), width=S)
    im = Image.blend(im, over, .55)
    dots(dl, rnd, 40, .8, 2.6)
    return glow(im, p, m, 5, .35)


def tech(im, p, rnd):
    m, d = layer(im)
    o = (W * S * .84, H * S * .5)
    for r in range(70, 640, 34):
        a = rnd.uniform(0, 360)
        for _ in range(3):
            ln = rnd.uniform(30, 100)
            d.arc([o[0] - r * S, o[1] - r * S, o[0] + r * S, o[1] + r * S], a, a + ln, fill=rnd.randint(70, 230),
                  width=rnd.choice((1, 2, 5)) * S)
            a += ln + rnd.uniform(14, 60)
    for _ in range(16):                                    # 回路のような折れ線
        x, y = rnd.uniform(.4, .95) * W * S, rnd.uniform(0, 1) * H * S
        q = [(x, y)]
        for k in range(4):
            x, y = (x + rnd.uniform(30, 90) * S, y) if k % 2 == 0 else (x + 18 * S, y + rnd.choice((-18, 18)) * S)
            q.append((x, y))
        d.line(q, fill=150, width=S)
        d.ellipse([x - 3 * S, y - 3 * S, x + 3 * S, y + 3 * S], fill=240)
    return glow(im, p, m, 6, .5)


def swirl(im, p, rnd):
    m, d = layer(im)
    o = (W * S * .84, H * S * .5)
    for k in range(9):
        a0, w = k * math.tau / 9 + rnd.uniform(-.2, .2), rnd.uniform(5, 15)
        q = [(o[0] + 26 * S * math.exp(.62 * t) * math.cos(a0 + t) * 1.25,
              o[1] + 26 * S * math.exp(.62 * t) * math.sin(a0 + t)) for t in [i / 16 for i in range(90)]]
        for i, (u, v) in enumerate(zip(q, q[1:])):
            d.line([u, v], fill=int(60 + 110 * (1 - i / 90)), width=max(1, int(w * S * (i / 45 + .15))))
    im = glow(im, p, m.filter(ImageFilter.GaussianBlur(5 * S)).point(lambda v: int(v * .6)), 12, .4, .15)
    m, d = layer(im)
    dots(d, rnd, 80, .7, 2.8)
    return glow(im, p, m, 5, .5)


def wind(im, p, rnd):
    m, d = layer(im)
    for _ in range(46):                                    # 右奥へ吸い込まれる疾走線
        y0, x0, ln = rnd.uniform(-.3, 1.3) * H * S, rnd.uniform(.2, .8) * W * S, rnd.uniform(180, 620) * S
        w = rnd.uniform(1.5, 9) * S
        up, dn = [], []
        for i in range(31):
            t = i / 30
            x, y = x0 + ln * t, y0 + (H * S * .5 - y0) * .5 * t * t + math.sin(t * 3) * 16 * S
            hw = w * math.sin(math.pi * t) * .5
            up.append((x, y - hw)); dn.append((x, y + hw))
        d.polygon(up + dn[::-1], fill=rnd.randint(60, 220))
    dots(d, rnd, 40, .8, 2.6)
    return glow(im, p, m, 6, .5)


MOTIF = dict(bolt=bolts, flame=flame, wave=wave, snow=snow, leaf=leaf, rock=rock, star=star,
             crystal=crystal, tech=tech, swirl=swirl, wind=wind)


def shade_left(im, p):
    """文字の後ろだけ落として読みやすくする"""
    m = Image.new('L', (W, 1))
    for x in range(W):
        m.putpixel((x, 0), int(205 * max(0, min(1, (W * .74 - x) / (W * .22)))))
    return Image.composite(Image.new('RGB', im.size, p['dark']), im, m.resize(im.size))


def title(im, p):
    x0, yb, maxw = 46 * S, 196 * S, int(W * S * p.get('tw', .665))   # tw は題字の幅。パックの写真が2枚並ぶ弾は狭くする
    size = 116                                             # 長い名前は字を少し小さくしてから横に詰める
    while size > 88 and ImageFont.truetype(FONT, size * S).getlength(p['title']) * .84 > maxw:
        size -= 2
    f = ImageFont.truetype(FONT, size * S)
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
                      else lerp(p['hot'], p['low'], (u - .52) / .48))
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
    im = shade_left(MOTIF[p['motif']](rays(background(p), p, rnd), p, rnd), p)
    im = title(im, p).resize((W, H), Image.LANCZOS)
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, sid + '.webp')
    im.save(path, quality=88, method=6)
    os.makedirs(os.path.join(OUT, 's'), exist_ok=True)     # タイトル一覧に並べる小さい版
    im.resize((480, 120), Image.LANCZOS).save(os.path.join(OUT, 's', sid + '.webp'), quality=84, method=6)
    print(sid, os.path.getsize(path) // 1024, 'KB')


if __name__ == '__main__':
    from concurrent.futures import ProcessPoolExecutor
    with ProcessPoolExecutor(min(4, os.cpu_count() or 1)) as ex:
        list(ex.map(make, sys.argv[1:] or PACKS))
    with open(os.path.join(OUT, 'index.json'), 'w', encoding='utf-8') as fp:
        json.dump({k: {n: v[n] for n in ('setName', 'title', 'cards', 'also', 'img') if n in v}
                   for k, v in PACKS.items()}, fp, ensure_ascii=False, indent=1)
