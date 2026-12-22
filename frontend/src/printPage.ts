// 서버에서 본문과 표만 추린 ERP 인쇄본을 앱과 격리된 읽기 전용 문서로 표시한다.
export function printPage(body: string, zoom: number) {
  return `<!doctype html><html lang="ko"><head><meta charset="utf-8">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
    <style>
      body{margin:0;padding:14px;color:#172941;font:13px/1.5 system-ui,sans-serif;zoom:${zoom}%}
      h2{font-size:17px;margin:0 0 12px;border-bottom:2px solid #344967;padding-bottom:8px}
      h2 small{font:12px monospace} .section-break{display:flex;flex-wrap:wrap;gap:8px 16px;margin-bottom:10px}
      .column-break{flex:1 1 180px;min-width:0;overflow-wrap:anywhere}
      .data-field{color:#51617a;margin-bottom:8px}.value{color:#101c2c;font-weight:550}
      table{border-collapse:collapse;width:100%;font-size:12px;overflow-wrap:normal}
      .column-break:has(table){overflow:auto;flex-basis:100%}
      th,td{padding:5px;border:1px solid #ccd6e3;vertical-align:top}th{background:#edf3fc}
      .text-right{text-align:right}.text-center{text-align:center}p{margin:4px 0}
    </style></head><body>${body}</body></html>`
}
