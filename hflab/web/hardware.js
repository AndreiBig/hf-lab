function hardwareIcon(key, value){
 const repeat=(n,draw)=>Array.from({length:n},(_,i)=>draw(i)).join('')
 const fan=x=>`<g transform="translate(${x} 39)"><circle r="15"/><g class="turbine">${repeat(7,i=>`<path transform="rotate(${i*360/7})" d="M0 3Q-7 9 0 13L4 11Q0 9 2 3Z"/>`)}</g><circle r="3" fill="currentColor"/></g>`
 const parts={
  CPU:()=>`<g transform="translate(52 39) scale(1 .63) rotate(45)">
  ${repeat(4,i=>`<g transform="rotate(${90*i})">${repeat(7,j=>`<path d="M${j*6-18} -24v-${j%2?7:13}"/>`)}</g>`)}
  <rect x="-24" y="-24" width="48" height="48" rx="5"/><rect x="-18" y="-18" width="36" height="36" rx="3"/><rect class="die" x="-11" y="-11" width="22" height="22"/></g>`,
  GPU:()=>`<g transform="translate(0 10) skewY(-11)"><path d="M10 19h82v40H10zM10 19l7-5h82v39l-7 6M92 19l7-5M21 59v5h45v-5M4 13h6v53"/>${fan(31)}${fan(71)}</g>`,
  RAM:()=>repeat(2,i=>`<g transform="translate(${10+i*8} ${31+i*16}) skewY(-16)"><path d="M0 0h74v24H0zM0 0l4-3h74v24l-4 3M74 0l4-3"/>${repeat(6,j=>`<rect x="${5+j*11}" y="4" width="8" height="13"/>`)}<path stroke-dasharray="2 2" stroke-width="4" d="M4 21h66"/></g>`),
  VRAM:()=>repeat(4,i=>`<path transform="translate(52 ${50-i*9})" fill-opacity="${value>=(4-i)*25?.48:.12}" d="M-31 0 0-15 31 0 31 6 0 21-31 6Z M-31 0 0 15 31 0M0 15v6"/>`)
 }
 return `<svg class="silicon" viewBox="0 0 104 80" aria-hidden="true" fill="currentColor" fill-opacity=".16" stroke="currentColor" stroke-linejoin="round" stroke-width="1.25" style="--cycle:${4-value*.034}s">${parts[key]()}</svg>`
}
