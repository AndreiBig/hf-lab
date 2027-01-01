// Companion surfaces use the existing tab router and the shared telemetry feed.
const nx=(()=>{
 const body=document.body,all=s=>Array.from(document.querySelectorAll(s))
 const make=(tag,id,parent=body)=>{
    const el=document.createElement(tag);el.id=id;parent.append(el);return el
 }
 const logo='<svg width="26" height="26" viewBox="0 0 32 32" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true"><circle cx="16" cy="16" r="3" fill="currentColor"/>'+[0,60,120].map(a=>'<ellipse cx="16" cy="16" rx="14" ry="6" transform="rotate('+a+' 16 16)"/>').join('')+'</svg>'
 const actions={hub:'Comenzi',space:'Spațiu',flow:'Flux',log:'Istoric'}
 const controls=Object.entries(actions).map(([k,v],i)=>'<button type="button" data-nx="'+k+'">'+icon([10,7,8,6][i])+v+'</button>').join('')
 const toggle=make('button','nxToggle',dock)
 toggle.title='Centru AI · Ctrl + Shift + K';toggle.setAttribute('aria-label','Centru AI')
 toggle.innerHTML=logo;toggle.dataset.nx='hub';dock.insertBefore(toggle,toggle.previousElementSibling)
 const panel=make('aside','nxPanel')
 panel.hidden=true;panel.setAttribute('aria-label','Centru AI')
 panel.innerHTML='<header>'+logo+' CENTRU AI<button data-nx="close" aria-label="Închide centrul">×</button></header><nav>'+controls+'</nav><div id="nxView"></div>'
 const view=$('#nxView'),grip=make('button','nxGrip'),aura=make('div','nxAura')
 grip.hidden=true;grip.title='Trage pentru redimensionare · Dublu clic pentru închidere'
 grip.setAttribute('aria-label','Reglează lățimea cu săgețile sau apasă Enter pentru a închide')
 const closePin=make('button','nxUnpin')
 closePin.hidden=true;closePin.dataset.nx='unpin'
 const monitor=make('div','nxMonitor',details)
 monitor.innerHTML='<span id="nxThermal"></span><button data-nx="flow">Flux</button><button data-nx="chat">Chat rapid</button><div hidden id="nxPlayer"><button>Redă</button><input type="range" min="0" step=".1" aria-label="Poziție redare"><time></time></div>'
 let current='dashboard',mode='',pinned=null,width=39,player,activity='',recording=false,events=[],steps=[],start=0
 const title=id=>tabs().find(t=>t.dataset.tabId===id)?.title||id
 const profiles={Programare:['testare','settings',36],Multimedia:['testare','modele',40],Cercetare:['documente','testare',44]}
 function action(label,fn,parent=view){
    const button=document.createElement('button')
    button.textContent=label;button.onclick=fn;parent.append(button);return button
 }
 function record(text,id){
    events.unshift({text,id,time:new Date().toLocaleTimeString('ro-RO')})
    events.length=Math.min(80,events.length)
    if(mode==='log')draw()
 }
 function phase(text,reset=false){
    if(reset||!start){start=performance.now();steps=[]}
    if(steps.at(-1)?.text===text)return
    steps.push({text,time:((performance.now()-start)/1000).toFixed(2)+' s'})
    if(mode==='flow')draw()
 }
 function resize(value){
    width=Math.min(56,Math.max(30,value))
    root.style.setProperty('--nxWidth',width+'vw')
 }
 function unpin(){
    pinned?.el.classList.remove('nxPinned')
    if(pinned?.folded&&root.classList.contains('compact'))$('#mast button')?.click()
    pinned=null;body.classList.remove('nxSplit');grip.hidden=closePin.hidden=true
 }
 function pin(target){
    if(innerWidth<1050)return
    const el=$('#view-'+current)||all('#labNavigation .tabitem').find(t=>t.offsetWidth&&t.offsetHeight&&!t.classList.contains('nxPinned'))
    if(!el)return
    unpin();pinned={el,id:current,folded:innerWidth<1500&&!root.classList.contains('compact')}
    if(pinned.folded)$('#mast button')?.click()
    resize(width)
    el.classList.add('nxPinned');body.classList.add('nxSplit')
    closePin.textContent=title(current)+'  ×';grip.hidden=closePin.hidden=false
    close();goTo(target|| (current==='dashboard'?'testare':'dashboard'))
 }
 grip.onpointerdown=e=>{grip.setPointerCapture(e.pointerId)}
 grip.onpointermove=e=>{if(grip.hasPointerCapture(e.pointerId))resize(100-100*e.clientX/innerWidth)}
 grip.ondblclick=unpin
 grip.onkeydown=e=>{
    if(e.key==='Enter')unpin()
    if(e.key.startsWith('Arrow'))resize(width+(e.key==='ArrowLeft'?2:-2))
 }
 function layout(name){
    let [main,side,size]=profiles[name]
    try{const saved=JSON.parse(pref('workspace.'+name));if(saved)[main,side,size]=saved}catch{}
    if(![main,side].every(id=>tabs().some(t=>t.dataset.tabId===id)))return
    unpin();resize(size);goTo(side)
    whenReady(()=>current===side&&($('#view-'+side)||all('#labNavigation .tabitem').find(t=>t.offsetWidth&&t.offsetHeight)),()=>pin(main))
 }
 function hardware(){
    put('nxModel',data.model||'Fără model activ')
    for(const k of ['CPU','GPU','RAM','VRAM']){
       const value=data[k]
       put('nx'+k,value==null?'—':Math.round(value)+'%')
       const progress=$('#nxMeter'+k)
       if(progress)progress.value=value||0
    }
 }
 function serviceLabel(card){
    return (card.dataset.up==='1'?'Activ · ':'Configurare · ')+(card.querySelector('.name')?.textContent||card.dataset.key)
 }
 function draw(){
    view.replaceChildren()
    for(const b of panel.querySelectorAll('nav button'))b.setAttribute('aria-pressed',String(b.dataset.nx===mode))
    if(mode==='hub'){
       view.innerHTML='<small>MODEL ACTIV</small><strong id="nxModel"></strong><section><button data-nx="chat">Chat rapid</button><button data-nx="galaxy">Galaxy</button></section><div id="nxMeters">'+['CPU','GPU','RAM','VRAM'].map(k=>'<div>'+k+'<b id="nx'+k+'"></b><progress id="nxMeter'+k+'" max="100"></progress></div>').join('')+'</div><small>FAVORITE · CTRL + K</small>'
       hardware()
       const links=make('section','nxLinks',view)
       for(const id of favorites.size?favorites:['testare','modele','settings'])action(title(id),()=>{close();goTo(id)},links)
       view.insertAdjacentHTML('beforeend','<small>SERVICII LOCALE</small>')
       action('Panou servere →',()=>{close();goTo('servere')})
       for(const card of all('.dock[data-key]')){
          const key=card.dataset.key
          action(serviceLabel(card),()=>{close();all('.dock[data-key]').find(c=>c.dataset.key===key)?.click()}).dataset.service=key
       }
    }else if(mode==='space'){
       view.innerHTML='<small>SPAȚIU DE LUCRU</small><p>Trage de bara dintre secțiuni pentru a regla lățimea. Poți muta și redimensiona centrul AI și chatul rapid.</p>'
       if(innerWidth<1050){view.append('Două secțiuni necesită o fereastră de cel puțin 1050 px.');return}
       if(pinned)action('Închide panoul din dreapta',()=>{unpin();draw()})
       else action('Fixează în dreapta · '+title(current),()=>pin())
       for(const name in profiles){
          const row=document.createElement('section');view.append(row)
          action(name,()=>layout(name),row)
          if(pinned)action('Salvează aici',e=>{save('workspace.'+name,JSON.stringify([current,pinned.id,width]));e.target.textContent='Salvat'},row)
          if(pref('workspace.'+name))action('Reset',()=>{localStorage.removeItem('lab.workspace.'+name);draw()},row)
       }
    }else{
       const log=mode==='log',rows=log?events:steps
       view.innerHTML=log?'<small>CRONOLOGIE · SESIUNE</small>':'<small>ULTIMUL FLUX · TIMP DE LA START</small>'
       if(!rows.length)view.append(log?'Nicio activitate înregistrată.':'Pornește înregistrarea sau trimite o întrebare pentru a vedea etapele.')
       for(const r of rows){
          const item=document.createElement(r.id?'button':'div')
          item.className='nxEvent';item.textContent=r.text
          const t=document.createElement('time');t.textContent=r.time;item.prepend(t);view.append(item)
          if(r.id)item.onclick=()=>{close();goTo(r.id)}
       }
       if(rows.length)action('Șterge',()=>{rows.length=0;draw()})
    }
 }
 function close(){
    if(panel.contains(document.activeElement))toggle.focus({preventScroll:true})
    panel.hidden=true;mode=''
 }
 function command(key){
    expandIsland(false)
    if(key in actions){
       const opening=panel.hidden
       mode=key;panel.hidden=false;draw()
       if(opening){
          if(panel.style.left)move(panel,panel.offsetLeft,panel.offsetTop)
          panel.querySelector('[aria-pressed=true]').focus({preventScroll:true})
       }
       return
    }
    if(key==='unpin'){unpin();if(mode==='space')draw();return}
    close()
    if(key==='chat'||key==='closeChat'){
       body.classList.toggle('nxMini',key==='chat')
       if(key==='chat'){
          const chat=$('#nxChat')
          if(chat?.style.left)move(chat,chat.offsetLeft,chat.offsetTop)
          $('#nxChat textarea')?.focus({preventScroll:true})
       }
    }
    if(key==='galaxy'){
       goTo('modele')
       whenReady(()=>current==='modele'&&$('#library .nxGalaxySwitch'),b=>{
          if(b.getAttribute('aria-pressed')!=='true')b.click()
          requestAnimationFrame(()=>requestAnimationFrame(()=>{
             if(current==='modele')($('#library .nxSpace')||b).scrollIntoView({block:'center',behavior:'instant'})
          }))
       })
    }
 }
 document.addEventListener('keydown',e=>{
    if(document.querySelector('dialog[open]'))return
    if(e.key==='Escape'){
       if(!panel.hidden){close();e.stopImmediatePropagation();return}
       if($('#nxChat [aria-expanded=true]'))return
       if(body.classList.contains('nxMini')){
          body.classList.remove('nxMini');toggle.focus({preventScroll:true})
          e.stopImmediatePropagation();return
       }
       $('#boot')?.remove()
    }
    if(e.ctrlKey&&e.shiftKey&&e.key.toLowerCase()==='k'){e.preventDefault();e.stopImmediatePropagation();command('hub')}
 },true)
 let drag
 document.addEventListener('pointerdown',e=>{
    const bar=e.target.closest('#nxPanel header,.nxChatTop')
    if(!bar||e.target.closest('button'))return
    const el=bar.closest('#nxPanel,#nxChat'),r=el.getBoundingClientRect()
    drag={el,x:e.clientX-r.left,y:e.clientY-r.top};bar.setPointerCapture(e.pointerId)
 })
 document.addEventListener('lostpointercapture',()=>drag=null)
 function move(el,x,y){
    const left=Math.max(0,Math.min(root.clientWidth-el.offsetWidth,x))
    const top=Math.max(0,Math.min(innerHeight-el.offsetHeight,y))
    Object.assign(el.style,{right:'auto',bottom:'auto',left:left+'px',top:top+'px'})
 }
 window.addEventListener('resize',()=>{
    if(innerWidth<1050&&pinned)unpin()
    for(const el of [panel,$('#nxChat')])if(el?.style.left&&el.offsetWidth)move(el,el.offsetLeft,el.offsetTop)
    if(mode==='space')draw()
 })
 let raf=0
 document.addEventListener('pointermove',e=>{
    if(drag){move(drag.el,e.clientX-drag.x,e.clientY-drag.y);return}
    if(e.pointerType==='touch'||raf||root.dataset.effects!=='on'||!['teste','testare'].some(k=>current===k||pinned?.id===k))return
    raf=requestAnimationFrame(()=>{
       raf=0
       for(const el of all('#studio .portrait,#pairLab .portrait')){
          const r=el.getBoundingClientRect()
          if(!r.width)continue
          el.style.setProperty('--gx',Math.tanh((e.clientX-r.left-r.width/2)/260)*5+'px')
          el.style.setProperty('--gy',Math.tanh((e.clientY-r.top-r.height/2)/240)*4+'px')
       }
    })
 },{passive:true})
 function voice(level){$('#studio .portrait')?.style.setProperty('--level',Number(level).toFixed(2))}
 function adapt(){
    const next=data.temp>=85?'hot':recording||player&&!player.paused?'voice':
       current==='teste'&&$('#benchPane:not(.paneOff)')?'bench':current==='testare'&&$('#dialog pre')?'code':
       current==='antrenare'?'training':activity
    if(aura.dataset.scene!==next)aura.dataset.scene=next
 }
 document.addEventListener('lab:voice',e=>{
    if(recording!==!!e.detail){
       recording=!!e.detail;adapt()
       phase(recording?'Microfon':'Captură oprită',recording)
       if(!recording)record('Captură oprită','testare')
    }
    voice(e.detail?Math.max(...e.detail.bands)/255:0)
 })
 const playerBox=$('#nxPlayer'),seek=playerBox.querySelector('input')
 function updatePlayer(){
    if(!player)return
    playerBox.hidden=!player.isConnected
    playerBox.firstChild.textContent=player.paused?'Redă':'Pauză'
    seek.disabled=!Number.isFinite(player.duration)
    seek.max=seek.disabled?0:player.duration;seek.value=player.currentTime
    playerBox.lastChild.textContent=Math.floor(player.currentTime)+' s'
 }
 playerBox.firstChild.onclick=()=>player.paused?player.play().catch(updatePlayer):player.pause()
 seek.oninput=()=>player.currentTime=+seek.value
 for(const event of ['play','pause','timeupdate','ended','emptied'])document.addEventListener(event,e=>{
    if(!(e.target instanceof HTMLMediaElement))return
    if(event==='play')player=e.target
    if(player!==e.target)return
    if(event==='emptied'){player=null;playerBox.hidden=true;adapt();return}
    updatePlayer()
    if(event!=='timeupdate')adapt()
 },true)
 function beginPrompt(){
    phase('Mesaj',!['Transcriere','Captură oprită'].includes(steps.at(-1)?.text))
 }
 document.addEventListener('keydown',e=>{
    if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing&&e.target.closest('#composer textarea'))beginPrompt()
 },true)
 const jobs={nxRunMedia:'Multimedia',nxRunImage:'Imagine',nxBenchRun:'Benchmark',nxDocAdd:'Indexare',nxSend:'Chat rapid'}
 document.addEventListener('click',e=>{
    const button=e.target.closest('button')
    if(!button)return
    if(button.dataset.nx&&button.closest('#nxBar,#nxPanel,#quickDock,#nxMonitor,.nxChatTop,#nxUnpin'))command(button.dataset.nx)
    if(button.matches('#composer button[aria-label="Submit"]'))beginPrompt()
    if(button.id==='nxSend'&&!$('#nxChat textarea')?.value.trim())return
    if(button.id==='nxQuickLoad'&&$('#nxChat input')?.value)command('closeChat')
    if(jobs[button.id]){
       phase(jobs[button.id],!(button.id==='nxRunMedia'&&steps.at(-1)?.text==='Captură oprită'))
       activity=button.id==='nxRunImage'?'image':button.id==='nxBenchRun'?'bench':''
       adapt()
    }
 },true)
 const watched=new WeakSet()
 function watch(){
    for(const id of ['replyStats','nxMediaStats','nxBenchStats','nxDocStats','nxImageStats','nxReplies']){
       const el=document.getElementById(id)
       if(!el)continue
       if(watched.has(el))continue
       watched.add(el)
       let before=el.textContent
       new MutationObserver(()=>{
          const text=el.textContent.trim()
          if(before===text&&el.id!=="nxReplies")return
          before=text
          if(!text)return
          if(el.id==='replyStats'){
             if(/Pregătesc|Continui răspunsul/.test(text))phase('Model',!['Mesaj','Transcriere','Captură oprită'].includes(steps.at(-1)?.text))
             else if(/tokeni|^\d+[.]\d+s$/.test(text)){
                phase('Răspuns');record('Răspuns în chat','testare');adapt()
             }else if(text.includes('…'))phase('Generare')
             else phase('Verifică mesajul din chat')
          }else if(el.id==='nxReplies'){
             el.scrollTop=el.scrollHeight
             if(el.querySelector('.nx-assistant:last-child')?.textContent==='Generez…')phase('Chat rapid',true)
             else if(el.querySelector('[data-finished]')){phase('Răspuns rapid');record('Chat rapid','testare')}
             else phase('Generare')
          }else{
             const [label,id]=({nxMediaStats:[$('#nxTranscript textarea')?.value?'Transcriere':'Multimedia','testare'],
                nxBenchStats:['Benchmark','benchmark'],nxDocStats:['Documente','documente'],nxImageStats:['Imagine','testare']})[el.id]
             phase(label);record(label+' · actualizare',id);activity='';adapt()
          }
       }).observe(el,{childList:true,subtree:true,characterData:true})
    }
 }
 document.addEventListener('lab:pane',adapt)
 function route(id){
    current=id
    if(id===pinned?.id)unpin()
    if(mode==='space')draw()
    activity=''
    requestAnimationFrame(()=>requestAnimationFrame(()=>{
       if(current!==id)return
       adapt()
       if(['testare','documente','teste'].includes(id))watch()
    }))
 }
 function sample(d){
    if($('#flight')&&!$('#nxBar')){
       const bar=make('div','nxBar',$('#flight'))
       bar.parentNode.prepend(bar)
       bar.innerHTML='<b>'+logo+' NEURAL</b>'+controls+'<button type="button" data-nx="galaxy">'+logo+' Galaxy</button>'
    }
    if(mode==='hub'){
       hardware()
       for(const btn of all('#nxView [data-service]')){
          const card=all('.dock[data-key]').find(c=>c.dataset.key===btn.dataset.service)
          if(card)btn.textContent=serviceLabel(card)
       }
    }
    const model=d.model||''
    if(root.dataset.activeModel!==model){
       root.dataset.activeModel=model
       document.dispatchEvent(new CustomEvent('lab:model'))
    }
    const heading=$('.nxChatTop b')
    const caption='Chat rapid · '+(d.model||'Fără model activ')
    if(heading&&heading.textContent!==caption)heading.textContent=caption
    put('nxThermal',d.temp==null?'GPU —':(d.temp>=85?'Temperatură ridicată · ':'GPU ')+d.temp+' °C'+(d.watts?' · '+d.watts+' W':''))
    if(player&&!player.isConnected){player=null;playerBox.hidden=true}
    if(player&&!player.paused&&!recordingNow&&!d.busy&&!d.activities?.length)put('liveCaption',player.tagName==='VIDEO'?'Redare video':'Redare audio')
    adapt();watch()
 }
 function boot(){
    const el=make('div','boot')
    el.innerHTML=logo+'HF LAB<small></small><div class="bootScan"></div><button>Omite</button>'
    el.lastChild.onclick=()=>el.remove()
    const since=performance.now()
    function check(){
       if(!el.isConnected)return
       const elapsed=performance.now()-since
       const ready=!!$('#flight')&&!!old
       el.querySelector('small').textContent=!$('#flight')?'Interfață':!old?'Conectare telemetrie':themes.includes(root.dataset.lab)?root.dataset.lab+' · conectat':'Conectat'
       const scan=el.querySelector('.bootScan')
       if(ready)scan.textContent=['CPU','GPU','RAM','VRAM'].map(k=>k+' '+(data[k]==null?'—':data[k]+'%')).join('  ·  ')
       if(elapsed>2200||ready&&elapsed>1450)el.remove()
       else setTimeout(check,90)
    }
    check()
 }
 return {sample,boot,route,voice,record,unpin}
})()
