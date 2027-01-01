// Comenzi globale. Preferințele rămân în browser, istoricul în această filă.
const tabs=()=>[...document.querySelectorAll('#sections [role=tablist] [data-tab-id]')]
const dock=document.createElement('div')
dock.id='quickDock'
dock.innerHTML=`<button title="Comenzi rapide · Ctrl + K" aria-label="Comenzi rapide" aria-haspopup="dialog"><svg viewBox="0 0 24 24"><path d="M8 8H5a3 3 0 1 1 3-3v14a3 3 0 1 1-3-3h14a3 3 0 1 1-3 3V5a3 3 0 1 1 3 3z"/></svg></button><button title="Notificări" aria-label="Notificări" aria-haspopup="dialog"><svg viewBox="0 0 24 24"><path d="M5 10a7 7 0 0 1 14 0v4l2 3H3l2-3zM10 20q2 3 4 0"/></svg></button>`
const palette=document.createElement('dialog')
palette.id='quickPalette'
palette.setAttribute('aria-label','Comenzi rapide și notificări')
palette.innerHTML=`<header><strong>HF LAB</strong><button title="Închide" aria-label="Închide">Esc</button></header><input type="search" aria-label="Caută comenzi" placeholder="Caută o secțiune sau o comandă…" autocomplete="off"><div class="quickRows"></div>`
document.body.append(dock,palette)
const searchBox=palette.querySelector('input'),quickRows=palette.querySelector('.quickRows')
// secțiunile mutate în alt tab: id vechi → [tab, panou, nume]
const places={cont:['settings','accountPane','Cont'],sistem:['settings','systemPane','Sistem'],themes:['settings','lookPane','Aspect'],
    servere:['interfete',null,'Servere'],compara:['teste','comparePane','Compară modele'],benchmark:['teste','benchPane','Benchmark']}
