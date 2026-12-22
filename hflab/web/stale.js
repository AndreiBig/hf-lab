// Fiecare apel spre funcțiile aplicației poartă semnătura paginii (hflab/stale.py)
(()=>{
    const send=window.fetch.bind(window),layout='__LAYOUT__'
    let stale=false
    const never=()=>new Promise(()=>{}) // pagina veche nu mai cere nimic, deci nu adună nici mesaje de eroare
    function warn(){
        if(stale)return
        stale=true
        const bar=document.createElement('div'),text=document.createElement('span'),button=document.createElement('button')
        bar.id='staleBar';bar.setAttribute('role','alert')
        text.textContent='__MESSAGE__'
        button.type='button';button.textContent='Reîncarcă pagina';button.onclick=()=>location.reload()
        bar.append(text,button);document.body.append(bar)
    }
    window.fetch=async(input,init)=>{
        const url=new URL(input?.url||input,location.href)
        if(url.origin!==location.origin||!/\/(queue\/join|run\/|api\/predict)/.test(url.pathname))return send(input,init)
        if(stale)return never()
        const headers=new Headers(init?.headers||input?.headers)
        headers.set('x-hflab-layout',layout)
        const reply=await send(input,{...init,headers})
        if(reply.status===409&&reply.headers.has('x-hflab-layout')){warn();return never()}
        return reply
    }
})()
