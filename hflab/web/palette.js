const gallery=element.querySelector('#paletteLab')
const cards=[...gallery.querySelectorAll('.toneCard')]
const root=document.documentElement
const saved=()=>localStorage.getItem('lab.theme') || 'JARVIS'
let active=cards.some(c=>c.dataset.lab===saved())?saved():'JARVIS'
function preview(name){
    root.dataset.lab=name
    for(const card of cards){
        card.setAttribute('aria-pressed',String(card.dataset.lab===name))
        card.querySelector('b').hidden=card.dataset.lab!==active
    }
    const changed=name!==active
    gallery.querySelector('[role=status]').textContent=(changed?'Previzualizare · ':'Temă activă · ')+name
    gallery.querySelectorAll('.paletteTools button').forEach(button=>button.disabled=!changed)
}
for(const card of cards)card.onclick=()=>preview(card.dataset.lab)
gallery.querySelector('[data-reset]').onclick=()=>preview(active)
gallery.querySelector('[data-save]').onclick=()=>{
    active=root.dataset.lab
    localStorage.setItem('lab.theme',active)
    preview(active)
}
gallery.addEventListener('keydown',e=>{if(e.key==='Escape')preview(active)})
const observer=new ResizeObserver(()=>{if(!gallery.offsetWidth && root.dataset.lab!==active)preview(active)})
observer.observe(gallery)
preview(active)
return ()=>{observer.disconnect();root.dataset.lab=active}
