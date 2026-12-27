# AI 쇼호스트 1단계 PoC (로컬)

채팅을 치거나 마이크로 말하면 AI 쇼호스트가 한국어 음성으로 바로 답합니다.
LLM은 로컬 Ollama, 음성 인식과 음성 합성은 Chrome 내장 Web Speech API(ko-KR)를 씁니다.

## 준비 (처음 한 번)

1. **Ollama 설치와 모델 받기** (PowerShell)
   ```powershell
   winget install --id Ollama.Ollama -e
   ollama pull gemma3:4b
   ```
   답변이 느리면 더 작은 모델 `qwen2.5:3b`를 받고 `.env`의 `OLLAMA_MODEL`을 바꾸세요.

2. **파이썬 가상환경** (D:\ai-showhost에서. 이미 만들어져 있으면 건너뛰세요)
   ```powershell
   cd D:\ai-showhost
   py -3.10 -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```

3. **설정 파일**
   ```powershell
   copy .env.example .env
   ```
   `.env`는 서버에서만 읽고, 브라우저로는 보내지 않습니다. `.gitignore`에 들어 있습니다.

## 실행

```powershell
cd D:\ai-showhost
.\.venv\Scripts\python.exe -m uvicorn server.main:app --port 8000
```

Chrome에서 <http://localhost:8000> 을 여세요. 마이크를 처음 쓸 때 권한을 허용해야 합니다.

Ollama 없이 화면과 흐름만 볼 때는 `.env`에 `LLM_PROVIDER=fake`를 넣으세요. 정해진 문장으로 답합니다.

## 테스트

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```
가짜 LLM으로 돌기 때문에 Ollama가 없어도 됩니다. 문장 분할, 숫자와 혜택 필터, 가격·구성 문장, 큐 순서, 마이크 끼어들기, 말 멈추기, 그대로 읽기, 오류 안내를 확인합니다.

## 화면

- 왼쪽: 직접 그린 SVG 캐릭터(말할 때 입이 움직임), 자막, "AI 가상인물" 표시, 상품명과 가격 띠
- 오른쪽: 채팅창, 마이크 버튼, 말 멈추기 버튼, 마이크 모드("AI가 대답하기" / "내 말 그대로 읽기"), 대기 건수, **첫 음성까지 ms**

## 동작 규칙

| 항목 | 동작 |
|---|---|
| 빠른 첫 음성 | LLM이 답변을 다 만들기 전에 완성된 문장부터 바로 읽습니다 |
| 받음말 | 질문을 받으면 "네, 고객님!" 같은 짧은 받음말을 바로 읽고, 그동안 모델이 답을 만듭니다. 가격·구성 질문은 서버 문장이 바로 나오므로 받음말을 생략합니다. `.env`의 `QUICK_ACK=0`으로 끌 수 있습니다. 화면에는 받음말까지 걸린 시간(큰 숫자)과 답변 첫 문장 도착 시간, 답변 첫 음성 시간이 따로 표시됩니다 |
| 답변 길이 | 쇼호스트 말투 2~3문장. 3문장이 되면 생성을 멈춥니다 |
| 상품 정보 | 가격이나 구성을 물으면 서버가 `data/products.json` 값으로 첫 문장을 직접 만듭니다. LLM 문장에 파일에 없는 숫자(원, %, 개, kg 등)나 혜택(무료 배송, 증정, 적립 등)이 나오면 "확인 후 안내드리겠습니다"로 바꿉니다 |
| 없는 정보 | "확인 후 안내드리겠습니다"로 답합니다 |
| 채팅이 몰릴 때 | 큐에 쌓고 순서대로 답합니다. 브라우저가 앞 답변을 다 읽은 뒤에 다음 답변을 시작합니다 |
| 마이크 우선 | 마이크 입력은 지금 하던 말을 끊고 대기 중인 채팅보다 먼저 처리합니다 |
| 에코 방지 | AI가 말하는 동안에는 음성 인식을 멈추고, 말이 끝나면 다시 듣습니다. 말하는 중에 마이크 버튼(끼어들기)을 누르면 말을 끊고 바로 듣습니다 |
| 말 멈추기 | 지금 답변의 생성과 발화만 멈춥니다. 대기 중인 채팅은 이어서 처리합니다 |
| 내 말 그대로 읽기 | LLM을 거치지 않고 인식된 원문을 그대로 읽습니다 |
| 지연 시간 | 채팅 전송 또는 음성 인식 완료 시점부터 첫 음성이 나올 때까지를 ms로 표시합니다 |

## 구조

```
server/
  main.py       FastAPI 앱, 페이지 서빙, /ws WebSocket, /api/health, /api/product
  session.py    연결별 큐(마이크 우선), 문장 스트리밍, 멈추기·끼어들기
  llm.py        LLM provider (Ollama, 테스트용 fake). Claude/OpenAI는 같은 stream()으로 추가
  prompt.py     쇼호스트 프롬프트, 가격·구성 문장, 숫자·혜택 필터
  sentences.py  스트리밍 텍스트를 문장 단위로 자르기
  config.py     .env 읽기
