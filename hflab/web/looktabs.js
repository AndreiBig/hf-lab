const buttons=[...element.querySelectorAll('[data-pane]')]
const key='lab.pane.'+buttons[0].dataset.pane // fiecare comutator își ține minte alegerea
function show(id){
    for(const button of buttons){
        const on=button.dataset.pane===id
        button.setAttribute('aria-pressed',String(on))
        document.querySelector('#'+button.dataset.pane)?.classList.toggle('paneOff',!on)
    }
    localStorage.setItem(key,id)
    document.dispatchEvent(new Event('lab:pane'))
    requestAnimationFrame(()=>window.dispatchEvent(new Event('resize'))) // graficele ascunse își reiau lățimea
}
for(const button of buttons)button.onclick=()=>show(button.dataset.pane)
// coloanele apar în pagină după acest element
requestAnimationFrame(()=>{
    const saved=localStorage.getItem(key)
    show(buttons.some(b=>b.dataset.pane===saved)?saved:buttons[0].dataset.pane)
})
