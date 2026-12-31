// ==UserScript==
// @name         ポケカ買い得リスト：まとめてカート
// @namespace    https://lurdsrot2-coder.github.io/pokecards/
// @version      3.8
// @description  買い得リストの「まとめてカートへ」から開いたときだけ、店ごとの商品を1件ずつ自動でカートに入れる（ホビステ／フルアヘッド／カードラボ／トレトク／BIGWEB／福福トレカ／マイカ／トレコロ／オルタ／カードラッシュ／キャンプ／晴れる屋2／遊々亭／まんぞく屋）。メルカリは「メルカリで探す」「メルカリ検索リスト」「♡ メルカリのいいね」から開いた画面を読んで買い得リストに返すだけ
// @match        https://www.hobbystation-single.jp/pk/product/detail/*
// @match        https://pokemon-card-fullahead.com/shopdetail/*
// @match        https://pokemon-card-fullahead.com/shop/basket.html*
// @match        https://www.c-labo-online.jp/product/*
// @match        https://www.cardrush-pokemon.jp/product/*
// @match        https://www.cardrush-pokemon.jp/cart*
// @match        https://www.c-labo-online.jp/cart*
// @match        https://www.toretoku.jp/item/details/*
// @match        https://www.bigweb.co.jp/ja/products/pokemon/cardViewer/*
// @match        https://pokemon.fukufukutoreka.com/products/detail/*
// @match        https://myca.dmm.com/pokemon-trading-card-game/items/single-card/*
// @match        https://www.torecolo.jp/shop/g/*
// @match        https://olta-tcg.com/pokemon/product/detail/*
// @match        https://torecacamp-pokemon.com/products/*
// @match        https://www.hareruya2.com/products/*
// @match        https://yuyu-tei.jp/sell/poc/card/*
// @match        https://shopmanzokuya.com/products/detail/*
// @match        https://jp.mercari.com/search*
// @match        https://jp.mercari.com/mypage/favorites*
// @run-at       document-idle
// @grant        none
// @updateURL    https://lurdsrot2-coder.github.io/pokecards/docs/hobbystation-autocart.user.js
// @downloadURL  https://lurdsrot2-coder.github.io/pokecards/docs/hobbystation-autocart.user.js
// ==/UserScript==
// ---- メルカリのいいね！ ----
// 買い得リストの「♡ メルカリのいいね」から開いた いいね！一覧（#pclikes）だけを読む。
// 自分のいいね！一覧の「もっと見る」を押して全部出し、販売中のものを買い得リストへ送る。
// 一覧ページの外へは移動しない
(function(){
  'use strict';
  if(location.hostname!=='jp.mercari.com' || !/^\/mypage\/favorites/.test(location.pathname)) return;
  if(!/pclikes/.test(location.hash)) return;
  history.replaceState(null,'',location.pathname+location.search);
  const sleep=ms=>new Promise(r=>setTimeout(r,ms));
  const bar=document.createElement('div');
  bar.style.cssText='position:fixed;left:0;right:0;bottom:0;z-index:2147483647;padding:10px 14px;'
    +'background:#1b1f3b;color:#fff;font:bold 14px sans-serif';
  bar.textContent='買い得リスト：いいね！を読み取っています…';
  document.body.appendChild(bar);
  const tiles=()=>[...document.querySelectorAll('[data-testid="grid-liked-item"]')];
  const moreBtn=()=>[...document.querySelectorAll('button')].find(b=>b.textContent.trim()==='もっと見る');
  (async()=>{
    const t0=Date.now();
    while(Date.now()-t0<20000){
      if(tiles().length) break;
      if(/いいね！した商品はありません|いいね！がありません/.test(document.body.innerText)) break;
      await sleep(400);
    }
    if(document.hidden){
      bar.textContent='買い得リスト：このタブを表示すると読み取ります';
      await new Promise(r=>{ const f=()=>{ if(!document.hidden){ removeEventListener('visibilitychange',f); r(); } };
                             addEventListener('visibilitychange',f); });
    }
    // 「もっと見る」が無くなるまで押す（48件ずつ増える。最大100回＝4,800件）
    for(let k=0; k<100; k++){
      const b=moreBtn(); if(!b) break;
      const before=tiles().length;
      b.click();
      bar.textContent='買い得リスト：いいね！を読み取っています…（'+before+'件）';
      for(let w=0; w<40 && tiles().length===before; w++) await sleep(250);
      if(tiles().length===before) break;
    }
    const items=[], seen=new Set();
    for(const e of tiles()){
      const h=(e.closest('a')||e.querySelector('a')||{getAttribute:()=>''}).getAttribute('href')||'';
      const m=h.match(/\/item\/(m\d+)/), s=h.match(/\/shops\/product\/(\w+)/);
      const id=m?m[1]:s?'s'+s[1]:'';
      if(!id || seen.has(id)) continue;
      seen.add(id);
      if(e.querySelector('[data-testid="item-tile-sticker"]')) continue;     // 売り切れ
      const g=t=>((e.querySelector('[data-testid="'+t+'"]')||{}).textContent||'').trim();
      const p=+g('item-tile-price').replace(/\D/g,'');
      if(!p) continue;
      const img=(e.querySelector('img')||{}).src||'';
      items.push({i:id, p:p, n:g('thumbnail-item-name').slice(0,100), c:g('item-tile-supplemental-text').slice(0,20),
                  a:/現在/.test(g('item-tile-price'))?1:0, img:/^https:/.test(img)?img.split('?')[0]:''});
    }
    let sent=false;
    try{ if(window.opener){ window.opener.postMessage({pcLikes:{t:Date.now(), items:items}}, '*'); sent=true; } }catch(_){}
    bar.textContent = sent
      ? '買い得リストに送りました：販売中のいいね！ '+items.length+'件'
      : '買い得リストのタブが見つかりません。買い得リストの「♡ メルカリのいいね」から開き直してください';
    bar.style.background = sent ? '#0b5d3b' : '#7a1d1d';
  })();
})();
// ---- メルカリ ----
// 買い得リストの「メルカリで探す」から開いた検索結果（#pcmc=<カードid>）だけを読む。
// 開いた画面に出ている出品を読むだけで、次の検索や別のページへの移動は一切しない
// （メルカリは自動での利用を規約で禁じているため。検索するのは毎回ユーザーの操作）
(function(){
  'use strict';
  if(location.hostname!=='jp.mercari.com') return;
  const m=location.hash.match(/pcmc=([^&]+)/);
  if(!m) return;
  let job=null;
  try{ job=JSON.parse(decodeURIComponent(m[1])); }catch(_){}
  if(!job || !(job.id || job.w)) return;
  const word=job.w?String(job.w):'';
  history.replaceState(null,'',location.pathname+location.search);
  const sleep=ms=>new Promise(r=>setTimeout(r,ms));
  // 鑑定品・海外版・まとめ売りなどは、同じカード1枚の値段ではないので外す
  const NG=/psa|bgs|ars|cgc|鑑定|まとめ|セット売|枚セット|英語|海外|中国|韓国|簡体|繁体|オリパ|引退|スリーブ|ローダー|ファイル|空箱|未開封|box/i;
  // 番号の頭（032/080 → 32）。番号を書いていない出品は「未確認」として返す
  const head=String(job.num||'').match(/^0*(\d+)\s*\//);
  const numRe=head ? new RegExp('(^|[^0-9])0*'+head[1]+'\\s*[/／]') : null;
  const bar=document.createElement('div');
  bar.style.cssText='position:fixed;left:0;right:0;bottom:0;z-index:2147483647;padding:10px 14px;'
    +'background:#1b1f3b;color:#fff;font:bold 14px sans-serif';
  bar.textContent='買い得リスト：出品を読み取っています…';
  document.body.appendChild(bar);
  const cells=()=>[...document.querySelectorAll('li[data-testid="item-cell"]')];
  const priced=()=>cells().filter(c=>c.querySelector('[data-testid="item-tile-price"]'));
  (async()=>{
    // 表示を待つ。0件の検索は「見つかりません」が出る
    const t0=Date.now();
    while(Date.now()-t0<20000){
      if(priced().length) break;
      if(/該当する商品が見つかりません|見つかりませんでした/.test(document.body.innerText)) break;
      await sleep(400);
    }
    // 一覧は画面に入ったところから描かれる。裏のタブだと描かれないので、表に出るまで待つ
    if(document.hidden){
      bar.textContent='買い得リスト：このタブを表示すると読み取ります';
      await new Promise(r=>{ const f=()=>{ if(!document.hidden){ removeEventListener('visibilitychange',f); r(); } };
                             addEventListener('visibilitychange',f); });
      bar.textContent='買い得リスト：出品を読み取っています…';
    }
    // 少しずつ下まで流して描かせる（読み込み済みの結果を描くだけで、追加の検索はしない）。
    // 一気に一番下へ飛ぶと、途中の出品が描かれないまま残る
    for(let y=0, i=0; y<document.body.scrollHeight && i<60; y+=Math.max(300, innerHeight*0.7), i++){
      scrollTo(0,y);
      await sleep(300);
    }
    // 描き終わるのを待つ（数が2回続けて変わらなくなるまで、最大4秒）
    for(let i=0, last=-1, same=0; i<8 && same<2; i++){
      await sleep(500);
      const n=priced().length;
      same = n===last ? same+1 : 0; last=n;
    }
    scrollTo(0,0);
    const items=[], seen=new Set();
    let ng=0;
    // 検索リストのことばに鑑定・まとめなどが入っていれば、それは外さない
    const ngOn=!(word && NG.test(word));
    for(const c of priced()){
      if(word){
        // 検索リスト：ふつうの出品もメルカリShopsの出品も読む
        const a=c.querySelector('a[href*="/item/"],a[href*="/shops/product/"]');
        const h=a?a.getAttribute('href'):'';
        const mi=h.match(/\/item\/(m\d+)/), si=h.match(/\/shops\/product\/(\w+)/);
        const id=mi?mi[1]:si?'s'+si[1]:'';
        if(!id || seen.has(id)) continue;
        seen.add(id);
        const n=(c.querySelector('[data-testid="thumbnail-item-name"]')||{}).innerText||'';
        const p=+((c.querySelector('[data-testid="item-tile-price"]')||{}).innerText||'').replace(/\D/g,'');
        if(!p) continue;
        if(ngOn && NG.test(n)){ ng++; continue; }
        if(c.querySelector('[data-testid="item-tile-sticker"]')) continue;
        const img=(c.querySelector('img')||{}).src||'';
        items.push({i:id, p:p, n:n.slice(0,100), s:0, img:/^https:/.test(img)?img.split('?')[0]:''});
        continue;
      }
      const a=c.querySelector('a[href*="/item/"]');
      const id=a && (a.getAttribute('href').match(/\/item\/(m\d+)/)||[])[1];
      if(!id || seen.has(id)) continue;
      seen.add(id);
      const n=(c.querySelector('[data-testid="thumbnail-item-name"]')||{}).innerText||'';
      const p=+((c.querySelector('[data-testid="item-tile-price"]')||{}).innerText||'').replace(/\D/g,'');
      if(!p) continue;
      if(NG.test(n)){ ng++; continue; }
      const sold=!!c.querySelector('[data-testid="item-tile-sticker"]');
      items.push({i:id, p:p, n:n.slice(0,80), s:sold?1:0, k:numRe?(numRe.test(n)?1:0):1});
    }
    if(word){
      let sent=false;
      try{ if(window.opener){ window.opener.postMessage({pcWord:{q:word, t:Date.now(), items:items.slice(0,120), ng:ng}}, '*'); sent=true; } }catch(_){}
      bar.textContent = sent
        ? '買い得リストに送りました：「'+word+'」販売中 '+items.length+'件（鑑定品・まとめ売りなど '+ng+'件は除外）'
        : '買い得リストのタブが見つかりません。買い得リストの「メルカリ検索リスト」から開き直してください';
      bar.style.background = sent ? '#0b5d3b' : '#7a1d1d';
      return;
    }
    const res={id:job.id, t:Date.now(), items:items.slice(0,80), ng:ng};
    const on=items.filter(x=>!x.s).length, so=items.length-on;
    let sent=false;
    try{ if(window.opener){ window.opener.postMessage({pcMercari:res}, '*'); sent=true; } }catch(_){}
    bar.textContent = sent
      ? '買い得リストに送りました：販売中 '+on+'件・売切 '+so+'件（鑑定品・まとめ売りなど '+ng+'件は除外）'
      : '買い得リストのタブが見つかりません。買い得リストの「メルカリ」ボタンから開き直してください';
    bar.style.background = sent ? '#0b5d3b' : '#7a1d1d';
  })();
})();
(function(){
  'use strict';
  const KEY='pcAutoCart';
  const SHOPS={'www.hobbystation-single.jp':'HB','pokemon-card-fullahead.com':'FA',
    'www.c-labo-online.jp':'CL','www.toretoku.jp':'TT','www.bigweb.co.jp':'BW',
    'www.cardrush-pokemon.jp':'CR',
    'pokemon.fukufukutoreka.com':'FF','myca.dmm.com':'MY','www.torecolo.jp':'TR','olta-tcg.com':'OL',
    'torecacamp-pokemon.com':'TC','www.hareruya2.com':'H2','yuyu-tei.jp':'YY','shopmanzokuya.com':'MZ'};
  const shop=SHOPS[location.hostname];
  if(!shop) return;
  // 同じスクリプトが2つ入っていると、1枚を2回入れてしまう。先に動いた方だけ動く
  if(document.documentElement.dataset.pcAutoRun) return;
  document.documentElement.dataset.pcAutoRun='1';
  // フルアヘッド・カードラボ・カードラッシュは、押すとカート画面に移動する店。
  // カードラボとカードラッシュはどちらもカラーミーショップで、ボタンのidも同じ
  const NAV = shop==='FA' || shop==='CL' || shop==='CR';

  const sleep=ms=>new Promise(r=>setTimeout(r,ms));
  const norm=u=>String(u).replace(/[?#].*$/,'').replace(/\/+$/,'');
  const load=()=>{ try{ return JSON.parse(sessionStorage.getItem(KEY)||'null'); }catch(_){ return null; } };
  const save=s=>sessionStorage.setItem(KEY, JSON.stringify(s));
  async function waitFor(fn, ms){
    const t0=Date.now();
    for(;;){
      let v=null; try{ v=fn(); }catch(_){}
      if(v) return v;
      if(Date.now()-t0>ms) return null;
      await sleep(250);
    }
  }
  const waitText=(re,ms)=>waitFor(()=>re.test(document.body.innerText),ms)
                          .then(v=>v?true:'カートに入らず');

  // 買い得リストからは #pcq=<JSON> で来る。2件目からはこのタブの sessionStorage で続ける
  let st=null;
  const m=location.hash.match(/pcq=([^&]+)/);
  if(m){
    try{
      const j=JSON.parse(decodeURIComponent(m[1]));
      if(j && Array.isArray(j.q) && j.q.length)
        st={shop:j.shop||shop, q:j.q, total:j.q.length, ok:0, ng:[], wait:0};
    }catch(_){}
    if(st){ save(st); history.replaceState(null,'',location.pathname+location.search); }
  }else{
    st=load();
  }
  // BIGWEB：最後の1件でカートを書き戻したときは、店の画面に読み直させるため
  // ページを開き直している。その後に結果を出す
  if(shop==='BW' && sessionStorage.getItem('pcBwDone')){
    const t=sessionStorage.getItem('pcBwDone'); sessionStorage.removeItem('pcBwDone');
    const d=document.createElement('div');
    d.style.cssText='position:fixed;left:0;right:0;top:0;z-index:2147483647;padding:10px 14px;'
      +'background:#1b1f3b;color:#fff;font:bold 15px sans-serif';
    d.textContent=t;
    document.body.appendChild(d);
    setTimeout(()=>d.remove(), 20000);
  }
  // 普通に見ているときは何もしない（別の店のキューが残っていても動かさない）
  if(!st || !st.q.length || st.shop!==shop) return;

  const cur=st.q[0];
  const onProduct = norm(location.pathname)===norm(cur.u);
  if(!onProduct && !(NAV && st.wait)) return;

  // ---- 画面上部の帯 ----
  const bar=document.createElement('div');
  bar.style.cssText='position:fixed;left:0;right:0;top:0;z-index:2147483647;padding:10px 14px;'
    +'background:#1b1f3b;color:#fff;font:bold 15px sans-serif;display:flex;gap:12px;align-items:center';
  const msg=document.createElement('span');
  const stop=document.createElement('button');
  stop.textContent='止める';
  stop.style.cssText='margin-left:auto;padding:4px 12px;font:bold 13px sans-serif;cursor:pointer';
  bar.append(msg, stop);
  document.body.appendChild(bar);
  let stopped=false, bwFixed=false;
  stop.onclick=()=>{ stopped=true; sessionStorage.removeItem(KEY); finish(true); };
  const show=()=>{
    const no=Math.min(st.total, st.total-st.q.length+1);
    msg.textContent='自動でカートに入れています '+no+' / '+st.total
      +'（入れた '+st.ok+'・飛ばした '+st.ng.length+'）';
  };
  show();

  function finish(byUser){
    stop.remove();
    msg.innerHTML='';
    msg.append((byUser?'止めました。':'終わりました。')
      +'入れた '+st.ok+'件 ／ 飛ばした '+st.ng.length+'件 ');
    const cartUrl={HB:'/cart',FA:'/shop/basket.html',CL:'/cart',TT:'/cart',FF:'/cart',MY:'/cart',TR:'/shop/cart/cart.aspx',OL:'/cart',CR:'/cart',TC:'/cart',H2:'/cart',YY:'/cart/sell',MZ:'/cart'}[shop];
    if(cartUrl){
      const a=document.createElement('a');
      a.href=cartUrl; a.textContent='カートを見る';
      a.style.cssText='color:#7df;margin-left:8px';
      msg.append(a);
    }else{
      // BIGWEBのカートはこのタブの中にある。閉じずに、右上のカートから買う
      msg.append((st.fixed?'店の画面が消しかけたカート '+st.fixed+'件を戻しました。':'')
        +'（カートはこのタブの右上。このタブを閉じないでください）');
      // 最後の1件でカートを書き戻したときは、店の画面がまだ古いカートを持っている。
      // そのまま触ると、また消える。開き直して読み直させる
      if(bwFixed && !byUser){
        sessionStorage.setItem('pcBwDone', msg.textContent);
        setTimeout(()=>location.reload(), 300);
      }
    }
    if(st.ng.length){
      const d=document.createElement('div');
      d.style.cssText='position:fixed;left:0;right:0;top:44px;z-index:2147483647;padding:8px 14px;'
        +'background:#3b1b24;color:#fff;font:13px sans-serif;max-height:40vh;overflow:auto';
      d.innerHTML='飛ばしたもの（買い得リストでは「入れた」になっていません）<br>'
        + st.ng.map(x=>'・'+String(x.name).replace(/</g,'&lt;')+'（'+String(x.why).replace(/</g,'&lt;')+'）').join('<br>');
      document.body.appendChild(d);
    }
  }

  function advance(){
    if(stopped) return;
    if(!st.q.length){ sessionStorage.removeItem(KEY); finish(false); return; }
    save(st); show();
    // 店に負担をかけないよう少し間をあける
    setTimeout(()=>{ if(!stopped) location.href=location.origin+st.q[0].u; }, GAP[shop]||800);
  }
  // 遊々亭は短い間隔で開くと 429（アクセスが多すぎ）で弾かれる
  const GAP={YY:5000};
  // 買い得リストへ1件ごとに知らせる。「入った」と届いたものだけ、リスト側で「入れた」になる
  function tell(msg){
    try{ if(window.opener) window.opener.postMessage({pcAutoCart:Object.assign({shop:shop}, msg)}, '*'); }catch(_){}
  }
  // 動き出したことを先に知らせる。これが届かないと、買い得リスト側は
  // 「スクリプトが入っていない／古い」と判断して確認待ちを戻す
  tell({hello:1, ver:'3.8'});
  // 店で「在庫なし」と確認できたもの。買い得リスト側で「売切」にしてもらう。
  // 価格違い・店違い・押せなかった、は売り切れとは限らないので含めない
  const isSoldOut=res=>typeof res==='string' && /^(状態.の)?在庫なし$/.test(res);
  function next(res, name){
    if(stopped) return;
    // k は買い得リストの行の印。同じ商品ページに状態違いが複数あっても取り違えない
    const k=cur.k?[cur.k]:[];
    tell(res===true ? {ok:[cur.u], okK:k}
                    : {ng:[cur.u], ngK:k, soldK:isSoldOut(res)?k:[], sold:isSoldOut(res)?[cur.u]:[]});
    if(res===true) st.ok++; else st.ng.push({u:cur.u, name:name, why:res});
    st.q.shift(); st.wait=0;
    advance();
  }

  // ---- 店ごとの「カートに入れる」----
  async function hb(){
    const b=document.querySelector('button.add-cart');
    if(!b || b.disabled || b.offsetParent===null) return '在庫なし';
    const q=document.querySelector('input[name=quantity]'); if(q) q.value='1';
    b.click();
    return waitText(/カートに追加しました/,15000);
  }
  async function ff(){
    const b=document.querySelector('button.add-cart');
    if(!b || b.disabled || b.offsetParent===null) return '在庫なし';
    b.click();
    return waitText(/カートに追加しました/,15000);
  }
  async function tr(){
    const b=await waitFor(()=>document.querySelector('button.block-add-cart--btn'), 8000);
    if(!b || b.disabled || b.offsetParent===null) return '在庫なし';
    b.click();
    return waitText(/カゴに入れました/,15000);
  }
  // キャンプ・晴れる屋2（どちらもShopify）。商品データで在庫を確かめてから、cart/add.js で入れる。
  // 晴れる屋2の傷有りは状態ごとのバリエーション。商品URLの ?variant= からも取る
  // 422 だけでは「売り切れ」か「カートに入れられる上限」か区別がつかないので、
  // 売り切れの判定は商品データの available で行う
  async function tc(){
    const vid=String(cur.v||(String(cur.u||'').match(/[?&]variant=(\d+)/)||[])[1]||'');
    if(!vid) return 'バリエーションが不明';
    const n=Math.max(1,+cur.n||1);
    try{
      const r=await fetch(location.pathname.replace(/\/+$/,'')+'.js',{credentials:'same-origin'});
      if(r.ok){
        const p=await r.json();
        const v=(p.variants||[]).find(x=>String(x.id)===vid);
        if(!v) return '商品が見つからない';
        if(v.available===false) return '在庫なし';
      }
    }catch(_){}
    // すでにカートに入っていれば、その分は足さない。押し直し・やり直しで2枚3枚と増えないように
    let have=0;
    try{
      const c=await fetch('/cart.js',{credentials:'same-origin'}).then(r=>r.json());
      for(const it of (c.items||[])) if(String(it.variant_id)===vid) have+=it.quantity;
    }catch(_){}
    if(have>=n) return true;
    let r2;
    try{
      r2=await fetch('/cart/add.js',{method:'POST',credentials:'same-origin',
        headers:{'Content-Type':'application/json','Accept':'application/json'},
        body:JSON.stringify({items:[{id:Number(vid),quantity:n-have}]})});
    }catch(e){ return 'カートに入らず（通信エラー）'; }
    if(r2.ok) return true;
    let j={}; try{ j=await r2.json(); }catch(_){}
    const why=String(j.description||j.message||r2.status).slice(0,40);
    return /sold out|売り切れ|在庫切れ/i.test(why) ? '在庫なし' : 'カートに入らず（'+why+'）';
  }
  // 遊々亭。「カートへ」は店のページの中から /api/cart_order_edit に送っているだけなので、
  // 同じものを同じページから送る（キズありは …/damage のページで kizu=1 になっている）。
  // すでにカートに入っている分は足さない
  async function yy(){
    const btn=await waitFor(()=>document.querySelector('.cart_sell_in'), 8000);
    // ボタンが無いのは売り切れとは限らない（店に弾かれた画面など）。売切にはしない
    if(!btn) return '画面が出ず';
    const val=s=>((btn.parentElement && btn.parentElement.querySelector(s))
                  || document.querySelector(s) || {}).value || '';
    const zt=(document.querySelector('#cart_sell_zaiko_pc')||{}).textContent||'';
    if(/×/.test(zt)) return '在庫なし';
    const n=Math.max(1,+cur.n||1);
    // カートの品物には「gid＋弾＋番号＋キズ」をつないだ印（31sv02a104900 など）が入っている。
    // それで同じ品物を見つけて、数量欄（input.stock）の数を足す
    const key=val('.cart_gid')+val('.cart_ver')+val('.cart_cid')+(val('.cart_kizu')||'0');
    let have=0;
    try{
      const h=await fetch('/cart/sell',{credentials:'same-origin'}).then(r=>r.text());
      const d=new DOMParser().parseFromString(h,'text/html');
      const seen=new Set();
      for(const x of d.querySelectorAll('input[type=hidden]')){
        if(x.value!==key) continue;
        let c=x; for(let k=0;k<8 && c && !c.querySelector('input.stock'); k++) c=c.parentElement;
        const q=c && c.querySelector('input.stock');
        if(!q || seen.has(q)) continue;
        seen.add(q);
        have+=(+q.value||0);
      }
    }catch(_){}
    if(have>=n) return true;
    const tok=(document.querySelector('meta[name="csrf-token"]')||{}).content||'';
    const body=new URLSearchParams({gid:val('.cart_gid'), ver:val('.cart_ver'), cid:val('.cart_cid'),
      mode:'add', type:'sell', counter:String(n-have), kizu:val('.cart_kizu')||'0',
      time:new Date().toISOString()});
    let r;
    try{
      r=await fetch('/api/cart_order_edit',{method:'POST',credentials:'same-origin',
        headers:{'X-CSRF-TOKEN':tok,'X-Requested-With':'XMLHttpRequest',
                 'Content-Type':'application/x-www-form-urlencoded; charset=UTF-8','Accept':'application/json'},
        body});
    }catch(e){ return 'カートに入らず（通信エラー）'; }
    let j={}; try{ j=await r.json(); }catch(_){}
    return (r.ok && j.status==='SUCCESS') ? true : 'カートに入らず（'+String(j.status||r.status).slice(0,30)+'）';
  }
  async function ol(){
    // 状態ごとに行が分かれている。リストの状態と価格が同じ行だけ押す
    // （状態違いの行や、価格が変わった行を取り違えないため）
    // ボタンの文字は「カートに追加」だったが、今は「追加」になっている。どちらでも押す
    const btns=()=>[...document.querySelectorAll('button')].filter(b=>/^(カートに)?追加$/.test(b.innerText.trim()));
    if(!await waitFor(()=>btns().length, 10000)) return 'ボタンが見つからない';
    const rowOf=b=>{ let p=b;
      while(p.parentElement && btns().filter(x=>p.parentElement.contains(x)).length<2) p=p.parentElement;
      return p; };
    const want='¥'+Number(cur.p).toLocaleString('en-US');
    const rows=btns().map(b=>({b, t:rowOf(b).innerText.trim()}))
                     .filter(r=>r.t.includes(want) && (!cur.c || r.t.startsWith(cur.c)));
    if(!rows.length) return '価格が変わっています（'+want+'の行なし）';
    const hit=rows.find(r=>!r.b.disabled);
    if(!hit) return '在庫なし';
    // 押したあとの「カートに追加しました」の表示は当てにならない（出なくなった）。
    // カート本体の数量が増えたかで確かめる
    const qty=async()=>{
      try{
        const r=await fetch('/api',{method:'POST',headers:{'content-type':'application/json'},
          credentials:'same-origin',body:JSON.stringify({query:'query { cart { items { quantity } } }'})});
        const j=await r.json();
        return j.data.cart.items.reduce((s,i)=>s+(+i.quantity||0),0);
      }catch(_){ return -1; }
    };
    const before=await qty();
    if(before<0) return 'カートを確認できず';
    hit.b.click();
    for(let i=0;i<24;i++){            // 最大12秒
      await sleep(500);
      if((await qty())>before) return true;
    }
    return 'カートに入らず';
  }
  async function my(){
    // 店を取り違えないよう、ボタンの近くに店名が出ているものだけ押す
    const near=e=>{
      if(!cur.m) return true;
      let p=e; for(let i=0;i<8&&p;i++,p=p.parentElement) if(p.innerText && p.innerText.includes(cur.m)) return true;
      return false;
    };
    const btns=re=>[...document.querySelectorAll('button')].filter(e=>
      re.test(e.innerText) && e.offsetParent!==null && !e.disabled && near(e));
    // カートに入ると、その出品のボタンは「カートへ移動」に変わる
    // 画面は先に「カートに追加」で描かれ、あとからカートの中身を読んで「カートへ移動」に
    // 描き直される。描き直しの前に押すと空振りする（入れたのに失敗扱いになっていた）ので少し待つ
    if(!await waitFor(()=>btns(/カートに追加|カートへ移動/)[0], 10000)) return '在庫なし／店違い';
    await sleep(1500);
    const b=btns(/カートに追加/)[0]||btns(/カートへ移動/)[0];
    if(!b) return '在庫なし／店違い';
    if(/カートへ移動/.test(b.innerText)) return true;      // もう入っている（前に押したぶん）
    const moved=btns(/カートへ移動/).length;
    b.click();
    // 「カートに追加しました」は数秒で消えるので、ボタンが「カートへ移動」に変わったことでも確かめる
    return (await waitFor(()=>/カートに追加しました/.test(document.body.innerText)
                              || btns(/カートへ移動/).length>moved, 15000)) ? true : 'カートに入らず';
  }
  async function tt(){
    // 状態（A／B）ごとに枚数を選ぶ。リストの状態と同じ欄で1枚にする
    const a=await waitFor(()=>[...document.querySelectorAll('.priceArea')].find(x=>
      x.querySelector('select') && x.innerText.split('\n')[0].trim()===cur.c), 8000);
    if(!a) return '状態'+cur.c+'の在庫なし';
    const sel=a.querySelector('select');
    if(sel.options.length<2) return '在庫なし';
    sel.value='1'; sel.dispatchEvent(new Event('change',{bubbles:true}));
    const b=document.querySelector('.js_inCartBtn'); if(!b) return 'ボタンなし';
    b.click();
    return waitText(/カートに追加しました/,15000);
  }
  async function bw(){
    // BIGWEBのカートはこのタブの sessionStorage にある。必ず同じタブで続けること
    const id=(location.pathname.match(/cardViewer\/(\d+)/)||[])[1];
    const c=await waitFor(()=>{ const x=document.querySelector('.one-image-item-container');
      return x && x.querySelector('button.cart-button') && x; }, 15000);
    if(!c) return '画面が出ず／在庫なし';
    // BIGWEBは開いた直後に、タブに保存したカート（sessionStorage の cartItems）を
    // 少し遅れて読み込む。読み込む前に「カートに追加」を押すと、
    // 「今の1枚だけのカート」で保存し直して、それまでの分が消える（12/31 実際に消えた）。
    // 読み込みを待ってから押し、押したあとで消えた分があれば書き戻す
    const snap=()=>{ try{ return JSON.parse(sessionStorage.getItem('cartItems')||'[]').filter(Boolean); }catch(_){ return []; } };
    await sleep(1500);
    const prev=snap();
    // カートの中のこの商品の枚数（cartItems の quantity）
    const inCart=()=>snap().filter(x=>String(x.id)===id).reduce((s,x)=>s+(+x.quantity||0),0);
    // リストで×Nにしたぶん入れる。すでに入っている分は足さない（やり直しで増えないように）
    const n=Math.max(1,+cur.n||1), have=inCart();
    if(have>=n) return true;
    // 数量欄は、カートに無い商品なら「入れる枚数」（0から）、もう入っている商品なら
    // 「カートの合計枚数」が出ていて、ボタンも「数量を変更」になる。どちらも
    // 欄の数が「カートに入れたあとの合計」になるよう＋を押す
    const plus=()=>[...c.querySelectorAll('button.cart-button')].find(b=>b.innerText.trim()==='add');
    const val=()=>+((c.querySelector('input.cart-input')||{}).value||0);
    const total=()=>have>0 ? val() : have+val();
    // 「＋」は押すたびに描き換わるので、毎回探し直す。在庫の上限で押せなくなったらそこまで
    while(total()<n){
      const p=plus(), before=val();
      if(!p || p.disabled) break;
      p.click();
      if(!await waitFor(()=>val()>before, 3000)) break;
    }
    const fin=total();
    if(fin<=have) return have ? '在庫が足りず'+have+'枚だけ入れた' : '在庫なし';
    const put=await waitFor(()=>[...c.querySelectorAll('button')].find(b=>
      /カートに(追加|入れる)|数量を変更/.test(b.innerText) && !b.disabled), 5000);
    if(!put) return '追加ボタンなし';
    await sleep(300);
    put.click();
    // 反映が遅いことがあるので、カートに載るのを最大6秒待つ
    if(!await waitFor(()=>inCart()>=fin, 6000)) return 'カートに入らず';
    await sleep(300);
    // ほかの商品が消えたり減ったりしていたら、押す前の状態に書き戻す。
    // 次の商品へはページごと開き直すので、店の画面もこの保存を読み直す
    const now=snap(), lost=[];
    for(const p of prev){
      if(String(p.id)===id) continue;
      const x=now.find(y=>String(y.id)===String(p.id));
      if(!x) { now.push(p); lost.push(p); }
      else if((+x.quantity||0)<(+p.quantity||0)){ x.quantity=p.quantity; x.temp_quantity=p.quantity; lost.push(p); }
    }
    if(lost.length){
      sessionStorage.setItem('cartItems', JSON.stringify(now));
      st.fixed=(st.fixed||0)+lost.length;
      bwFixed=true;
    }
    return fin>=n ? true : '在庫が足りず'+fin+'枚だけ入れた';
  }
  // まんぞく屋（EC-CUBE）。「カートに入れる」は商品ページのフォームを店の中から送っているだけなので、
  // 同じフォームをこのページから送る。在庫を超える数を送ると、在庫ぶんだけ入って「在庫不足」が返る。
  // 入ったかどうかは、カート画面の枚数（「￥20 × 2」）で確かめる。すでに入っている分は足さない
  async function mz(){
    const f=document.getElementById('form1');
    const b=f && f.querySelector('button.add-cart');
    const pc=f && (f.querySelector('[name=ProductClass]')||{}).value;
    if(!f || !b || b.disabled || !pc) return '在庫なし';
    const stock=((document.querySelector('.productStock')||{}).innerText||'');
    if(/×|なし|品切/.test(stock)) return '在庫なし';
    const lim=+((stock.match(/(\d+)\s*点/)||[])[1]||0);       // 「◯」は数が出ない（たくさんある）
    const n=Math.max(1,+cur.n||1);
    const count=async()=>{
      try{
        const h=await fetch('/cart',{credentials:'same-origin'}).then(r=>r.text());
        const d=new DOMParser().parseFromString(h,'text/html');
        let s=0;
        for(const a of d.querySelectorAll('a[href*="/cart/remove/"]')){
          if(!/\/cart\/remove\/(\d+)$/.test(a.getAttribute('href')) || RegExp.$1!==String(pc)) continue;
          let r=a; while(r && !/×\s*\d/.test(r.textContent)) r=r.parentElement;
          s+=+(((r||{}).textContent||'').match(/×\s*(\d+)/)||[])[1]||0;
        }
        return s;
      }catch(_){ return -1; }
    };
    const have=await count();
    if(have<0) return 'カートを確認できず';
    if(have>=n) return true;
    const want=lim ? Math.min(n, lim) : n;
    if(want<=have) return '在庫が足りず'+have+'枚だけ入れた';
    const fd=new FormData(f); fd.set('quantity', String(want-have));
    let j={};
    try{
      const r=await fetch(f.action,{method:'POST',credentials:'same-origin',body:fd,
        headers:{'X-Requested-With':'XMLHttpRequest','Accept':'application/json'}});
      try{ j=await r.json(); }catch(_){}
    }catch(e){ return 'カートに入らず（通信エラー）'; }
    const after=await count();
    if(after>=n) return true;
    if(after>have) return '在庫が足りず'+after+'枚だけ入れた';
    const why=String((j.messages||[])[0]||'').slice(0,40);
    return /在庫/.test(why) && !have ? '在庫なし' : 'カートに入らず'+(why?'（'+why+'）':'');
  }
  // 押すとカート画面に移動する店。移動できたら、次の画面でこの続きをやる
  async function nav(){
    const b = shop==='FA' ? document.querySelector('a.add_cart')
                          : document.getElementById('submit_cart_input_btn');
    if(!b || b.disabled || b.offsetParent===null) return '在庫なし';
    // カラーミーの店は枚数を選べる。リストで×Nにしたぶんをそのまま入れる
    const q=document.querySelector('select[id^="cart_addquantity_"]');
    const want=Math.max(1, parseInt(cur.n,10)||1);
    if(q && want>1){
      const max=q.options.length;
      q.value=String(Math.min(want, max));
      q.dispatchEvent(new Event('change',{bubbles:true}));
    }
    st.wait=1; save(st);
    b.click();
    await sleep(15000);               // ここまで残っていたら移動できていない
    return 'カートに入らず';
  }

  const name=(document.title.split('/').pop()||document.title||'').trim().slice(0,40);

  // カート画面に着いた（直前の1件が入った）
  if(!onProduct){
    tell({ok:[cur.u], okK:cur.k?[cur.k]:[]});
    st.ok++; st.q.shift(); st.wait=0;
    advance();
    return;
  }
  // 店に弾かれた画面（429 など）。売り切れではないので、残りは全部「入らなかった」で返して止める
  {
    const head=(document.title+' '+(document.body?document.body.innerText.slice(0,400):''));
    if((document.body?document.body.innerText.length:0)<600
       && /Too Many Requests|\b429\b|Service Unavailable|\b503\b|Access Denied|Forbidden|\b403\b/i.test(head)){
      stopped=true;
      tell({ng:st.q.map(x=>x.u), ngK:st.q.map(x=>x.k).filter(Boolean)});
      for(const x of st.q) st.ng.push({u:x.u, name:x.u, why:'店に弾かれた（アクセスが多すぎ）'});
      st.q=[]; sessionStorage.removeItem(KEY);
      finish(true);
      msg.prepend('店に弾かれたので止めました（売切にはしていません）。少し時間をおいてから押し直してください。');
      return;
    }
  }
  // 商品ページ
  if(NAV) st.wait=0;
  const run={HB:hb,FA:nav,CL:nav,CR:nav,TT:tt,BW:bw,FF:ff,MY:my,TR:tr,OL:ol,TC:tc,H2:tc,YY:yy,MZ:mz}[shop];
  (async()=>{
    let res;
    try{ res=await run(); }catch(e){ res='エラー '+(e&&e.message||e); }
    next(res, name);
  })();
})();
