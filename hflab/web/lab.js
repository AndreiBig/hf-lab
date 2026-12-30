()=>{
 // ICONS
 document.body.classList.add("dark")
 const $=s=>document.querySelector(s),root=document.documentElement
 const themes=['JARVIS','FRIDAY','ULTRON','MATRIX','AURORA','NEBULA']
 const pref=k=>localStorage.getItem('lab.'+k), save=(k,v)=>localStorage.setItem('lab.'+k,v)
 const select=t=>root.dataset.lab=t
 select(themes.includes(pref('theme'))?pref('theme'):themes[0])
 root.classList.toggle('eco',pref('eco')==='1')
 const paths=['M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z','M16 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0 M4 21q0-12 16-6l1 6','M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0L22 22','M2 7l10-5 10 5v10l-10 5-10-5z M2 7l10 5 10-5 M12 12v10','M3 3h18v14H9l-6 5z M7 9h10','M12 2v20 M2 7h7v10H2z M15 7h7v10h-7z','M2 3h20v7H2z M2 14h20v7H2z M5 6h3 M5 17h3','M2 19h20 M5 16v-6 M12 16V4 M19 16V7','M3 3h18v14H3z M12 17v4 M7 21h10','M2 6h20 M2 17h20 M7 3v6 M17 14v6','M12 2l10 10-10 10L2 12z M12 8l4 4-4 4-4-4z']
 paths.splice(6,0,'M4 2h11l5 5v15H4zM14 2v6h6M8 12h8m-8 4h6')
 const glyphs={dashboard:0,cauta:2,modele:3,testare:4,documente:6,teste:8,interfete:7,settings:10} // Dialog AI și Antrenare au iconița lor
 const groups={cauta:'Modele',testare:'Chat AI',dialog:'Train AI',settings:'Sistem'} // titlul stă deasupra primului tab din secțiune
 const icon=i=>'<svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6"><path d="'+paths[i]+'"/></svg>'
 // HARDWARE
 let old,series={},data={},sound
 const put=(id,v)=>{let el=$('#'+id);if(el&&el.textContent!==String(v))el.textContent=v}
 document.addEventListener('pointermove',event=>{
   const target=event.target.closest('#sections [role=tab],#sections .dock,#sections .nodeCard,#systemLive .sysUnit,#docLibrary button,#options .prefCard,.toneCard,.labBanner,.dialogSide')
   if(!target||event.pointerType==='touch'||root.classList.contains('eco')||matchMedia('(prefers-reduced-motion: reduce)').matches)return
   const rect=target.getBoundingClientRect()
   if(target.matches('.dock')){
     target.style.setProperty('--lean',((event.clientX-rect.left)/rect.width-.5)*36+'deg')
     target.style.setProperty('--rise',(.5-(event.clientY-rect.top)/rect.height)*24+'deg')
   }
   target.style.setProperty('--mx',event.clientX-rect.left+'px')
   target.style.setProperty('--my',event.clientY-rect.top+'px')
 },{passive:true})
 // ISLAND
 // EXPERIENCE
 // SYSTEM
 function sync(){
   if(document.hidden)return
   watchPair()
   const mast=$('#mast')
   if(!mast)return
   if(!mast.querySelector('button')){
     mast.insertAdjacentHTML('afterbegin','<button aria-label="Meniu"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M2 5h20M2 12h14M2 19h20"/></svg></button>')
     const menu=mast.querySelector('button'), mobile=matchMedia('(max-width:760px)')
     const updateMenu=()=>{
       const expanded=mobile.matches===root.classList.contains('compact')
       menu.setAttribute('aria-expanded',String(expanded))
       menu.setAttribute('aria-controls','sections')
       menu.title=expanded?'Restrânge meniul':'Deschide meniul'
     }
     menu.onclick=()=>{root.classList.toggle('compact');updateMenu()}
     mobile.addEventListener('change',()=>{root.classList.remove('compact');updateMenu()})
     document.addEventListener('keydown',e=>{
       if(e.key==='Escape'&&mobile.matches&&root.classList.contains('compact')){
         root.classList.remove('compact');updateMenu();menu.focus()
       }
     })
     document.addEventListener('click',e=>{
       if(mobile.matches&&!e.target.closest('#mast button')&&
          (e.target.closest('[role=tab]')||!e.target.closest('[role=tablist]'))){
         root.classList.remove('compact');updateMenu()
       }
     })
     updateMenu()
     if(pref('boot')!=='0'&&!root.matches('.eco')&&!matchMedia('(prefers-reduced-motion: reduce)').matches){
       let intro=document.createElement('div');intro.id='boot';intro.textContent='HF LAB  /  INIȚIALIZARE AI';document.body.append(intro);setTimeout(()=>intro.remove(),850)
     }
   }
   mast.querySelector('time').textContent=new Date().toLocaleString('ro-RO')
   document.querySelectorAll('#sections [role=tablist] [role=tab]').forEach(el=>{
     const i=glyphs[el.dataset.tabId],group=groups[el.dataset.tabId]
     if(group&&!el.previousElementSibling?.matches('.navGroup')){
       const title=document.createElement('div')
       title.className='navGroup';title.textContent=group;title.setAttribute('aria-hidden','true');el.before(title)
     }
     if(!el.querySelector('svg')&&paths[i]){el.title=el.textContent.trim();el.insertAdjacentHTML('afterbegin','<span class="navGlyph" aria-hidden="true">'+icon(i)+'</span>')}
   })
   for(const btn of document.querySelectorAll('button.label-wrap')){
     const expanded=String(btn.classList.contains('open'))
     if(btn.getAttribute('aria-expanded')!==expanded)btn.setAttribute('aria-expanded',expanded)
   }
   const raw=$('#sample')?.textContent
   if(raw&&raw!==old?.raw){
     data=JSON.parse(raw)
     if(old&&data.total>old.total)data.CPU=Math.max(0,Math.min(100,Math.round(100*(1-(data.idle-old.idle)/(data.total-old.total)))))
     old={...data,raw}
     root.classList.toggle('busy',data.busy)
     for(const k of ['CPU','GPU','RAM','VRAM'])series[k]=[...(series[k]||[]),data[k]].slice(-32)
     recordSystem(data)
     updateIsland(data)
     notifyJobs(data)
   }
   checkIsland()
   refreshExperience()
   if(previousTab?.dataset.tabId==='settings')renderSystem()
   const studio=$('#studio')
   if(studio&&previousTab?.dataset.tabId==="testare"){
     const streaming=data.busy||/^(Pregătesc răspunsul|generez|gândește)/i.test($('#replyStats')?.textContent.trim()||'')
     const phase=streaming?'Generez răspunsul':data.model?'Model activ':'În așteptare'
     put('studioPhase',phase)
     put('studioModel',data.model||'Niciun model încărcat')
     const label=$('#studioModel')
     if(label)label.dataset.active=String(!!data.model)
     studio.dataset.stream=String(streaming)
   }
   const panel=$('#flight .metrics')
   if(!panel||panel.dataset.last===raw)return
   panel.dataset.last=raw
   put('model',data.model||(data.held||[]).join(', ')||'Niciun model încărcat')
   const free=$('#freeModel')
   if(free&&!free.dataset.busy){
     const held=data.held||[]
     free.disabled=!held.length
     free.title=held.length?'Scoate din memorie: '+held.join(', ')+'. Fișierele rămân pe disc.':'Niciun model în memorie'
     free.textContent=held.length>1?'Golește modelele ('+held.length+')':'Golește modelul'
   }
   put('phase',data.busy?'GENERARE ÎN CURS':(data.model||data.held?.length)?'MODEL ACTIV':'ÎN AȘTEPTARE')
   for(const [k,u] of Object.entries({speed:' tok/s',temp:' °C',watts:' W',count:''}))put(k,data[k]==null?'N/A':data[k]+u)
   panel.innerHTML=['CPU','GPU','RAM','VRAM'].map(k=>{
     const v=data[k], samples=series[k]||[]
     const points=samples.map((x,i)=>x==null?'':((i&&samples[i-1]!=null?'L':'M')+(31-samples.length+1+i)*5+' '+(49-x*.44))).join(' ')
     const area=points&&!samples.includes(null)?`<defs><linearGradient id="history${k}" x2="0" y2="1"><stop stop-color="currentColor" stop-opacity=".42"/><stop offset="1" stop-color="currentColor" stop-opacity=".02"/></linearGradient></defs><path fill="url(#history${k})" stroke="none" d="${points} L155 54 H${(32-samples.length)*5}Z"/>`:''
     const dot=v==null?'':'<circle cx="155" cy="'+(49-v*.44)+'" r="2" fill="currentColor"/>'
     return '<article>'+hardwareIcon(k,v||0)+'<small>'+k+'</small><div class="track" style="--v:'+(v||0)+'%"></div><b>'+(v==null?'N/A':v+'%')+'</b>'+
       '<svg aria-hidden="true" viewBox="0 0 160 54" preserveAspectRatio="none">'+area+'<path d="'+points+'" stroke="currentColor" vector-effect="non-scaling-stroke" stroke-width="2" fill="none"/>'+dot+'</svg></article>'
   }).join('')
 }
 document.addEventListener('click',e=>{
   if(pref('sound')!=='1'||!e.target.closest('button'))return
   sound??=new AudioContext()
   const o=sound.createOscillator(),g=sound.createGain()
   g.gain.value=.025;o.connect(g).connect(sound.destination);o.start();o.stop(sound.currentTime+.06)
 })
 // COMPARISON
 document.addEventListener('visibilitychange',sync)
 sync();setInterval(sync,750)
}
