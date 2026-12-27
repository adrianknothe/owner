// node tests/test_features.js  (wymaga: npm i xlsx) – porównywarka, ryzyko portfela, zmiany/alerty, tryb inwestora, RSI vs backend
const fs=require('fs'),path=require('path'),assert=require('assert');global.XLSX=require('xlsx');
const el=()=>new Proxy(function(){},{get:(t,k)=>k=='classList'?{toggle(){},add(){},remove(){},contains:()=>false}:k=='style'?{}:k=='dataset'?{}:k=='open'?false:k=='value'?'':k=='checked'?false:k=='files'?[]:k=='length'?0:el(),set:()=>true,apply:()=>el()});
const store={};global.document={querySelector:()=>el(),querySelectorAll:()=>[],documentElement:{},addEventListener(){},createElement:()=>el(),hidden:false};global.addEventListener=()=>{};global.innerWidth=1200;global.getComputedStyle=()=>({getPropertyValue:()=>'#000'});
global.localStorage={getItem:k=>store[k]??null,setItem(k,v){store[k]=v},removeItem(k){delete store[k]}};global.window={};global.Chart=function(){this.destroy=()=>{}};global.fetch=async u=>({json:async()=>({})});global.setInterval=()=>{};global.URL={createObjectURL:()=>''};global.Blob=function(){};global.confirm=()=>true;global.alert=console.log;global.scrollTo=()=>{};
const js=require('./load')(),fx=JSON.parse(fs.readFileSync(path.join(__dirname,'rsi_fixture.json'),'utf8'));global.FIX=fx;
/* szyfrowany stan: zapis w JS, odczyt w JS i (test_alerty.py) w Pythonie; decyzje synchronizacji */
global.Blob=require('buffer').Blob;global.location={hash:'',origin:'https://x',pathname:'/owner/'};
eval(js+`
(async()=>{const k=b64u(new Uint8Array(32).map((_,i)=>i)),t=await tgEnc({own:['NVDA'],u:5},k);assert(t.includes('OWNER1:')&&!t.includes('NVDA'));assert.deepStrictEqual(await tgDec(t,k),{own:['NVDA'],u:5});
 await assert.rejects(tgDec(t,b64u(new Uint8Array(32))));if(process.argv[2]=='wzor')console.log(t);
 TG={tok:'123456789:'+'A'.repeat(35),chat:'777',key:k};assert.deepStrictEqual(tgParse(tgLink()),TG);assert.deepStrictEqual(tgParse(tgCode()),TG);assert.strictEqual(tgParse('OW1.abc'),null);TG=null;
 const a={u:1,pf:null,wl:['A'],al:[],nt:{}},b={...a,u:2,wl:['B']},H=tgHash;
 assert.strictEqual(tgPlan(null,H(a),0,0,true),'push');assert.strictEqual(tgPlan(a,H(a),H(a),1,true),'none');assert.strictEqual(tgPlan(a,H(b),H(a),1,true),'push');assert.strictEqual(tgPlan(b,H(a),H(a),1,true),'pull');assert.strictEqual(tgPlan(b,H({...a,wl:['C']}),H(a),1,true),'both');assert.strictEqual(tgPlan(b,H(b),H(a),1,true),'same');assert.strictEqual(tgPlan(b,H(a),undefined,undefined,false),'pull');console.log('TG OK')})().catch(e=>{console.log('FAIL',e);process.exit(1)})`);
