// numele evenimentelor trebuie scrise aici: Gradio le caută în text
const events=['install','cancel','run','halt','chat','model','get','see','pick','models','train','opendock','remove','back','freerun','anyway','forget']
const press=event=>{
    const button=event.target.closest('button[data-op]')
    if(!button)return
    const box=button.closest('[data-face]')
    const face=box.dataset.face
    const op=button.dataset.op
    if(button.dataset.ask&&!button.dataset.asked){ // prima apăsare arată ce urmează (mărimea descărcării, parola)
        const title=button.textContent
        const label=button.getAttribute('aria-label')
        button.dataset.asked='1'
        button.textContent=button.dataset.ask
        button.setAttribute('aria-label',button.dataset.ask)
        button.back=setTimeout(()=>{delete button.dataset.asked;button.textContent=title;button.setAttribute('aria-label',label)},8000)
        return
    }
    if(button.dataset.asked){
        clearTimeout(button.back)
        delete button.dataset.asked
    }
    if(['install','run','halt','get','remove','back','freerun','anyway'].includes(op)){ // o singură apăsare; cardul redesenat îl reactivează
        button.disabled=true
        setTimeout(()=>{button.disabled=false},6000)
    }
    if(op==='server')trigger('opendock',{key:face})
    else if(events.includes(op))trigger(op,{face,model:box.querySelector('select')?.value??null})
    if(['server','models','train','chat','see','install','run','remove','back'].includes(op))window.scrollTo(0,0)
}
element.addEventListener('click',press)
// „Mai multe” rămâne deschis și după ce cardurile se redesenează
const unfolded=new Set()
element.addEventListener('toggle',event=>{
    const face=event.target.closest('[data-face]')?.dataset.face
    if(face!==undefined&&event.target.matches('.faceFold'))unfolded[event.target.open?'add':'delete'](face)
},true)
new MutationObserver(()=>{
    for(const fold of element.querySelectorAll('.faceFold:not([open])'))
        if(unfolded.has(fold.closest('[data-face]').dataset.face))fold.open=true
}).observe(element,{childList:true,subtree:true})
element.addEventListener('change',event=>{
    if(event.target.matches('select[data-op]'))trigger('model',{face:event.target.closest('[data-face]').dataset.face,model:event.target.value})
})
