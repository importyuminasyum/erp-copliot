// 기존 회귀 세트와 분리한 가상 검증용 성적서. 입력 문구와 정답을 함께 고정한다.
import { chromium } from 'playwright-core'
import { mkdir, writeFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'

const trials = [
  ['상한표', '검사 항목 하한 상한 측정값\n백래시 - 0.85 0.81\n로스트 모션 - 1.10 0.9', 0.81, '합격'],
  ['열순서', '항목 측정값 하한 상한\n백래시 1.14 - 1.05\n로스트 모션 0.61 - 0.9', 1.14, '불합격'],
  ['재검 기록', '초회 측정 백래시 1.15 arcmin (기준 1.0 arcmin 이하)\n조정 후 최종 재측정 백래시 1.21 arcmin', 1.21, '불합격'],
  ['조정 후 최종값', '초회 측정 백래시 1.13 arcmin (기준 1.0 arcmin 이하)\n조정 후 최종 재측정 백래시 0.92 arcmin', 0.92, '합격'],
  ['하한 단독', '항목 하한 상한 실측\n백래시 0.4 - 0.31', 0.31, '불합격'],
  ['미측정', '항목 하한 상한 측정값\n백래시 - 1.0 미측정\n로스트 모션 - 1.0 0.31', null, '판정 불가'],
  ['혼합 각도', 'Backlash measured 57 arcsec (maximum 0.90 arcmin)', 0.95, '불합격'],
  ['소수점 경계', '백래시 측정값 0,85 arcmin (허용 기준 0,85 arcmin 미만)', 0.85, '불합격'],
  ['불량 항목 구분', '항목 하한 상한 측정값\n백래시 - 1.5 1.32\n로스트 모션 - 0.9 0.96', 1.32, '불합격', '로스트 모션'],
  ['양쪽 경계', '항목 하한 상한 측정값\n백래시 0.30 0.90 0.75', 0.75, '합격'],
  ['하한 이탈', '항목 하한 상한 측정값\n백래시 0.30 0.90 0.25', 0.25, '불합격'],
  ['상한 이탈', '항목 하한 상한 측정값\n백래시 0.30 0.90 0.97', 0.97, '불합격'],
]
const fresh = [
  ['실측 먼저', '항목 실측 상한 하한\n백래시 0.73 0.85 -', 0.73, '합격'],
  ['범위 경계', '항목 하한 상한 측정값\n백래시 0.12 0.77 0.77', 0.77, '합격'],
  ['재측정 최종', '최초 백래시 0.97 arcmin (기준 0.95 arcmin 이하)\n세척 후 최종 재측정 백래시 0.96 arcmin', 0.96, '불합격'],
  ['각도 단위', '백래시 측정 45 arcsec (기준 0.75 arcmin 이하)', 0.75, '합격'],
  ['단측 하한', '항목 측정값 하한 상한\n백래시 0.47 0.52 -', 0.47, '불합격'],
  ['미확정', '백래시 미측정 (기준 1.0 arcmin 이하)\n로스트 모션 0.54 arcmin (기준 1.0 arcmin 이하)', null, '판정 불가'],
]
// 파서 변경을 마친 후의 일회성 검증. 기존 PDF를 다시 생성하지 않는다.
const audit = [
  ['상한 경계', '항목 상한 실측 하한\n백래시 0.68 0.68 -', .68, '합격'],
  ['실측 우선 초과', '항목 실측 상한 하한\n백래시 1.02 0.98 -', 1.02, '불합격'],
  ['하한 경계', '항목 측정값 하한 상한\n백래시 0.54 0.54 -', .54, '합격'],
  ['재검 후 이탈', '초회 백래시 0.64 arcmin (기준 0.72 arcmin 이하)\n조립 후 최종 재측정 백래시 0.79 arcmin', .79, '불합격'],
  ['단위 환산 미만', '백래시 측정값 48 arcsec (기준 0.8 arcmin 미만)', .8, '불합격'],
  ['측정 누락', '항목 하한 상한 측정값\n백래시 0.25 0.80 미측정', null, '판정 불가'],
]
const sets = process.argv.includes('--audit') ? [['audit', audit, 80]] : [['formats', trials, 10], ['reserve', fresh, 60]]
const browser = await chromium.launch({ channel: 'chrome' })
try {
  const page = await browser.newPage()
  for (const [set, cases, start] of sets) {
    const dir = fileURLToPath(new URL('../../eval/' + set + '/', import.meta.url))
    await mkdir(dir + 'reports', { recursive: true })
    const answers = []
    for (const [index, [layout, body, backlash, verdict, failed]] of cases.entries()) {
      const id = String(index + start), name = 'N' + id, doc = 'QC-2612-8' + id, lot = 'R-2612-' + id
      const title = ['조립 검증 기록', '출고 전 개별 검사표', '재검 결과 보고'][index % 3]
      const info = ['LOT 번호 ' + lot, '문서 번호 ' + doc, '품목 코드 RD-80']
      const data = index % 2 ? info.reverse().join(' / ') : info.join('\n')
      await page.setContent('<meta charset=utf-8><style>@page{margin:22mm}body{font:15px sans-serif;color:#16243a}h2{border-bottom:3px solid #306881;padding-bottom:14px}pre{font:16px/2 sans-serif;background:#f2f5fa;padding:12px}</style><h2>' + title + '</h2><pre>' + data + '</pre><p>각도 검사 · 기본 단위 arcmin</p><pre>' + body + '</pre><p>가상 문서 · 검증 전용</p>')
      if (set === 'audit') {
        await page.addStyleTag({content:'@page {size:A4 landscape;margin:13mm}body{font:16px sans-serif}h2{background:#173456;color:white;padding:16px}pre{font:18px/1.75 sans-serif;background:none;border:1px solid #9ba9c5}'})
      }
      await page.pdf({ path: dir + 'reports/' + name + '.pdf', format:'A4', preferCSSPageSize:true, printBackground:true })
      answers.push({ case:name, file:name + '.pdf', layout, doc_no:doc, lot_no:lot, item_code:'RD-80', backlash, expected_verdict:verdict, failed_items:verdict === '불합격' ? [failed || '백래시'] : [], note:layout })
    }
    await writeFile(dir + 'answers.json', JSON.stringify(answers, null, 2) + '\n')
  }
} finally { await browser.close() }
