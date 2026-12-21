import type { Track } from './SemiconductorView'

export type Intent = 'production' | 'shipment' | 'request' | 'release' | 'change' | 'unknown' | 'scope'
export type Answer = { text:string; refs:{stage:number; label:string}[] }
export const time = (s:string|null) => s ? s.slice(5,16).replace('-','/').replace('T',' ') : '발송 대기'
export const qty = (v:number) => v.toLocaleString('ko-KR')+'개'

// 선택 범위나 쓰기 요청은 모델 분류보다 먼저 확인한다.
export function matchIntent(question:string, {lot,product,change}:Track):Intent|null {
  const q=question.toUpperCase().replace(/\s+/g,'')
  if (/(결재해|보내줘|발송해|수정해|바꿔|등록해|승인해|적용해|반영해|삭제해|차단해|출하해|처리해|취소해|중지해|중단해)/.test(q)) return 'change'
  const ids=[lot.number,lot.order,lot.record,lot.delivery,lot.expected,lot.applied,
    product.item,change.ecr,change.mail,product.latest,...product.changes.filter(c=>c.approved && !c.sent).map(c=>c.ecn)]
  const mentions:string[]=question.toUpperCase().match(/[A-Z]+-[A-Z0-9-]*\d[A-Z0-9-]*/g) ?? []
  if (mentions.some(id=>!ids.includes(id)) || /전체|모든|다른LOT|다른로트|합계|총몇|품번별|제품별|고객별/.test(q)) return 'scope'
  if (/매출|원가|단가|급여|전화번호|연락처|이메일주소|불량률/.test(q)) return 'unknown'
  if (/버전.*(만들|만든|제작|썼|사용)|실제버전/.test(q)) return 'production'
  if (/출하|출고|고객|납품|재고|배송|출하처/.test(q)) return 'shipment'
  if (/ECR|변경사유|변경요청|변경내용|무엇이바뀌/.test(q)) return 'request'
  if (/미적용|적용여부|판정|생산|작업지시|근거|실제적용/.test(q)) return 'production'
  if (/배포|승인|메일|발송|최신/.test(q)) return 'release'
  if (product.changes.some(c=>!c.sent && mentions.includes(c.ecn))) return 'release'
  if (/ECN|적용/.test(q)) return 'production'
  return null
}

export function answerFor(intent:Intent,{lot,product,change}:Track):Answer {
  const mail = {stage:2,label:change.mail || '배포 기록'}
  const production = {stage:3,label:lot.record}
  const approval = {stage:1,label:change.ecn}
  const prefix = lot.number+' · '
  switch (intent) {
    case 'shipment':
      return lot.delivery ? {
        text:prefix+time(lot.shipped_at)+'에 '+lot.customer+'로 '+qty(lot.quantity)+'를 출하했습니다.'+
          (lot.status==='미적용'?' 구버전 생산분이므로 고객 영향 확인이 필요합니다.':''),
        refs:[production,{stage:4,label:lot.delivery}],
      } : {
        text:prefix+'출하 전표가 없습니다. 생산한 '+qty(lot.quantity)+'는 사내 재고이며 출하 고객은 없습니다.',
        refs:[production,{stage:4,label:'미출하 확인'}],
      }
    case 'request':
      return {text:change.ecr+' · 요청 사유는 ‘'+change.reason+'’입니다. 변경 내용은 ‘'+change.description+'’입니다.',
        refs:[{stage:0,label:change.ecr},approval]}
    case 'release': {
      const pending=product.changes.filter(c=>c.approved && !c.sent).map(c=>c.ecn)
      return {text:prefix+'생산 당시 기준은 '+change.ecn+'입니다. '+time(change.approved_at)+' 승인 후 '+time(change.sent_at)+
        '에 배포 메일을 발송했습니다. 현재 최신 배포는 '+product.latest+'입니다.'+
        (pending.length?' '+pending.join(', ')+'은 승인됐지만 메일이 발송되지 않아 제외했습니다.':''),
        refs:[approval,mail,production]}
    }
    case 'production': {
      const reason=lot.status==='미적용' ? '실제 적용한 '+lot.applied+'은 구버전입니다.' :
        lot.status==='확인 필요' ? '생산 기록에 적용 번호가 없어 미적용으로 단정할 수 없습니다.' :
        '실제 적용 번호가 일치합니다.'+(lot.expected!==product.latest?' '+product.latest+' 배포 전에 생산했습니다.':'')
      return {text:prefix+lot.status+'. '+time(lot.started_at)+' 생산 시작 시점의 최신 배포는 '+lot.expected+
        '입니다. '+reason,refs:[mail,production]}
    }
    case 'change': return {text:'읽기 전용입니다. 승인, 발송, 생산 변경을 실행하지 않았습니다.',refs:[]}
    case 'scope': return {text:'지금은 '+lot.number+' 한 건만 확인합니다. 다른 LOT는 흐름도에서 선택해 주세요.',refs:[]}
    default: return {text:'이 LOT의 기록으로 답을 확인하지 못했습니다. 아래 질문 중 하나를 선택해 주세요.',refs:[]}
  }
}
