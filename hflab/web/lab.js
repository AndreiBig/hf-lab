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
 const icon=i=>'<svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6"><path d="'+paths[i]+'"/></svg>'
 let old,series={},data={},sound
 const put=(id,v)=>{let el=$('#'+id);if(el&&el.textContent!==String(v))el.textContent=v}
 document.addEventListener('pointermove',event=>{
   const target=event.target.closest('#sections [role=tab],#sections .dock,#sections .nodeCard')
   if(!target||event.pointerType==='touch'||root.classList.contains('eco')||matchMedia('(prefers-reduced-motion: reduce)').matches)return
   const rect=target.getBoundingClientRect()
   target.style.setProperty('--mx',event.clientX-rect.left+'px')
   target.style.setProperty('--my',event.clientY-rect.top+'px')
 },{passive:true})
 function sync(){
   watchPair()
   const mast=$('#mast')
   if(!mast)return
   if(!mast.querySelector('button')){
     mast.insertAdjacentHTML('afterbegin','<button aria-label="Meniu">☰</button>')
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
   document.querySelectorAll('#sections [role=tablist] [role=tab]').forEach((el,i)=>{
     if(!el.querySelector('svg')&&paths[i]){el.title=el.textContent.trim();el.insertAdjacentHTML('afterbegin','<span class="navGlyph" aria-hidden="true">'+icon(i)+'</span>')}
   })
   for(const [id,names] of [['themes',themes],['options',['eco','boot','sound']]]){
     const box=$('#'+id)
     if(!box||box.childElementCount)continue

     names.forEach((k,i)=>{
       if(id==='themes'){
         const el=document.createElement('button')
         el.className='skin'
         el.style.setProperty('--shade',['#2476ff','#984bff','#bf1e37','#00973a','#b579ff','#536bff'][i])
         el.setAttribute('aria-pressed',String((pref('theme')||themes[0])===k))
         el.innerHTML='<div class="skinPreview"><i></i></div><div class="skinBody"><div class="skinName"><strong>'+k+'</strong><b>ACTIVĂ</b></div><span>'+['Cyan și albastru electric','Violet și roz neon','Roșu metalic','Verde digital','Turcoaz și violet','Albastru cosmic'][i]+'</span></div>'
         el.style.setProperty('--swatch',['#40ecff','#ff80e8','#ff6057','#57ff98','#52ffda','#8ecaff'][i])
         el.onmouseenter=()=>select(k)
         el.onmouseleave=()=>select(pref('theme')||themes[0])
         el.onclick=()=>{save('theme',k);select(k);box.querySelectorAll('button').forEach(b=>b.setAttribute('aria-pressed',String(b===el)))}
         box.append(el)
       }else{
         const el=document.createElement('label')
         el.className='prefCard'
         el.innerHTML=icon([8,0,10][i])+'<div><strong>'+['Mod Performance','Animație la pornire','Sunete la apăsare'][i]+'</strong><span>'+['Oprește animațiile și efectele costisitoare pentru a economisi resurse GPU.','Afișează secvența de inițializare la deschiderea HF Lab.','Redă un semnal discret la apăsarea butoanelor.'][i]+'</span><input type="checkbox" role="switch"></div>'
         const sw=el.querySelector('input')
         sw.checked=k==='boot'?pref(k)!=='0':pref(k)==='1'
         sw.onchange=e=>{save(k,+e.target.checked);if(k==='eco')root.classList.toggle(k,e.target.checked)}
         box.append(el)
       }
     })
   }
   const raw=$('#sample')?.textContent
   if(raw&&raw!==old?.raw){
     data=JSON.parse(raw)
     if(old&&data.total>old.total)data.CPU=Math.max(0,Math.min(100,Math.round(100*(1-(data.idle-old.idle)/(data.total-old.total)))))
     old={...data,raw}
     root.classList.toggle('busy',data.busy)
     for(const k of ['CPU','GPU','RAM','VRAM'])series[k]=[...(series[k]||[]),data[k]].slice(-32)
   }
   for(const k of ['CPU','GPU','RAM','VRAM']){
     const label=$('#live'+k)
     if(!label) continue
     put('live'+k,data[k]==null?'N/A':data[k]+'%')
     const gauge=label.nextElementSibling
     gauge.hidden=data[k]==null
     if(!gauge.hidden&&gauge.value!==data[k]) gauge.value=data[k]
   }
   const studio=$('#studio')
   if(studio){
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
   put('model',data.model||'Niciun model încărcat')
   put('phase',data.busy?'GENERARE ÎN CURS':data.model?'MODEL ACTIV':'ÎN AȘTEPTARE')
   for(const [k,u] of Object.entries({speed:' tok/s',temp:' °C',watts:' W',count:''}))put(k,data[k]==null?'N/A':data[k]+u)
   panel.innerHTML=['CPU','GPU','RAM','VRAM'].map(k=>{
     const v=data[k], samples=series[k]||[]
     const points=samples.map((x,i)=>x==null?'':((i&&samples[i-1]!=null?'L':'M')+(31-samples.length+1+i)*5+' '+(49-x*.44))).join(' ')
     const dot=v==null?'':'<circle cx="155" cy="'+(49-v*.44)+'" r="2" fill="currentColor"/>'
     return '<article><small>'+k+'</small><div class="track" style="--v:'+(v||0)+'%"></div><b>'+(v==null?'N/A':v+'%')+'</b>'+
       '<svg aria-hidden="true" viewBox="0 0 160 54" preserveAspectRatio="none"><path d="'+points+'" stroke="currentColor" vector-effect="non-scaling-stroke" stroke-width="2" fill="none"/>'+dot+'</svg></article>'
   }).join('')
 }
 document.addEventListener('click',e=>{
   if(pref('sound')!=='1'||!e.target.closest('button'))return
   sound??=new AudioContext()
   const o=sound.createOscillator(),g=sound.createGain()
   g.gain.value=.025;o.connect(g).connect(sound.destination);o.start();o.stop(sound.currentTime+.06)
 })
 // COMPARISON
 sync();setInterval(sync,750)
}
