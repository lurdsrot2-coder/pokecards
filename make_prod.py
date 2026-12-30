# 弾ごとの国内の製造枚数（推定）を作る → docs/prod.json
#   python make_prod.py <最新のdata.json>
# 公表されているのは全世界の累計と、1996〜98年度の国内の出荷だけ。弾ごとの数字は公表されていない。
import json,sys,os,statistics as st
R=os.path.dirname(os.path.abspath(__file__))+'/docs/'
# 国内の出荷実績（億枚・年度）。木村誠「ポケモン」事例研究 2005
REAL={1996:.87,1997:4.99,1998:7.64}
# 全世界の累計（億枚・各年3月末）。株式会社ポケモン「数字でみるポケモン」の各年の公表値
CUM={2017:236,2018:257,2019:272,2020:304,2021:341,2022:432,2023:529,2024:648,2025:750,2026:850}
# 国内の割合。国内売上（2022年度 約976億・2023年度1,337億・2024年度 約1,200億円）÷1枚33〜36円を全世界の枚数で割ると 30・31・33% → 31%とする
JP=.31
# 国内の出荷のうち拡張パックの割合。1998年3月末: 拡張3,320万パック×10枚、スターター320万個×60枚 → 63%
PACK=.63
Y=dict(REAL)
for y in range(2017,2026): Y[y]=(CUM[y+1]-CUM[y])*JP
for y in (2015,2016): Y[y]=(236-215)/2*JP          # 2015年3月末 215億
for y in range(2005,2015): Y[y]=(215-140)/10*JP    # 2005年2月 140億
for y in range(1999,2005): Y[y]=REAL[1998]*(Y[2005]/REAL[1998])**((y-1998)/7)   # 間は同じ割合で減ったとみなす
Y[2026]=Y[2025]                                    # まだ公表されていないので前の年度と同じとみなす
def main(src):
    cards=json.load(open(src,encoding='utf-8'))['cards'];rel=json.load(open(R+'release.json',encoding='utf-8'));I=json.load(open(R+'banners/index.json',encoding='utf-8'))
    by={}
    for c in cards: by.setdefault(c.get('setName'),[]).append(c)
    P=[]
    for e in I.values():
        t=e['setName'];d=rel.get(t,'')
        if e.get('deck') or len(d)<10: continue
        p=[c['price'] for c in by.get(t,[]) if c.get('price') and c.get('rarityLabel') in('C','U')]
        P.append([t,int(d[:4])*12+int(d[5:7])-1,st.median(p) if len(p)>=5 else None,0.])
    P.sort(key=lambda x:x[1])
    # 毎月の枚数を、その月に売り場の中心だった弾（発売から12か月以内。無ければ直前の弾）で分ける。
    # 同じ時期の弾どうしでは、C・Uの時価が高い弾ほど少なめに配る（時価の平方根に反比例）
    for m in range(P[0][1],2026*12+12):
        fy=m//12 if m%12>=3 else m//12-1
        live=[p for p in P if 0<=m-p[1]<12] or [p for p in P if p[1]==max(q[1] for q in P if q[1]<=m)]
        k=[p[2] for p in live if p[2]];mid=st.median(k) if k else 1
        w=[(mid/(p[2] or mid))**.5 for p in live]
        n=6 if fy==1996 else 12                    # 1996年度は10月から
        for p,q in zip(live,w): p[3]+=Y[fy]*PACK/n*q/sum(w)
    json.dump({'years':{str(y):round(Y[y],2) for y in sorted(Y)},'real':sorted(REAL),'note':{'拡張パック第1弾（初版）':' 再販込み'},'sets':{p[0]:round(p[3],3) for p in P}},open(R+'prod.json','w',encoding='utf-8',newline='\n'),ensure_ascii=False,indent=0)
    return P
if __name__=='__main__':
    P=main(sys.argv[1]);print({y:round(v,1) for y,v in sorted(Y.items())})
    for p in P: print(f"{p[1]//12}.{p[1]%12+1:02d} {p[0][:34]:<36} 時価{p[2]} → {p[3]:.2f}億")
    print('合計',round(sum(p[3] for p in P),1),'年度の合計×割合',round(sum(Y.values())*PACK,1))
