"""Refresh view data only while its page is being used."""
import json

import gradio as gr


def view_timer(*routes: str, seconds=1, on_entry=False, pane=None):
    """Like Timer.tick, but stop polling after navigating away.

    Jobs run independently on the server. Global telemetry still tracks them.
    """
    script = """
    const routes = new Set(ROUTES), pane=PANE
    let timer, entry
    function update(){
        clearInterval(timer)
        clearTimeout(entry)
        const active=document.querySelector('#sections [data-tab-id][aria-selected=true]')
        if(!document.hidden && routes.has(active?.dataset.tabId)&&
           (!pane||document.querySelector('[data-pane="'+pane+'"]')?.getAttribute('aria-pressed')==='true')){
            if(ON_ENTRY)entry=setTimeout(()=>trigger('enter'),350)
            timer=setInterval(()=>trigger('tick'), PERIOD)
        }
    }
    const nav=document.querySelector('#sections [role=tablist]')
    const observer=new MutationObserver(update)
    if(nav)observer.observe(nav,{subtree:true,attributes:true,attributeFilter:['aria-selected']})
    if(pane)document.addEventListener('lab:pane',update)
    document.addEventListener('visibilitychange',update)
    update()
    return ()=>{
        clearInterval(timer)
        clearTimeout(entry)
        observer.disconnect()
        if(pane)document.removeEventListener('lab:pane',update)
        document.removeEventListener('visibilitychange',update)
    }
    """
    return gr.HTML('', elem_classes=['viewTimer'], container=False,
                   js_on_load=script.replace('ROUTES', json.dumps(routes)).replace('PANE', json.dumps(pane))
                   .replace('PERIOD', str(int(seconds * 1000))).replace('ON_ENTRY', json.dumps(on_entry)))


def view_entry(route, pane=None):
    """Run a view's data refresh after its first paint, only if still selected."""
    script = """
    const route=ROUTE, pane=PANE
    let selected=false, frame, pending
    function update(){
        const active=document.querySelector('#sections [data-tab-id][aria-selected=true]')
        const current=active?.dataset.tabId===route&&(!pane||
            document.querySelector('[data-pane="'+pane+'"]')?.getAttribute('aria-pressed')==='true')
        if(current===selected)return
        selected=current
        cancelAnimationFrame(frame)
        clearTimeout(pending)
        if(current)frame=requestAnimationFrame(()=>{
            pending=setTimeout(()=>trigger('enter'),80)
        })
    }
    const observer=new MutationObserver(update)
    const nav=document.querySelector('#sections [role=tablist]')
    if(nav)observer.observe(nav,{subtree:true,attributes:true,attributeFilter:['aria-selected']})
    document.addEventListener('lab:pane',update)
    update()
    return ()=>{
        cancelAnimationFrame(frame)
        clearTimeout(pending)
        observer.disconnect()
        document.removeEventListener('lab:pane',update)
    }
    """
    return gr.HTML('', elem_classes=['viewTimer'], container=False,
                   js_on_load=script.replace('ROUTE', json.dumps(route)).replace('PANE', json.dumps(pane)))
