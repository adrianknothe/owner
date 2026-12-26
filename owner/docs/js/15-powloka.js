/* ---------- powłoka: menu „Więcej” na telefonie ---------- */
(()=>{const s=$('#side'),m=$('#more');if(!s||!m)return;const set=o=>{s.classList.toggle('open',o);m.setAttribute&&m.setAttribute('aria-expanded',String(o))};
 m.onclick=e=>{e.stopPropagation&&e.stopPropagation();set(!s.classList.contains('open'))};
 document.addEventListener('click',e=>{if(!e.target.closest)return;if(!e.target.closest('#side')||e.target.closest('nav button[data-t]'))set(false)});
 document.addEventListener('keydown',e=>{if(e.key=='Escape')set(false)})})();
