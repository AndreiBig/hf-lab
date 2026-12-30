const canvas = element.querySelector('canvas'), ctx = canvas.getContext('2d')
const toggle = element.querySelector('.flightTop button')
const root = document.documentElement, reduce = matchMedia('(prefers-reduced-motion: reduce)')
const tau = Math.PI * 2
let active = localStorage.getItem('lab.effects') !== '0', visible = false
let frame, last = 0, w, h, a, b
const stars = Array.from({length:220},()=>[Math.random(),Math.random(),Math.random()])
const globe=element.querySelector('.spinGlobe')
let yaw=0,pitch=.18,drag=null,spin=0,time=0,mode
const nodes=Array.from({length:380},(_,i)=>{
    const y=1-2*(i+.5)/380,rad=Math.sqrt(1-y*y),angle=i*2.39996323
    return {x:Math.cos(angle)*rad,y,z:Math.sin(angle)*rad,u:0,v:0,d:0}
})
const edges=[]
nodes.forEach((p,i)=>{
    for(let j=0;j<i;j++){
        const q=nodes[j]
        if((p.x-q.x)**2+(p.y-q.y)**2+(p.z-q.z)**2<.049)edges.push([p,q])
    }
})
const home=()=>{yaw=-spin;pitch=.18;render(time)}
globe.onpointerdown=e=>{
    globe.setPointerCapture(e.pointerId)
    drag={x:e.clientX,y:e.clientY,yaw,pitch}
}
globe.onpointermove=e=>{
    if(!drag||!globe.hasPointerCapture(e.pointerId))return
    yaw=drag.yaw+(e.clientX-drag.x)*.012
    pitch=Math.max(-1.5,Math.min(1.5,drag.pitch+(e.clientY-drag.y)*.012))
    render(time)
}
globe.onpointerup=e=>{
    if(drag&&Math.hypot(e.clientX-drag.x,e.clientY-drag.y)<4)home()
    drag=null
}
globe.onlostpointercapture=()=>{drag=null}
globe.onkeydown=e=>{
    if(!['ArrowLeft','ArrowRight','ArrowUp','ArrowDown','Home','Enter',' '].includes(e.key))return
    e.preventDefault()
    if(!e.key.startsWith('Arrow'))return home()
    yaw+=e.key==='ArrowLeft'?-.22:e.key==='ArrowRight'?.22:0
    pitch+=e.key==='ArrowUp'?-.22:e.key==='ArrowDown'?.22:0
    render(time)
}
let wasBusy=false, burst=-2, previousModel=''
const stage=document.createElement('dialog')
stage.id='labStage'
stage.setAttribute('aria-label','HF Lab · Cinematic')
stage.innerHTML=`<header><strong>HF LAB <em> / </em><span></span></strong>
    <button type="button" aria-label="Închide Cinematic">Ieșire · Esc</button></header>
    <section><canvas aria-hidden="true"></canvas>
    <div class="stageMeters"></div><div class="stageMeters"></div>
    <div class="stageTitle"><small></small><strong></strong></div></section>
    <footer></footer>`
