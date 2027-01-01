const panel=element.querySelector('.voiceCapture')
const start=panel.querySelector('.micStart'),label=start.querySelector('span')
const cancel=panel.querySelector('.micCancel'),select=panel.querySelector('select')
const status=panel.querySelector('small'),level=panel.querySelector('meter')
const scope=panel.querySelector('canvas'), pen=scope.getContext('2d')
const readout=panel.querySelector('output')
const bins=new Uint8Array(1024)
function paintVoice(peak, samples){
    const css=getComputedStyle(panel)
    const a=css.getPropertyValue('--a').trim(), b=css.getPropertyValue('--b').trim()
    const width=scope.width, middle=78
    pen.clearRect(0,0,width,156)
    const radius=37+peak*25
    const light=pen.createRadialGradient(80,middle,0,80,middle,radius*1.6)
    light.addColorStop(0,'white');light.addColorStop(.24,a);light.addColorStop(.53,b);light.addColorStop(1,b+'00')
    pen.fillStyle=light;pen.fillRect(0,0,160,156)
    pen.strokeStyle=a;pen.lineWidth=2
    for(let i=0;i<7;i++){
        pen.beginPath();pen.ellipse(80,middle,radius+12,12+i*4,i*.49+peak,0,Math.PI*2);pen.stroke()
    }
    const ramp=pen.createLinearGradient(165,0,width,0)
    ramp.addColorStop(0,a);ramp.addColorStop(.65,b);ramp.addColorStop(1,a)
    pen.fillStyle=ramp
    for(let i=0;i<96;i++){
        const h=samples?2+bins[Math.floor(360*(i/96)**2)]*.42:3
        pen.fillRect(165+i*(width-180)/96,middle-h/2,4,h)
    }
    pen.strokeStyle=samples?'white':a;pen.beginPath()
    for(let i=0;i<400;i++){
        const y=samples?samples[i*4]*65:Math.sin(i*.083)*Math.sin(i*.025)*12
        pen.lineTo(165+i*(width-180)/400,middle+y)
    }
    pen.stroke()
}
let scopeVisible=false
const resizeScope=new ResizeObserver(([entry])=>{
    scopeVisible=entry.contentRect.width>0
    if(!scopeVisible)return
    scope.width=Math.max(460,entry.contentRect.width*2)
    paintVoice(0)
})
resizeScope.observe(scope)
const themeScope=new MutationObserver(()=>{if(scopeVisible)paintVoice(0)})
themeScope.observe(document.documentElement,{attributes:true,attributeFilter:['data-lab']})
const devices=navigator.mediaDevices
const source=panel.closest('#mediaStudio')?'#speechClip':'#composer'
const hasFile=()=>document.querySelector(source+' [aria-label*="Remove"], '+source+' audio[src]')
let current=null,disposed=false
async function listInputs(){
    try{
        const inputs=(await devices.enumerateDevices()).filter(d=>d.kind==='audioinput'&&d.deviceId&&d.deviceId!=='default')
        const previous=localStorage.getItem('lab.microphone')||''
        select.replaceChildren(new Option('Microfon implicit',''))
        inputs.forEach((d,i)=>select.add(new Option(d.label||'Microfon '+(i+1),d.deviceId)))
        if(inputs.some(d=>d.deviceId===previous))select.value=previous
    }catch{status.textContent='Nu am putut lista microfoanele.'}
}
select.onchange=()=>{
    localStorage.setItem('lab.microphone',select.value)
    status.textContent=''
}
function finish(discard){
    const c=current
    if(!c)return
    c.discard=discard
    current=null
    clearTimeout(c.limit);clearInterval(c.tick)
    if(c.recorder?.state==='recording')c.recorder.stop()
    c.stream?.getTracks().forEach(t=>t.stop())
    c.context?.close()
    start.disabled=select.disabled=false
    label.textContent='Înregistrează'
    cancel.hidden=level.hidden=true
    level.value=0
    paintVoice(0)
    document.dispatchEvent(new CustomEvent('lab:voice',{detail:null}))
    readout.textContent='În repaus'
    panel.removeAttribute('data-recording')
    if(discard)status.textContent='Înregistrare anulată.'
}
cancel.onclick=()=>finish(true)
start.onclick=async()=>{
    if(current){finish(false);return}
    if(hasFile()){
        status.textContent='Elimină atașamentul existent înainte de înregistrare.'
        return
    }
    const c=current={chunks:[],peak:0}
    start.disabled=select.disabled=true
    cancel.hidden=false
    status.textContent='Se solicită acces la microfon…'
    try{
        const stream=await devices.getUserMedia({audio:select.value?{deviceId:{exact:select.value}}:true})
        if(disposed||current!==c){stream.getTracks().forEach(t=>t.stop());return}
        c.stream=stream
        listInputs()
        c.context=new AudioContext()
        const analyser=c.context.createAnalyser()
        analyser.fftSize=2048
        c.context.createMediaStreamSource(stream).connect(analyser)
        await c.context.resume()
        if(current!==c)return
        const samples=new Float32Array(analyser.fftSize)
        const track=stream.getAudioTracks()[0]
        track.onended=()=>{
            if(current===c){
                finish(true)
                status.textContent='Microfon deconectat. Selectează alt dispozitiv.'
            }
        }
        const format=['audio/webm;codecs=opus','audio/ogg;codecs=opus','audio/mp4'].find(t=>MediaRecorder.isTypeSupported(t))
        if(!format)throw new Error('format')
        const rec=c.recorder=new MediaRecorder(stream,{mimeType:format})
        rec.ondataavailable=e=>{if(e.data.size)c.chunks.push(e.data)}
        rec.onstop=()=>{
            if(disposed||c.discard)return
            if(current===c)finish(false)
            if(!c.chunks.length||c.peak<.0005){
                status.textContent='Nu se aude semnal. Alege alt microfon din listă și încearcă din nou.'
                return
            }
            const input=document.querySelector(source+' input[type=file]')
            if(!input||hasFile()){
                status.textContent='Nu pot adăuga înregistrarea. Verifică atașamentele.'
                return
            }
            const type=format.split(';')[0]
            const ext=type==='audio/mp4'?'m4a':type.split('/')[1]
            const transfer=new DataTransfer()
            transfer.items.add(new File(c.chunks,'microfon.'+ext,{type}))
            if(!panel.isConnected||!panel.offsetWidth)return
            input.files=transfer.files
            input.dispatchEvent(new Event('change',{bubbles:true}))
            status.textContent=''
        }
        rec.onerror=()=>{if(current===c){finish(true);status.textContent='Eroare de înregistrare. Încearcă alt microfon.'}}
        rec.start()
        const begin=performance.now()
        label.textContent='Oprește'
        panel.dataset.recording='true'
        start.disabled=level.hidden=false
        c.tick=setInterval(()=>{
            analyser.getFloatTimeDomainData(samples)
            let peak=0
            for(const x of samples)peak=Math.max(peak,Math.abs(x))
            analyser.getByteFrequencyData(bins)
            paintVoice(Math.min(1,peak),samples)
            readout.textContent=peak>.98?'Nivel prea mare':peak<.0005?'Fără semnal':Math.round(20*Math.log10(peak))+' dBFS'
            c.peak=Math.max(c.peak,peak)
            level.value=Math.sqrt(peak)
            const seconds=Math.floor((performance.now()-begin)/1000)
            document.dispatchEvent(new CustomEvent('lab:voice',{detail:{seconds,bands:[3,8,16,27,45].map(i=>bins[i])}}))
            const note=seconds>1&&c.peak<.0005?' · Fără semnal. Încearcă alt microfon.':''
            status.textContent=seconds+' / 60 s'+note
        },100)
        c.limit=setTimeout(()=>finish(false),59500)
    }catch(e){
        if(current!==c)return
        finish(true)
        status.textContent=e.name==='NotAllowedError'?'Permite accesul la microfon în browser.':'Microfon indisponibil. Verifică dispozitivul și permisiunile.'
        listInputs()
    }
}
function stopOnHide(){
    if(document.hidden&&current)finish(true)
}
document.addEventListener('visibilitychange',stopOnHide)
// The recorder is mounted with the page shell. Discover devices only
// when this particular recorder becomes visible, without requesting access.
let visible=false
const visibility=new ResizeObserver(([entry])=>{
    const shown=entry.contentRect.width>0
    if(shown===visible)return
    visible=shown
    if(!shown){
        devices?.removeEventListener('devicechange',listInputs)
        if(current)finish(true)
    }else if(devices?.getUserMedia&&window.MediaRecorder){
        devices.addEventListener('devicechange',listInputs)
        listInputs()
    }
})
visibility.observe(panel)
if(!devices?.getUserMedia||!window.MediaRecorder){
    start.disabled=true
    status.textContent='Înregistrarea necesită localhost sau HTTPS și un browser compatibil.'
}
return ()=>{document.removeEventListener('visibilitychange',stopOnHide);resizeScope.disconnect();themeScope.disconnect();disposed=true;finish(true);visibility.disconnect();devices?.removeEventListener('devicechange',listInputs)}
