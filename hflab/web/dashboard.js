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
let pulseAt=-10
function home(){
    yaw=-spin;pitch=.18;aimX=aimY=driftX=driftY=0
    if(root.dataset.effects==='on')pulseAt=time
    render(time)
}
globe.onpointerdown=e=>{
    e.currentTarget.setPointerCapture(e.pointerId)
    drag={x:e.clientX,y:e.clientY,yaw,pitch}
}
globe.onpointermove=e=>{
    if(!drag||!e.currentTarget.hasPointerCapture(e.pointerId))return
    yaw=drag.yaw+(e.clientX-drag.x)*.012
    pitch=Math.max(-1.5,Math.min(1.5,drag.pitch+(e.clientY-drag.y)*.012))
    render(time)
}
globe.onpointerup=e=>{
    if(drag&&Math.hypot(e.clientX-drag.x,e.clientY-drag.y)<4&&!selectPlanet(e))home()
    drag=null
}
globe.onlostpointercapture=()=>{drag=null}
globe.onkeydown=e=>{
    if(scene==='universe'&&['Enter',' '].includes(e.key)){
        e.preventDefault();choosePlanet((chosen+1)%Math.max(1,catalog.length));return
    }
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
    stage.querySelector('.stageTitle strong').textContent=scene==='universe'&&catalog[chosen]||element.querySelector('#model').textContent
    element.querySelectorAll('.metrics article').forEach((card,i)=>{
        const pair=stageMeters[Math.floor(i/2)]
        if(pair.children[i%2]?.textContent===card.textContent)return
        const copy=card.cloneNode(true)
        copy.querySelector("canvas")?.remove()
        for(const attr of ["tabindex","role","title","aria-label","aria-haspopup"])copy.removeAttribute(attr)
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
launch.onclick=()=>openStage(false)
element.querySelector('.infinityLaunch').onclick=()=>openStage(true)
function openStage(infinity){
    if(stage.open)return
    stage.classList.toggle('infinity',infinity)
    stage.setAttribute('aria-label',infinity?'HF Lab · Infinity':'HF Lab · Cinematic')
    stage.querySelector('header>button').setAttribute('aria-label',infinity?'Închide Infinity':'Închide Cinematic')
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
// The same camera and timeline drive both the dashboard and the full-screen projection.
const scenes=[
    ['universe','Univers','M12 3a9 9 0 1 1-1 0M3 13C-6 28 31 4 20 9M12 9a3 3 0 1 1-.1 0'],
    ['reactor','Reactor','M12 2 21 7v10l-9 5-9-5V7zM12 7l4 2v6l-4 2-4-2V9z'],
    ['eclipse','Eclipsă','M3 14c2 4 19-2 18-5-.6-1.6-4-.7-5-.5M6 12a6 6 0 1 1 1 3.3'],
    ['flux','Vortex','M12 12C-1-8-1 32 12 12S25 32 12 12Z'],
    ['globe','Glob','M3 12h18M12 3a9 9 0 1 0 .01 0M12 3q-8 9 0 18 8-9 0-18']
]
let scene=localStorage.getItem('lab.projection')||'eclipse'
if(!scenes.some(([key])=>scene===key))scene='eclipse'
const reactor=canvas.parentElement
const pickers=[reactor,stage.querySelector('header')].map(host=>{
    const bar=document.createElement('div')
    bar.className='projectionModes'
    bar.setAttribute('role','group')
    bar.setAttribute('aria-label','Proiecție 3D')
    for(const [key,name,path] of scenes){
        const button=document.createElement('button')
        button.type='button';button.title=name;button.setAttribute('aria-label',name)
        button.dataset.scene=key
        button.innerHTML='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><path d="'+path+'"/></svg><span>'+name+'</span>'
        button.onclick=()=>{
            if(scene===key)return
            scene=key;localStorage.setItem('lab.projection',key)
            syncProjection();burst=time;home()
        }
        bar.append(button)
    }
    if(host===reactor)host.append(bar)
    else host.insertBefore(bar,host.lastElementChild)
    return bar
})
function syncProjection(){
    reactor.dataset.scene=scene
    stage.dataset.scene=scene
    const label=scenes.find(([key])=>scene===key)[1]+' 3D · Trage sau folosește săgețile pentru rotire. '+
        (scene==='universe'?'Clic pe o planetă sau Enter pentru modelul următor.':'Clic pentru recentrare.')
    globe.title=label+' · Impuls luminos cu efectele active'
    for(const bar of pickers)for(const button of bar.children)
        button.setAttribute('aria-pressed',String(button.dataset.scene===scene))
    for(const surface of [globe,screenCanvas])surface.setAttribute('aria-label',label)
}
screenCanvas.removeAttribute('aria-hidden')
screenCanvas.tabIndex=0;screenCanvas.setAttribute('role','button')
for(const k of ['onpointerdown','onpointermove','onpointerup','onlostpointercapture','onkeydown'])screenCanvas[k]=globe[k]
syncProjection()
let aimX=0,aimY=0,driftX=0,driftY=0,load=0,orbitTime=0
// COSMOS
const diskParticles=Array.from({length:900},(_,i)=>{
    const radius=.8+1.5*i/900
    return {radius,speed:.52/Math.pow(radius,1.5),offset:.085*Math.sin(i*37.19)*Math.cos(i*.36)}
})
for(const surface of [globe,screenCanvas]){
    surface.addEventListener('pointermove',e=>{
        if(e.pointerType==='touch'||drag||root.dataset.effects!=='on')return
        aimX=e.offsetX/Math.max(1,surface.clientWidth)-.5
        aimY=e.offsetY/Math.max(1,surface.clientHeight)-.5
    },{passive:true})
    surface.addEventListener('pointerleave',()=>{aimX=aimY=0})
}
// Low-resolution fractal dust is generated once and tinted by the theme at draw time.
let cloud,cloudTheme
function dust(){
    if(cloudTheme===mode)return cloud
    cloudTheme=mode
    cloud=document.createElement('canvas');cloud.width=432;cloud.height=216
    const c=cloud.getContext('2d')
    let seed=8147
    const rnd=()=>((seed=Math.imul(seed,1664525)+1013904223>>>0)/4294967296)
    const noise=document.createElement('canvas')
    for(let i=0;i<6;i++){
        noise.width=12<<i;noise.height=6<<i
        const src=noise.getContext('2d'),img=src.createImageData(noise.width,noise.height)
        for(let j=3;j<img.data.length;j+=4)img.data[j]=rnd()*255
        src.putImageData(img,0,0)
        c.globalAlpha=1/(i+1);c.drawImage(noise,0,0,432,216)
    }
    const img=c.getImageData(0,0,432,216)
    const rgb=spectrum[mode]||spectrum.JARVIS
    const tint=[1,3,5].map(i=>.72*parseInt(rgb[1].slice(i,i+2),16)+.28*parseInt(rgb[0].slice(i,i+2),16))
    for(let i=0;i<img.data.length;i+=4){
        const x=(i/4%432)/216-1,y=Math.floor(i/1728)/108-1
        const d=img.data[i+3]/255
        const band=y+.39*x+.14*Math.sin(6*x+d*4)+.48*(d-.75)
        img.data[i]=tint[0];img.data[i+1]=tint[1];img.data[i+2]=tint[2]
        img.data[i+3]=Math.max(0,d-.61)**2*1800*Math.exp(-band*band*4)*(1-x*x)*(1-y*y)
    }
    c.putImageData(img,0,0)
    return cloud
}
const spectrum={
    JARVIS:['#48eeff','#7866ff','#ff9970'],FRIDAY:['#fff28d','#ff4b32','#ffad54'],
    MATRIX:['#68ffbf','#007970','#dbff67'],ULTRON:['#ff5e65','#bd1759','#ffb772'],
    NEBULA:['#74c7ff','#b34aff','#ff87cd'],AURORA:['#48ffcb','#7885ff','#ff83ed']
}
function projection(ctx,t,r,busy,glow,dot){
    const [ice,deep,fire]=spectrum[mode]||spectrum.JARVIS
    const energy=busy?1:load
    const turn=yaw+spin+driftX*.6,tilt=pitch+driftY*.36
    const s=Math.sin,c=Math.cos
    function stroke(color,width,opacity){
        ctx.strokeStyle=color;ctx.lineWidth=width;ctx.globalAlpha=opacity;ctx.stroke()
    }
    function arc(radius,from,to,color,width,alpha){
        ctx.beginPath();ctx.arc(0,0,radius,from,to);stroke(color,width,alpha)
    }
    function spark(u,v,size,color){
        glow(u,v,size*6,color,.6)
        dot(u,v,size,'#ffffff',1)
        ctx.beginPath();ctx.moveTo(u-size*8,v);ctx.lineTo(u+size*8,v)
        ctx.moveTo(u,v-size*4);ctx.lineTo(u,v+size*4);stroke(color,.65/r,.92)
    }
    ctx.save()
    ctx.globalAlpha=.7
    ctx.drawImage(dust(),-3.45+driftX*.12,-1.7+driftY*.1,6.9,3.4)
    glow(.4,-.14,1.92,deep,.43)
    glow(-.72,.24,1.32,ice,.24)
    // Fragmented instrument ring with a live processor-load arc.
    ctx.save();ctx.rotate(-.8)
    for(let i=0;i<6;i++){
        const d=i*tau/6
        arc(1.05,d,d+.89,ice,.8/r,.32)
        arc(1.09,d+.1,d+.46,deep,2/r,.72)
    }
    arc(1.14,0,.001+energy*tau,ice,1.7/r,.82)
    for(let j=0;j<2;j++){
        ctx.beginPath()
        for(let i=j;i<144;i+=j?1:12){
            if(j&&i%12===0)continue
            const d=i*tau/144
            ctx.moveTo(c(d)*1.17,s(d)*1.17);ctx.lineTo(c(d)*(j?1.19:1.235),s(d)*(j?1.19:1.235))
        }
        stroke(ice,(j?.7:1.5)/r,j?.32:.84)
    }
    ctx.restore()
    if(scene==='eclipse'){
        ctx.rotate(-.26+.18*s(turn*.74)+tilt*.23)
        const inclination=.18+.17*s(tilt*1.65+.22*s(t*.42))
        // Split the inclined disk into two halves for correct occultation.
        function disk(front){
            const from=front?0:Math.PI
            for(let i=0;i<124;i++){
                const f=i/124,rad=.79+1.6*f*f
                const speed=.44/Math.pow(rad,1.5)
                const d=from+((turn+orbitTime*speed+i*2.39996)%Math.PI+Math.PI)%Math.PI
                const y=.035*s(i*47)+.014*c(i*5+t)
                const col=i%5===1?fire:i%3===0?deep:ice
                ctx.beginPath()
                ctx.ellipse(0,y,rad,rad*inclination,0,from,from+Math.PI)
                stroke(col,(i%8?.7:2)/r,(1-f)**2*.074)
                ctx.beginPath()
                ctx.ellipse(0,y,rad,rad*inclination,0,d,Math.min(d+.06+.48*(i%9)/9,from+Math.PI))
                stroke(i%7?col:'#ffffff',(i%5?.72:1.45)/r,.18+.48*(1-f))
            }
            // Keplerian differential rotation, sorted by hemisphere.
            ctx.fillStyle=ice
            for(let i=0;i<diskParticles.length;i++){
                const particle=diskParticles[i],rad=particle.radius
                const d=turn+orbitTime*particle.speed+i*2.39996
                if((s(d)>0)!==front)continue
                const u=rad*c(d),v=rad*inclination*s(d)+particle.offset
                const size=(i%19?1.12:2.1)/r
                ctx.globalAlpha=.26+.56*(1-i/diskParticles.length)
                ctx.fillStyle=i%4?ice:fire
                ctx.fillRect(u,v,size,size)
            }
        }
        disk(false)
        // The photon ring and its secondary image sit behind the near disk.
        glow(0,0,1.18,ice,.44)
        ctx.globalCompositeOperation='source-over'
        const shade=ctx.createRadialGradient(.1,.06,.12,0,0,.69)
        shade.addColorStop(0,'#01020b');shade.addColorStop(.83,'#030519');shade.addColorStop(1,deep)
        dot(0,0,.69,shade,1)
        ctx.globalCompositeOperation='lighter'
        for(let i=0;i<66;i++){
            const start=i*2.4+turn*.35
            const col=c(start+.66)<0?ice:fire
            arc(.68+i*.0022,start,start+.38+(i%6)*.24,col,(i%8?1:3)/r,.32*(1-i/70))
        }
        arc(.685,0,tau,'#ffffff',1.8/r,.92)
        arc(.624,0,tau,deep,.8/r,.68)
        arc(.715,Math.PI,1.93*Math.PI,ice,.036,.42)
        glow(-.62,-.3,.44,ice,.44);glow(.62,.27,.45,fire,.55)
        disk(true)
        for(const sign of [-1,1]){
            const u=sign*.74,v=inclination*.36
            const tint=sign<0?ice:fire
            glow(u,v,.29,tint,.58)
            // Grazing light stretches along the disk plane.
            ctx.save();ctx.translate(u,v);ctx.scale(1,.018)
            glow(0,0,.94,tint,.82)
            ctx.restore()
            spark(u,v,.023,sign<0?ice:fire)
        }
        const d=turn*2-t*.82
        spark(.69*c(d),.69*s(d),.017,ice)
    }else{
        // A trefoil with a twisting bundle of luminous field lines.
        const yawCos=c(turn),yawSin=s(turn),cp=c(tilt),sp=s(tilt)
        const count=r<104?108:168
        for(let k=0;k<36;k++){
            const offset=k*tau/36+t*.42
            ctx.beginPath()
            for(let i=0;i<=count;i++){
                const d=i*tau/count,twist=offset+d*5
                const radius=.68+.28*c(d*3)+.118*c(twist)
                const x=radius*c(2*d),y=radius*s(2*d),z=.42*s(3*d)+.118*s(twist)
                const depth=z*yawCos-x*yawSin
                const scale=1/(1-(depth*cp+y*sp)*.24)
                const u=(x*yawCos+z*yawSin)*scale,v=(y*cp-depth*sp)*scale
                ctx.lineTo(u,v)
                if(i===(k*17+Math.floor(t*(busy?56:23)))%count&&k%3===0){
                    ctx.fillStyle='#fff';ctx.globalAlpha=.9;ctx.fillRect(u-.009,v-.009,.018,.018)
                }
            }
            const color=k%4===0?fire:k<18?ice:deep
            stroke(color,(k%6?1:2.15)/r,(k%6?.34:.65)*Math.min(1,r/155))
            if(!(k%6))stroke(color,.064,.052)
        }
        glow(0,0,.47,ice,.58);glow(0,0,.145,'#ffffff',.9)
    }
    const age=t-burst
    if(root.dataset.effects==='on'&&age<1.2)arc(.25+age*1.48,0,tau,ice,.018,.68*(1-age/1.2))
    ctx.restore()
}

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
// Short perspective trails on recentering. Project into the same camera
// as the core without adding another animation loop.
function impulse(ctx,age,r){
    if(age<0||age>=1.12||root.dataset.effects!=='on')return
    const f=age/1.12
    ctx.save()
    ctx.rotate(.11*f)
    for(let layer=0;layer<3;layer++){
        ctx.beginPath()
        for(let i=layer;i<stars.length;i+=3){
            const [angle,depth,speed]=stars[i]
            const radius=.56+(.17+depth*.46)/(1.11-f*(.85+.22*speed))
            const length=(.012+f*.23)*radius
            const u=Math.cos(angle*tau),v=Math.sin(angle*tau)
            ctx.moveTo(radius*u,radius*v)
            ctx.lineTo((radius+length)*u,(radius+length)*v)
        }
        ctx.lineWidth=(.6+layer*.4)/r
        ctx.strokeStyle=[b,a,'#ffffff'][layer]
        ctx.globalAlpha=Math.sin(f*Math.PI)**2*.86
        ctx.stroke()
    }
    ctx.restore()
}
function render(t){
    const wide=stage.open
    drawCore(t,wide?screenPen:ctx,wide?screenCanvas.clientWidth:w,wide?screenCanvas.clientHeight:h,wide)
}
function drawCore(t,ctx,w,h,wide){
    if(!w||!h)return
    const small=wide?innerWidth<=760:w<620
    const r=wide?Math.min(w*(small?.31:.21),h*.29):small?Math.min(w*.26,79):Math.min(w*.154,(h-135)*.374)
    const x=w*((wide||small)?.5:.694),y=wide?h*.44:small?222:(h-135)*.5+12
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
    atmosphere(ctx,w,h,t,x,y,r)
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
    if(wide&&stage.classList.contains('infinity'))orbitMeters(ctx,r,t)
    if(scene==='universe'||scene==='reactor'){
        if(scene==='universe')universe(ctx,r,t,glow,dot)
        else quantum(ctx,r,t,glow,dot)
        impulse(ctx,t-pulseAt,r)
        ctx.restore()
        return
    }
    if(scene!=='globe'){
        projection(ctx,t,r,busy,glow,dot)
        impulse(ctx,t-pulseAt,r)
        ctx.restore()
        return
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
    impulse(ctx,t-pulseAt,r)
    ctx.restore()
}
function animate(now){
    if(!stage.open&&!visible)return
    if(now-last>42){
        const dt=Math.min(.09,(now-last)/1000)
        if(!drag)spin+=dt*.15
        orbitTime+=dt*(1+.58*(root.classList.contains('busy')?1:load))
        driftX+=(aimX-driftX)*.12;driftY+=(aimY-driftY)*.12
        if(Math.floor(time)!==Math.floor(time+dt)){
            load=energy()
        }
        time+=dt;render(time);last=now
    }
    frame=requestAnimationFrame(animate)
}
function update(){
    cancelAnimationFrame(frame)
    const locked=reduce.matches||root.classList.contains('eco'), on=active&&!locked
    const effects=on?'on':'off'
    if(root.dataset.effects!==effects)root.dataset.effects=effects
    if(!on)pulseAt=-10
    toggle.disabled=locked
    toggle.setAttribute('aria-pressed',String(on))
    toggle.title=locked?'Animații reduse în setări':on?'Oprește animațiile nucleului':'Pornește animațiile nucleului'
    if(document.hidden||(!visible&&!stage.open))return
    w=canvas.clientWidth;h=canvas.clientHeight
    reactor.classList.toggle('tight',w<620)
    h=canvas.clientHeight
    const scale=Math.min(devicePixelRatio,1.5)
    if(stage.open){
        const sw=screenCanvas.clientWidth,sh=screenCanvas.clientHeight
        const quality=Math.min(scale,Math.sqrt(3200000/Math.max(1,sw*sh)))
        if(screenCanvas.width!==Math.floor(sw*quality))screenCanvas.width=sw*quality
        if(screenCanvas.height!==Math.floor(sh*quality))screenCanvas.height=sh*quality
        screenPen.setTransform(quality,0,0,quality,0,0)
    }
    if(!w||!h)return
    if(canvas.width!==Math.floor(w*scale))canvas.width=w*scale
    if(canvas.height!==Math.floor(h*scale))canvas.height=h*scale
    ctx.setTransform(scale,0,0,scale,0,0)
    const style=getComputedStyle(root)
    a=style.getPropertyValue('--a').trim();b=style.getPropertyValue('--b').trim()
    mode=root.dataset.lab||'JARVIS'
    element.querySelector('#flightTheme').textContent=mode
    const small=w<620,diameter=small?Math.min(w*.52,158):Math.min(w*.308,(h-135)*.748)
    Object.assign(globe.style,{left:small?'50%':'69.4%',top:(small?222:(h-135)*.5+12)+'px',width:diameter+'px',height:diameter+'px'})
    render(time)
    if(on)frame=requestAnimationFrame(animate)
}
element.querySelector('#freeModel').onclick=event=>{event.currentTarget.dataset.busy='1';event.currentTarget.disabled=true;event.currentTarget.textContent='Golesc memoria…';trigger('freemodel')}
toggle.onclick=()=>{active=!active;localStorage.setItem('lab.effects',active?'1':'0');update()}
const viewport=new IntersectionObserver(([entry])=>{
    visible=entry.isIntersecting
    if(!stage.open)update()
})
viewport.observe(canvas)
const size=new ResizeObserver(update)
size.observe(canvas)
size.observe(screenCanvas)
const theme=new MutationObserver(update)
theme.observe(root,{attributes:true,attributeFilter:['class','data-lab']})
document.addEventListener('visibilitychange',update)
reduce.addEventListener('change',update)
return ()=>{element.querySelector('#flight')?.removeEventListener('lab:sample',receive);document.removeEventListener("visibilitychange",update);clearInterval(stageTimer);stage.onclose=null;stage.remove();document.removeEventListener("fullscreenchange",screenChange);cancelAnimationFrame(frame);viewport.disconnect();size.disconnect();theme.disconnect();reduce.removeEventListener('change',update)}