document.body.append(stage)
const screenCanvas=stage.querySelector('canvas'), screenPen=screenCanvas.getContext('2d')
const stageMeters=stage.querySelectorAll('.stageMeters')
let stageTimer, nativeStage=false
function refreshStage(){
    stage.querySelector('header span').textContent=root.dataset.lab||'JARVIS'
    stage.querySelector('small').textContent=element.querySelector('#phase').textContent
    stage.querySelector('.stageTitle strong').textContent=element.querySelector('#model').textContent
    element.querySelectorAll('.metrics article').forEach((card,i)=>{
        const pair=stageMeters[Math.floor(i/2)]
        if(pair.children[i%2]?.textContent===card.textContent)return
        const copy=card.cloneNode(true)
        copy.querySelector('svg:not(.silicon)')?.remove()
        if(pair.children[i%2])pair.children[i%2].replaceWith(copy)
        else pair.append(copy)
    })
    const tray=stage.querySelector('footer')
    const docks=[...document.querySelectorAll('.services .dock')]
    const key=docks.map(d=>d.textContent+d.dataset.up).join()
    if(tray.dataset.key!==key){
        tray.dataset.key=key
        tray.replaceChildren(...docks.map(d=>{
            const item=document.createElement('div')
            item.style.setProperty('--beam',d.style.getPropertyValue('--beam'))
            item.dataset.up=d.dataset.up
            item.append(d.querySelector('.hologram').cloneNode(true),d.querySelector('.name').cloneNode(true))
            item.title=d.querySelector('.state').textContent
            return item
        }))
    }
}
const launch=element.querySelector('.openStage')
launch.onclick=()=>{
    if(stage.open)return
    stage.showModal()
    refreshStage()
    stageTimer=setInterval(refreshStage,1000)
    update()
    if(!document.fullscreenElement&&root.requestFullscreen){
        root.requestFullscreen().then(()=>{
            if(!stage.open&&document.fullscreenElement===root)document.exitFullscreen().catch(()=>{})
        }).catch(()=>{})
    }
}
stage.querySelector('button').onclick=()=>stage.close()
function screenChange(){
    if(stage.open&&document.fullscreenElement===root)nativeStage=true
    else if(nativeStage&&stage.open)stage.close()
}
document.addEventListener('fullscreenchange',screenChange)
stage.onclose=()=>{
    clearInterval(stageTimer)
    const owned=nativeStage;nativeStage=false
    if(owned&&document.fullscreenElement===root)document.exitFullscreen().catch(()=>{})
    update()
}
function render(t){
    const wide=stage.open
    drawCore(t,wide?screenPen:ctx,wide?screenCanvas.clientWidth:w,wide?screenCanvas.clientHeight:h,wide)
}
function drawCore(t,ctx,w,h,wide){
    if(!w||!h)return
    const small=innerWidth<=760,r=wide?Math.min(w*(small?.31:.21),h*.29):small?Math.min(w*.26,79):Math.min(w*.175,(h-76)*.388)
    const x=w*((wide||small)?.5:.694),y=wide?h*.44:small?215:(h-76)*.5
    const busy=root.classList.contains('busy'), power=busy?1.6:1
    const model=element.querySelector('#model').textContent
    if((wasBusy&&!busy)||(previousModel&&model!==previousModel))burst=t
    previousModel=model
    wasBusy=busy
    ctx.clearRect(0,0,w,h)
    ctx.save()
    ctx.globalCompositeOperation='lighter'
    function glow(u,v,size,color,alpha){
        const g=ctx.createRadialGradient(u,v,0,u,v,size)
        g.addColorStop(0,color);g.addColorStop(1,color+'00')
        ctx.globalAlpha=alpha;ctx.fillStyle=g
        ctx.fillRect(u-size,v-size,2*size,2*size)
    }
    function dot(u,v,size,color,alpha){
        ctx.beginPath();ctx.arc(u,v,size,0,tau)
        ctx.globalAlpha=alpha;ctx.fillStyle=color;ctx.fill()
    }
    ctx.font='11px monospace'
    stars.forEach(([u,v,z],i)=>{
        if(mode==='MATRIX'){
            if(i%4)return
            ctx.fillStyle=a;ctx.globalAlpha=.12+z*.28
            ctx.fillText(i%8?'0':'1',w*u,(v+t*.055)%1*h)
        }else if(mode==='FRIDAY'){
            dot(w*u+Math.sin(t+v*40)*10,h*(1-(v+t*.065*z)%1),z*1.8,a,z*.7)
        }else{
            dot(u*w,v*h,z*(mode==='NEBULA'?1.8:1.1),a,(.16+.42*z)*(.8+.2*Math.sin(t+u*50)))
        }
    })
    ctx.translate(x,y)
    ctx.scale(r,r)
    glow(0,0,1.58,b,.52)
    if(mode==='AURORA'||mode==='NEBULA'){
        for(let i=0;i<50;i++){
            const angle=i*.13+t*.16
            const u=mode==='AURORA'?i*.096-2.4:Math.cos(angle)*1.25
            const v=mode==='AURORA'?.42*Math.sin(2*u+t*.48):Math.sin(angle)*.64-u*.32
            glow(u,v,.46,i<25?a:'#ce71ff',.055)
        }
    }
    const ca=Math.cos(yaw+spin),sa=Math.sin(yaw+spin),cp=Math.cos(pitch),sp=Math.sin(pitch)
    for(const p of nodes){
        const z=ca*p.z-sa*p.x
        p.d=z*cp+p.y*sp
        const scale=.98/(1-p.d*.19)
        p.u=(p.x*ca+p.z*sa)*scale
        p.v=(p.y*cp-z*sp)*scale
    }
    const scan=Math.sin(t*.92)
    for(let i=0;i<edges.length;i++){
        const [p,q]=edges[i],front=(p.d+q.d)*.5
        const hot=mode==='ULTRON'&&Math.abs(scan-p.v)<.1
        ctx.strokeStyle=hot?'#ffffff':front>0?a:b
        ctx.globalAlpha=hot?.78:.12+.32*Math.max(0,front)
        ctx.lineWidth=(front>0?1:.7)/r
        ctx.beginPath();ctx.moveTo(p.u,p.v);ctx.lineTo(q.u,q.v);ctx.stroke()
        if(i%23===0&&front>0){
            const f=(t*power*.58+i*.13)%1
            dot(p.u+(q.u-p.u)*f,p.v+(q.v-p.v)*f,.012,'#ffffff',.9)
        }
    }
    nodes.forEach((p,i)=>{
        const strength=.48+.44*p.d
        dot(p.u,p.v,(1+strength*1.3)/r,a,strength)
        if(i%11===0&&p.d>-.3){
            glow(p.u,p.v,.09,a,.57+.2*Math.sin(i+t*2))
            dot(p.u,p.v,.02,'#ffffff',.98)
        }
    })
    // A segmented equatorial dial and a pulse on model transitions.
    ctx.save()
    ctx.rotate(t*.09)
    ctx.strokeStyle=busy?'#fff':a
    for(let i=0;i<72;i++){
        ctx.rotate(tau/72)
        ctx.globalAlpha=i%6?.32:.85
        ctx.lineWidth=i%6?.006:.014
        ctx.beginPath();ctx.moveTo(1.09,0);ctx.lineTo(i%6?1.115:1.16,0);ctx.stroke()
    }
    const age=t-burst
    if(age<1.3){
        ctx.globalAlpha=.65*(1-age/1.3)
        ctx.lineWidth=.014
        ctx.beginPath();ctx.arc(0,0,.18+age,0,tau);ctx.stroke()
    }
    if(busy||age<1.3){
        for(let i=0;i<56;i++){
            const angle=i*2.4+t, dist=1.35*((i*.618+t*.7)%1)
            dot(Math.sin(angle)*dist,Math.cos(angle)*dist,.012,a,.9)
        }
    }
    ctx.restore()
    glow(0,0,.68,b,.44)
    glow(0,0,.32+.04*Math.sin(t*2),a,.62)
    glow(0,0,.114,'#ffffff',.95)
    ctx.lineWidth=.009
    for(let i=0;i<3;i++){
        const tilt=[-.35,.6,-1.13][i],phase=t*(.52+i*.21)*power+i*2
        ctx.save();ctx.rotate(tilt)
        const rx=1.38-i*.085,ry=.34+i*.19
        ctx.strokeStyle=i===1?b:a;ctx.globalAlpha=.48
        ctx.beginPath();ctx.ellipse(0,0,rx,ry,0,0,tau);ctx.stroke()
        for(let j=0;j<32;j++){
            const u=rx*Math.cos(phase-j*.018),v=ry*Math.sin(phase-j*.018)
            dot(u,v,.016*(1-j/34),a,.85-j*.026)
            if(!j){glow(u,v,.13,a,.9);dot(u,v,.024,'#ffffff',1)}
        }
        ctx.restore()
    }
    if(mode==='JARVIS'||mode==='ULTRON'){
        for(let i=0;i<100;i++){
            const start=i*tau/100+t*.07
            ctx.beginPath();ctx.arc(0,0,1.1,start,start+.012)
            ctx.strokeStyle=a;ctx.lineWidth=i%5?.016:.045;ctx.globalAlpha=.54;ctx.stroke()
        }
    }
    if(wide){
        ctx.lineWidth=.006
        for(let i=0;i<4;i++){
            const angle=(i<2?0:Math.PI)+(i%2?.37:-.37)
            ctx.save();ctx.rotate(angle)
            ctx.strokeStyle=a;ctx.globalAlpha=.48
            ctx.beginPath();ctx.moveTo(1.14,0);ctx.lineTo(1.51,0);ctx.stroke()
            dot(1.14+((t*.38+i*.25)%1)*.37,0,.017,a,.95)
            ctx.restore()
        }
    }
    ctx.restore()
}
function animate(now){
    if(now-last>42){
        const dt=Math.min(.09,(now-last)/1000)
        if(!drag)spin+=dt*.15
        time+=dt;render(time);last=now
    }
    frame=requestAnimationFrame(animate)
}
function update(){
    cancelAnimationFrame(frame)
    const locked=reduce.matches||root.classList.contains('eco'), on=active&&!locked
    root.dataset.effects=on?"on":"off"
    toggle.disabled=locked
    toggle.setAttribute('aria-pressed',String(on))
    toggle.title=locked?'Animații reduse în setări':on?'Oprește animațiile nucleului':'Pornește animațiile nucleului'
    if(document.hidden||(!visible&&!stage.open))return
    w=canvas.clientWidth;h=canvas.clientHeight
    const scale=Math.min(devicePixelRatio,1.5)
    if(stage.open){
        screenCanvas.width=screenCanvas.clientWidth*scale
        screenCanvas.height=screenCanvas.clientHeight*scale
        screenPen.setTransform(scale,0,0,scale,0,0)
    }
    canvas.width=w*scale;canvas.height=h*scale
    ctx.setTransform(scale,0,0,scale,0,0)
    const style=getComputedStyle(root)
    a=style.getPropertyValue('--a').trim();b=style.getPropertyValue('--b').trim()
    mode=root.dataset.lab||'JARVIS'
    element.querySelector('#flightTheme').textContent=mode
    const small=innerWidth<=760,diameter=small?Math.min(w*.52,158):Math.min(w*.35,(h-76)*.776)
    Object.assign(globe.style,{left:small?'50%':'69.4%',top:(small?215:(h-76)*.5)+'px',width:diameter+'px',height:diameter+'px'})
    render(time)
    if(on)frame=requestAnimationFrame(animate)
}
element.querySelector('#freeModel').onclick=event=>{event.currentTarget.dataset.busy='1';event.currentTarget.disabled=true;event.currentTarget.textContent='Golesc memoria…';trigger('freemodel')}
toggle.onclick=()=>{active=!active;localStorage.setItem('lab.effects',active?'1':'0');update()}
const viewport=new IntersectionObserver(([entry])=>{visible=entry.isIntersecting;update()})
viewport.observe(canvas)
const size=new ResizeObserver(update)
size.observe(canvas)
size.observe(screenCanvas)
const theme=new MutationObserver(update)
theme.observe(root,{attributes:true,attributeFilter:['class','data-lab']})
document.addEventListener('visibilitychange',update)
reduce.addEventListener('change',update)
return ()=>{document.removeEventListener("visibilitychange",update);clearInterval(stageTimer);stage.onclose=null;stage.remove();document.removeEventListener("fullscreenchange",screenChange);cancelAnimationFrame(frame);viewport.disconnect();size.disconnect();theme.disconnect();reduce.removeEventListener('change',update)}
