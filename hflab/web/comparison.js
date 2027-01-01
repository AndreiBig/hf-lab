function watchPair(){
  const lab=document.querySelector('#pairLab')
  if(!lab || lab.dataset.watching)return
  lab.dataset.watching='true'
  lab.querySelectorAll('.pairPick input').forEach(el=>el.placeholder='Alege modelul…')
  const clocks=new WeakMap()
  let metric='length'
  function updatePair(){
    const a=lab.querySelector('#sideA .pairReading'), b=lab.querySelector('#sideB .pairReading')
    if(!a || !b || !lab.querySelector('#pairMeter')) return
    const now=performance.now()
    const counts=[a,b].map((node,i)=>{
      const side=i?'B':'A'
      const face=lab.querySelector('.face'+side)
      if(face){
        const mood=node.dataset.live==='1'?'thinking':Number(node.dataset.length)>0?'happy':'calm'
        if(face.dataset.mood!==mood)face.dataset.mood=mood
      }
      let elapsed=node.dataset.elapsed
      if(node.dataset.live==='1'){
        if(!clocks.has(node))clocks.set(node,now-1000*Number(elapsed))
        elapsed=(now-clocks.get(node))/1000
        const duration=node.querySelector('.pairNumbers b')
        const formatted=elapsed.toFixed(1)+' s'
        if(duration&&duration.textContent!==formatted)duration.textContent=formatted
      }
      const value=metric==='time'?elapsed:node.dataset[metric]
      const text=metric==='length'?Number(value).toLocaleString('ro-RO'):
        Number(value).toFixed(1)+(metric==='time'?' s':'')
      put('pairCount'+side,side+' · '+(value===''?'N/A':text))
      return Number(value)
    })
    const largest=Math.max(.001,...counts)
    lab.querySelectorAll('.pairScale i').forEach((el,i)=>{
      el.style.transform='scaleX('+counts[i]/largest+')'
    })
    const ra=Number(a.dataset.rate),rb=Number(b.dataset.rate)
    let result='Răspunsuri succesive · A apoi B'
    if(a.dataset.live==='1'||b.dataset.live==='1')result='Generează modelul '+(a.dataset.live==='1'?'A':'B')
    else if(ra&&rb){
      const diff=Math.abs(ra-rb)
      result=diff<.05?'Viteze egale la precizia afișată':(ra>rb?'A':'B')+' mai rapid cu '+diff.toFixed(1)+' tok/s'
    }else if(a.dataset.length&&b.dataset.length)result='Diferența de viteză · N/A'
    put('pairDiff',result)
  }
  lab.addEventListener('click',event=>{
    const button=event.target.closest('button[data-metric]')
    if(!button)return
    metric=button.dataset.metric
    lab.querySelectorAll('[data-metric]').forEach(item=>item.setAttribute('aria-pressed',String(item===button)))
    updatePair()
  })
  let last=''
  const timer=setInterval(()=>{
    if(!lab.isConnected){clearInterval(timer);return}
    if(document.hidden||!lab.offsetWidth)return
    const readings=lab.querySelectorAll('.pairReading')
    const stamp=Array.from(readings,r=>r.dataset.live+'|'+r.dataset.elapsed+'|'+r.dataset.length+'|'+r.dataset.rate).join('/')
    if(last!==stamp||lab.querySelector('[data-live="1"]'))updatePair()
    last=stamp
  },200)
  updatePair()
}