const favorites=new Set((pref('pins')||'').split(',').filter(Boolean).map(id=>places[id]?.[0]||id))
function whenReady(find,action,tries=40){ // conținutul unui tab apare abia după prima deschidere
    const found=find()
    if(found)action(found)
    else if(tries)setTimeout(()=>whenReady(find,action,tries-1),75)
}
window.hfPane=id=>whenReady(()=>{const b=$('[data-pane='+id+']');return b?.onclick&&b.offsetParent&&b},b=>b.click())
window.hfScroll=selector=>whenReady(()=>{const el=$(selector);return el?.offsetParent&&el},el=>el.scrollIntoView({block:'start'}))
let journal=[],previousJobs=null,previousModel,previousTab,showAlerts=false
const fold=s=>s.normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase()
function goTo(id){
    if(document.body.classList.contains('cinema'))cinema(false)
    const [target,pane]=places[id]||[id]
    tabs().find(t=>t.dataset.tabId===target)?.click();window.scrollTo(0,0)
    if(pane)window.hfPane(pane)
}
function notice(text,id){
    nx.record(text,id)
    journal.unshift({text,id,stamp:new Date().toLocaleTimeString('ro-RO')})
    journal.length=Math.min(40,journal.length)
    if(palette.open&&showAlerts)drawCommands()
    else dock.lastChild.classList.add('unread')
}
function notifyJobs(sample){
    const jobs=new Map((sample.activities||[]).map(([id,title])=>[id,title]))
    if(previousJobs){
        for(const [id,title] of jobs)if(!previousJobs.has(id))notice(title+' · pornire',id)
        for(const [id,title] of previousJobs)if(!jobs.has(id))notice(title+' · activitate încheiată',id)
        if(previousModel!==sample.model)notice(sample.model?'Model încărcat · '+sample.model:'Model eliberat','testare')
    }
    previousJobs=jobs;previousModel=sample.model
    for(const tab of tabs())tab.classList.toggle('hasTask',jobs.has(tab.dataset.tabId))
    for(const card of document.querySelectorAll('.unit[data-repo]')){
        const task=sample.activities?.find(j=>j[0]==='cauta'&&j[2]===card.dataset.repo)
        let progress=card.querySelector('progress')
        if(!task){progress?.remove();continue}
        if(!progress){
            progress=document.createElement('progress')
            progress.max=100;progress.setAttribute('aria-label','Progres descărcare')
            card.querySelector('.commands').before(progress)
        }
        if(task[3]!=null)progress.value=task[3]
        else progress.removeAttribute('value')
    }
}
function togglePreference(name){
    const checkbox=$('#options [data-pref='+name+']')
    if(checkbox){checkbox.click();return}
    const enabled=pref(name)!=='1'
    save(name,enabled?'1':'0')
    if(name==='eco')root.classList.toggle('eco',enabled)
}
function drawCommands(){
    quickRows.replaceChildren()
    const heading=text=>{const el=document.createElement('small');el.textContent=text;quickRows.append(el)}
    function row(name,action,id){
        if(!fold(name).includes(fold(searchBox.value.trim())))return
        const line=document.createElement('div'),button=document.createElement('button')
        button.textContent=name;button.onclick=()=>{palette.close();action()}
        line.append(button)
        if(id){
            const star=document.createElement('button')
            star.innerHTML='<svg viewBox="0 0 24 24"><path d="m12 2 3 6 7 1-5 5 1 7-6-3-6 3 1-7-5-5 7-1z"/></svg>'
            star.setAttribute('aria-pressed',String(favorites.has(id)))
            star.title=(favorites.has(id)?'Scoate din favorite':'Adaugă la favorite')+' · '+name
            star.onclick=()=>{
                if(favorites.has(id))favorites.delete(id);else favorites.add(id)
                save('pins',[...favorites].join(','))
                drawCommands();searchBox.focus()
            }
            line.append(star)
        }
        quickRows.append(line)
    }
    if(showAlerts){
        heading(journal.length?'Activitate în această filă':'Nu ai notificări noi')
        for(const j of journal)row(j.stamp+' · '+j.text,()=>goTo(j.id))
        if(journal.length)row('Golește istoricul notificărilor',()=>{journal=[]})
        return
    }
    const addTab=t=>row(t.title||t.textContent.trim(),()=>goTo(t.dataset.tabId),t.dataset.tabId)
    if(favorites.size&&!searchBox.value){
        heading('Favorite')
        tabs().filter(t=>favorites.has(t.dataset.tabId)).forEach(addTab)
    }
    heading('Acțiuni')
    row(document.body.classList.contains('focusLab')?'Ieși din Focus':'Mod Focus',()=>document.body.classList.toggle('focusLab'))
    row('Chat AI · Mod Cinema',()=>{goTo('testare');cinema(true)})
    row('Centru de notificări',()=>openPalette(true))
    row('Efecte sonore · '+(pref('sound')==='1'?'oprește':'pornește'),()=>togglePreference('sound'))
    row('Mod Performance · '+(root.classList.contains('eco')?'oprește':'pornește'),()=>togglePreference('eco'))
    heading('Secțiuni')
    tabs().filter(t=>searchBox.value||!favorites.has(t.dataset.tabId)).forEach(addTab)
    if(searchBox.value)for(const [id,[,,name]] of Object.entries(places))row(name,()=>goTo(id))
    if(!quickRows.querySelector('button'))heading('Niciun rezultat')
}
function openPalette(alerts=false){
    expandIsland(false)
    showAlerts=alerts
    if(alerts)dock.lastChild.classList.remove('unread')
    palette.querySelector('strong').textContent=alerts?'NOTIFICĂRI':'COMENZI RAPIDE'
    searchBox.hidden=alerts;searchBox.value=''
    drawCommands()
    if(!palette.open)palette.showModal()
    if(!alerts)searchBox.focus()
}
dock.firstChild.onclick=()=>openPalette()
dock.lastChild.onclick=()=>openPalette(true)
palette.querySelector('header button').onclick=()=>palette.close()
palette.onclick=e=>{if(e.target===palette)palette.close()}
searchBox.oninput=drawCommands
palette.onkeydown=e=>{
    const choices=[...quickRows.querySelectorAll('div > button:first-child')]
    if(e.key==='Enter'&&e.target===searchBox){e.preventDefault();choices[0]?.click()}
    if(['ArrowDown','ArrowUp'].includes(e.key)&&choices.length){
        e.preventDefault()
        const i=choices.indexOf(document.activeElement)
        choices[e.key==='ArrowDown'?(i+1)%choices.length:i<=0?choices.length-1:i-1].focus()
    }
}
const exitCinema=document.createElement('button')
exitCinema.id='exitCinema';exitCinema.textContent='Ieși din Cinema'
exitCinema.onclick=()=>cinema(false)
document.body.append(exitCinema)
function cinema(on){
    if(on)nx.unpin()
    document.body.classList.toggle('cinema',on)
    const button=$('#cinemaToggle')
    if(button){button.textContent=on?'Ieși din Cinema · Esc':'Cinema';button.setAttribute('aria-pressed',String(on))}
}
document.addEventListener('keydown',e=>{
    if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'&&!document.querySelector('dialog[open]:not(#quickPalette)')){
        e.preventDefault();openPalette()
    }else if(e.key==='Escape'&&!document.querySelector('dialog[open]')){
        if(document.body.classList.contains('cinema'))cinema(false)
        else document.body.classList.remove('focusLab')
    }
})
let watchedNodes
const monitorCards=new MutationObserver(records=>{
    if(records.some(r=>[...r.addedNodes].some(n=>n.nodeType===1&&
        (n.matches('.nodeGrid,.nodeCard,.nodeDetails')||n.querySelector('.nodeDetails')))))updateServers()
})
const samples=new Map(),expanded=new Set(),pending=new Map()
document.addEventListener('click',e=>{
    const summary=e.target.closest('.nodeDetails summary')
    if(summary){
        const id=summary.closest('.nodeCard').dataset.service
        if(summary.parentElement.open)expanded.delete(id);else expanded.add(id)
    }
    const op=e.target.closest('.nodeActions button:enabled')?.dataset.op
    if(op==='start'||op==='stop'){
        const card=e.target.closest('.nodeCard')
        pending.set(card.dataset.service,{op,time:Date.now()})
        card.dataset.motion=op
    }
},true)
function updateServers(){
    for(const card of document.querySelectorAll('#nodes .nodeCard')){
        const {service:id,measured,ms,status}=card.dataset
        const task=pending.get(id)
        if(task){
            if(Date.now()-task.time>15000||((task.op==='start')===(status==='up'))){
                pending.delete(id);delete card.dataset.motion
            }else card.dataset.motion=task.op
        }
        if(card.dataset.plotted)continue
        card.dataset.plotted='1'
        const history=samples.get(id)||[]
        if(history.at(-1)?.stamp!==measured){
            if(history.length&&history.at(-1).state!==status)notice(card.querySelector('h3').textContent+' · '+card.querySelector('.nodeState').textContent,'servere')
            history.push({stamp:measured,ms:ms===''?null:Number(ms),state:status})
            if(history.length>24)history.shift()
            samples.set(id,history)
        }
        const detail=card.querySelector('details')
        if(!detail)continue
        if(expanded.has(id))detail.open=true
        const peak=Math.max(1,...history.map(s=>s.ms||0))
        const trace=card.querySelector('.trace')
        for(const sample of history){
            const bar=document.createElement('i')
            bar.style.height=sample.ms==null?'2px':Math.max(8,100*sample.ms/peak)+'%'
            bar.title=sample.ms==null?'Offline':sample.ms+' ms'
            trace.append(bar)
        }
        const previous=history.at(-2)?.ms
        card.style.setProperty('--rate',status==='up'?(previous!=null&&ms>previous?'2s':'4s'):'12s')
    }
}
const confirmBox=document.createElement('dialog')
confirmBox.id='confirmLab'
confirmBox.innerHTML='<strong></strong><p>Această acțiune nu poate fi anulată.</p><div><button>Anulează</button><button>Șterge</button></div>'
document.body.append(confirmBox)
let approval=null
document.addEventListener('click',e=>{
    const button=e.target.closest('#clearBench,#clearScores,#deleteRepoButton,#deleteTraining')
    if(!button||button===approval)return
    const target=button.id==='deleteRepoButton'?$('#deleteRepo textarea, #deleteRepo input'):
        button.id==='deleteTraining'?$('#trainingJob input'):null
    const name=target?.value.trim()
    if(target&&!name)return
    e.preventDefault();e.stopImmediatePropagation()
    confirmBox.querySelector('strong').textContent={
        clearBench:'Ștergi istoricul benchmark?',
        clearScores:'Ștergi scorurile de calitate?',
        deleteRepoButton:'Ștergi modelul local „'+name+'”?',
        deleteTraining:'Ștergi antrenarea „'+name+'”?'
    }[button.id]
    const [cancel,accept]=confirmBox.querySelectorAll('button')
    cancel.onclick=()=>confirmBox.close()
    accept.onclick=()=>{
        confirmBox.close()
        if(!button.isConnected||(target&&(!target.isConnected||target.value.trim()!==name)))return
        approval=button
        try{button.click()}finally{approval=null}
    }
    confirmBox.showModal()
    cancel.focus()
},true)
let blobUrls=[],audioCtx,signalFrame
function clearPreview(){
    cancelAnimationFrame(signalFrame)
    for(const url of blobUrls)URL.revokeObjectURL(url)
    blobUrls=[]
    $('#mediaTray')?.remove()
    $('#studio')?.removeAttribute('data-listen')
    document.querySelectorAll('#studio .aiSignal i').forEach(b=>b.style.removeProperty('height'))
}
function listen(player){
    if(!window.AudioContext||root.matches('.eco')||matchMedia('(prefers-reduced-motion:reduce)').matches)return
    audioCtx??=new AudioContext()
    audioCtx.resume()
    if(!player.meter){
        player.meter=audioCtx.createAnalyser()
        player.meter.fftSize=128
        audioCtx.createMediaElementSource(player).connect(player.meter).connect(audioCtx.destination)
    }
    const bins=new Uint8Array(64),bars=[...document.querySelectorAll('#studio .aiSignal i')]
    function signal(){
        if(player.paused||!player.isConnected||root.matches('.eco')){
            nx.voice(0)
            $('#studio')?.removeAttribute('data-listen')
            bars.forEach(b=>b.style.removeProperty('height'))
            return
        }
        $('#studio').dataset.listen='true'
        player.meter.getByteFrequencyData(bins)
        nx.voice(bins[3]/255)
        bars.forEach((b,i)=>b.style.height=(3+bins[i*3]/12)+'px')
        signalFrame=requestAnimationFrame(signal)
    }
    cancelAnimationFrame(signalFrame);signal()
}
function previewFiles(files){
    clearPreview()
    const tray=document.createElement('div')
    tray.id='mediaTray'
    tray.dataset.started=String(performance.now())
    for(const file of files){
        const type=file.type.split('/')[0]
        if(!['image','audio','video'].includes(type))continue
        const media=document.createElement(type==='image'?'img':type)
        const url=URL.createObjectURL(file)
        blobUrls.push(url)
        media.src=url;media.controls=true;media.preload='metadata';media.title=file.name
        if(type==='image')media.alt=file.name
        else media.onplay=()=>{
            tray.querySelectorAll('video,audio').forEach(p=>{if(p!==media)p.pause()})
            listen(media)
        }
        tray.append(media)
    }
    if(tray.children.length)$('#composer')?.before(tray)
}
document.addEventListener('change',e=>{
    if(e.target.matches('#composer input[type=file]')&&e.target.files.length)previewFiles(e.target.files)
},true)
document.addEventListener('dragover',e=>{
    if(e.dataTransfer?.types.includes('Files'))$('#composer')?.classList.toggle('dragReady',!!e.target.closest('#composer'))
})
document.addEventListener('dragleave',e=>{
    if(!e.relatedTarget?.closest?.('#composer'))$('#composer')?.classList.remove('dragReady')
})
document.addEventListener('drop',e=>{
    $('#composer')?.classList.remove('dragReady')
    if(e.target.closest('#composer')&&e.dataTransfer?.files.length)previewFiles(e.dataTransfer.files)
},true)
document.addEventListener('click',e=>{
    if(e.target.closest('#composer button[aria-label*="Remove"],#composer button[aria-label="Submit"]'))clearPreview()
    if(e.target.closest('#cinemaToggle'))cinema(!document.body.classList.contains('cinema'))
},true)
document.addEventListener('pointermove',e=>{
    const card=e.target.closest('article.unit')
    if(!card||e.pointerType==='touch'||root.matches('.eco')||matchMedia('(prefers-reduced-motion:reduce)').matches)return
    const box=card.getBoundingClientRect()
    card.style.setProperty('--tiltX',(0.5-(e.clientY-box.top)/box.height)*5+'deg')
    card.style.setProperty('--tiltY',((e.clientX-box.left)/box.width-.5)*6+'deg')
},{passive:true})
// React to keyboard and pointer navigation before the next telemetry poll.
const navSelection=new MutationObserver(changes=>{
    const change=changes.find(({target})=>target.matches('#sections [role=tab][data-tab-id][aria-selected=true]'))
    if(change)refreshExperience(change.target)
})
const reducedNav=matchMedia('(prefers-reduced-motion: reduce)')
// Measure the rail only when its geometry changes, never during a page switch.
const railOffsets=new WeakMap()
const railSize=new ResizeObserver(()=>{
    for(const tab of tabs())railOffsets.set(tab,tab.offsetTop)
})
whenReady(()=>$('#labNavigation [role=tablist]'),rail=>{
    navSelection.observe(rail,{attributes:true,subtree:true,attributeFilter:['aria-selected']})
    railSize.observe(rail)
    for(const tab of tabs())railSize.observe(tab)
})
function refreshExperience(selected){
    const active=selected||$('#sections [role=tab][aria-selected=true]')
    if(active!==previousTab){
        if(active){
            const view=document.getElementById('view-'+active.dataset.tabId)
            const last=previousTab&&document.getElementById('view-'+previousTab.dataset.tabId)
            if(last&&last!==view)last.classList.remove('viewActive')
            if(view){
                view.classList.add('viewActive')
                view.setAttribute('role','tabpanel')
                view.setAttribute('aria-label',active.title||active.textContent.trim())
                active.setAttribute('aria-controls',view.id)
                if(view.id==='view-settings'&&$('#systemPane:not(.paneOff)'))requestAnimationFrame(renderSystem)
            }
        }
        const heading=$('#mast b')
        if(active&&heading)heading.textContent=active.title||active.textContent.trim()
        if(previousTab&&active&&root.dataset.effects==='on'&&!reducedNav.matches&&!root.classList.contains('eco')){
            if(heading){
                heading.animate([{opacity:.82,transform:'translateY(3px)',color:'var(--a)'},{opacity:1,transform:'none'}],{duration:100,easing:'ease-out'})
            }
            const dy=railOffsets.get(previousTab)-railOffsets.get(active)
            if(Number.isFinite(dy))active.animate(
                [{transform:'translateY('+dy+'px)',opacity:.3},{transform:'translateY(0)',opacity:1}],
                {duration:120,easing:'ease-out',pseudoElement:'::before'})
        }
        previousTab=active
        if(active)nx.route(active.dataset.tabId)
        if(active?.dataset.tabId!=='testare'&&document.body.classList.contains('cinema')){
            cinema(false)
        }
        if(active?.dataset.tabId!=='testare'){
            document.getElementById('mediaTray')?.querySelectorAll('audio,video').forEach(p=>p.pause())
        }
    }
    // Keep telemetry, chat exports and server history outside the first paint.
    if(selected){
        if(['interfete','testare'].includes(selected.dataset.tabId)){
            requestAnimationFrame(()=>requestAnimationFrame(()=>{
                if(previousTab===selected)refreshExperience()
            }))
        }
        return
    }
    for(const tab of tabs())tab.classList.toggle('pinnedTab',favorites.has(tab.dataset.tabId))
    if(active?.dataset.tabId==='interfete'){
        const nodes=$('#nodes')
        if(nodes&&watchedNodes!==nodes){
            monitorCards.disconnect()
            monitorCards.observe(nodes,{subtree:true,childList:true})
            watchedNodes=nodes
        }
        updateServers()
    }
    const mobile=innerWidth<=760
    if(mobile&&dock.parentElement!==details)details.append(dock)
    if(!mobile&&dock.parentElement!==document.body)document.body.append(dock)
    if(document.body.classList.contains('cinema')){
        if($('#cinemaToggle')?.offsetWidth&&$('#cinemaToggle').getAttribute('aria-pressed')!=='true')cinema(true)
        else if(!$('#cinemaToggle')?.offsetWidth)$('#cinemaToggle')?.setAttribute('aria-pressed','false')
    }
    if(active?.dataset.tabId==='testare'){
        const studio=$('#studio')
        if(studio){
            const status=$('#replyStats')?.textContent.trim()||''
            studio.dataset.expression=studio.dataset.listen?'listen':$('.voiceCapture[data-recording=true]')?'listen':/gândește|pregătesc/i.test(status)?'think':studio.dataset.stream==='true'?'speak':'idle'
        }
        const tray=$('#mediaTray')
        if(tray){
            if($('#composer [aria-label*="Remove"]'))tray.dataset.attached='true'
            else if(tray.dataset.attached||performance.now()-Number(tray.dataset.started)>30000)clearPreview()
        }
        for(const pre of document.querySelectorAll('#dialog pre:not([data-export])')){
            if(!pre.querySelector('code'))continue
            pre.dataset.export='1'
            const tools=document.createElement('div')
            tools.className='codeTools'
            const copy=document.createElement('button'),download=document.createElement('button')
            copy.textContent='Copiază';download.textContent='Descarcă'
            copy.onclick=async()=>{
                try{await navigator.clipboard.writeText(pre.innerText);copy.textContent='Copiat'}catch{copy.textContent='Selectează codul'}
                setTimeout(()=>copy.textContent='Copiază',1400)
            }
            download.onclick=()=>{
                const link=document.createElement('a')
                link.href=URL.createObjectURL(new Blob([pre.innerText],{type:'text/plain'}))
                link.download='hf-lab-code.txt';link.click()
                setTimeout(()=>URL.revokeObjectURL(link.href),1000)
            }
            tools.append(copy,download);pre.before(tools)
        }
    }
}
document.addEventListener('pointerover',e=>{
    const button=e.target.closest('button:not([title])')
    if(!button)return
    const label=button.getAttribute('aria-label')||button.innerText.trim()
    if(label&&label.length<90)button.title=label
})

// Opt-in local diagnostics. The second frame follows the first painted selection.
if(new URLSearchParams(location.search).has('navTiming')){
    document.addEventListener('click',event=>{
        const target=event.target.closest('#sections [data-tab-id]')
        if(!target||target.getAttribute('aria-selected')==='true')return
        delete target.dataset.paintMs
        const start=performance.now()
        requestAnimationFrame(()=>requestAnimationFrame(()=>{
            if(target.getAttribute('aria-selected')==='true'){
                target.dataset.paintMs=Math.round(performance.now()-start)
            }
        }))
    },true)
}
