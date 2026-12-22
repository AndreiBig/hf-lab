element.addEventListener('click',event=>{
    const button=event.target.closest('button[data-op=wipe]')
    if(!button)return
    if(!button.dataset.asked){ // ștergerea cere a doua apăsare
        const title=button.textContent
        button.dataset.asked='1'
        button.textContent=button.dataset.ask
        button.back=setTimeout(()=>{delete button.dataset.asked;button.textContent=title},8000)
        return
    }
    clearTimeout(button.back)
    delete button.dataset.asked
    button.disabled=true
    button.textContent='Se șterge…'
    setTimeout(()=>{button.disabled=false;button.textContent='Șterge'},8000) // dacă ștergerea a fost refuzată
    trigger('wipe',{id:button.dataset.id})
})
