import {areas,place} from '../../../frontend/src/spaceModel.ts'

export function makeSpace(cells,edges) {
  const zones=Object.keys(areas).flatMap(key=>{
    const group=cells.filter(x=>x.area===key)
    if (!group.length) return []
    return [{key,...areas[key],detail:group.length+'건',blocks:place(key,group)}]
  })
  return {zones,edges}
}
export function caseSpace(flow){
  const teams={설계:'design',생산:'product',구매:'supply',품질:'quality',영업:'sales'}
  const byKind={item:'design',receipt:'material',production:'product',work_order:'assembly',lot:'material',
    purchase_order:'supply',incoming_inspection:'quality',sales_order:'sales',delivery:'delivery',design_change:'design'}
  const nodes=flow.steps.map((s,i)=>({
    id:String(i),area:byKind[s.kind]||teams[flow.team],kind:'doc',title:s.number||s.label,
    detail:s.label,search:[s.label,s.number,...s.facts].join(' '),dept:flow.team,
    status:s.state==='attention'?'issue':s.state!=='confirmed'||s.approval_pending?'attention':'record'
  }))
  return makeSpace(nodes,nodes.slice(1).map((n,i)=>({source:String(i),target:n.id,kind:'trace'})))
}
