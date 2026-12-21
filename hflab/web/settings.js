const panel=element.querySelector('#preferenceLab')
const reduced=matchMedia('(prefers-reduced-motion: reduce)')
const switches=panel.querySelectorAll('[data-pref]')
function statusNote(){
    const eco=panel.querySelector('[data-pref=eco]').checked
    const note=panel.querySelector('.prefNote')
    note.textContent=eco?'Mod Performance activ · Animațiile sunt suspendate.':reduced.matches?
        'Animațiile sunt suspendate de preferințele sistemului.':'Preferințele de mai sus se salvează automat în acest browser.'
}
for(const input of switches){
    const key='lab.'+input.dataset.pref
    const value=localStorage.getItem(key)
    input.checked=value===null?input.dataset.pref==='boot':value==='1'
    input.onchange=()=>{
        localStorage.setItem(key,input.checked?'1':'0')
        if(input.dataset.pref==='eco')document.documentElement.classList.toggle('eco',input.checked)
        statusNote()
    }
}
for(const link of panel.querySelectorAll('[data-panel]')){
    link.onclick=()=>{
        const section=document.getElementById(link.dataset.panel)
        if(!section)return
        section.tabIndex=-1
        section.focus({preventScroll:true})
        section.scrollIntoView({block:'start'})
    }
}
statusNote()
reduced.addEventListener('change',statusNote)
return ()=>reduced.removeEventListener('change',statusNote)
