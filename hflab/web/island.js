const island=document.createElement('aside')
island.id='liveIsland'
island.setAttribute('aria-label','Activitatea HF Lab')
island.innerHTML=`<button id="liveSwitch" aria-controls="liveDetails" aria-expanded="false">
  <span class="liveWave" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i></span>
  <span id="liveCaption">Conectare…</span>
  <svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor"><path d="M3 6l5 5 5-5"/></svg>
</button>
<section id="liveDetails" hidden><div id="liveJobs"></div>
<button data-route="sistem" class="liveReadings"></button></section>`
document.body.append(island)
document.addEventListener('scroll',()=>island.classList.toggle('scrolled',window.scrollY>35),{passive:true})
const liveSwitch=$('#liveSwitch'), details=$('#liveDetails')
function expandIsland(open){
    details.hidden=!open
    liveSwitch.setAttribute('aria-expanded',String(open))
}
liveSwitch.onclick=()=>expandIsland(details.hidden)
island.onclick=e=>{
    const route=e.target.closest('[data-route]')?.dataset.route
    if(!route)return
    expandIsland(false)
    const tab=$('[data-tab-id="'+route+'"]')
    tab?.click()
    window.scrollTo(0,0)
    liveSwitch.focus({preventScroll:true})
}
document.addEventListener('pointerdown',e=>{if(!island.contains(e.target))expandIsland(false)})
document.addEventListener('keydown',e=>{
    if(e.key==='Escape'&&!details.hidden){expandIsland(false);liveSwitch.focus()}
})
island.onfocusout=e=>{if(e.relatedTarget&&!island.contains(e.relatedTarget))expandIsland(false)}
let received=0,jobSignature=''
function checkIsland(){
    if(received&&performance.now()-received>15000){
        received=0
        island.dataset.running='false'
        put('liveCaption','Date întârziate')
        expandIsland(false)
        liveSwitch.disabled=true
    }
}
function updateIsland(sample){
    received=performance.now()
    liveSwitch.disabled=false
    const jobs=sample.activities||[]
    island.dataset.running=String(!!jobs.length)
    const [route,label,description,percent]=jobs[0]||[]
    put('liveCaption',jobs.length>1?jobs.length+' activități':label?label+(percent==null?'':' '+percent+'%'):sample.model?'Model activ':'În așteptare')
    const rows=jobs.length?jobs:[['testare',sample.model?'Chat AI':'Alege un model',sample.model||'Niciun model încărcat',null]]
    const signature=JSON.stringify(rows)
    if(signature!==jobSignature){
        jobSignature=signature
        const list=$('#liveJobs'),focused=document.activeElement?.dataset.route
        list.replaceChildren()
        for(const [tab,title,name,value] of rows){
            const item=document.createElement('button'), caption=document.createElement('strong'),info=document.createElement('span')
            item.dataset.route=tab
            caption.textContent=title+(value==null?'':' · '+value+'%')
            info.textContent=name
            item.append(caption,info)
            if(value!=null){
                const progress=document.createElement('progress')
                progress.max=100;progress.value=value;item.append(progress)
            }
            list.append(item)
            if(tab===focused)item.focus({preventScroll:true})
        }
    }
    const metrics=island.querySelector('.liveReadings')
    if(!metrics.children.length)metrics.innerHTML=['CPU','GPU','RAM'].map(k=>'<span>'+k+'<strong></strong></span>').join('')
    ;['CPU','GPU','RAM'].forEach((key,i)=>metrics.children[i].lastChild.textContent=sample[key]==null?'—':Math.round(sample[key])+'%')
}
