// Gradio folosește etichetele și ca valori. Înlocuim numai reprezentarea vizuală.
function installIcons() {
 const paths = new Map()
 function add(keys, d, color = 'var(--a)') {
   for (const key of keys) paths.set(key, {d,color})
 }
 add('✅✓', 'M3 12l6 6L21 5','#44dcaa')
 add('❌', 'M5 5l14 14M19 5L5 19','#ff787e')
 add('⚠', 'M12 2L1 21h22zM12 9v5m0 3v1','#ffc85d')
 add('🚫','M20 12a8 8 0 1 1-16 0 8 8 0 1 1 16 0M6 6l12 12','#ff787e')
 add('🔎','M16 10a6 6 0 1 1-12 0 6 6 0 1 1 12 0l6 11')
 add('🎯⏱','M21 13a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 13l4-4M9 1h6')
 add('💻🎮🪟','M2 4h20v13H2zM12 17v4M7 21h10')
 add('🧠🐍🦙🧩','M5 5h14v14H5zM9 9h6v6H9zM9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3M19 9h3m-3 6h3')
 add('⚡','M14 2L4 14h7l-1 8 10-13h-7z')
 add('📁📂','M2 6V4h7l3 3h10v13H2zM2 10h20')
 add('💽💾','M5 4h14l3 10v6H2v-6zM2 14h20M6 17h3')
 add('🔌','M8 3v5m8-5v5M5 8h14v4q0 6-7 6t-7-6zM12 18v4')
 add('🧪','M8 2h8m-6 0v8L3 21h18l-7-11V2M8 14h8')
 add('🗑🧹','M3 6h18M6 6l1 15h10l1-15M9 6V3h6v3M10 10v7m4-7v7')
 add('💬💭','M2 4h20v13H9l-6 5zM7 9h10M7 13h6')
 add('🖼','M2 3h20v18H2zM3 18l6-7 4 4 4-5 5 7M15 7h1')
 add('👁','M1 12Q12-4 23 12 12 28 1 12M15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0')
 add('🎬','M2 4h20v16H2zM2 9h20M8 4L5 9m10-5-3 5m9-5-3 5')
 add('🎙','M9 5a3 3 0 1 1 6 0v6a3 3 0 1 1-6 0zM5 10q0 8 7 8t7-8M12 18v4')
 add('🔊','M3 9h4l6-5v16l-6-5H3zM17 8q4 4 0 8M20 5q6 7 0 14')
 add('🔐🔒','M4 10h16v11H4zM7 10V7a5 5 0 1 1 10 0v3M12 14v3')
 add('⬇📥','M12 2v14l-6-6m6 6 6-6M3 20h18')
 add('⬆📤','M12 16V2l-6 6m6-6 6 6M3 20h18')
 add('▶⏭','M5 3l14 9-14 9z')
 add('⏸','M8 4v16M16 4v16')
 add('⏹⬜','M4 4h16v16H4z')
 add('⏏','M3 15l9-11 9 11zM3 20h18')
 add('⏳','M5 2h14M5 22h14M7 2v5l10 10v5M17 2v5L7 17v5')
 add('📋📓📚','M4 3h16v18H4zM8 8h8M8 12h8M8 16h4')
 add('🌍🌐🇷','M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M2 12h20M12 2q-9 10 0 20 9-10 0-20')
 add('🧮➕','M4 7h7M7 4v7M14 7h6M4 17h6M14 15h6m-6 4h6')
 add('📐','M3 3v18h18zM7 13v4h4z')
 add('🏷','M3 3h9l10 10-9 9L3 12zM8 8h1')
 add('✏📝','M3 21l1-6L17 2l5 5L9 20zM14 5l5 5')
 add('🔗📎','M9 15l6-6M6 12l-2 2a4 4 0 0 0 6 6l3-3M12 6l2-2a4 4 0 0 1 6 6l-3 3')
 add('🕒','M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M12 6v6l5 3')
 add('🎓','M2 9l10-5 10 5-10 5zM6 11v6q6 4 12 0v-6m4-2v8')
 add('📦','M3 7l9-5 9 5v10l-9 5-9-5zM3 7l9 5 9-5M12 12v10M8 4l9 5')
 add('🚀','M6 14Q10 3 21 3q0 11-11 15zM9 10H5l-3 5 5-1m7 1v4l-5 3 1-5M6 18l-3 3M17 9a2 2 0 1 1-4 0 2 2 0 1 1 4 0')
 add('👍','M3 10h4v11H3zM7 10l5-8q3 0 2 7h6q2 0 1 4l-2 8H7')
 add('👎','M3 14h4V3H3zM7 14l5 8q3 0 2-7h6q2 0 1-4l-2-8H7')
 add('🩺','M6 3H3v5a5 5 0 0 0 10 0V3h-3M8 13v2a6 6 0 0 0 12 0v-3m2-2a2 2 0 1 1-4 0 2 2 0 1 1 4 0')
 add('⚖','M12 2v19M6 21h12M3 6h18M5 6l-4 9h8zM19 6l-4 9h8z')
 add('👉☝','M3 12h18l-7-7m7 7-7 7')
 add('ℹ','M12 8v.1M12 12v5M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0')
 for(const [key,color] of Object.entries({'🔵':'#559eff','🟣':'#b285ff','🟢':'#44dcaa','🟡':'#ffc85d','🔴':'#ff787e','⚪':'#98adc2'}))
   add(key,'M19 12a7 7 0 1 1-14 0 7 7 0 1 1 14 0M15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0',color)
 const tokens=new RegExp('(['+[...paths.keys()].join('')+'](?:️|🇴)?)','u')
 const rendered=new WeakMap()
 function draw(node) {
   if(!rendered.has(node)&&!tokens.test(node.data))return
   const parent=node.parentElement
   if(!parent||parent.closest('svg,textarea,script,style,.lab-inline,pre,.message,.user,.bot,[contenteditable=true]'))return
   if(rendered.has(node)){
     if(!node.data)return
     rendered.get(node).remove()
     rendered.delete(node)
   }
   if(!tokens.test(node.data))return
   const wrapper=document.createElement('span')
   wrapper.className='lab-inline'
   node.data.split(tokens).forEach((value,i)=>{
     if(i%2===0){wrapper.append(value);return}
     const {d,color}=paths.get([...value][0])
     const svg=document.createElementNS('http://www.w3.org/2000/svg','svg')
     svg.setAttribute('viewBox','0 0 24 24')
     svg.setAttribute('aria-hidden','true')
     svg.style.color=color
     const path=document.createElementNS(svg.namespaceURI,'path')
     path.setAttribute('d',d)
     svg.append(path)
     wrapper.append(svg)
   })
   node.before(wrapper)
   rendered.set(node,wrapper)
   node.data=''
 }
 function visit(node){
   if(node.nodeType===3)return draw(node)
   if(node.nodeType!==1||node.matches('svg,.lab-inline'))return
   const walker=document.createTreeWalker(node,NodeFilter.SHOW_TEXT)
   while(walker.nextNode())draw(walker.currentNode)
 }
 visit(document.body)
 new MutationObserver(records=>{
   for(const record of records){
     if(record.type==='characterData')draw(record.target)
     else{
       record.removedNodes.forEach(n=>rendered.get(n)?.remove())
       record.addedNodes.forEach(visit)
     }
   }
 }).observe(document.body,{subtree:true,characterData:true,childList:true})
}
installIcons()
