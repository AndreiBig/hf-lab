element.addEventListener('click', event=>{
    const button=event.target.closest('button[data-op]')
    if(!button || button.disabled)return
    const key=button.closest('[data-service]').dataset.service
    const op=button.dataset.op
    if(op==='settings'){
        trigger('configure',{key})
        document.querySelector('#nodeConfig')?.scrollIntoView({block:'start'})
    }else{
        trigger('control',{key,op})
        document.querySelector('#nodeFeedback')?.scrollIntoView({block:'nearest'})
    }
})
