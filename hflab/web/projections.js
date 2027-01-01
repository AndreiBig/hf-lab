// Local coordinates are y-up, with the camera facing the positive-z faces.
const syncProjections=(()=>{
 const tau=2*Math.PI,{sin,cos}=Math
 function mesh(key){
   const faces=[],vertices=[]
   let layer=0
   function face(points,light){
     const ids=points.map(point=>vertices.push(point)-1)
     faces.push({ids,light,layer,z:0})
   }
   function slab(shape,z,d,l=1){
     const a=shape.map(([x,y])=>[x,y,z-d/2]),b=shape.map(([x,y])=>[x,y,z+d/2])
     face(a,l*.6);face(b,l)
     a.forEach((v,i)=>{
       const j=(i+1)%a.length
       face([v,a[j],b[j],b[i]],l*[.5,.75,1.35,.85][i%4])
     })
   }
   function box(x,y,z,w,h,d,l){
     slab([[x-w/2,y-h/2],[x+w/2,y-h/2],[x+w/2,y+h/2],[x-w/2,y+h/2]],z,d,l)
   }
   function gem(x,y,z,r,h,n){
     const at=i=>[x+r*cos(tau*i/n),y,z+r*sin(tau*i/n)]
     for(let i=0;i<n;i++){
       face([at(i),at(i+1),[x,y+h,z]],.6+i%3*.55)
       face([at(i),at(i+1),[x,y-h*.52,z]],.38+i%2*.6)
     }
   }
   // Sweep a faceted ribbon around a parametric 3D path.
   function ribbon(path,width,n=44){
     const edge=(i,s)=>{
       const t=tau*i/n,[x,y,z]=path(t),[u,v]=path(t+.001)
       const f=width*s/Math.hypot(u-x,v-y)
       return [x-(v-y)*f,y+(u-x)*f,z+s*width*.65]
     }
     for(let i=0;i<n;i++)face([edge(i,-1),edge(i,1),edge(i+1,1),edge(i+1,-1)],1.2+.65*cos(tau*i/n*3))
   }
   const ring=(r,w,z=0)=>ribbon(t=>[r*cos(t),r*sin(t),z],w,32)
   switch(key){
     case 'openwebui':
       box(0,4,0,85,54,8,.45);box(0,23,5,81,3,2,1.9)
       for(let i=0;i<3;i++)box(-16*i,-6+i*8,6,9,13,3,1.6)
       box(0,-29,0,10,14,7,1);box(0,-36,0,41,3,13,1.5);break
     case 'unsloth':
       for(let i=0;i<5;i++){
         const a=i*tau/5
         face([[0,0,19],[42*sin(a),42*cos(a),0],[18*sin(a+.63),18*cos(a+.63),0]],1.8)
         face([[0,0,19],[42*sin(a),42*cos(a),0],[18*sin(a-.63),18*cos(a-.63),0]],.65)
       }
       break
     case 'search':
       ring(28,4);gem(0,0,0,15,19,6)
       slab([[16,-21],[23,-16],[44,-36],[37,-43]],0,9,1.8);break
     case 'library':
       for(let i=-2;i<=2;i++){
         const x=i*15,h=57+9*cos(i*2)
         box(x,0,0,11,h,31,.9+i*.26)
         box(x,12,16,8,3,2,2);box(x,-15,16,8,2,2,2)
       }
       break
     case 'compare':
       ribbon(t=>[46*cos(t),20*sin(2*t),20*sin(t)],4,64)
       for(const s of [-1,1])gem(28*s,0,0,9,13,4)
       break
     case 'bench':
       for(let i=0;i<5;i++){
         const h=14+i*12
         box(i*17-34,h/2-31,0,12,h,18,.58+i*.32)
       }
       break
     case 'batch':
       for(let i=-1;i<=1;i++)for(let j=-1;j<=1;j++)box(i*25,j*25,5*(i+j),20,20,13,1.1+.4*(i+j))
       break
     case 'night':
       for(let i=0;i<24;i++){
         const moon=(j,r,x)=>[x+r*cos(1.05+j*4.18/24),r*sin(1.05+j*4.18/24),0]
         face([moon(i,40,0),moon(i+1,40,0),moon(i+1,34,14),moon(i,34,14)],1+sin(i*.28)*.8)
       }
       gem(16,6,0,10,19,5);gem(36,24,0,5,10,4);break
     case 'network':
       for(let i=0;i<3;i++)ribbon(t=>[40*cos(t)*cos(i*2.094)-14*sin(t)*sin(i*2.094),40*cos(t)*sin(i*2.094)+14*sin(t)*cos(i*2.094),28*sin(t)],1.8,30)
       gem(0,0,0,12,17,5);break
     case 'voice':
       for(let i=-6;i<=6;i++)box(i*8,0,0,4,10+56*(.5+.5*cos(i*1.63))*cos(i*.18),8,1.5+.45*sin(i))
       break
     case 'dialog':
       for(const s of [-1,1]){
         const x=s*13,y=s*18
         box(x,y,0,66,28,12,1+.4*s)
         slab([[x-9*s,y-12],[x-19*s,y-22],[x-19*s,y-12]],0,9,1)
         for(let j=-1;j<=1;j++)box(x+j*13,y,8,6,6,3,2)
       }
       break
     case 'book':
       for(const s of [-1,1])for(let i=0;i<3;i++){
         const y=i*5
         slab([[0,-32],[s*42,-23+y],[s*42,25+y],[0,16]],-i*5,3,1.65-i*.45)
       }
       break
     case 'train':
       for(let i=0;i<21;i++){
         const x=29*cos(i*.31),z=29*sin(i*.31),y=i*4-40
         for(const s of [-1,1])face([[s*x,y,s*z],[s*x+4,y+3,s*z],[0,y+1,0]],1.2+s*.55)
         if(i%2===0)for(const s of [-1,1])gem(x*s,y,z*s,4,5,4)
       }
       break
     case 'prefs':
       ring(30,6);gem(0,0,0,15,20,6)
       for(let i=0;i<10;i++)box(37*cos(i*tau/10),37*sin(i*tau/10),0,11,11,12,1.5)
       break
     case 'look':
       ribbon(t=>[22*sin(t)+24*sin(2*t),22*cos(t)-24*cos(2*t),23*sin(3*t)],4,72);break
     case 'account':
       slab([[-34,28],[0,40],[34,28],[29,-12],[0,-39],[-29,-12]],0,10,.68)
       gem(0,9,12,13,15,7);box(0,-8,12,8,17,5,2);break
     case 'system':
       ribbon(t=>[42*cos(t),42*sin(t),14*sin(6*t)],2.5)
       gem(0,0,0,25,32,6);break

     case 'CPU':
       box(0,-7,0,66,5,66,.5)
       box(0,0,0,57,6,57,1)
       for(let i=-24;i<=24;i+=6)for(const s of [-1,1]){
         face([[i-1,-5,s*27],[i+1,-5,s*27],[i+1,-5,s*38],[i-1,-5,s*38]],2)
         face([[s*27,-5,i-1],[s*38,-5,i-1],[s*38,-5,i+1],[s*27,-5,i+1]],2)
       }
       box(0,7,0,37,5,37,.55)
       for(const x of [-8,8])for(const z of [-8,8])box(x,12,z,14,4,14,1.7)
       break
     case 'GPU':
       box(0,0,0,96,44,13,.4);box(-49,0,0,3,54,19,1.3)
       box(-8,-24,0,58,4,3,2)
       for(const x of [-23,23]){
         layer=1
         const point=(a,r)=>[x+r*cos(a),r*sin(a),8]
         face(Array.from({length:28},(_,i)=>point(tau*i/28,20)),.24)
         layer=2
         for(let i=0;i<11;i++){
           const a=tau*i/11
           face([point(a,5),point(a+.3,18),point(a+.72,18),point(a+.35,6)],1+i%3*.32)
         }
         face(Array.from({length:12},(_,i)=>point(tau*i/12,5)),2)
       }
       break
     case 'RAM':
       for(const s of [-1,1]){
         layer=s*3
         const y=-s*9,z=s*11
         box(0,y,z,94,27,3,.65);box(0,y+14,z,94,2,4,2)
         layer++
         for(let i=-36;i<=36;i+=12){
           box(i,y,z+3,10,15,3,.25);box(i,y-12,z+2,9,3,1,1.8)
         }
       }
       break
     case 'VRAM':
       for(let i=-2;i<=1;i++){layer=i;box(0,i*14+5,0,54,4,54,1+i*.24)}
       layer=2
       gem(0,29,0,11,11,4);break
     case 'strata':
       for(let i=0;i<3;i++){
         const w=43-i*11,y=i*19-27
         slab([[-w,y],[0,y+21],[w,y],[w-13,y-6],[0,y+8],[13-w,y-6]],0,22,.75+i*.5)
       }
       break
     case 'ollama':
       box(0,-3,0,47,45,33,.88);box(0,-15,21,30,18,14,1.55)
       for(const s of [-1,1]){
         slab([[s*10,19],[s*17,41],[s*22,34],[s*21,19]],0,11,1.5)
         box(s*12,4,18,5,6,3,.12);box(s*4,-12,29,5,3,2,.1)
       }
       break
     case 'llama.cpp':gem(-14,-14,0,31,53,5);gem(18,-17,9,24,36,5);break
     case 'lmstudio':
       for(let i=-2;i<=2;i++)box(i*16,0,0,10,73-Math.abs(i)*23,17,1.7-Math.abs(i)*.45)
       break
     case 'vllm':slab([[-44,29],[-23,29],[0,-9],[23,29],[44,29],[0,-36]],0,23,1.45);break
     case 'docker-model-runner':
     case 'hflab':
       for(const x of [-15,15])for(const y of [-15,15])for(const z of [-15,15])box(x,y,z,25,25,25,1+y/32)
       break
     case 'sglang':slab([[31,33],[-31,33],[-31,-7],[14,-7],[14,-18],[-31,-18],[-31,-33],[31,-33],[31,8],[-14,8],[-14,18],[31,18]],0,20,1.3);break
     case 'jan':gem(0,0,0,34,41,3);gem(0,-16,0,33,23,3);break
     default:gem(0,-5,0,39,44,8)
   }
   return {faces,vertices,points:vertices.map(()=>[0,0,0])}
 }
 function draw(m,t){
   const {ctx:c,w,h,color,key,faces,vertices,points}=m
   if(!w||!h)return
   const scale=Math.min(w/160,h/145),base=55
   c.clearRect(0,0,w,h)
   c.save();c.translate(w/2,h*.46);c.scale(scale,scale)
   function aura(x,y,r,ratio,alpha){
     c.save();c.translate(x,y);c.scale(1,ratio)
     const g=c.createRadialGradient(0,0,0,0,0,r)
     g.addColorStop(0,color);g.addColorStop(1,'transparent')
     c.globalAlpha=alpha;c.fillStyle=g;c.fillRect(-r,-r,r*2,r*2);c.restore()
   }
   aura(0,0,94,.81,m.hot?.42:.26);aura(0,base,86,.24,.68)
   c.strokeStyle=color
   for(let i=0;i<5;i++){
     c.globalAlpha=[.35,.8,.5,.75,.32][i]
     c.lineWidth=i===3?1.6:.8
     c.setLineDash(i===2?[1,3]:i===4?[10,6]:[])
     c.lineDashOffset=t*8
     const r=35+i*8
     c.beginPath();c.ellipse(0,base,r,r*.21,0,0,tau);c.stroke()
   }
   c.setLineDash([])
   const beam=c.createLinearGradient(0,base,0,-36)
   beam.addColorStop(0,color);beam.addColorStop(1,'transparent')
   c.fillStyle=beam;c.globalAlpha=.18
   c.beginPath();c.moveTo(-33,base);c.lineTo(-56,-36);c.lineTo(56,-36);c.lineTo(33,base);c.fill()
   for(let i=0;i<49;i++){
     const phase=(i*.618+t*.13)%1,x=sin(i*47)*74
     c.globalAlpha=.65*sin(phase*Math.PI)
     c.fillStyle=i%4?color:'#fff';c.fillRect(x,base-117*phase,1,i%6?1.5:6)
   }
   for(let i=0;i<3;i++){
     const a=t+i*tau/3,x=59*cos(a),y=base+12.4*sin(a)
     aura(x,y,10,.64,1);c.globalAlpha=1;c.fillStyle='white';c.fillRect(x-2,y-1,4,2)
   }
   if(m.card.classList.contains('sceneLens')||m.label){
     const paint=root.dataset.lab
     c.save()
     c.globalCompositeOperation='lighter'
     c.globalAlpha=.48;c.fillStyle=color;c.strokeStyle=color
     if(paint==='MATRIX'){
       c.font='6px monospace'
       for(let j=0;j<12;j++)for(let k=0;k<4;k++){
         c.globalAlpha=.54-.12*k
         c.fillText((j+k)%2?'1':'0',(j%2?1:-1)*(52+j*3),(t*21+j*23)%100-47-k*7)
       }
     }else if(paint==='NEBULA'){
       for(let i=0;i<76;i++){
         const u=t*.26+i*.11+i%2*Math.PI
         c.fillRect((32+i*.91)*cos(u),(18+i*.34)*sin(u)+5*cos(i*27),1.35,1.35)
       }
     }else if(paint==='AURORA'||paint==='FRIDAY'){
       for(let i=0;i<9;i++){
         c.beginPath();c.globalAlpha=.19
         for(let j=-22;j<=22;j++)c.lineTo(j*5,18*sin(j*.21+t+i*.13)+i*2-12)
         c.stroke()
       }
     }else{
       for(const side of [-1,1]){
          c.beginPath()
          for(let j=0;j<15;j++){
            const offset=paint==='ULTRON'?6*sin(3.7*j+Math.floor(t*4)):0
            c.lineTo(side*(49+4*j),offset+Math.min(11,Math.max(0,j-4)*3))
          }
          c.stroke()
          c.fillRect(side*(49+56*(t*.48%1)),10,3,2)
       }
     }
     c.restore()
     c.save()
     c.globalCompositeOperation='lighter'
     for(let j=0;j<2;j++){
       c.strokeStyle=j?'#97aaff':color
       c.lineWidth=.85;c.globalAlpha=.54
       c.setLineDash(j?[1,4]:[18,6,3,6])
       c.lineDashOffset=(j?1:-1)*t*11
       c.beginPath();c.ellipse(0,-3,75,27,(j?1:-1)*(.38+.13*sin(t)),0,tau);c.stroke()
     }
     c.restore()
   }
   const flat=key==='CPU'||key==='VRAM'
   const yaw=m.turn+m.x*.76+(flat?t*.32+.61:.37+.41*sin(t*.71))
   const pitch=(flat?.53:.23)+m.y*.4+.05*sin(t)
   const a=cos(yaw),b=sin(yaw),d=cos(pitch),e=sin(pitch)
   c.translate(0,-2+sin(t*1.6)*3)
   vertices.forEach(([x,y,z],i)=>{
     const p=points[i],depth=z*a-x*b
     p[2]=depth*d+y*e
     const f=300/(300-p[2])
     p[0]=(x*a+z*b)*f;p[1]=(depth*e-y*d)*f
   })
   for(const face of faces){
     let sum=0
     for(const i of face.ids)sum+=points[i][2]
     face.z=sum/face.ids.length
   }
   // Keep surface details on their board even at oblique camera angles.
   const order=key==='VRAM'?1:Math.sign(a)
   faces.sort((u,v)=>(u.layer-v.layer)*order||u.z-v.z)
   c.lineJoin='round';c.lineWidth=.85
   for(const {ids,light,z} of faces){
     c.beginPath()
     for(const i of ids)c.lineTo(points[i][0],points[i][1])
     c.closePath()
     c.globalAlpha=.78;c.fillStyle='#030c20';c.fill()
     c.fillStyle=color;c.globalAlpha=Math.min(.94,light*(.37+z*.003));c.fill()
     c.strokeStyle=light>1.3?'#efffff':color;c.globalAlpha=Math.min(.97,.68+z*.006);c.stroke()
   }
   // A narrow moving highlight follows the projected edges.
   const scan=52*sin(t*.86)
   c.globalCompositeOperation='lighter'
   c.strokeStyle=color;c.lineWidth=1.6
   for(const {ids,z} of faces){
     if(z<0)continue
     const [x,y]=points[ids[0]],strength=1-Math.abs(y-scan)/9
     if(strength<=0)continue
     c.globalAlpha=strength*.53
     c.beginPath();c.moveTo(x,y);c.lineTo(...points[ids[1]].slice(0,2));c.stroke()
     c.fillStyle='#fff';c.fillRect(x-1,y-1,2,2)
   }
   c.restore()
 }
 const cards=new Map(),motion=matchMedia('(prefers-reduced-motion: reduce)')
 const dialog=document.createElement('dialog')
 dialog.id='projectionView'
 dialog.innerHTML='<header><strong></strong><button type="button" aria-label="Închide">×</button></header><canvas aria-hidden="true"></canvas><p>Rotire prin glisare sau ← → · Home pentru recentrare</p>'
 dialog.setAttribute('aria-label','Hologramă hardware')
 dialog.querySelector('button').onclick=()=>dialog.close()
 document.body.append(dialog)
 let raf=0,last=0,clock=0,animate=true
 const wake=()=>{if(!raf&&!document.hidden)raf=requestAnimationFrame(frame)}
 function frame(now){
   raf=0
   if(switching||document.hidden||$('#labStage')?.open){last=0;return}
   const interval=dialog.open?24:48
   if(last&&now-last<interval){wake();return}
   if(last&&animate)clock+=Math.min(now-last,80)*.001
   last=now
   let active=false
   for(const m of cards.values()){
     if(!m.visible||!m.card.isConnected||dialog.open!==(m.card===dialog))continue
     active=true
     m.x+=(m.tx-m.x)*.24;m.y+=(m.ty-m.y)*.24
     draw(m,clock)
   }
   if(active&&animate)wake()
   else last=0
 }
 // Allow the selected panel to paint before resuming the projection loop.
 let switching=false,navFrame=0
 document.addEventListener('click',event=>{
    if(!event.target.closest('#labNavigation [data-tab-id],[data-pane]'))return
    switching=true
    cancelAnimationFrame(navFrame)
    navFrame=requestAnimationFrame(()=>{
       navFrame=requestAnimationFrame(()=>{switching=false;wake()})
    })
 },true)
 const visibility=new IntersectionObserver(entries=>{
   for(const entry of entries){
     const m=cards.get(entry.target)
     if(m)m.visible=entry.isIntersecting
   }
   wake()
 })
 const sizes=new ResizeObserver(entries=>{
   for(const {target,contentRect:{width:w,height:h}} of entries){
     const m=cards.get(target.parentElement)
     if(!m||m.canvas!==target||!w||!h)continue
     const r=Math.min(devicePixelRatio,1.6)
     if(target.width!==Math.floor(w*r))target.width=w*r
     if(target.height!==Math.floor(h*r))target.height=h*r
     m.ctx.setTransform(r,0,0,r,0,0);m.w=w;m.h=h
     if(m.visible&&!animate)draw(m,clock)
   }
 })
 function theme(){
   animate=!motion.matches&&root.dataset.effects!=='off'&&!root.classList.contains('eco')&&!document.body.classList.contains('eco')
   const style=getComputedStyle(root)
   for(const m of cards.values()){
     const origin=m.source||m.card
     m.color=origin.closest('.faceCard,.nodeCard,.dock')?.style.getPropertyValue('--beam').trim()||({GPU:'#72acff',RAM:'#55f9bb',VRAM:'#e5a0ff'})[m.key]||style.getPropertyValue(m.key==='CPU'||origin.classList.contains('sceneLens')?'--a':'--b').trim()||'#60dbff'
   }
   wake()
 }
 new MutationObserver(theme).observe(root,{attributes:true,attributeFilter:['data-lab','data-effects','class']})
 motion.addEventListener('change',theme)
 document.addEventListener('close',wake,true)
 document.addEventListener('visibilitychange',wake)
 function attach(card,key,hardware){
   const canvas=card.querySelector('canvas')||document.createElement('canvas'),ctx=canvas.getContext('2d')
   if(!ctx)return
   canvas.setAttribute('aria-hidden','true')
   if(card!==dialog)card.insertBefore(canvas,card.querySelector('.silicon,.hologram'))
   card.classList.add('projected')
   const m={card,canvas,ctx,key,...mesh(key),turn:0,tx:0,ty:0,x:0,y:0}
   cards.set(card,m);visibility.observe(card);sizes.observe(canvas)
   let start=null,drag=false
   canvas.onpointerdown=e=>{
     if(e.button!==0)return
     drag=false;start=[e.clientX,m.turn];canvas.setPointerCapture(e.pointerId)
   }
   canvas.onpointermove=e=>{
     if(start){
       const delta=e.clientX-start[0]
       if(Math.abs(delta)>5)drag=true
       if(drag)m.turn=start[1]+delta*.021
     }else if(animate){
       m.tx=e.offsetX/m.w-.5;m.ty=e.offsetY/m.h-.5
     }
     m.hot=true;wake()
   }
   canvas.onpointerleave=()=>{m.hot=false;m.tx=m.ty=0;wake()}
   canvas.onlostpointercapture=()=>{start=null}
   canvas.onclick=e=>{if(drag&&e.detail){e.stopPropagation();e.preventDefault()}drag=false}
   if(hardware){
     card.setAttribute('aria-haspopup','dialog')
     if(card.tagName!=='BUTTON'){
       card.tabIndex=0;card.setAttribute('role','button')
     }
     card.title='Mărește holograma '+(card.dataset.label||key)
     card.onclick=()=>{
       attach(dialog,key,false)
       const enlarged=cards.get(dialog)
       enlarged.source=card
       enlarged.turn=m.turn
       enlarged.label=card.dataset.label
       dialog.setAttribute('aria-label','Hologramă '+(enlarged.label||key))
       theme();reading();dialog.showModal()
     }
   }
   card.onkeydown=e=>{
     if(e.key==='Home'){
       e.preventDefault();m.turn=m.tx=m.ty=m.x=m.y=0;wake()
     }else if(e.key==='ArrowLeft'||e.key==='ArrowRight'){
       e.preventDefault();m.turn+=e.key==='ArrowLeft'?-.3:.3;wake()
     }else if(hardware&&card.tagName!=='BUTTON'&&(e.key==='Enter'||e.key===' ')){
       e.preventDefault();card.click()
     }
   }
 }
 // Build the library projection only on demand, even in a large collection.
 document.addEventListener('click',event=>{
   const source=event.target.closest('.unit .sigil[data-preview]')
   if(!source||dialog.open)return
   const unit=source.closest('.unit')
   const key={code:'train',vision:'network',text:'book',audio:'voice',image:'look',chat:'dialog'}[source.dataset.preview]
   attach(dialog,key,false)
   const enlarged=cards.get(dialog)
   if(!enlarged)return
   enlarged.source=source
   enlarged.label=unit.dataset.short||unit.dataset.name
   const details=document.createElement('div')
   details.className='orbitSpecs'
   for(const selector of ['.art span','.availability','.specs','.fit']){
     const value=unit.querySelector(selector)?.innerText.trim()
     if(!value)continue
     const item=document.createElement('span')
     item.textContent=value;details.append(item)
   }
   dialog.querySelector('canvas').after(details)
   dialog.setAttribute('aria-label','Proiecție 3D · '+enlarged.label)
   theme();reading();dialog.showModal()
 })
 function reading(){
   const {key,label}=cards.get(dialog)
   const title=dialog.querySelector('strong')
   const text=label&&label!==key?label:key+'  /  '+(data[key]==null?'Telemetrie indisponibilă':data[key]+'%')
   if(title.textContent!==text)title.textContent=text
 }
 dialog.onclose=()=>{dialog.querySelector('.orbitSpecs')?.remove();visibility.unobserve(dialog);sizes.unobserve(dialog.querySelector('canvas'));cards.delete(dialog);wake()}
 const scenes=[
   ['#view-cauta .labBanner','search','Căutare'],
   ['#view-modele .labBanner','library','Bibliotecă'],
   ['#comparePane .pairTitle','compare','Compară modele'],
   ['#benchPane .opsHead','bench','Benchmark'],
   ['#batchPanel h3','batch','Lucru în lot'],
   ['#nightPanel h3','night','Coada de noapte'],
   ['#faces .paletteIntro','network','Interfețe'],
   ['#studioHead','voice','Studio AI'],
   ['#view-dialog .labBanner','dialog','Dialog AI'],
   ['#docLibrary .docHero','book','Documente'],
   ['#view-antrenare .labBanner','train','Antrenare LoRA'],
   ['#prefsPane .prefHead','prefs','Preferințe'],
   ['#paletteLab .paletteIntro','look','Aspect'],
   ['#accountPane .labBanner','account','Cont'],
   ['#systemPane .opsHead','system','Sistem']
 ]
 function mount(host,key,label,before=null){
   if(!host)return false
   const existing=host.querySelector('.sceneLens')
   if(existing&&cards.has(existing)){
     if(!before&&!host.classList.contains('sceneHero'))host.classList.add('sceneHero')
     return false
   }
   existing?.remove()
   const lens=document.createElement('button')
   lens.type='button';lens.className='sceneLens'
   lens.dataset.label=label
   lens.setAttribute('aria-label','Mărește holograma '+label)
   host.insertBefore(lens,before)
   attach(lens,key,true)
   if(!cards.has(lens)){lens.remove();return false}
   if(!before)host.classList.add('sceneHero')
   return true
 }
 function decorate(){
   let changed=false
   for(const [selector,key,label] of scenes){
     const el=$(selector)
     if(!el)continue
     const host=el.matches('h3')?el.parentElement:el
     if(mount(host,key,label))changed=true
   }
   for(const unit of document.querySelectorAll('#systemLive .sysUnit')){
     const obj=unit.querySelector('.sysObject')
     if(obj&&mount(obj.parentElement,unit.dataset.sensor,unit.dataset.sensor,obj))changed=true
   }
   for(const node of document.querySelectorAll('#nodes .nodeCard')){
     if(mount(node,node.dataset.service,node.querySelector('h3').textContent,node.querySelector('.hologram')))changed=true
   }
   for(const pick of document.querySelectorAll('#faces .facePick')){
     if(cards.has(pick)){if(!pick.classList.contains('projected'))pick.classList.add('projected');continue}
     attach(pick,pick.closest('.faceCard').dataset.face||'hflab',false)
     changed=true
   }
   return changed
 }
 // Gradio replaces the inner HTML of these live views on status changes.
 // Observe only new card markup, ignoring telemetry text and our own canvases.
 const watched=new WeakSet()
 const updates=new MutationObserver(records=>{
   for(const record of records)for(const node of record.addedNodes){
     if(node.nodeType===1&&!node.matches('canvas,.sceneLens')&&
       (node.matches('.dock,.facePick,.faceCard,.hologram,.faceGrid,.docHero,.nodeCard,.paletteIntro,.services')||
        node.querySelector('.facePick,.docHero,.nodeCard,.dock'))){
       refresh()
       return
     }
   }
 })
 function refresh(){
   for(const id of ['#faces','#docLibrary','#nodes','#localDocks']){
     const host=$(id)
     if(host&&!watched.has(host)){
       watched.add(host)
       updates.observe(host,{childList:true,subtree:true})
     }
   }
   // Live HTML reconciliation can reuse a button but drop its canvas.
   for(const [card,m] of cards)if(!card.isConnected||m.canvas.parentElement!==card){
     sizes.unobserve(m.canvas);visibility.unobserve(card);cards.delete(card)
   }
   let changed=decorate()
   for(const card of document.querySelectorAll('#flight .metrics article,.services .dock')){
     if(cards.has(card))continue
     attach(card,card.dataset.key||card.querySelector('small').textContent,!card.dataset.key)
     changed=true
   }
   if(changed)theme()
   if(dialog.open)reading()
 }
 // Static section headers are mounted once. Live views signal replacement
 // through the observer above. Keep the timer path free of full DOM scans.
 let nextScan=0
 return (force=false)=>{
   const now=performance.now()
   if(force||now>=nextScan){
     refresh()
     nextScan=now+($('#localDocks .dock.projected')?5000:750)
   }else if(dialog.open)reading()
 }
})()
