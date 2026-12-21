# 맥 점검 순서 (아직 확인 못 한 것만)

> **먼저 한 번에 자동 점검:** `./scripts/mac_check.sh` (Ollama를 켜 두면 LLM까지, 20~40분)
> 끝나면 생기는 `mac_check_result.txt` 내용을 그대로 붙여 넣어 주세요. 아래 표는 **눈으로 봐야 하는 것**(화면, PDF)만 확인하면 됩니다.

작업 공간에서는 Docker·GPU·모델 다운로드가 막혀 있어서, 아래는 맥에서 처음 확인하는 항목입니다.
결과가 다르면 화면을 캡처해서 알려 주세요. 모든 명령은 `erp-copilot` 폴더에서 실행합니다.

## 0. 최신 코드로 바꾸기 (5분)

```bash
cd "$HOME/ssafy/최종 pjt"
unzip -o ~/Downloads/erp-copilot.zip
cd erp-copilot
chmod +x erp/install.sh scripts/*.sh
docker compose -p erpcopilot -f erp/.frappe_docker/pwd.yml start
```

| 기대 결과 | 확인 |
| --- | --- |
| 1~2분 뒤 http://localhost:8080 에 ERPNext 로그인 화면 | ☐ |

## 1. 화면 켜기 — `dev.sh` (5분)

```bash
./scripts/dev.sh
```

| 기대 결과 | 확인 |
| --- | --- |
| 처음엔 "백엔드 준비", "화면 준비"가 나오고 1~3분 뒤 "백엔드 … 화면 http://localhost:5173" | ☐ |
| http://localhost:5173 왼쪽 아래 배지가 **ERPNext 실시간** (영향 연결 화면에서) | ☐ |
| Ctrl+C 하면 "끔"과 함께 둘 다 꺼짐 | ☐ |

## 2. 시연 흐름 (LLM 없이) (5분)

1. 성적서 검사 → `QC-2412-003_재검사_불합격`
2. 판정 카드의 근거 줄(`p.1 "1 백래시 …"`) 클릭 → **오른쪽에 원본 PDF가 보이는지** ← 처음 확인하는 것
3. 승인자 이름 → 승인하고 ERP 반영 → ERPNext › LOT (Batch) › R-2411-07 이 Disabled

| 기대 결과 | 확인 |
| --- | --- |
| 진행 단계 6개가 차례로 초록/주황 | ☐ |
| 원본 PDF가 화면 안에 보임 (안 보이면 브라우저 이름 알려 주기) | ☐ |
| 승인 후 ERPNext에서 R-2411-07 사용 중지 | ☐ |

끝나면 되돌리기: `erp/.venv/bin/python erp/seed/reset_demo.py && rm -rf backend/data`

## 3. 로컬 LLM (20~30분, 처음 모델 받기 포함)

Ollama 설치: https://ollama.com/download → 설치 후 **메뉴바의 Ollama 앱은 종료** (아래 스크립트가 메모리 절약 설정으로 켬)

```bash
./scripts/ollama_16gb.sh          # 다른 터미널 창. 처음엔 모델 약 3GB 받음
```

새 창에서:
```bash
backend/.venv/bin/python scripts/check_llm.py
```

| 기대 결과 | 확인 |
| --- | --- |
| "✓ 연결됨 (ollama)", "✓ 모델 있음" | ☐ |
| 표준 성적서: 백래시 1.4, 불합격 ✓ | ☐ |
| 값이 떨어진 줄(K04): 백래시 1.2, 불합격 ✓ ← 규칙은 이 값을 로스트 모션에 잘못 붙임 | ☐ |
| 쉼표 소수점(K03): 백래시 1.3, 불합격 ✓ ← 규칙은 3으로 읽음 | ☐ |
| 걸린 시간 (적어 두기): 표준 ___초 / 메모 ___초 | ☐ |

두 개 다 맞으면 20건 평가:
```bash
backend/.venv/bin/python scripts/evaluate.py
backend/.venv/bin/python scripts/evaluate.py --set hard
```

| 기대 결과 | 확인 |
| --- | --- |
| 위험한 오답 **0건** | ☐ |
| 최종 판정 ___/20 (규칙도 20/20 — 기본 세트로는 LLM 차이가 안 보임) | ☐ |
| `--set hard` 최종 판정 ___/8, 운 좋은 정답 ___건 (규칙: 5/8, 운 좋은 정답 2건) ← **LLM을 쓰는 이유는 이 숫자** | ☐ |
| 화면 › AI 정확도에 "LLM qwen3.5:4b" 칸이 생김 | ☐ |

메모리 확인 (LLM이 돌고 있을 때): `./scripts/memcheck.sh` → "System-wide memory free percentage"가 ___%

## 4. 화면에서 LLM으로 시연 (5분)

`dev.sh`를 껐다 켠 뒤 (Ctrl+C → `./scripts/dev.sh`), 성적서 검사 오른쪽 위 배지가 **LLM qwen3.5:4b**.

| 기대 결과 | 확인 |
| --- | --- |
| "값 추출 진행 중…"이 보이다가 다음 단계로 넘어감 | ☐ |
| 변경 요청 설명 문장이 자연스러운 한국어 (숫자는 1.4, 6, 2, 1 그대로) | ☐ |
| 전체 걸린 시간 ___초 | ☐ |

## 알려 주면 좋은 것

- 3번의 점수와 시간, 4번 시간 → 4B로 갈지 9B로 갈지 정함
- 원본 PDF가 안 보였으면 브라우저 이름
- 어디서든 ✖ 가 나오면 그 화면 캡처
