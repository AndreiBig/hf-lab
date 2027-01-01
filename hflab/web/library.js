const libraryRoot = () => element.querySelector('.vault')
let filter = 'all', query = '', order = 'default'
function organize() {
    const root = libraryRoot()
    if (!root) return
    const input = root.querySelector('input')
    if (input.value !== query) input.value = query
    root.querySelector('select').value = order
    const grid = root.querySelector('.units')
    const cards = [...grid.children]
    const matches = card => (card.dataset.model+' '+card.textContent+' '+card.dataset.name)
        .toLowerCase().includes(query.trim().toLowerCase())
    root.querySelectorAll('[data-filter]').forEach(button => {
        const key = button.dataset.filter
        button.setAttribute('aria-pressed', key === filter)
        button.dataset.count = cards.filter(c => key === 'all' || c.dataset.place === key).length
    })
    cards.sort((a,b) => {
        const x = a.dataset, y = b.dataset
        if(order === 'size') return y.size - x.size
        if(order === 'alpha') return x.name.localeCompare(y.name,'ro')
        return x.missing - y.missing || y.place.localeCompare(x.place) ||
            Number(!a.matches('.chat,.code')) - Number(!b.matches('.chat,.code')) ||
            x.name.localeCompare(y.name,'ro')
    })
    cards.forEach((card,i) => {
        card.style.order = i
        card.hidden = (filter !== 'all' && card.dataset.place !== filter) || !matches(card)
    })
    root.querySelector('.noResults').hidden = cards.some(c => !c.hidden)
    syncGalaxy(root,cards.filter(c=>!c.hidden))
}
element.addEventListener('input',e=>{
    if(e.target.matches('input')) query=e.target.value
    if(e.target.matches('.vaultBar select')) order=e.target.value
    organize()
})
element.addEventListener('click',e=>{
    const button=e.target.closest('button')
    if(!button)return
    if(button.matches('.nxGalaxySwitch')){
        galaxyMode=!galaxyMode
        localStorage.setItem('lab.galaxy',String(+galaxyMode))
        organize()
        return
    }
    if(button.dataset.filter){filter=button.dataset.filter; organize(); return}
    const action = button.dataset.op
    if(button.dataset.ask&&!button.dataset.asked){ // prima apăsare arată cât spațiu ocupă copia
        const title=button.textContent
        button.dataset.asked='1'
        button.textContent=button.dataset.ask
        setTimeout(()=>{delete button.dataset.asked;button.textContent=title},8000)
        return
    }
    if(['runmodel','measure','pairmodel','findmodel','rescan','allmodels','strata','stratachat','stratahalt','unsloth','unslothchat','unslothhalt','toollama'].includes(action)){
        trigger(action,{model:button.closest('.unit')?.dataset.model})
        if(!['rescan','allmodels'].includes(action)) window.scrollTo(0,0)
    }
})
watch('value',organize)
organize()

return ()=>endGalaxy()
