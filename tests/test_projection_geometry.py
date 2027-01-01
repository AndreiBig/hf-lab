"""Exercise the actual dashboard geometry without starting a browser or a model."""
import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js unavailable")
def test_projection_geometry():
    script = (Path(__file__).parents[1] / "hflab/web/projections.js").read_text()
    source = script.split("const syncProjections=(()=>{", 1)[1].split(" const cards=new Map()", 1)[0]
    subprocess.run(["node"], input=source + """
const assert=require('node:assert/strict')
const ctx=new Proxy({}, {get:(_,key)=>key==='createRadialGradient'||key==='createLinearGradient'
 ? ()=>({addColorStop(){}}) : (...args)=>args.forEach(v=>{if(typeof v==='number')assert(Number.isFinite(v))})})
const root={dataset:{lab:'JARVIS'}}
const keys='CPU GPU RAM VRAM search library compare bench batch night network voice dialog book train prefs look account system strata ollama llama.cpp vllm jan lmstudio sglang docker-model-runner lemonade hflab unsloth openwebui'.split(' ')
for(const key of keys){
 const model={...mesh(key),key,ctx,w:192,h:148,color:'#69bcff',card:{classList:{contains:()=>true}},x:0,y:0}
 assert(model.faces.length>0,key)
 for(const turn of [0,Math.PI/2,Math.PI,4.7]){
   model.turn=turn
   draw(model,1.3)
   assert(model.points.every(p=>p.every(Number.isFinite)),key)
   assert(model.faces.every(f=>Number.isFinite(f.z)&&Number.isFinite(f.light)),key)
 }
}
""", text=True, check=True, timeout=15)


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js unavailable")
def test_cosmos_all_palettes():
    import json
    import re
    web = Path(__file__).parents[1] / "hflab/web"
    colors = re.findall(r'data-lab=(\w+)\].*?--a:(#\w+);--b:(#\w+)', (web / "themes.css").read_text())
    assert len(colors) == 6
    dashboard = (web / "dashboard.js").read_text()
    glow = dashboard[dashboard.index("    function glow("):dashboard.index("    ctx.font='11px monospace'")]
    source = (web / "cosmos.js").read_text()
    subprocess.run(["node"], input="""
const assert=require("node:assert/strict")
const tau=Math.PI*2,yaw=.4,pitch=.2,spin=.45,orbitTime=13,time=4,visible=true
const element={querySelector:()=>({addEventListener(){}})}
const document={createElement:()=>({setAttribute(){},replaceChildren(){}})}
const reactor={querySelector:()=>({append(){}})},root={dataset:{effects:'on'}}
const Option=class {}
const ctx=new Proxy({}, {get:(_,key)=>{
 if(key==='getTransform')return ()=>({a:130,d:130,e:120,f:120})
 if(key==='createRadialGradient')return ()=>({addColorStop:(i,c)=>assert.match(c,/^#[0-9a-f]{6}([0-9a-f]{2})?$/i)})
 return (...args)=>args.forEach(v=>{if(typeof v==='number')assert(Number.isFinite(v))})
}})
""" + source + glow + """
receive({detail:{planets:['One','qwen3.5-9b-Q4_K_M','Two'],held:['Ollama: qwen3.5:9b'],GPU:68,VRAM:80.8}})
assert.equal(chosen,1)
let mode,a,b
for([mode,a,b] of """ + json.dumps(colors) + """){
 for(const t of [0,.5,10]){
   atmosphere(ctx,800,400,t,400,200,130)
   quantum(ctx,130,t,glow,dot)
   universe(ctx,130,t,glow,dot)
   orbitMeters(ctx,130,t)
   assert.equal(locations.length,3)
 }
}
""", text=True, check=True, timeout=15)
