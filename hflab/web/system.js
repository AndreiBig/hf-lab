const readings=[]
let intervalSeconds=90
function recordSystem(sample){
    const time=Date.now()
    readings.push({time,sample})
    while(readings[0].time<time-300000) readings.shift()
}
document.addEventListener('click',event=>{
    const button=event.target.closest('#systemLive [data-window]')
    if(!button)return
    intervalSeconds=Number(button.dataset.window)
    renderSystem()
})
document.addEventListener('lab:pane',()=>{
    if($('#view-settings.viewActive #systemPane:not(.paneOff)'))requestAnimationFrame(renderSystem)
})
function renderSystem(){
    const box=$('#systemLive')
    if(!box||!box.offsetWidth||!readings.length)return
    const end=readings[readings.length-1].time
    const stamp=end+'-'+intervalSeconds
    if(box.dataset.drawn===stamp)return
    box.dataset.drawn=stamp
    box.querySelectorAll('[data-window]').forEach(button=>{
        button.setAttribute('aria-pressed',String(Number(button.dataset.window)===intervalSeconds))
    })
    put('sysClock','Ultima citire · '+new Date(end).toLocaleTimeString('ro-RO'))
    const span=intervalSeconds*1000
    const windowData=readings.filter(r=>end-r.time<=span)
    const details={
        CPU:data.threads?data.threads+' fire logice':'',
        GPU:[data.temp!=null?data.temp+' °C':'',data.watts!=null?data.watts+' W':''].filter(Boolean).join(' · '),
        RAM:data.ramFree+' GiB disponibili',
        VRAM:data.videoTotal&&data.videoUsed!=null?(data.videoUsed/1024).toFixed(1)+' / '+(data.videoTotal/1024).toFixed(1)+' GiB':''
    }
    for(const card of box.querySelectorAll('[data-sensor]')){
        const key=card.dataset.sensor,v=data[key],values=[]
        put('live'+key,v==null?'N/A':v+'%')
        put('detail'+key,details[key]||'Date indisponibile')
        card.style.setProperty('--cycle',(5-(v||0)*.035)+'s')
        let line='',area='',previous=null,start,last
        function close(){
            if(previous!==null)area+='L'+last+' 78H'+start+'Z'
            previous=null
        }
        for(const {time,sample} of windowData){
            const value=sample[key]
            if(value==null){close();continue}
            if(previous!==null&&time-previous>7500)close()
            values.push(value)
            const x=396-392*(end-time)/span
            if(previous===null)start=x
            const point=(previous===null?'M':'L')+x.toFixed(2)+' '+(75-value*.7).toFixed(2)
            line+=point;area+=point
            previous=time;last=x
        }
        close()
        card.querySelector('.trace').setAttribute('d',line)
        card.querySelector('.area').setAttribute('d',area)
        const dot=card.querySelector('.sysChart circle')
        dot.setAttribute('cy',75-(v||0)*.7)
        dot.setAttribute('opacity',v==null?0:1)
        const mean=values.length?(values.reduce((a,b)=>a+b,0)/values.length).toFixed(1)+'%':'—'
        const peak=values.length?Math.max(...values)+'%':'—'
        card.querySelector('.sysCaption span').textContent='Medie '+mean
        card.querySelector('.sysCaption span:last-child').textContent='Vârf '+peak
    }
}
