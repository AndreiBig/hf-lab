const buttons=[...element.querySelectorAll('[data-pane]')]
function show(id){
    for(const button of buttons){
        const on=button.dataset.pane===id
        button.setAttribute('aria-pressed',String(on))
        document.querySelector('#'+button.dataset.pane)?.classList.toggle('paneOff',!on)
    }
    localStorage.setItem('lab.pane',id)
}
for(const button of buttons)button.onclick=()=>show(button.dataset.pane)
const saved=localStorage.getItem('lab.pane')
const first=buttons.some(b=>b.dataset.pane===saved)?saved:'lookPane'
// coloanele apar în pagină după acest element
requestAnimationFrame(()=>show(first))
