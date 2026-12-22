element.addEventListener('click',event=>{
    const button=event.target.closest('button[data-op]')
    if(!button)return
    const face=button.closest('[data-face]').dataset.face
    const op=button.dataset.op
    if(op==='install'&&!button.dataset.asked){ // prima apăsare arată cât se descarcă
        const title=button.textContent
        button.dataset.asked='1'
        button.textContent=button.dataset.ask
        button.setAttribute('aria-label',button.dataset.ask)
        button.back=setTimeout(()=>{delete button.dataset.asked;button.textContent=title;button.setAttribute('aria-label',title)},8000)
        return
    }
    if(op==='install'){
        clearTimeout(button.back)
        delete button.dataset.asked
        button.disabled=true
    }
    if(op==='install'||op==='cancel')trigger(op==='install'?'install':'cancel',{face})
    else if(op==='server')trigger('opendock',{key:face})
    else if(['pick','models','train'].includes(op))trigger(op,{face})
    if(op!=='pick'&&op!=='cancel')window.scrollTo(0,0)
})
