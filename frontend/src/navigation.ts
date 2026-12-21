export const pageLabels = {
  home: '업무 홈',
  flow: '업무 흐름 보기',
  impact: '제품·고객 추적',
  quality: '공급사 품질 이력',
  bom: '부품 구성표 (BOM)',
  chat: 'AI에게 질문하기',
  agent: '성적서 검사',
  compare: '구매 문서 대조',
  scan: '스캔 문서 검토',
  requests: '변경 요청',
  audit: '감사 기록',
  accuracy: 'AI 정확도',
} as const

export type Page = keyof typeof pageLabels
