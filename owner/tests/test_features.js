// node tests/test_features.js  (wymaga: npm i xlsx) – porównywarka, ryzyko portfela, zmiany/alerty, tryb inwestora, RSI vs backend
const fs=require('fs'),path=require('path'),assert=require('assert');global.XLSX=require('xlsx');
const el=()=>new Proxy(function(){},{get:(t,k)=>k=='classList'?{toggle(){},add(){},remove(){},contains:()=>false}:k=='style'?{}:k=='dataset'?{}:k=='open'?false:k=='value'?'':k=='checked'?false:k=='files'?[]:k=='length'?0:el(),set:()=>true,apply:()=>el()});
const store={};global.document={querySelector:()=>el(),querySelectorAll:()=>[],documentElement:{},addEventListener(){},createElement:()=>el(),hidden:false};global.addEventListener=()=>{};global.innerWidth=1200;global.getComputedStyle=()=>({getPropertyValue:()=>'#000'});
global.localStorage={getItem:k=>store[k]??null,setItem(k,v){store[k]=v},removeItem(k){delete store[k]}};global.window={};global.Chart=function(){this.destroy=()=>{}};global.fetch=async u=>({json:async()=>({})});global.setInterval=()=>{};global.URL={createObjectURL:()=>''};global.Blob=function(){};global.confirm=()=>true;global.alert=console.log;global.scrollTo=()=>{};
const js=require('./load')(),fx=JSON.parse(fs.readFileSync(path.join(__dirname,'rsi_fixture.json'),'utf8'));global.FIX=fx;
eval(js+`
const near=(a,b,e=0.01)=>assert(Math.abs(a-b)<e,a+' != '+b);
// RSI: front = backend (Wilder, ten sam seed)
const r=rsi(FIX.c);FIX.rsi.forEach((v,i)=>{if(i>=14&&v!=null)near(r[i],v,0.11)});
// porównywarka: wspólna oś dat, rebase, statystyki, brak interpolacji
const AA=cmpAlign([{t:[1,2,3,4,5],c:[10,11,12,13,14]},{t:[2,3,5,6],c:[20,22,21,25]},null],10);assert.deepStrictEqual(AA.dates,[2,3,5]);assert.deepStrictEqual(AA.series[0],[11,12,14]);assert.deepStrictEqual(AA.series[1],[20,22,21]);assert.strictEqual(AA.series[2],null);
assert.strictEqual(cmpStats([1,2,3]),null);const up=Array.from({length:30},(_,i)=>100+i),SS=cmpStats(up);near(SS.ret,29);assert.strictEqual(SS.mdd,0);const dn=cmpStats([...up,90]);assert(dn.mdd<-20);
// ryzyko portfela: koncentracja, look-through ETF, braki sektora
FD={QQQ:{etf:{hold:[['NVDA','Nvidia',9],['MSFT','Microsoft',8]],sectors:{technology:50,healthcare:10}}}};NT={NVDA:{kind:'trading',acct:'IKE'}};
const RR=pfRisk([{y:'NVDA',v:300,cur:'USD',etf:false,sec:'Information Technology'},{y:'QQQ',v:500,cur:'USD',etf:true,sec:''},{y:'XYZ',v:200,cur:'PLN',etf:false,sec:''}]);
near(RR.top1,50);near(RR.top3,100);near(RR.eff,1/(0.09+0.25+0.04));near(RR.look.NVDA.d,30);near(RR.look.NVDA.e,4.5);near(RR.semi.d+RR.semi.e,34.5);near(RR.sec.technology,30+25);near(RR.secUnk,20);near(RR.cur.USD,80);near(RR.kind.trading,30);near(RR.kind.nieoznaczone,70);assert.strictEqual(pfRisk([]),null);
assert.strictEqual(geoOf('CDR.WA'),'Polska (GPW)');assert.strictEqual(geoOf('VWCE.DE'),'Europa (poza Polską)');assert.strictEqual(geoOf('AAPL'),'USA');
// zmiany od ostatniej wizyty + alerty
D={updated_at:Date.now()/1e3-60,results:[{symbol:'AAA',price:105,lv:3,plan:{setup:'Trend'},earnings_days:3,fund:{rec:'buy',target:120}},{symbol:'BBB',price:50,lv:1,plan:null,earnings_days:null,fund:null}],diag:{cut:false,reddit:1,stocktwits:false,fx:true}};
wl=['AAA','BBB','ZZZ'];PF=null;SB={ts:1,st:{AAA:{lv:2,pl:null,ed:null,rec:'hold',tg:100},BBB:{lv:2,pl:null,ed:null}}};AL=[{id:1,sym:'AAA',kind:'above',price:100,fired:null},{id:2,sym:'BBB',kind:'above',price:60,fired:null}];
checkAlerts();assert(AL[0].fired&&!AL[1].fired);const ch=changes(),TT=ch.map(c=>c.t+':'+c.s);
['Nowe setupy:AAA','Poprawa sygnału:AAA','Pogorszenie sygnału:BBB','Zbliżające się wyniki:AAA','Konsensus analityków:AAA','Przekroczone poziomy:AAA','Nieaktualne dane:ZZZ'].forEach(k=>assert(TT.includes(k),'brak '+k+' w '+TT));assert(TT.some(t=>t.startsWith('Nieaktualne dane:')&&t.endsWith(':'))); // StockTwits niedostępny
saveSeen();assert(JSON.parse(store.seen).st.AAA.lv==3);drawChg();
// tryb inwestora i notatki
D.results[0].hi52_pct=-40;FD={AAA:{m:{payout:95,de:200,revg:15,fcf:-1,pe:50}}};const HH=invHtml('AAA');assert(HH.includes('Payout')&&HH.includes('Ujemny free cash flow')&&HH.includes('Wzrost przychodów')&&HH.includes('poniżej szczytu'));
NT.AAA={review:'2020-01-01'};assert(invHtml('AAA').includes('Termin ponownego sprawdzenia'));
// porównywarka renderuje się bez błędów także przy brakach danych
CM=['AAA','BBB'];FD={};drawCmp().then(()=>{console.log('FEATURES OK')}).catch(e=>{console.error('FAIL',e);process.exit(1)});
// ręczne mapowanie kolumn (nierozpoznane nagłówki) i częściowe zamknięcia
(async()=>{const book=rows=>{const wb=XLSX.utils.book_new();for(const [n,a] of Object.entries(rows))XLSX.utils.book_append_sheet(wb,XLSX.utils.aoa_to_sheet(a),n);const b=XLSX.write(wb,{type:'buffer',bookType:'xlsx'});return{name:'m.xlsx',lastModified:5,arrayBuffer:async()=>b.buffer.slice(b.byteOffset,b.byteOffset+b.byteLength)}};
 const f=book({'Open Position':[['Instrument','Ile sztuk','Kurs wejścia'],['AAPL.US',3,100],['MSFT.US',2,200]],'Closed Positions':[['Position','Symbol','Gross P/L','Close Time','Volume'],[7,'AAPL.US',10,'2026-02-01 10:00:00',1],[7,'AAPL.US',25,'2026-02-02 10:00:00',2]]});
 let F=await parseFile(f);const o=F.sheets.find(x=>x.kind=='open');assert(o.missing.includes('vol')&&o.missing.includes('op')&&o.acc.length==0);
 F=await parseFile(f,{'Open Position':{vol:o.hdr.indexOf('Ile sztuk'),op:o.hdr.indexOf('Kurs wejścia')}});const o2=F.sheets.find(x=>x.kind=='open');assert.strictEqual(o2.missing.length,0);assert.strictEqual(o2.acc.length,2);assert.strictEqual(o2.acc[0].vol,3);
 const c=F.sheets.find(x=>x.kind=='closed');assert.strictEqual(c.acc.length,2);assert.strictEqual(new Set(c.acc.map(r=>r.id)).size,2);  // dwa częściowe zamknięcia tej samej pozycji nie zlewają się
 // EU: waluta w tabeli, regiony, akumulacja
 D={results:[{symbol:'SAP.DE',name:'SAP',mkt:'DE',cur:'EUR',price:200.5,exch:'XETRA',index:'DAX',lv:3,vscore:1,conf:'niska',compl:55,dvol:90,flags:[],reasons:[],plan:null,comps:{tech:[1]},change_pct:1,week_pct:1,month_pct:1,rsi:50,adx:20,vol_ratio:1,atr_pct:2,rs:null,hi52_pct:-3}],indices:[],news:{},market_news:[],reddit:[],st_trending:[],market:{name:'Byczy',a50:60,adv:50,buy:20,sell:10},market_by:{DE:{name:'Mieszany',a50:50,n:80}},fx:{}};
 assert(tr(D.results[0]).includes('EUR'));assert.strictEqual(accDist('Vanguard FTSE All-World UCITS ETF (USD) Accumulating'),'Akumulujący');assert.strictEqual(accDist('iShares Core DAX UCITS ETF (DE) EUR (Dist)'),'Dystrybuujący');assert.strictEqual(accDist('SPDR S&P 500'),null);
 drawOv();drawScan();console.log('FEATURES2 OK')})().catch(e=>{console.error('FAIL2',e);process.exit(1)});

// zakładka długoterminowa i wiadomości z pamięci
(async()=>{D={results:[{symbol:'AAA',name:'Alfa',mkt:'US',sector:'IT',exch:'NASDAQ',etf:false,lt:{s:80,l:'Silne',a:'Gromadź',cov:90,p:{quality:90,growth:80,value:60,safety:70,income:null,trend:90},why:['ROE 28%'],fl:[]}},{symbol:'ETFX',etf:true,lt:null},{symbol:'BBB',name:'Beta',mkt:'DE',etf:false,lt:null}],news:{},market_news:[],indices:[]};NW={AAA:{ts:1,items:[{title:'X <b>',url:'javascript:alert(1)',src:'S',ts:1,sent:0}]}};
 drawLt();const nh=newsFor('AAA');assert(nh.includes('&lt;b&gt;')&&!nh.includes('javascript:alert')&&nh.includes('href="#"'));assert(newsFor('ZZZ').includes('Brak zapisanych'));console.log('FEATURES3 OK')})().catch(e=>{console.error('FAIL3',e);process.exit(1)});

// procenty do celu, stan wejścia, nazwa metryki względnej
(async()=>{const px={symbol:'P',name:'P',lv:3,vscore:1,conf:'wysoka',compl:90,flags:[],reasons:[],sma20:9,price:10,cur:'USD',etf:false,rs:8.04,rsi:50,adx:20,change_pct:1,week_pct:1,month_pct:1,vol_ratio:1,atr_pct:2,hi52_pct:-3,dvol:10,
 plan:{setup:'Wybicie',quality:70,entry:10,stop:9.7,t1:10.45,t2:10.9,horizon:'3–10 sesji',atr_pct:2,state:'teraz',pull:null,zlo:9.9,zhi:10,up1:4.5,up2:9,dn:-3,rng10:6.3}};
 assert(pp(8.04).includes('+8.0 p.p.')||pp(8.04).includes('+8,0 p.p.'));assert(action(px).includes('Wejście teraz')&&action(px).includes('+4,5%')||action(px).includes('+4.5%'));
 const w={...px,plan:{...px.plan,state:'czekaj',pull:9.8,alt:{entry:9.8,stop:9.5,t1:10.25,t2:10.7,up1:4.6,up2:9.2}}};assert(action(w).includes('Poczekaj')&&action(w).includes('9,80'));
 D={results:[px],news:{},market_news:[],indices:[]};NW={};const h=planHtml(px);assert(h.includes('Potencjał do celu')&&h.includes('wejście teraz')&&h.includes('Brak wystarczających danych historycznych'));assert(planHtml(w).includes('Lepsze wejście'));
 BT={stats:{Wybicie:{all:{ev:100,t1:40,stop:30,amb:10}}}};assert(planHtml(px).includes('cel 1 przed stopem w 40%'));
 assert(tr(px).includes('+4,5%')||tr(px).includes('+4.5%'));assert(tr(px).includes('p.p.'));assert(COLS.some(c=>c[1]=='Wynik vs rynek 3M')&&COLS.some(c=>c[0]=='up1'));
 drawRec();drawScan();console.log('FEATURES4 OK')})().catch(e=>{console.error('FAIL4',e);process.exit(1)});

// zaawansowany wykres, czytanie wykresu, scenariusze Monte Carlo
(async()=>{const n=300,c=[],o=[],hh=[],ll=[],v=[],t=[];let p=100;for(let i=0;i<n;i++){const d=Math.sin(i/9)*2+0.15;o.push(p);p=p+d;c.push(+p.toFixed(2));hh.push(+(Math.max(o[i],p)+1).toFixed(2));ll.push(+(Math.min(o[i],p)-1).toFixed(2));v.push(1000+i);t.push(20000+i)}
 H={t,c,o,h:hh,l:ll,v};const Lv=levels(H);assert(Lv.up.every(z=>z.p>Lv.last)&&Lv.dn.every(z=>z.p<Lv.last)&&Lv.up.length<=3);
 const R=readChart(H,null);assert(R.some(r=>r.startsWith('Trend'))&&R.some(r=>r.includes('RSI'))&&R.some(r=>r.includes('MACD'))&&R.some(r=>r.includes('Bollinger')));assert(readChart({c:[1,2,3],t:[1,2,3],v:[1,1,1]},null)[0].includes('Za mało'));
 D={results:[],indices:[],news:{},market_news:[]};cur='AAA';RN=252;CT='candle';drawChart();CT='line';tgl.macd=1;tgl.bb=1;tgl.fib=1;drawChart();RN=-1;drawChart();
 const mc={H:10,sc:{neutral:{pt:38,ps:50,pa:3,pn:9,pu:49,er:-0.1,q:[-8,-3,0,3,8],mu:0},trend:{pt:50,ps:38,pa:3,pn:9,pu:60,er:0.2,q:[-6,-1,2,5,10],mu:0.2},reversal:{pt:25,ps:62,pa:3,pn:10,pu:35,er:-0.4,q:[-10,-5,-2,1,6],mu:-0.2}},fan:[[.95,.94,.93,.93,.92,.92,.91,.91,.9,.9],[.98,.98,.97,.97,.97,.96,.96,.96,.96,.95],[1,1,1,1,1,1,1,1,1,1],[1.02,1.03,1.03,1.04,1.04,1.05,1.05,1.05,1.06,1.06],[1.05,1.06,1.07,1.08,1.09,1.1,1.1,1.11,1.12,1.12]]};
 const X={symbol:'AAA',price:100,plan:{entry:100,stop:96,t1:106,t2:112},mc,mcl:{pu:55,p20:12,q:[-30,-10,5,20,45]},cf:[4,6,[['cena powyżej SMA200',true],['RSI poniżej 75',false]]],exch:'NASDAQ',cur:'USD'};
 D.results=[X];const sh=scenHtml(X);assert(sh.includes('Monte Carlo')&&sh.includes('Neutralny')&&sh.includes('Kalibracja modelu: brak')&&sh.includes('12 miesięcy')&&sh.includes('nie prognoza'));
 BT={calib:[{pred:38,real:35,n:120}]};assert(scenHtml(X).includes('przewidziane 38% → zrealizowane 35%'));BT=null;
 assert(scenHtml({symbol:'Z'}).includes('Brak symulacji'));drawScen();FD={AAA:{ts:1,m:{target:120,tlow:90,thigh:140,rec:'buy',analysts:12,gm:40,om:20,fcf:2e9}}};
 assert(consHtml('AAA').includes('+20,0%')||consHtml('AAA').includes('+20.0%'));assert(ratiosHtml('AAA').includes('Marża brutto'));assert(consHtml('ZZZ').includes('Brak danych'));
 fillInst('AAA');fillFd('AAA');console.log('FEATURES5 OK')})().catch(e=>{console.error('FAIL5',e);process.exit(1)});

// pulpit: rynki wg kategorii, tabele okazji, wykresy kołowe i sektorowe
(async()=>{const mk=(symbol,name,cat,ch)=>({symbol,name,cat,price:100,change_pct:ch,week_pct:1,month_pct:2,ytd_pct:5,rsi:55,above50:true,above200:true,spark:[1,2,3,4]});
 D={results:[{symbol:'AAA',name:'Alfa',lv:3,vscore:1.2,plan:{up1:4.5,state:'teraz'},etf:false,sector:'Technology',mkt:'US',change_pct:1,lt:{s:80,a:'Gromadź',up:12}},{symbol:'BBB',lv:0,etf:false,sector:'Technology',mkt:'US',change_pct:-1},{symbol:'CCC',lv:2,etf:true}],
  indices:[mk('^GSPC','S&P 500 (US500)','idx',1.1),mk('^VIX','VIX – zmienność','idx',-2),mk('GC=F','Złoto','com',.5),mk('BTC-USD','Bitcoin','cry',2.2)],news:{},market_news:[],reddit:[{s:'GME',rank:1,mentions:5,prev:3}],st_trending:[],market:{name:'Byczy',a50:60,adv:55,buy:20,sell:10},market_by:{DE:{name:'Mieszany',a50:50,n:80}},fng:{score:55,rating:'Neutral'}};
 drawOv();MT='com';drawMkt();MT='idx';drawMkt();drawTick();drawHkpi();drawRisk2();drawTop();drawTopLt();drawDonut();drawSec();console.log('FEATURES6 OK')})().catch(e=>{console.error('FAIL6',e);process.exit(1)});

// symulator portfela papierowego
(async()=>{PP=null;drawSim();assert.strictEqual(xt('BRK-B'),'BRK.B.US');
 PP={cfg:{slippage_pct:.05,cost_pct:.1,max_drawdown_halt_pct:15,daily_loss_limit_pct:3,weekly_loss_limit_pct:6,risk_pct:1,max_weight_pct:20,max_sector_pct:40,max_positions:8,min_quality:60,min_confirm_frac:.6,min_dvol_musd:20,max_hold_sessions:15},version:'1.0',updated:1.7e9,equity:10200,cash:8000,start:{capital:10000},stats:{n:3,win:67,avg_r:.4,pf:1.5,ret:2,spy:1,mdd:-3},limits:{day:.5,week:1,dd:-1,blocked:[]},halt:{reason:'test <b>x</b>'},
  curve:[{d:'2026-01-02',e:10000,spy:500},{d:'2026-01-05',e:10200,spy:505}],pending:[{sym:'BRK-B',shares:5,zlo:99,zhi:100,stop:95,t1:106,t2:112}],positions:[{sym:'AAA<i>',shares:10,entry:100,mark:104,stop:96,t1:106,t2:112,hold:2,half:false,setup:'Trend'}],
  todo:[{ts:1.7e9,k:'sell',s:'XYZ',x:'XYZ.US',m:'Sprzedano 10 szt. XYZ'}],journal:[{ts:1.7e9,t:'reject',s:'Q',m:'Odrzucono <script>'}],closed:[{sym:'C',setup:'Trend',entry:10,exit:11,pnl_pct:10,r:1.2,hold:3}]};
 const txt=simCopy(PP);assert(txt.includes('KUP BRK.B.US')&&txt.includes('SPRZEDAJ XYZ.US')&&txt.includes('TRZYMAJ'));drawSim();
 PP.live=[{sym:'ABC',setup:'Trend',ts:1,px:10,a:{st:'otwarta',ret:2.5,r:.8},b:{st:'czeka na otwarcie',ret:null,r:null}}];PP.live_stats={n:1,cmp:0};PP.equity_live=PP.equity+5;PP.positions.length&&(PP.positions[0].prov=true,PP.positions[0].live=PP.positions[0].mark);drawSim();assert($('#simb').innerHTML.includes('kupić od razu')&&$('#simb').innerHTML.includes('ABC'));
 PP.curve=[];PP.pending=[];PP.positions=[];PP.todo=[];PP.journal=[];PP.closed=[];PP.halt=null;drawSim();console.log('FEATURES7 OK')})().catch(e=>{console.error('FAIL7',e);process.exit(1)});

// portfel: migawka wartości, plany inwestycyjne z odpowiednikami, decyzja łączona (krótki + długi termin)
(async()=>{const row=(o)=>({name:'N',price:100,cur:'USD',lv:2,vscore:0,conf:'średnia',compl:80,flags:[],reasons:[],atr_pct:2,etf:false,above200:true,rsi:50,plan:null,sector:'IT',lt:null,mkt:'US',...o});
 D={results:[row({symbol:'NVDA',lv:3,lt:{s:80,l:'Silne',a:'Gromadź',cov:90,p:{},why:['ROE 30%'],fl:[],up:15}}),row({symbol:'BAD',lv:0,lt:{s:30,l:'Słabe',a:'Unikaj',cov:70,p:{},why:[],fl:['ujemny free cash flow'],up:null}}),row({symbol:'SPY',etf:true,lv:1,price:500})],indices:[],news:{},market_news:[],fx:{USD:{r:4,d:'x'}}};FD={};NT={};
 PF={v:2,acct:'PLN',snap:{asOf:1,file:'x',open:{a:{id:'a',sym:'NVDA.US',vol:2,op:100,mk:null,pv:800,t:0,cat:'Akcje',mv:900},b:{id:'b',sym:'NOSCAN.US',vol:1,op:10,mk:null,pv:100,t:0,cat:'Akcje',mv:70}}},closed:{},cash:{},plans:[{name:'Plan',asof:'d',cash:10,items:[{name:'Core S&P 500 UCITS',short:'Core S&P 500',val:1000,pl:-50,plp:-4.76,cur:90,tgt:80,proxy:'SPY'}]}]};
 const C=pfCalc(),n=C.H.find(h=>h.y=='NVDA'),b=C.H.find(h=>h.y=='NOSCAN'),e=C.H.find(h=>h.manual);
 near(n.V.va,2*100*4);near(n.V.total,(800/800-1)*100+0,1e-9+100);                 // wycena z ceny skanera: 2 szt. × 100 USD × 4 = 800 PLN
 near(b.V.va,70);near(b.V.total,-30);assert(b.V.note[0].includes('zrzutu'));      // brak ceny: wartość z migawki zamiast zera
 assert(e&&e.proxy=='SPY'&&e.V.va==1000&&C.cashPlans==10&&C.nk==3);
 assert.strictEqual(advise({...n,w:5}).act,'Dokup');                                // długi 'Gromadź' + krótki 'Kupno' + mała waga
 const bad=row({symbol:'BAD',lv:0,lt:D.results[1].lt});assert.strictEqual(advise({y:'BAD',x:bad,m:{},V:{total:-40},type:'Akcje',w:3}).act,'Sprzedaj');
 const ea=advise(e);assert(ea.act.startsWith('Trzymaj plan')&&ea.why.some(w=>w.includes('SPY'))&&!ea.why.some(w=>w.includes('Poziom obrony')));
 assert(plansHtml().includes('nadwaga')&&plansHtml().includes('Core S&amp;P 500'));drawPf();console.log('FEATURES8 OK')})().catch(e=>{console.error('FAIL8',e);process.exit(1)});
// portfel: sprawdzian tezy dla pozycji w stracie
(async()=>{const row=(o)=>({name:'N',price:100,cur:'USD',lv:2,vscore:0,conf:'średnia',compl:80,flags:[],reasons:[],atr_pct:2,etf:false,above200:true,above50:true,rsi:50,plan:null,sector:'IT',lt:null,mkt:'US',...o});
 const lt=(s,a,up)=>({s,l:'x',a,cov:80,p:{},why:[],fl:[],up});
 const weakX=row({symbol:'WEAK',lv:1,above200:false,above50:false,mom_pct:20,rs:-10,news_n:3,news_sent:-2,lt:lt(45,'Trzymaj',-5),mcl:{q:[-50,-30,-10,15,60]}}),alt=row({symbol:'ALT',lv:2,lt:lt(82,'Gromadź',20)}),
  strongX=row({symbol:'STR',lv:2,mom_pct:80,rs:5,news_n:2,news_sent:3,lt:lt(70,'Trzymaj',20),mcl:{q:[-30,-10,5,25,70]}});
 D={results:[weakX,alt,strongX],indices:[],news:{},market_news:[],fx:{}};FD={};NT={};PF={v:2,acct:'PLN',snap:{asOf:1,file:'x',open:{}},closed:{},cash:{}};
 const hw={y:'WEAK',x:weakX,m:{},V:{total:-45,va:1000},type:'Akcje',w:5},hs={y:'STR',x:strongX,m:{},V:{total:-20,va:500},type:'Akcje',w:5};
 const aw=advise(hw),as=advise(hs);
 assert(aw.th.p==0&&aw.th.n==8&&aw.act.includes('zamknięcie')&&aw.cls=='a-sell');near(aw.th.need,81.82,.1);assert(aw.th.pb<=5);
 assert(aw.alts.some(a=>a.symbol=='ALT')&&aw.why.some(w=>w.includes('Droga do ceny zakupu'))&&aw.why.some(w=>w.includes('Podatek')));
 assert(as.th.p==8&&as.act.includes('teza w mocy')&&as.th.pb>0&&as.th.pb<100);
 const html=lossHtml({H:[{...hw,A:aw},{...hs,A:as}]});assert(html.includes('WEAK')&&html.includes('STR')&&html.includes('niepotwierdzona')&&html.indexOf('WEAK')<html.indexOf('STR'));
 assert.strictEqual(thesis({y:'E',x:row({etf:true}),V:{total:-30},type:'ETF'}),null);console.log('FEATURES9 OK')})().catch(e=>{console.error('FAIL9',e);process.exit(1)});
// symulator: precyzyjne zlecenia do XTB
(async()=>{const now=Date.now()/1e3;PP.todo=[{ts:now,k:'buy',s:'ABC',x:'ABC.US',m:'m',qty:5,lo:99,hi:100,lim:100.5,sl:95,t1:106,t2:112,usd:500,live:true,px:99.8},{ts:now-5,k:'move',s:'DEF',x:'DEF.US',m:'m',qty:3,sl:50.2,t2:70},{ts:now-9,k:'sell',s:'GHI',x:'GHI.US',m:'m',qty:4,px:12.3,why:'cel 1',left:4}];PP.positions=[{sym:'DEF',shares:3,shares0:6,entry:50.2,mark:60,stop:50.2,t1:60,t2:70,hold:4,half:true,setup:'Trend'}];PP.pending=[];
 const tx=simCopy(PP);assert(tx.includes('KUP ABC.US | 5 szt. | LIMIT ≤ 100,50')&&tx.includes('TP1 106,00 (2 szt.)')&&tx.includes('TP2 112,00 (3 szt.)')&&tx.includes('ZMIEŃ SL DEF.US')&&tx.includes('SPRZEDAJ GHI.US | 4 szt. | cel 1')&&tx.includes('TRZYMAJ DEF.US'));
 drawSim();const h=$('#simb').innerHTML;assert(h.includes('Zlecenia do wykonania w XTB')&&h.includes('LIMIT ≤ 100,50')&&h.includes('Układ zleceń w XTB')&&h.includes('TERAZ'));console.log('FEATURES10 OK')})().catch(e=>{console.error('FAIL10',e);process.exit(1)});
// analiza portfela: ryzyko, korelacje, niezależność decyzji od ceny zakupu
(async()=>{const rnd=(s=>()=>(s=(s*16807)%2147483647)/2147483647-.5)(7),N=260,t=[...Array(N)].map((_,i)=>20000+i),mk=r=>{const c=[100];r.slice(1).forEach(v=>c.push(c[c.length-1]*(1+v)));return{t,c}};
 const m=t.map(()=>rnd()*.02),e=t.map(()=>rnd()*.02),S={SPY:mk(m),BB:mk(m.map(v=>2*v)),CC:mk(e),NEWCO:{t:t.slice(100),c:t.slice(100).map(()=>5)}};
 const A=alignR(S,'SPY',250);assert(A.days.length==250&&!A.r.NEWCO);
 const R=riskCalc([{k:'BB',s:'BB',v:500},{k:'CC',s:'CC',v:500},{k:'NEWCO',s:'NEWCO',v:100}],A,null);
 near(Object.values(R.rc).reduce((a,b)=>a+b,0),100,1e-6);assert(R.rc.BB>R.rc.CC*2&&R.skip[0]=='NEWCO'&&R.T==1000);near(stress(R,'SPY',-.1),-.1*(500*2+500*R.beta_('SPY')[1].b),1e-6);near(R.beta_('SPY')[0].b,2,1e-6);
 const one=riskCalc([{k:'x',s:'BB',v:1},{k:'y',s:'BB',v:1}],A,null);near(one.bets,1,1e-6);assert(R.bets>1.3&&R.mdd<0&&R.var21>R.var1);
 const fxr_=A.days.map(()=>.01),F=riskCalc([{k:'BB',s:'BB',v:1},{k:'CC',s:'CC',v:1}],A,fxr_);assert(F.vol>R.vol*.95&&F.var1<R.var1);
 const x={symbol:'W',name:'N',price:100,cur:'USD',lv:1,vscore:0,conf:'średnia',compl:80,flags:[],reasons:[],atr_pct:2,etf:false,above200:false,above50:false,mom_pct:20,rs:-10,sma50:110,sma200:120,news_n:3,news_sent:-2,rsi:50,plan:null,sector:'IT',mkt:'US',lt:{s:45,l:'x',a:'Trzymaj',cov:80,p:{},why:[],fl:[],up:-5}};
 D={results:[x],indices:[],news:{},market_news:[],fx:{}};PRK=null;FD={};PF={v:2,acct:'PLN',snap:{asOf:1,file:'x',open:{}},closed:{},cash:{}};const hh=l=>({y:'W',x,m:{},V:{total:l,va:1000},type:'Akcje',w:5});
 assert.strictEqual(advise(hh(-45)).act,advise(hh(30)).act);   // ta sama spółka = ta sama decyzja, niezależnie od ceny zakupu
 assert(triggers(hh(0)).some(s=>s.includes('SMA200')&&s.includes('+20')));
 FD={W:{x:{r90:8,sur:[['a',1,.9],['b',1,.9],['c',1,1.1],['d',2,1]],gu:3,gd:1}}};const th=thesis(hh(0));near(th.B.ex,.75,1e-9);assert(th.B.tr==0&&th.q>0&&th.q<.25&&th.T.some(z=>z[1].includes('3 z 4')));
 // cztery złe sygnały trendu przy zdrowych fundamentach i oczekiwaniach nie dają „zamknij”
 const y={...x,lv:2,news_sent:1,lt:{...x.lt,s:80,up:30}};D.results=[y];const ay=advise({...hh(-30),x:y,m:{revg:10,fcf:5}});assert(ay.th.q>=.5&&ay.cls!='a-sell');
 FD={};const C={H:[{...hh(-45),A:advise(hh(-45))}]};C.H[0].cur='USD';drawPlan(C);assert($('#pfplan').innerHTML.includes('Do zamknięcia')&&$('#pfplan').innerHTML.includes('Zwolniony kapitał'));console.log('FEATURES11 OK')})().catch(e=>{console.error('FAIL11',e);process.exit(1)});
// skuteczność: progi oceny liczone na zapisanych sygnałach
{const e=evid({Trend:{n10:900,a10:-1.8,x10:0,ev:900,t1:250,stop:560},Wybicie:{n10:100,a10:-2.5,x10:.1,ev:100,t1:30,stop:60},Odbicie:{n:0,n10:0}});near(e.a,-1.87,1e-9);near(e.t1,28,1e-9);assert(e.n==1000&&e.k=='brak'&&evid({T:{n10:50,a10:3,x10:2,ev:50,t1:30,stop:10}}).k=='malo'&&evid({T:{n10:200,a10:3,x10:2,ev:200,t1:120,stop:60}}).k=='plus'&&evid({})===null);SG={stats:{Trend:{n10:900,a10:-1.8,x10:0,ev:900,t1:250,stop:560}}};assert(evidHtml().includes('nie mają dotąd przewagi')&&evidHtml().includes('−1,8%'));console.log('FEATURES12 OK')}
`);
// kursy na żywo: świeższy kurs zastępuje cenę ze skanu, starszy nie; stan wejścia liczony od kursu
eval(js+`
{const n=Date.now()/1e3,p={state:'teraz',zlo:98,zhi:100,entry:99,stop:95,t1:106,t2:112},x={symbol:'AAA',mkt:'US',price:99,change_pct:0,lv:3,vscore:1,plan:p,strong:{ok:true,p:9,n:9,yes:['a'],miss:[]},etf:false,atr_pct:2,flags:[],reasons:[]};D={results:[x],indices:[],updated_at:n-3600};
 assert.strictEqual(entryState(x)[0],'kup');liveSet('AAA',104,n,100);assert.strictEqual(x.price,104);assert(Math.abs(x.change_pct-4)<1e-9);assert.strictEqual(entryState(x)[0],'czekaj');
 liveSet('AAA',50,n-10,100);assert.strictEqual(x.price,104);liveSet('AAA',94,n+1,100);assert.strictEqual(entryState(x)[0],'nie');
 const y={...x,symbol:'BBB',price:120};D.results.push(y);liveSet('BBB',90,n-90000,100);assert.strictEqual(y.price,120);
 const w={price:101,plan:{state:'czekaj',pull:97,zlo:99,zhi:102,alt:{stop:93,t1:104}}};assert.strictEqual(entryState(w)[0],'czekaj');w.price=97.1;assert.strictEqual(entryState(w)[0],'kup');
 assert(sentOf('Company cuts guidance after probe')<=-2&&sentOf('Company raises dividend')>0&&sentOf('Nothing here')==0);assert.strictEqual(fhS('BRK-B'),'BRK.B');assert.deepStrictEqual(strongL().map(q=>q.symbol),['AAA','BBB']);assert(liveSyms().length<=50);console.log('LIVE OK')}`);
