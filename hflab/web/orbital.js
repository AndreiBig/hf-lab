const orbital=(()=>{
 const trigger=document.createElement('button')
 trigger.type='button';trigger.id='orbitTrigger';trigger.title='Meniu radial · Alt + M'
 trigger.setAttribute('aria-label','Meniu radial');trigger.setAttribute('aria-haspopup','dialog')
 trigger.innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="3"/><circle cx="12" cy="12" r="9" stroke-dasharray="5 2"/><path d="M12 1v5m0 12v5M1 12h5m12 0h5"/></svg>'
 dock.insertBefore(trigger,dock.lastChild)
 const wheel=document.createElement('dialog')
 wheel.id='orbitWheel';wheel.setAttribute('aria-label','Navigare radială')
 const destinations=[
   ['dashboard','Dashboard',0],['testare','Chat AI',4],['modele','Modele',3],
   ['servere','Servere',7],['sistem','Sistem',9],['themes','Teme',10],
   ['benchmark','Benchmark',8],['documente','Documente',6]
 ]
 const items=destinations.map(([id,label,i],j)=>{
   const el=document.createElement('button'),u=j*Math.PI/4
   el.type='button';el.innerHTML=icon(i)+'<span>'+label+'</span>'
   el.style.left=50+36*Math.sin(u)+'%';el.style.top=50-36*Math.cos(u)+'%'
   el.onclick=()=>{
     wheel.close();goTo(id)
     if(id==='servere')whenReady(()=>$('#serverArea button.label-wrap'),button=>{
        if(button.getAttribute('aria-expanded')!=='true')button.click()
        button.scrollIntoView({block:'start'})
     })
   }
   wheel.append(el);return el
 })
 const hub=document.createElement('button')
 hub.type='button';hub.textContent='Închide';hub.setAttribute('aria-label','Închide meniul radial')
 hub.onclick=()=>wheel.close();wheel.append(hub);document.body.append(wheel)
 trigger.onclick=()=>{if(!wheel.open){wheel.showModal();items[0].focus()}}
 wheel.onkeydown=e=>{
    if(!['ArrowUp','ArrowDown','ArrowLeft','ArrowRight'].includes(e.key))return
    e.preventDefault()
    const step=['ArrowDown','ArrowRight'].includes(e.key)?1:-1
    items[(items.indexOf(e.target)+step+items.length)%items.length].focus()
 }
 wheel.onclick=e=>{if(e.target===wheel)wheel.close()}
 document.addEventListener('keydown',e=>{
    if(!e.altKey||e.code!=='KeyM'||e.repeat)return
    if(document.querySelector('dialog[open]')&&!wheel.open)return
    e.preventDefault();wheel.open?wheel.close():trigger.click()
 })
 // Only the visible route owns a live telemetry path.
 let host,flow,lastModel=''
 const resize=new ResizeObserver(()=>layout())
 function layout(){
    if(!flow||!host?.offsetWidth)return
    const panel=host.querySelector('.metrics'),model=host.querySelector('.flightModel')
    if(!panel?.children.length)return
    const rect=host.getBoundingClientRect(),m=model.getBoundingClientRect()
    const x=m.left-rect.left+m.width*.48,y=m.bottom-rect.top+2
    const bend=panel.getBoundingClientRect().top-rect.top-10
    const paths=[]
    for(const card of panel.children){
       const box=card.getBoundingClientRect(),u=box.left-rect.left+box.width/2,v=box.top-rect.top
       const route=v>bend+42
       const rail=u<rect.width/2?4:rect.width-4
       const d='M'+x+' '+y+' H6 V'+bend+(route?' H'+rail+' V'+(v-7):'')+' H'+u+' V'+v
       paths.push('<path d="'+d+'"/><path class="packet" pathLength="100" d="'+d+'"/>')
    }
    flow.innerHTML=paths.join('')
 }
 function sample(d){
    const flight=$('#flight')
    if(!flight)return
    if(host!==flight){
        resize.disconnect();host=flight
        flow=document.createElementNS('http://www.w3.org/2000/svg','svg')
        flow.id='energyPaths';flow.setAttribute('aria-hidden','true')
        host.append(flow);resize.observe(host);resize.observe(host.querySelector('.reactor'))
    }
    flight.dispatchEvent(new CustomEvent('lab:sample',{detail:d}))
    const active=d.busy||!!d.activities?.length||((d.model||d.held?.length)&&d.GPU>12)
    host.dataset.flow=active?'live':d.model||d.held?.length?'ready':'idle'
    const rate=Math.max(.65,2.1-Math.min(1.45,(d.GPU||0)/100+(d.speed||0)/140))
    host.style.setProperty('--flowTime',rate+'s')
    if(lastModel!==d.model){lastModel=d.model;requestAnimationFrame(layout)}
 }
 // Observe local media without rerouting its sound through an AudioContext.
 let frame=0,source,context,meter,playing
 function stop(){
   cancelAnimationFrame(frame)
   source?.disconnect();meter?.disconnect()
   source?.mediaStream.getTracks().forEach(track=>track.stop())
   if(context?.state==='running')context.suspend().catch(()=>{})
   source=meter=playing=null;nx.voice(0)
 }
 document.addEventListener('playing',e=>{
   const media=e.target
   if(!media.closest?.('#studio,#view-testare')||!media.captureStream||root.dataset.effects!=='on')return
   stop()
   try{
     const stream=media.captureStream()
     if(!stream.getAudioTracks().length)return
     context??=new AudioContext()
     context.resume().catch(()=>{})
     playing=media
     source=context.createMediaStreamSource(stream);meter=context.createAnalyser()
     meter.fftSize=512;source.connect(meter)
     const levels=new Float32Array(512)
     let last=0
     function step(now){
       if(!media.isConnected||media.paused||root.dataset.effects!=='on')return stop()
       if(now-last>48){
          last=now;meter.getFloatTimeDomainData(levels)
          let sum=0
          for(const s of levels)sum+=s*s
          nx.voice(Math.min(1,Math.sqrt(sum/512)*6))
       }
       frame=requestAnimationFrame(step)
     }
     frame=requestAnimationFrame(step)
   }catch{stop()}
 },true)
 for(const name of ['pause','ended','emptied'])document.addEventListener(name,e=>{if(e.target===playing)stop()},true)
 return {sample}
})()
