/* ---------- aplikacja na ekranie początkowym telefonu ---------- */
let BIP=null;
const isApp=()=>{try{return navigator.standalone===true||matchMedia('(display-mode: standalone)').matches}catch(e){return false}},
 isIOS=()=>{try{return/iPhone|iPad|iPod/.test(navigator.userAgent)||(/Macintosh/.test(navigator.userAgent)&&navigator.maxTouchPoints>1)}catch(e){return false}},
 isDroid=()=>{try{return/Android/.test(navigator.userAgent)}catch(e){return false}};
function instBtn(){const b=$('#addhome');if(b)b.style.display=!isApp()&&(BIP||isIOS()||isDroid())?'':'none'}
function instDlg(){const d=$('#lvd'),has=!!(PF&&PF.snap),steps=isIOS()?['Otwórz tę stronę w Safari.','Kliknij Udostępnij (kwadrat ze strzałką w górę).','Wybierz „Do ekranu początkowego” i potwierdź „Dodaj”.']:['Otwórz tę stronę w Chrome.','Kliknij menu z trzema kropkami.','Wybierz „Dodaj do ekranu głównego” albo „Zainstaluj aplikację”.'];
 d.innerHTML=`<h2>Owner na ekranie telefonu</h2><ol>${steps.map(s=>`<li>${s}</li>`).join('')}</ol>${isIOS()?`<div class="mute">iPhone daje aplikacji z ekranu osobną pamięć. Portfel i klucz Finnhub trzeba w niej wczytać jeszcze raz.${has?' Najpierw zapisz kopię tutaj, a potem w nowej aplikacji wybierz Portfel i „Wczytaj kopię (JSON)”.':''}</div>`:''}<div class="row" style="margin:16px 0 0">${isIOS()&&has?'<button class="btn pri" id="inbk">Zapisz kopię portfela</button>':''}<button class="btn sp" id="inq">Zamknij</button></div>`;
 const k=$('#inbk');if(k)k.onclick=()=>pfBackup();$('#inq').onclick=()=>d.close();d.showModal()}
addEventListener('beforeinstallprompt',e=>{e.preventDefault();BIP=e;instBtn()});
addEventListener('appinstalled',()=>{BIP=null;instBtn()});
{const b=$('#addhome');if(b)b.onclick=async()=>{if(!BIP)return instDlg();const p=BIP;BIP=null;try{await p.prompt()}catch(e){instDlg()}instBtn()};instBtn()}
document.addEventListener('visibilitychange',()=>{if(!document.hidden)load()});
