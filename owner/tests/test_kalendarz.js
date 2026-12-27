// node tests/test_features.js  (wymaga: npm i xlsx) – porównywarka, ryzyko portfela, zmiany/alerty, tryb inwestora, RSI vs backend
const fs=require('fs'),path=require('path'),assert=require('assert');global.XLSX=require('xlsx');
const el=()=>new Proxy(function(){},{get:(t,k)=>k=='classList'?{toggle(){},add(){},remove(){},contains:()=>false}:k=='style'?{}:k=='dataset'?{}:k=='open'?false:k=='value'?'':k=='checked'?false:k=='files'?[]:k=='length'?0:el(),set:()=>true,apply:()=>el()});
const store={};global.document={querySelector:()=>el(),querySelectorAll:()=>[],documentElement:{},addEventListener(){},createElement:()=>el(),hidden:false};global.addEventListener=()=>{};global.innerWidth=1200;global.getComputedStyle=()=>({getPropertyValue:()=>'#000'});
global.localStorage={getItem:k=>store[k]??null,setItem(k,v){store[k]=v},removeItem(k){delete store[k]}};global.window={};global.Chart=function(){this.destroy=()=>{}};global.fetch=async u=>({json:async()=>({})});global.setInterval=()=>{};global.URL={createObjectURL:()=>''};global.Blob=function(){};global.confirm=()=>true;global.alert=console.log;global.scrollTo=()=>{};
const js=require('./load')(),fx=JSON.parse(fs.readFileSync(path.join(__dirname,'rsi_fixture.json'),'utf8'));global.FIX=fx;
/* kalendarz */
eval(js+`
{assert.strictEqual(new Date(nyTs('2027-01-27','14:00')).toISOString(),'2027-01-27T19:00:00.000Z');assert.strictEqual(new Date(nyTs('2027-04-28','14:00')).toISOString(),'2027-04-28T18:00:00.000Z');assert.strictEqual(new Date(nyTs('2027-03-17','14:00')).toISOString(),'2027-03-17T18:00:00.000Z');assert.strictEqual(new Date(nyTs('2027-11-10','08:30')).toISOString(),'2027-11-10T13:30:00.000Z');
 const now=Date.UTC(2027,0,12,9);PF={acct:'PLN',snap:{open:{1:{sym:'TSM.US'},2:{sym:'OCDO.UK'}}}};wl=['MSFT'];AL=[];D={results:[{symbol:'TSM',name:'TSMC'},{symbol:'MSFT',name:'Microsoft'},{symbol:'QQQQ',strong:{p:8,n:9}}]};
 FD={TSM:{x:{ed:'2027-01-14'}},MSFT:{x:{ed:'2027-01-26',xd:'2027-02-18'}},QQQQ:{x:{ed:'2027-01-13'}},'OCDO.L':{x:{ed:'nan'}}};MK={e:[{d:'2027-01-08',t:'08:30',k:'jobs'},{d:'2027-01-13',t:'08:30',k:'cpi'}]};KD=null;OFF.US=['2027-01-18'];OFF.UK=['2027-03-26'];
 const L=calEv(now);assert.deepStrictEqual(L.map(e=>e.d+e.k+(e.s||'')),['2027-01-13wynQQQQ','2027-01-13mak','2027-01-14wynTSM','2027-01-18ses','2027-01-26wynMSFT','2027-02-18divMSFT','2027-03-26ses']);
 assert.strictEqual(L.find(e=>e.s=='TSM').w,'own');assert.strictEqual(edIn('TSM',now),2);assert.strictEqual(edIn('OCDO.L',now),null);
 const T=icsOf(L);assert(T.includes('DTSTART:20270113T133000Z')&&T.includes('DTSTART;VALUE=DATE:20270114')&&T.endsWith('END:VCALENDAR\\r\\n'));T.split('\\r\\n').forEach(l=>assert(Buffer.byteLength(l)<=75,l));assert.strictEqual((T.match(/BEGIN:VEVENT/g)||[]).length,L.length);console.log('KAL OK')}`);
