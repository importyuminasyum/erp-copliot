// SVG viewBox units shrink inside split panes. Work in screen pixels to keep
// captions readable without changing node coordinates or the projection model.
const viewers = new WeakMap()

function layout(svg) {
  const scale=svg.getScreenCTM()?.a
  if (!scale || !svg.clientWidth) return
  const captions=[...svg.querySelectorAll('[data-caption]')]
  svg.style.setProperty('--caption', Math.max(14,12.5/scale)+'px')
  const boxes=captions.map(el=>[...el.querySelectorAll('text')].map(t=>t.getBBox()))
  captions.forEach((el,i)=>{
    const lines=boxes[i]
    const left=Math.min(...lines.map(b=>b.x))-6
    const top=Math.min(...lines.map(b=>b.y))-4
    const rect=el.querySelector('rect')
    rect.setAttribute('x', left)
    rect.setAttribute('y', top)
    rect.setAttribute('width', Math.max(...lines.map(b=>b.x+b.width))-left+6)
    rect.setAttribute('height', Math.max(...lines.map(b=>b.y+b.height))-top+4)
  })
  const bounds=svg.getBoundingClientRect()
  const occupied=[...svg.querySelectorAll('[data-cube]')].map(el=>el.getBoundingClientRect())
  const candidates=captions.map(el=>({el,box:el.getBoundingClientRect(),rank:Number(el.dataset.caption)}))
  for (const {el,box:b} of candidates.sort((a,b)=>a.rank-b.rank)) {
    const overlaps=occupied.some(r=>b.left<r.right+2 && b.right+2>r.left && b.top<r.bottom+2 && b.bottom+2>r.top)
    const fits=b.left>=bounds.left && b.right<=bounds.right && b.top>=bounds.top && b.bottom<=bounds.bottom
    const hidden=overlaps||!fits
    el.style.visibility=hidden?'hidden':'visible'
    if(!hidden) occupied.push(b)
  }
}
export const vCaptions={
  mounted(el){
    layout(el)
    let frame
    const schedule=()=>{
      cancelAnimationFrame(frame)
      frame=requestAnimationFrame(()=>layout(el))
    }
    const observer=new ResizeObserver(schedule)
    observer.observe(el)
    document.fonts.ready.then(()=>{if(viewers.has(el))schedule()})
    viewers.set(el,{schedule,stop(){observer.disconnect();cancelAnimationFrame(frame)}})
  },
  updated(el){viewers.get(el)?.schedule()},
  unmounted(el){viewers.get(el)?.stop();viewers.delete(el)}
}
