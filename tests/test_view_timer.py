"""Client timer lifecycle without any network requests or real browser state."""
import shutil
import subprocess

import pytest

from hflab.polling import view_timer


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js unavailable")
def test_view_timer_lifecycle():
    script = view_timer("testare", seconds=2, on_entry=True).js_on_load
    harness = """
const assert = require('node:assert/strict')
let selected='dashboard', observer, onVisibility, count=0
const timers=new Set(),pending=new Set()
function setTimeout(fn,ms){assert.equal(ms,350);pending.add(fn);return fn}
function clearTimeout(fn){pending.delete(fn)}
function setInterval(fn,ms){assert.equal(ms,2000); timers.add(fn); return fn}
function clearInterval(fn){timers.delete(fn)}
class MutationObserver {
    constructor(fn){observer=fn}
    observe(){}
    disconnect(){observer=null}
}
const document={
    hidden:false,
    querySelector(){return {dataset:{tabId:selected}}},
    addEventListener(type,fn){onVisibility=fn},
    removeEventListener(type,fn){assert.equal(onVisibility,fn);onVisibility=null}
}
function trigger(type){assert.equal(type,'tick');count++}
const dispose=(()=>{
""" + script + """
})()
assert.equal(timers.size,0)
selected='testare';observer();observer()
assert.equal(timers.size,1)
assert.equal(pending.size,1)
for(const fn of timers)fn()
assert.equal(count,1)
document.hidden=true;onVisibility()
assert.equal(timers.size,0)
document.hidden=false;onVisibility()
assert.equal(timers.size,1)
selected='modele';observer()
assert.equal(pending.size,0)
assert.equal(timers.size,0)
selected='testare';observer()
assert.equal(timers.size,1)
dispose()
assert.equal(pending.size,0)
assert.equal(timers.size,0)
assert.equal(observer,null)
assert.equal(onVisibility,null)
"""
    subprocess.run(["node", "-e", harness], check=True, timeout=10)


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js unavailable")
def test_entry_refresh_only_for_visible_pane():
    from hflab.polling import view_entry

    script = view_entry("teste", "benchPane").js_on_load
    harness = """
const assert=require('node:assert/strict')
let route='dashboard', pane='comparePane', change, onPane, calls=0
const frames=new Set(), pending=new Set()
function requestAnimationFrame(fn){frames.add(fn);return fn}
function cancelAnimationFrame(fn){frames.delete(fn)}
function setTimeout(fn){pending.add(fn);return fn}
function clearTimeout(fn){pending.delete(fn)}
function run(tasks){for(const fn of tasks)fn();tasks.clear()}
function trigger(event){assert.equal(event,'enter');calls++}
class MutationObserver{
    constructor(fn){change=fn}
    observe(){}
    disconnect(){change=null}
}
const document={
    querySelector(s){
        if(s.includes('data-pane'))return {getAttribute:()=>String(s.includes(pane))}
        return {dataset:{tabId:route}}
    },
    addEventListener(name,fn){onPane=fn},
    removeEventListener(name,fn){assert.equal(onPane,fn);onPane=null}
}
const dispose=(()=>{
""" + script + """
})()
route='teste';change()
assert.equal(frames.size,0)
pane='benchPane';onPane();onPane()
assert.equal(frames.size,1)
run(frames)
assert.equal(calls,0)
route='dashboard';change()
run(pending)
assert.equal(calls,0)
route='teste';change();run(frames);run(pending)
assert.equal(calls,1)
pane='comparePane';onPane();pane='benchPane';onPane()
dispose()
assert.equal(frames.size,0)
assert.equal(onPane,null)
assert.equal(change,null)
"""
    subprocess.run(["node", "-e", harness], check=True, timeout=10)