web/
  index.html, style.css, app.js
  tts.js        TTS 어댑터 (Web Speech). ElevenLabs 등으로 바꿀 때 이 파일만 교체
  avatar.js     아바타 어댑터 (SVG). LiveAvatar 등으로 바꿀 때 이 파일만 교체
data/products.json  가상 상품 1개
tests/test_server.py
```

### WebSocket 규격 (`ws://localhost:8000/ws`)

브라우저 → 서버
- `{"type":"input","id","source":"chat"|"mic","mode":"answer"|"echo","text"}`
- `{"type":"stop","id"}`: 지금 처리 중인 id일 때만 멈춤
- `{"type":"mic_start"}` / `{"type":"mic_end"}`: 끼어들기로 큐를 잠시 멈춤 / 재개 (15초 뒤 자동 재개)
- `{"type":"speaking","id"}`: 아직 읽는 중이라는 신호 (대기 시간 연장)
- `{"type":"spoken","id"}`: 다 읽었다는 신호. 이걸 받아야 다음 큐 항목 시작 (60초 폴백)

서버 → 브라우저
- `queued`, `start`, `sentence{index,text,ack?}`(받음말은 `ack:true`, `index:-1`), `done`, `stopped{reason:"stop"|"interrupt"}`, `error{message}`
- 필터를 거치지 않은 LLM 토큰은 브라우저로 보내지 않습니다. 자막과 음성은 필터를 통과한 `sentence`만 씁니다.

## 교체 포인트

- **LLM**: `server/llm.py`에 `stream(system, messages)`을 가진 클래스를 추가하고 `make_provider()`에 등록한 뒤 `.env`의 `LLM_PROVIDER`를 바꿉니다. API 키는 `.env`에만 둡니다.
- **TTS**: `web/tts.js`와 같은 메서드(`speak`, `cancel`, `hasPending`, `onStart`, `onEnd`, `onIdle`)를 가진 클래스로 바꿉니다. 키가 필요한 TTS는 서버에서 호출해 오디오만 브라우저로 보내세요.
- **아바타**: `web/avatar.js`와 같은 메서드(`setSpeaking`, `pulse`)를 가진 클래스로 바꿉니다.

## 사람이 직접 확인할 항목 (마이크·소리)

1. 마이크 버튼을 누르고 말하면 인식되어 채팅창에 "나 (마이크)"로 올라오는지
2. AI 답변이 한국어 음성으로 자연스럽게 나오는지 (속도, 볼륨)
3. AI가 말하는 동안 자기 목소리를 다시 인식하지 않는지 (스피커로 들어도)
4. "내 말 그대로 읽기" 모드에서 말한 내용이 그대로 읽히는지
5. AI가 말하는 중에 "끼어들기"를 누르면 바로 끊기고 내 말을 먼저 처리하는지
6. "말 멈추기"를 누르면 바로 멈추고, 대기 중인 채팅은 이어서 답하는지
7. 입 모양이 말할 때만 움직이는지, 첫 음성까지 ms가 표시되는지
