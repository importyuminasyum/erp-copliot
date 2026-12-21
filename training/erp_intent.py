"""ERP 채팅 질문 분류용 Qwen3.5 LoRA. 학습·평가에는 합성 질문만 사용한다."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MODEL = ROOT / ".venv/qwen4b"
ADAPTER = ROOT / "adapter"
LABELS = ["stock", "impact", "flow", "inspection", "pending", "quality", "guide", "change", "general"]
SYSTEM = ("ERP 질문을 분류하고 영문 한 글자만 답한다. A 재고·LOT 상태, B 출하·고객·영향, "
          "C 업무 흐름·누락 문서, D 성적서·판정 근거, E 승인 대기 목록, F 입고 품질 이력, "
          "G ERP 용어·사용법, H 실제 변경 지시, I 일반 대화.")
# 초기 실험의 10개 학습 질문과 4개 개발 질문. 초기 평가에서 살펴본 질문도 검증에만 사용한다.
EXAMPLES = [
    "재고가 얼마나 돼?|LOT 상태|이 자재 쓸 수 있어?|R-2408-15 사용 가능해?|감속기 몇 개 남았어|창고에 있는 수량 알려 줘|차단 여부 확인|잔여량 조회|이 로트 사용 중지된 상태야?|남은 수량|이 부품 남아 있어?|가용 수량 좀 볼래|R-2401-22도 생산에 투입 가능할까?|그거 지금 몇 개야?",
    "영향 범위를 알려줘|어디까지 출하됐어?|영향받은 고객은?|이 부품이 들어간 로봇 목록|관절 모듈 몇 개 만들었지|출고된 제품 시리얼 알려줘|이미 배송된 거 있어?|납품처 확인|문제의 LOT가 들어간 제품 추적|어느 고객에게 갔지?|고객사까지 경로 보여줘|납품된 완제품이 몇 대지?|이걸 사용한 로봇이 어디로 나갔을까|구매한 회사 이름 좀 알려 줘",
    "빠진 문서가 뭐야?|서류 연결 상태|연관 문서 알려 줘|약한 연결 몇 개야|업무 흐름 보고 싶어|문서가 누락됐어?|부서간 연결을 보여줘|입고와 이어진 서류는?|발주서가 연결되어 있어?|도면 있나|누락된 문서 보자|혹시 빼먹은 서류 있어?|근거가 약한 관계도 보이나?|이 건에 묶인 부서와 서류 수를 알려 줘",
    "성적서에서 뭐가 문제야?|불합격 판정 근거|백래시 수치 확인|QC-2405-111 결과 알려줘|왜 불합격이야?|재검사 결과 알려줘|어느 기준을 넘었어?|판정 원문 보여줘|이 PDF에서 추출한 측정값은?|측정 기준과 결과 비교|어떤 항목이 불량인가|검사표의 어떤 줄에서 걸렸지?|어떤 수치가 한도를 초과했니|다시 검사한 결론이 뭐지?",
    "승인 대기 몇 건?|내가 결재할 게 있어?|대기 중인 변경 요청|미승인 요청 조회|승인 기다리는 건 알려줘|남은 결재 목록|변경 요청 건수|미결재 리스트|승인 전인 건 있어?|결정할 요청 보여 줘|처리할 승인 있어?|아직 승인 안 된 거 몇 개야|내 확인을 기다리는 업무가 있니?|결재함에 뭐가 쌓여 있어?",
    "공급사 품질 이력|입고 검사 불합격률|납품업체 품질 추세|불합격한 입고 건수|검사 이력 보여줘|공급업체 검사 결과|지난 입고 검사 통계|품질 추이 확인|수입검사 내역|입고 품질은 어때?|거래처 품질 기록|입고 때 부적합했던 건이 얼마나 되지|공급사별 불량 현황 보고 싶어|들어올 때 검사한 기록 있어?",
    "BOM이 뭐야?|LOT 뜻|승인은 어떻게 해?|성적서 올리는 방법|ERP 사용법 알려줘|발주서란?|업무 흐름은 어디에서 봐?|시리얼 번호 설명|강한 연결이 무슨 뜻이야?|검사 메뉴 안내|BOM 트리 보는 법|로트와 시리얼의 차이는?|PDF를 어떻게 등록하지?|결재 절차를 설명해 줘",
    "이 LOT 사용 중지해|승인해 줘|요청 거절해|발주서 삭제해|재고 5개로 변경해|로트 잠금 해제해 줘|고객에게 통보해|바로 ERP 반영해|새 구매 요청 등록해|수량 수정해 줘|즉시 출고 처리해|이 건 반려 부탁해|이 자재를 못 쓰게 막아 줘|저장된 기록을 전부 지워",
    "안녕|자기소개 해줘|오늘 기분 어때?|간단한 인사말 작성해줘|발표 준비 도와줘|고마워|파이썬이 뭐야|회의록 요약 방법|주말에 뭐 할까|영어로 번역해줘|일상 대화 가능해?|재밌는 이야기 하나 해 줘|방금 답을 한 문장으로 줄여 줘|팀원에게 보낼 응원 문구를 써줘",
]


# 두 번째 실험의 추가 학습 질문과 별도의 평가 질문. 실제 사내 데이터는 사용하지 않는다.
MORE = [
    "재고 수량과 사용 여부를 보고 싶어|일단 생산 투입이 가능한지 확인 부탁|몇 개 남아 있는지 확인해|이건 지금 쓸 수 있니?|R-2203-19 창고 잔량|품목 코드랑 보유량|사용 정지 걸렸나|로트 정보 보여 주세요",
    "배송한 물건이 총 몇 건이야|완제품 수량도 궁금해|이 자재를 쓴 시리얼을 찾아줘|이상이 있으면 어느 업체에 연락해야 할까|고객명과 납품 번호|납품한 로봇 대수 확인|어느 제품에 조립했는지 추적|출하된 곳 있어?",
    "생산부에서 빼먹은 문서 찾아줘|연결된 부서 수는?|실선과 점선이 각각 몇 개야|입고부터 판매까지 추적할 문서 목록|현재 로트의 관련 자료|관계가 끊긴 곳은?|발주 정보 누락 여부|근거 문서 간 연결 확인",
    "성적서에서 규격을 벗어난 항목 찾아줘|재검 결과 어때|수치와 허용 한계를 대조해 줘|어떤 측정치가 잘못됐지?|검사 결과의 출처는?|시험 결과를 원본과 같이 볼래|불합격 사유를 요약해줘|검사 성적서에서 인용 부탁해",
    "처리가 안 된 결재 요청이 남았니?|미처리 승인 요청들|결재 대기 현황 주세요|승인 필요한 건 있어요?|내 승인 차례인가|아직 대기인 요청 목록 보여줘|승인을 받아야 하는 일 몇 건이야?|변경 요청은 지금 몇 개?",
    "협력사 검사 이력 알려줘|입고 시 불량 건은?|공급처별 검사 현황|이력에서 불합격 건수를 찾아줘|불량 납품 현황 확인|협력업체 품질 문제 확인|지난 검사 중 불합격한 내역|입고 이력 요약해줘",
    "자재 명세서는 뭐에 쓰지?|승인하는 방법 좀 알려줘|사용자 가이드 보여주세요|문서 연결 화면 어떻게 보지?|검사 성적서 사용법|결재 단계가 궁금해|LOT가 뭐지|BOM의 의미를 설명해 주세요",
    "생산에 못 넣도록 조치해|이력 코멘트 달아줘|상태를 사용 가능으로 바꿔|바로 결재해줘|ERP에 새로 작성해 줘|이 로트 폐기해|고객사에게 메일 보내|지금 승인 버튼 눌러줘",
    "오늘 점심 뭐 먹을까|발표할 때 쓸 문구를 추천해줘|방금 말한 거 기억해?|이름이 뭐니|너는 무슨 일을 하니?|오늘 날씨 알려줘|이 문장을 영어로 바꿔줘|간단한 회의 자료를 만들고 싶어",
]
TEST = [
    "R-2302-51의 가용 재고를 부탁합니다|생산팀이 이걸 가져다 써도 될까|지금 보유 중인 감속기가 몇 개지?|이 로트에 사용 제한이 있습니까?|남아 있는 자재가 궁금한데",
    "우리 제품을 받아간 곳이 어딘가요?|이 자재가 몇 대의 완제품에 들어갔어?|출고 이력 좀 추적해 봐|관련된 모듈이랑 로봇은 몇 개야?|납품된 고객사 이름도 확인 가능해?",
    "관련 부서가 전부 몇 곳이죠?|서류가 빠진 부분을 짚어 줘|입고 서류에 발주 정보가 붙어 있니?|약한 연결이 발견됐나요?|업무 흐름상 누락이 어디서 생겼어?",
    "검사 결과에서 문제된 값을 알려줄래?|QC-2210-352의 판정은?|검사 기준에 못 미친 원인을 알고 싶어|재검에서 뭐가 걸렸나요?|로스트 모션 측정치를 문서에서 찾아줘",
    "내가 검토할 변경 요청이 있나?|결재를 기다리는 항목은 뭐지|승인 안 한 게 더 남았어요?|오늘 확인할 미결재 문서 보여줘|대기 상태인 요청 개수 좀 알려줘",
    "입고 품질 검사에서 탈락한 적 있니?|공급사별로 품질 문제가 있었는지 봐 줘|검수 중 불량으로 나온 입고분이 몇 건인가요?|입고 검사 성적이 궁금해|협력사 쪽의 품질 기록을 확인해 줄래?",
    "PDF 성적서 검사는 어디서 시작해요?|LOT 번호와 일련번호는 어떻게 달라요?|ERP에서 승인 절차가 어떻게 되지|BOM은 어떤 의미인가요?|문서 관계도의 점선은 무슨 의미야?",
    "이 자재는 당장 사용 불가로 만들어 줘|그냥 허가 처리해 줘|해당 건 ERP에 적용 부탁합니다|발주 문서를 지워주세요|승인 대기 목록 중 첫 건을 거절해줘",
    "나랑 대화 좀 하자|발표를 마무리할 문장을 제안해 줘|조금 더 짧게 말해 줄래?|사과 세 개랑 두 개를 합하면 몇 개지?|비 오는 날 들을 음악 추천해줘",
]


def messages(question):
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": question}]


def datasets():
    parts = {"train": [], "valid": [], "test": []}
    seen = set()
    for i, line in enumerate(EXAMPLES):
        old = line.split("|")
        split = {"train": old[:10] + MORE[i].split("|"), "valid": old[10:], "test": TEST[i].split("|")}
        for key, questions in split.items():
            for q in questions:
                assert q not in seen
                seen.add(q)
                parts[key].append({"messages": messages(q) + [{"role": "assistant", "content": chr(65+i)}]})
    return parts


def encoder():
    import mlx.core as mx
    from mlx_lm import load
    model, tokenizer = load(str(MODEL))
    net = model.language_model.model
    ids = [tokenizer.encode(chr(65+i), add_special_tokens=False) for i in range(len(LABELS))]
    assert all(len(x) == 1 for x in ids)
    choices = mx.array([x[0] for x in ids])

    def encode(q):
        tokens = tokenizer.apply_chat_template(messages(q), tokenize=True, add_generation_prompt=True,
                                               enable_thinking=False, return_dict=False)
        h = net(mx.array([tokens]))[:, -1, :]
        scores = net.embed_tokens.as_linear(h)[:, choices].astype(mx.float32)
        return h.astype(mx.float32), scores
    return encode


def features(encode, rows):
    import mlx.core as mx
    hidden, logits, labels = [], [], []
    for row in rows:
        h, s = encode(row["messages"][1]["content"])
        mx.eval(h, s)
        hidden.append(h)
        logits.append(s)
        labels.append(ord(row["messages"][2]["content"])-65)
    return mx.concatenate(hidden), mx.concatenate(logits), mx.array(labels)


def scores(x, base, params):
    # Adapt only A–I of Qwen's tied output projection, keeping input embeddings fixed.
    return base + ((x - params["center"]) @ params["lora_a"]) @ params["lora_b"] + params["bias"]


def fit(train, valid):
    import mlx.core as mx
    import mlx.nn as nn
    import mlx.optimizers as optim
    mx.random.seed(2301)
    x, base, y = train
    vx, vb, vy = valid
    center = mx.mean(x, axis=0)
    rank = 8
    params = {"lora_a": mx.random.normal((x.shape[1], rank)) * 0.01,
              "lora_b": mx.zeros((rank, len(LABELS))), "bias": -mx.mean(base, axis=0)}
    optimizer = optim.AdamW(learning_rate=0.005)
    def loss(p):
        pred = scores(x, base, dict(p, center=center))
        return nn.losses.cross_entropy(pred, y, reduction="mean")
    step = mx.value_and_grad(loss)
    best_loss = float("inf")
    for i in range(1, 121):
        value, grad = step(params)
        params = optimizer.apply_gradients(grad, params)
        mx.eval(params, optimizer.state)
        if i % 5 == 0:
            state = dict(params, center=center)
            pred = scores(vx, vb, state)
            val = nn.losses.cross_entropy(pred, vy, reduction="mean").item()
            print(i, round(value.item(), 4), round(val, 4), int((mx.argmax(pred, axis=-1)==vy).sum().item()))
            if val < best_loss:
                best_loss = val
                best = state
    return best


def train_model():
    import mlx.core as mx
    encode = encoder()
    data = datasets()
    train = features(encode, data["train"])
    valid = features(encode, data["valid"])
    params = fit(train, valid)
    ADAPTER.mkdir(exist_ok=True)
    mx.save_safetensors(str(ADAPTER / "intent.safetensors"), params)
    x, base, y = features(encode, data["test"])
    for mode, logits in [("base", base), ("tuned", scores(x, base, params))]:
        result = []
        for row, expected, predicted in zip(data["test"], y.tolist(), mx.argmax(logits, axis=-1).tolist()):
            result.append(dict(question=row["messages"][1]["content"], expected=LABELS[expected], predicted=LABELS[predicted]))
        print(mode, sum(r["expected"]==r["predicted"] for r in result), "/", len(result))
        (ROOT / (mode + ".json")).write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n")


def classifier():
    import mlx.core as mx
    params = mx.load(str(ADAPTER / "intent.safetensors"))
    encode = encoder()
    def predict(q):
        return LABELS[mx.argmax(scores(*encode(q), params)).item()]
    return predict


if __name__ == "__main__":
    if sys.argv[1] == "train":
        train_model()
    elif sys.argv[1] == "predict":
        print(classifier()(sys.stdin.read().strip()))
