// ERP의 사용 중지 설정은 검사 결과와 별개의 값이다.
export function lotStatus(disabled: boolean | undefined | null) {
  return disabled == null ? '상태 미확인' : disabled ? '사용 중지' : '중지 설정 없음'
}