// przebudowa: słaba teza = połowa, resztówki zamykane, limit wagi, suma kupna i gotówki = sprzedaż minus koszt
eval(js+`
{PF={acct:'PLN',snap:{open:{}}};D={results:[],indices:[],fx:{USD:{r:4}}};const h=(y,va,cls,q,o={})=>({y,vol:2,px:100,cur:'USD',type:'Akcje',manual:false,pvOK:true,pv:va*1.2,V:{va},x:{symbol:y,price:100},A:{cls,th:{ok:true,q}},...o}),
 C={H:[h('BIG',3000,'a-hold',.6),h('LEU',1100,'a-red',.29),h('TINY',97,'a-red',.4),h('BAD',500,'a-sell',.1),h('NOD',300,'a-red',.3,{x:null}),{y:'E',short:'Core',plan:'P1',manual:true,proxy:'SPY',type:'ETF',x:{},V:{va:5003}}],tv:10000};
 const g=(P,y)=>P.O.find(o=>o.y==y);let P=rebuild(C,'min','etf',0);near2(g(P,'LEU').amt,550);near2(g(P,'LEU').sh,1);assert(g(P,'TINY').full&&g(P,'BAD').full);assert(!g(P,'BIG')&&!g(P,'NOD')&&P.skip.includes('NOD'));near2(P.freed,1147);near2(P.B.reduce((s,b)=>s+b.amt,0),1147*.995);assert.strictEqual(P.cash,0);assert.strictEqual(P.B[0].s,'SPY');near2(P.loss,-1147*.2);
 P=rebuild(C,'mid','cash',100);near2(g(P,'BIG').amt,1800);assert.strictEqual(P.B.length,0);near2(P.cash,(1147+1800)*.995+100);const w=topW(C,P);near2(w.top,1200/(10000-2947+P.cash)*100);
 P=rebuild(C,'def','etf',0);near2(g(P,'BIG').amt,2200);near2(g(P,'LEU').amt,550);
 assert.strictEqual(nextSes('US',new Date(2026,11,27,12)),'2026-12-28');assert.strictEqual(nextSes('UK',new Date(2026,11,27,12)),'2026-12-29');assert.strictEqual(nextSes('US',new Date(2027,0,1,12)),'2027-01-04');assert.strictEqual(mktOf('OCDO.L'),'UK');console.log('REB OK')}
function near2(a,b){assert(Math.abs(a-b)<.01,a+' != '+b)}`);

