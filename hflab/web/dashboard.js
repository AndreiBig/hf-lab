const canvas = element.querySelector('canvas'), ctx = canvas.getContext('2d')
const toggle = element.querySelector('.flightTop button')
const root = document.documentElement, reduce = matchMedia('(prefers-reduced-motion: reduce)')
const tau = Math.PI * 2
let active = localStorage.getItem('lab.effects') !== '0', visible = false
let frame, last = 0, w, h, a, b
const stars = Array.from({length:220},()=>[Math.random(),Math.random(),Math.random()])
function render(t){
    const small = innerWidth<=760, r = small ? Math.min(w*.31,80) : Math.min(w*.175,(h-76)*.42)
    const x = w*(small?.5:.684), y = small?213:(h-76)*.5
    const power = root.classList.contains('busy')?1.35:1
    ctx.clearRect(0,0,w,h)
    ctx.save()
    ctx.globalCompositeOperation='lighter'
    ctx.fillStyle=a
    for(const [u,v,z] of stars){
        ctx.globalAlpha=(.15+.45*z)*(.8+.2*Math.sin(t+u*50))
        ctx.fillRect(u*w,v*h,1.6*z+.3,1.6*z+.3)
    }
    ctx.translate(x,y)
    ctx.scale(r,r)
    function glow(x,y,radius,color,strength){
        const g=ctx.createRadialGradient(x,y,0,x,y,radius)
        g.addColorStop(0,color);g.addColorStop(1,'transparent')
        ctx.globalAlpha=strength;ctx.fillStyle=g
        ctx.fillRect(x-radius,y-radius,2*radius,2*radius)
    }
    function arc(radius,start,end,color,width,alpha){
        ctx.beginPath();ctx.arc(0,0,radius,start,end)
        ctx.lineWidth=width;ctx.strokeStyle=color;ctx.globalAlpha=alpha;ctx.stroke()
    }
    glow(0,0,1.36,b,.6)
    for(let i=0;i<120;i++){
        const s=i*tau/120
        arc(1.02,s,s+.009,a,i%5?.026:.067,i%5?.33:.8)
    }
    for(let i=0;i<3;i++){
        const s=t*(i%2?-.21:.15)+i*2.1
        arc(.935,s,s+1.65,a,.006,.56)
        arc(.972,s,s+.36,a,.022,.78)
        glow(.972*Math.cos(s),.972*Math.sin(s),.085,a,.9)
    }
    ctx.save()
    ctx.rotate(-.16)
    ctx.scale(1,.085)
    glow(0,0,small?1.65:2.6,a,.43)
    ctx.scale(1,.12)
    glow(0,0,2.4,'#ffffff',.9)
    ctx.restore()
    for(let j=0;j<3;j++){
        ctx.save()
        ctx.rotate(-.16+j*1.04+.08*Math.sin(t+j))
        ctx.scale(1,.34+.06*Math.cos(t+j))
        arc(1.23,0,tau,a,.008,.38)
        const s=t*.78+j*2
        arc(1.23,s-.5,s,'#ffffff',.016,.9)
        ctx.restore()
    }
    // Filamentele au mișcare continuă, fără schimbări bruște de luminozitate.
    for(let j=0;j<42;j++){
        const f=j/42*tau
        ctx.beginPath()
        for(let i=0;i<=150;i++){
            const u=tau*i/150
            const d=.58+.12*Math.sin(3*u+t+f)+.072*Math.cos(5*u-t*.8-f*2)+.04*Math.sin(8*u+t+f)
            ctx.lineTo(d*Math.cos(u),d*Math.sin(u))
        }
        ctx.lineWidth=.004;ctx.strokeStyle=j%3?b:a;ctx.globalAlpha=.54;ctx.stroke()
    }
    for(let j=0;j<5;j++){
        const s=j*tau/5+t*.18
        ctx.beginPath()
        for(let i=0;i<=28;i++){
            const u=i/28,d=.21+.66*u
            const angle=s+.08*Math.sin(u*19+t*3)+.042*Math.cos(i*13.4+t*4)+.034*Math.cos(i*3+t*2)
            ctx.lineTo(d*Math.cos(angle),d*Math.sin(angle))
        }
        ctx.globalAlpha=.12+.65*Math.pow((1+Math.cos(t*2+j*4))/2,5)
        ctx.lineWidth=.009;ctx.strokeStyle=a;ctx.stroke()
    }
    const p=.25+.024*Math.sin(t*2)
    glow(0,0,.62*power,b,.9)
    glow(0,0,p*1.6,a,1)
    glow(0,0,p,'#ffffff',1)
    glow(0,0,.14,'#ffffff',1)
    ctx.restore()
}
function animate(now){
    if(now-last>40){render(now/1000);last=now}
    frame=requestAnimationFrame(animate)
}
function update(){
    cancelAnimationFrame(frame)
    const locked=reduce.matches||root.classList.contains('eco'), on=active&&!locked
    root.dataset.effects=on?"on":"off"
    toggle.disabled=locked
    toggle.setAttribute('aria-pressed',String(on))
    toggle.title=locked?'Animații reduse în setări':on?'Oprește animațiile nucleului':'Pornește animațiile nucleului'
    if(!visible)return
    w=canvas.clientWidth;h=canvas.clientHeight
    const scale=Math.min(devicePixelRatio,1.5)
    canvas.width=w*scale;canvas.height=h*scale
    ctx.setTransform(scale,0,0,scale,0,0)
    const style=getComputedStyle(root)
    a=style.getPropertyValue('--a').trim();b=style.getPropertyValue('--b').trim()
    render(0)
    if(on)frame=requestAnimationFrame(animate)
}
toggle.onclick=()=>{active=!active;localStorage.setItem('lab.effects',active?'1':'0');update()}
const viewport=new IntersectionObserver(([entry])=>{visible=entry.isIntersecting;update()})
viewport.observe(canvas)
const size=new ResizeObserver(update)
size.observe(canvas)
const theme=new MutationObserver(update)
theme.observe(root,{attributes:true,attributeFilter:['class','data-lab']})
reduce.addEventListener('change',update)
return ()=>{cancelAnimationFrame(frame);viewport.disconnect();size.disconnect();theme.disconnect();reduce.removeEventListener('change',update)}
