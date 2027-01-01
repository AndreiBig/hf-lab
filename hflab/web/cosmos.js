// The same world coordinates feed both the dashboard and the panoramic view.
const flight=element.querySelector('#flight')
let sample={},catalog=[],chosen=0,locations=[],center=[0,0,1],lastActive=''
const planetList=document.createElement('select')
planetList.className='planetList'
planetList.setAttribute('aria-label','Explorează modelele instalate')
reactor.querySelector('.flightTitle').append(planetList)
planetList.onchange=()=>choosePlanet(planetList.selectedIndex)
function choosePlanet(i){
    if(!catalog[i])return
    chosen=i;planetList.selectedIndex=i
    planetList.title=catalog[i]
    if(stage.open)refreshStage()
    pulseAt=time
    render(time)
}
function matchModel(names,value){
    const raw=value.replace(/^Ollama: /i,'')
    const exact=names.indexOf(raw)
    if(exact>=0)return exact
    const base=raw.split('/').pop().replace(/:/g,'-').toLowerCase()
    return base?names.findIndex(n=>n.toLowerCase().replace(/-(?:i?q[0-9]|f16|bf16)[a-z0-9_]*$/,'')===base):-1
}
function receive(event){
    sample=event.detail
    const names=sample.planets||[],name=catalog[chosen]
    if(names.length!==catalog.length||names.some((v,i)=>v!==catalog[i])){
        catalog=names
        planetList.replaceChildren(...(names.length?names:['Biblioteca este goală']).map((v,i)=>new Option(v,String(i))))
        planetList.disabled=!names.length
        chosen=Math.max(0,catalog.indexOf(name))
        planetList.selectedIndex=chosen
    }
    const index=[sample.model,...(sample.held||[])].filter(Boolean)
        .map(n=>matchModel(names,n)).find(i=>i>=0)
    const current=names[index]||''
    if(lastActive!==current){
        lastActive=current
        const i=catalog.indexOf(current)
        if(i>=0)chosen=planetList.selectedIndex=i
    }
    planetList.title=catalog[chosen]||''
    if(root.dataset.effects!=='on'&&(visible||stage.open))render(time)
}
flight.addEventListener('lab:sample',receive)
function energy(){
    const gpu=(sample.GPU??sample.CPU??0)/100
    return Math.min(1,gpu*.72+(sample.busy?.2:0)+Math.min(.2,(sample.speed||0)/350))
}
function selectPlanet(e){
    if(scene!=='universe'||!locations.length)return false
    const rect=(stage.open?screenCanvas:canvas).getBoundingClientRect()
    const [x,y,r]=center
    let best=.18,hit=-1
    for(const p of locations){
        const dist=Math.hypot((e.clientX-rect.left-x)/r-p.u,(e.clientY-rect.top-y)/r-p.v)
        if(dist<best){best=dist;hit=p.i}
    }
    if(hit<0)return false
    choosePlanet(hit);return true
}
function project(x,y,z,angle,tilt){
    const depth=z*Math.cos(angle)-x*Math.sin(angle)
    const d=depth*Math.cos(tilt)+y*Math.sin(tilt),k=1/(1-.15*d)
    return {u:(x*Math.cos(angle)+z*Math.sin(angle))*k,v:(y*Math.cos(tilt)-depth*Math.sin(tilt))*k,d,k}
}
function universe(c,r,t,glow,dot){
    const transform=c.getTransform()
    center=[transform.e*r/transform.a,transform.f*r/transform.d,r]
    const tilt=.49+pitch*.64,turn=yaw+spin*.32
    locations=[]
    c.save();c.lineWidth=.8/r
    for(let i=0;i<5;i++){
        const radius=.37+i*.171
        c.beginPath()
        for(let j=0;j<=96;j++){
            const angle=tau*j/96
            const p=project(radius*Math.cos(angle),.13*Math.sin(angle+i),radius*Math.sin(angle),turn,tilt)
            c.lineTo(p.u,p.v)
        }
        c.strokeStyle=i%2?b:a;c.globalAlpha=.4;c.stroke()
    }
    catalog.forEach((name,i)=>{
        const orbit=i%5,rad=.37+orbit*.171
        const phi=i*2.39996+orbitTime*.23/(rad+.42)
        const p=project(rad*Math.cos(phi),.13*Math.sin(phi+orbit),rad*Math.sin(phi),turn,tilt)
        locations.push({...p,i})
    })
    c.beginPath()
    for(const p of locations)c.lineTo(p.u,p.v)
    c.strokeStyle=a;c.globalAlpha=.25;c.setLineDash([2/r,5/r]);c.stroke();c.setLineDash([])
    locations.sort((p,q)=>p.d-q.d)
    const paint=p=>{
        const i=p.i,selected=i===chosen,live=catalog[i]===lastActive
        const color=live?'#ffd880':[a,'#ffa17b','#9396ff','#79ffd7','#f798e1'][i%5]
        const radius=(selected?.114:.048+i%4*.009)*p.k
        c.save();c.translate(p.u,p.v)
        glow(0,0,radius*2.6,color,selected?.85:.43)
        c.globalCompositeOperation='source-over'
        const g=c.createRadialGradient(-radius*.34,-radius*.42,0,0,0,radius)
        g.addColorStop(0,'#ffffff');g.addColorStop(.42,color);g.addColorStop(.88,'#101735');g.addColorStop(1,color)
        dot(0,0,radius,g,1)
        if(selected||i%4===0){
            c.beginPath();c.ellipse(0,0,radius*1.65,radius*.48,-.4,0,tau)
            c.lineWidth=1.1/r;c.strokeStyle=color;c.stroke()
        }
        if(selected){
            c.beginPath();c.arc(0,0,radius*1.95,t,t+4.9);c.strokeStyle='#fff';c.stroke()
        }
        c.restore()
    }
    locations.filter(p=>p.d<0).forEach(paint)
    glow(0,0,.61,a,.78);glow(0,0,.31,'#ffb34e',.95)
    dot(0,0,.119+.012*Math.sin(3*t),'#fffdf3',1)
    locations.filter(p=>p.d>=0).forEach(paint)
    c.restore()
}
function quantum(c,r,t,glow,dot){
    const intensity=energy(),phase=orbitTime*.56
    c.save()
    glow(0,0,.95,b,.6)
    // Segmented toroidal coils, projected at three independent inclinations.
    for(let layer=0;layer<3;layer++){
        const rad=.97-layer*.176,angle=yaw+.86*layer+phase*(layer%2?-.7:.55)
        const tilt=pitch+.63+layer*.34+.21*Math.sin(phase+layer)
        const at=(u,offset=0,y=0)=>project((rad+offset)*Math.cos(u),y,(rad+offset)*Math.sin(u),angle,tilt)
        for(let i=0;i<48;i++){
            const u=tau*i/48+phase*(layer%2?1:-1),p=at(u),end=u+.108
            const color=layer===1?'#ffb567':layer===2?'#e1faff':a
            const light=.5+.4*Math.sin(u*3+t*2+layer)
            c.beginPath()
            for(const q of [at(u,-.055),at(u,.043),at(end,.043),at(end,-.055)])c.lineTo(q.u,q.v)
            c.closePath();c.fillStyle=color;c.globalAlpha=(.36+p.d*.22)*light;c.fill()
            c.strokeStyle=color;c.globalAlpha=.48+p.d*.24;c.lineWidth=.85/r;c.stroke()
            const edge=at(u,.043,.06)
            c.beginPath();c.moveTo(p.u,p.v);c.lineTo(edge.u,edge.v)
            c.lineWidth=1.5/r;c.globalAlpha=light;c.stroke()
            if(i%12===0)glow(p.u,p.v,.17,color,.78)
        }
    }
    const beat=.27+.026*Math.sin(t*(3+intensity*6))+intensity*.058
    glow(0,0,beat*2.1,a,.67);glow(0,0,beat*1.34,'#ffffff',.42)
    for(let i=0;i<10;i++){
        c.beginPath()
        for(let j=0;j<=60;j++){
            const u=tau*j/60,rad=beat*(.75+.28*Math.sin(3*u+t*2+i*.65))
            c.lineTo(rad*Math.cos(u),rad*Math.sin(u))
        }
        c.strokeStyle=i%3?a:'#fff';c.globalAlpha=.6;c.lineWidth=.94/r;c.stroke()
    }
    dot(0,0,beat*.37,'#fff',1);c.restore()
}
function orbitMeters(c,r,t){
    c.save()
    c.font='600 '+Math.max(.085,11/r)+'px monospace'
    c.textAlign='center';c.textBaseline='middle'
    ;['CPU','GPU','VRAM','RAM'].forEach((key,i)=>{
        const start=i*tau/4+.14,v=sample[key],len=tau/4-.28
        for(const [portion,alpha] of [[1,.2],[(v||0)/100,.95]]){
            c.beginPath();c.arc(0,0,1.22,start,start+len*portion)
            c.strokeStyle=i%2?a:'#ddb3ff';c.globalAlpha=alpha;c.lineWidth=2/r;c.stroke()
        }
        const u=start+len*.5
        c.fillStyle='#f0faff';c.globalAlpha=1
        c.fillText(key+' '+(v==null?'—':v+'%'),1.47*Math.cos(u),1.47*Math.sin(u))
    })
    c.restore()
}
function atmosphere(c,w,h,t,x,y,r){
    c.save();c.translate(x,y);c.strokeStyle=a;c.lineWidth=1
    if(mode==='AURORA'||mode==='FRIDAY'){
        for(let j=0;j<20;j++){
            c.beginPath()
            for(let i=-42;i<=42;i++){
                const v=i*.055
                c.lineTo(v*r,r*(.27*Math.sin(v*3+t+j*.06)+.32*Math.cos(v+t*.4)+j*.026-.32))
            }
            c.globalAlpha=.045+.055*Math.sin(j*.16);c.strokeStyle=j<10?a:b;c.stroke()
        }
    }else if(mode==='ULTRON'){
        c.globalAlpha=.46
        for(let j=0;j<5;j++){
            c.rotate(tau/5);c.beginPath()
            for(let i=0;i<20;i++)c.lineTo(r*(.68+i*.044),r*(.09*Math.sin(i*42+Math.floor(t*5)+j)+.17*Math.cos(i*.28+t)))
            c.stroke()
        }
    }else if(mode==='NEBULA'){
        c.fillStyle='#ffcbfb'
        for(let i=0;i<220;i++){
            const v=i/220,u=9*v+t*.17+i%3*tau/3
            c.globalAlpha=.36+.24*Math.sin(i+t)
            c.fillRect(r*1.87*v*Math.cos(u),r*v*Math.sin(u)+9*Math.sin(i*34),1.6,1.6)
        }
    }else if(mode==='MATRIX'){
        c.font='10px monospace';c.fillStyle=a
        for(let j=-10;j<=10;j++)for(let i=0;i<8;i++){
            c.globalAlpha=.38-i*.044
            c.fillText((i+j)%2?'1':'0',r*j*.16,((j*j*43+42*t)%h)-y-i*12)
        }
    }else{
        for(let j=0;j<12;j++){
            c.rotate(tau/12);c.globalAlpha=.27
            c.beginPath();c.moveTo(r*1.02,0);c.lineTo(r*1.21,0);c.lineTo(r*1.32,12);c.lineTo(r*1.52,12);c.stroke()
            c.fillStyle=a;c.fillRect(r*(1.02+.19*(t%1)),0,3,2)
        }
    }
    c.restore()
}
