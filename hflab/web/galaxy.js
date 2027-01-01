// Orthographic orbits, perspective projection and back-to-front planet rendering.
let galaxyMode=localStorage.getItem('lab.galaxy')==='1'
let endGalaxy=()=>{},chosenModel='',orbitAngle=.25,elevation=.63
function syncGalaxy(vault,cards){
    endGalaxy()
    const toggle=vault.querySelector('.nxGalaxySwitch')
    if(!toggle)return
    toggle.setAttribute('aria-pressed',String(galaxyMode))
    vault.classList.toggle('galaxyOpen',galaxyMode)
    if(!galaxyMode||!cards.length)return
    const box=document.createElement('section')
    box.className='nxSpace'
    box.innerHTML=`<div class="nxSky"><canvas aria-label="Galaxia modelelor. Folosește săgețile pentru selecție." tabindex="0"></canvas>
      <header><span>ORBITĂ LOCALĂ</span><button type="button" class="nxPause">Pauză</button></header>
      <footer>Trage pentru rotire · Selectează o planetă</footer></div>
      <div class="nxPlanet"><small></small><h3></h3><div class="nxSpec"></div><div class="nxOps"></div>
      <nav><button type="button" aria-label="Model precedent">‹</button><span></span><button type="button" aria-label="Model următor">›</button></nav>
      <div class="nxIndex"></div></div>`
    vault.querySelector('.units').before(box)
    const canvas=box.querySelector('canvas'),pen=canvas.getContext('2d'),html=document.documentElement
    const reduced=matchMedia('(prefers-reduced-motion: reduce)')
    const tau=Math.PI*2,pauser=box.querySelector('.nxPause')
    let running=true,visible=false,w=0,h=0,raf=0,previous=0,drag=null,projection=[],hover=-1
    let selected=Math.max(0,cards.findIndex(c=>c.dataset.model===chosenModel))
    const colors={vision:'#b895ff',image:'#fa89bf',audio:'#ffb96a',code:'#52ffc8',chat:'#56cdff',text:'#aabaff'}
    const planets=cards.map((card,i)=>{
        const kind=Object.keys(colors).find(k=>card.classList.contains(k))||'text'
        const name=card.dataset.name||card.querySelector('.unitTitle,h3')?.textContent||card.dataset.model
        const color=colors[kind],size=Math.max(0,Number(card.dataset.size)||0)
        const button=document.createElement('button')
        button.type='button';button.textContent=name;button.title=name
        button.style.setProperty('--planet',color)
        button.onclick=()=>choose(i)
        box.querySelector('.nxIndex').append(button)
        return {name,color,button,card,i,kind,size,active:card.querySelector('.availability')?.textContent.trim()==='Activ'}
    })
    const largest=Math.max(1,...planets.map(p=>p.size))
    function choose(i){
        selected=(i+cards.length)%cards.length
        const p=planets[selected]
        chosenModel=p.card.dataset.model
        box.style.setProperty('--planet',p.color)
        box.querySelector('small').textContent=[p.card.querySelector('.art span')?.textContent,p.card.querySelector('.availability')?.textContent].filter(Boolean).join(' · ')
        box.querySelector('h3').textContent=p.name
        box.querySelector('.nxSpec').textContent=Array.from(p.card.querySelectorAll('.specs span,.fit'),e=>e.textContent).join(' · ')
        box.querySelector('nav span').textContent=(selected+1)+' / '+cards.length
        planets.forEach(item=>item.button.setAttribute('aria-pressed',String(item===p)))
        const ops=box.querySelector('.nxOps')
        ops.replaceChildren()
        for(const source of p.card.querySelectorAll('button[data-op]:not([data-ask])')){
            const btn=source.cloneNode(true)
            btn.removeAttribute('data-op')
            btn.onclick=e=>{e.stopPropagation();source.click()}
            ops.append(btn)
        }
        draw()
    }
    const nav=box.querySelectorAll('nav button')
    nav[0].onclick=()=>choose(selected-1);nav[1].onclick=()=>choose(selected+1)
    const stars=Array.from({length:260},(_,i)=>[i*.618033%1,i*i*.317%1,.25+i%5*.18])
    const loops=Math.max(2,Math.min(5,Math.ceil(cards.length/4)))
    function ball(x,y,r,color,selected,ring){
        const halo=pen.createRadialGradient(x,y,0,x,y,r*2.7)
        halo.addColorStop(0,color);halo.addColorStop(1,color+'00')
        pen.globalAlpha=selected?.78:.32;pen.fillStyle=halo;pen.fillRect(x-3*r,y-3*r,r*6,r*6)
        pen.globalAlpha=1
        const g=pen.createRadialGradient(x-r*.43,y-r*.46,r*.05,x,y,r)
        g.addColorStop(0,'#ffffff');g.addColorStop(.26,color);g.addColorStop(.92,'#071021');g.addColorStop(1,color)
        pen.beginPath();pen.arc(x,y,r,0,tau);pen.fillStyle=g;pen.fill()
        if(ring||selected){
            pen.beginPath();pen.ellipse(x,y,r*1.54,r*.52,-.35,0,Math.PI)
            pen.strokeStyle=color;pen.lineWidth=1.6;pen.stroke()
        }
        if(selected){
            pen.beginPath();pen.arc(x,y,r+6,0,tau);pen.lineWidth=1;pen.strokeStyle='#ffffffaa';pen.stroke()
        }
    }
    function draw(){
        if(!w||!h)return
        pen.clearRect(0,0,w,h)
        for(const [x,y,v] of stars){pen.fillStyle='rgba(185,221,255,'+v+')';pen.fillRect(x*w,y*h,v*1.7,v*1.7)}
        const mid=w*.5,cy=h*.51,rad=Math.min(w*.415,h*.45/Math.max(.7,elevation))
        pen.save();pen.translate(mid,cy);pen.rotate(-.23)
        for(let l=0;l<loops;l++){
            const r=rad*(.37+.63*l/(loops-1))
            pen.strokeStyle='#87c9ff36';pen.lineWidth=1
            pen.beginPath();pen.ellipse(0,0,r,r*elevation,0,0,tau);pen.stroke()
        }
        pen.restore()
        projection=planets.map(p=>{
            const l=p.i%loops,r=rad*(.37+.63*l/(loops-1))
            const count=Math.ceil((planets.length-l)/loops)
            const a=l*1.36+orbitAngle*(1-l*.12)+tau*Math.floor(p.i/loops)/count
            const x=r*Math.cos(a),y=r*Math.sin(a)*elevation,z=Math.sin(a)*r/rad
            return {...p,x:mid+x*.9737+y*.228,y:cy+y*.9737-x*.228,z,r:(6+Math.cbrt(p.size/largest)*13)*Math.min(1,w/480)*(1+z*.22)}
        }).sort((p,q)=>p.z-q.z)
        const sun=pen.createRadialGradient(mid,cy,1,mid,cy,rad*.48)
        sun.addColorStop(0,'white');sun.addColorStop(.14,'#acecff');sun.addColorStop(.25,'#57baff88');sun.addColorStop(1,'#305aff00')
        pen.fillStyle=sun;pen.fillRect(mid-rad,cy-rad,2*rad,2*rad)
        for(const p of projection)ball(p.x,p.y,p.r,p.color,p.i===selected||p.i===hover,p.active||p.kind==='vision')
        const point=projection.find(p=>p.i===(hover<0?selected:hover))
        if(point){
            const name=point.name.length>26?point.name.slice(0,25)+'…':point.name
            pen.font='600 12px system-ui'
            const width=pen.measureText(name).width+18,left=Math.max(3,Math.min(w-width-3,point.x-width*.5)),top=Math.max(52,Math.min(h-58,point.y+point.r+11))
            pen.fillStyle='#061425ed';pen.fillRect(left,top,width,24)
            pen.fillStyle=point.color;pen.fillText(name,left+9,top+16)
        }
    }
    function loop(now){
        if(now-previous>40){
            if(!drag&&hover<0)orbitAngle+=Math.min(now-previous,80)*.00011
            previous=now;draw()
        }
        raf=requestAnimationFrame(loop)
    }
    function resume(){
        cancelAnimationFrame(raf)
        const enabled=!reduced.matches&&html.dataset.effects!=='off'&&!html.classList.contains('eco')
        pauser.hidden=!enabled
        pauser.textContent=running?'Pauză':'Reia'
        if(visible&&!document.hidden&&enabled&&running)raf=requestAnimationFrame(loop)
        else draw()
    }
    pauser.onclick=()=>{running=!running;resume()}
    const resize=new ResizeObserver(()=>{
        const scale=Math.min(devicePixelRatio,1.5)
        w=canvas.clientWidth;h=canvas.clientHeight
        canvas.width=w*scale;canvas.height=h*scale
        pen.setTransform(scale,0,0,scale,0,0);draw()
    })
    const view=new IntersectionObserver(([entry])=>{visible=entry.isIntersecting;resume()})
    const prefs=new MutationObserver(resume)
    prefs.observe(html,{attributes:true,attributeFilter:['data-effects']})
    resize.observe(canvas);view.observe(canvas)
    document.addEventListener('visibilitychange',resume)
    function hit(e){
        const bounds=canvas.getBoundingClientRect()
        return projection.slice().reverse().find(p=>Math.hypot(p.x-e.clientX+bounds.left,p.y-e.clientY+bounds.top)<p.r+7)?.i??-1
    }
    canvas.onpointerdown=e=>{canvas.setPointerCapture(e.pointerId);drag=[e.clientX,e.clientY,orbitAngle,elevation]}
    canvas.onpointermove=e=>{
        if(drag){
            orbitAngle=drag[2]+(e.clientX-drag[0])*.009
            elevation=Math.max(.31,Math.min(.86,drag[3]+(e.clientY-drag[1])*.003))
        }else hover=hit(e)
        draw()
    }
    canvas.onpointerup=e=>{
        if(drag&&Math.hypot(e.clientX-drag[0],e.clientY-drag[1])<5&&hit(e)>=0)choose(hit(e))
        drag=null;hover=-1
    }
    canvas.onpointercancel=canvas.onlostpointercapture=()=>{drag=null}
    canvas.onpointerleave=()=>{hover=-1;draw()}
    canvas.onkeydown=e=>{
        if(['ArrowRight','ArrowLeft'].includes(e.key)){e.preventDefault();choose(selected+(e.key==='ArrowRight'?1:-1))}
    }
    function updateActive(){
        for(const p of planets){
            if(!p.card.dataset.short||html.dataset.activeModel===undefined)continue
            p.active=html.dataset.activeModel===p.card.dataset.short
            const label=p.card.querySelector('.availability')
            if(label&&p.card.dataset.missing==='0')label.lastChild.textContent=p.active?'Activ':'Instalat'
        }
        choose(selected)
    }
    document.addEventListener('lab:model',updateActive)
    updateActive()
    endGalaxy=()=>{document.removeEventListener('lab:model',updateActive);cancelAnimationFrame(raf);view.disconnect();resize.disconnect();prefs.disconnect();document.removeEventListener('visibilitychange',resume);box.remove()}
}
