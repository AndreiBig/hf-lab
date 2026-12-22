let request=0
function waitForConfig(label){
    const panel=document.querySelector('#nodeConfig')
    if(!panel)return
    const id=++request,start=performance.now()
    const old=panel.parentElement.querySelector('.configWait')
    old?.remove()
    const progress=document.createElement('span')
    progress.className='configWait'
    progress.setAttribute('role','status')
    progress.textContent='Se încarcă setările pentru '+label+'…'
    panel.before(progress)
    panel.inert=true
    panel.setAttribute('aria-busy','true')
    progress.scrollIntoView({block:'start'})
    function poll(){
        if(id!==request||!panel.isConnected){
            progress.remove()
            return
        }
        const ready=panel.querySelector('input')?.value===label
        if(ready||performance.now()-start>15000){
            panel.inert=false
            panel.removeAttribute('aria-busy')
            if(ready)progress.remove()
            else{
                progress.textContent='Verifică serviciul selectat. Configurarea pentru '+label+' întârzie.'
                setTimeout(()=>progress.remove(),5000)
            }
        }else setTimeout(poll,100)
    }
    setTimeout(poll,150)
}
element.addEventListener('click', event=>{
    const button=event.target.closest('button[data-op]')
    if(!button || button.disabled)return
    const card=button.closest('[data-service]')
    const key=card.dataset.service
    const op=button.dataset.op
    if(op==='settings'){
        waitForConfig(card.querySelector('h3').textContent.trim())
        trigger('configure',{key})
    }else{
        trigger('control',{key,op})
        document.querySelector('#nodeFeedback')?.scrollIntoView({block:'nearest'})
    }
})
