// Butonul „Dictează”: înregistrează și trimite sunetul la transcriere; textul ajunge în caseta de mesaj.
const button=element.querySelector('button')
const MAX=120
let current=null,disposed=false,safety
function idle(){
    clearTimeout(safety)
    button.disabled=false;button.textContent='Dictează';button.setAttribute('aria-pressed','false');button.title=''
}
function warn(text){idle();button.title=text;button.textContent=text;setTimeout(()=>{if(!disposed&&!current&&button.textContent===text)button.textContent='Dictează'},5000)}
function finish(discard){
    const c=current
    if(!c)return
    c.discard=discard;current=null
    clearInterval(c.tick)
    if(c.recorder?.state==='recording')c.recorder.stop()
    c.stream?.getTracks().forEach(t=>t.stop())
    if(discard)idle()
}
async function begin(){
    const c=current={chunks:[]}
    button.textContent='Permite microfonul…'
    try{
        const chosen=localStorage.getItem('lab.microphone')||''
        let stream
        try{stream=await navigator.mediaDevices.getUserMedia({audio:chosen?{deviceId:{exact:chosen}}:true})}
        catch(e){
            if(!chosen||e.name==='NotAllowedError')throw e
            stream=await navigator.mediaDevices.getUserMedia({audio:true})
        }
        if(disposed||current!==c){stream.getTracks().forEach(t=>t.stop());return}
        c.stream=stream
        const format=['audio/webm;codecs=opus','audio/ogg;codecs=opus','audio/mp4'].find(t=>MediaRecorder.isTypeSupported(t))
        const rec=c.recorder=new MediaRecorder(stream,format?{mimeType:format}:{})
        rec.ondataavailable=e=>{if(e.data.size)c.chunks.push(e.data)}
        rec.onstop=()=>{
            if(disposed||c.discard)return
            if(current===c)finish(false)
            button.disabled=true;button.textContent='Transcriu…'
            safety=setTimeout(idle,180000)
            const reader=new FileReader()
            reader.onload=()=>trigger('dictate',{audio:String(reader.result).split(',')[1]||''})
            reader.onerror=()=>warn('Înregistrarea nu a mers')
            reader.readAsDataURL(new Blob(c.chunks))
        }
        rec.start()
        const t0=performance.now()
        button.setAttribute('aria-pressed','true')
        const show=()=>{
            const s=Math.floor((performance.now()-t0)/1000)
            button.textContent='Oprește · '+s+' s'
            if(s>=MAX)finish(false)
        }
        show();c.tick=setInterval(show,250)
    }catch(e){
        if(current!==c)return
        finish(true)
        warn(e.name==='NotAllowedError'?'Microfonul nu este permis':'Microfon indisponibil')
    }
}
button.onclick=()=>current?finish(!current.recorder):begin()
const done=()=>{if(!current)idle()}
const hide=()=>{if(document.hidden&&current)finish(true)}
document.addEventListener('lab:dictated',done)
document.addEventListener('visibilitychange',hide)
if(!navigator.mediaDevices?.getUserMedia||!window.MediaRecorder){button.disabled=true;button.title='Dictarea are nevoie de localhost sau HTTPS.'}
return ()=>{disposed=true;finish(true);clearTimeout(safety);document.removeEventListener('lab:dictated',done);document.removeEventListener('visibilitychange',hide)}
