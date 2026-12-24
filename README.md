# 모닝 거시·블록체인 브리핑 (0원 자동화)

매일 아침 **오전 7시 30분(KST)**에 Mac이 꺼져 있어도 **GitHub Actions(무료)**가 자동으로 실행되어:
1. Yahoo Finance에서 직전 미국 증시(S&P500·나스닥·다우)·미 10년물 금리·환율·유가·비트코인·이더리움·빅테크 7종목의 **실측 수치**를 가져오고
2. 국내외 거시경제 + 블록체인(규제·STO·RWA·스테이블코인 / 기술·개발·보안 / 해외·X발 화제) 뉴스를 수집한 뒤
3. **Google Gemini 무료 API**로 프리미엄 경제지 스타일의 한국어 심층 브리핑을 생성해
4. 신문 지면 스타일의 모바일 웹페이지(`docs/briefings/briefing-YYYYMMDD.html`, **GitHub Pages 무료**)로 발행하고
5. **텔레그램 봇**으로 `"오늘의 한 줄" + 핵심 헤드라인 + 웹페이지 링크`를 보내줍니다.

> 총 유지비: **월 0원** (GitHub Actions 무료 + GitHub Pages 무료 + Gemini API 무료 티어 + Telegram 무료)

---

## 5분 셋업 가이드

### 1단계. 텔레그램 봇 만들기 (2분)
1. 텔레그램에서 **`@BotFather`** 검색 후 `/newbot` 입력
2. 봇 이름과 아이디(`..._bot`)를 정하면 **`TELEGRAM_BOT_TOKEN`** 발급됨 → 복사
3. 방금 만든 내 봇을 검색해서 **시작(Start)** 버튼을 눌러 아무 메시지나 1개 전송
4. 브라우저에서 아래 주소 열기 (`<토큰>` 부분에 내 토큰 넣기):
   `https://api.telegram.org/bot<토큰>/getUpdates`
5. 화면에 나오는 `"chat":{"id": 123456789}` 숫자가 **`TELEGRAM_CHAT_ID`** → 복사

### 2단계. Gemini 무료 API 키 발급 (1분, 카드 등록 불필요)
1. [Google AI Studio](https://aistudio.google.com/apikey) 접속 → Google 계정 로그인
2. **Create API key** 클릭 → **`GEMINI_API_KEY`** 복사
   - ⚠️ **결제(Billing) 계정을 연결하지 마세요.** 연결하지 않아야 0원 무료 티어로 유지됩니다.

### 3단계. GitHub 레포지토리에 올리고 Secrets & Pages 켜기 (2분)
1. GitHub에서 새 **Public** 레포지토리 생성 (예: `morning-briefing`)
   - *무료 계정에서 GitHub Pages를 쓰려면 Public 레포가 필요합니다. (Secrets는 Public 레포에서도 절대 외부에 노출되지 않습니다.)*
2. 이 폴더를 GitHub에 푸시:
   ```bash
   git init
   git add .
   git commit -m "Initial morning briefing setup"
   git branch -M main
   git remote add origin https://github.com/<내아이디>/morning-briefing.git
   git push -u origin main
   ```
3. GitHub 레포 → **Settings → Secrets and variables → Actions → New repository secret**에서 3개 등록:
   - `GEMINI_API_KEY`
   - `TELEGRAM_BOT_TOKEN`
   - `TELEGRAM_CHAT_ID`
4. GitHub 레포 → **Settings → Pages**:
   - **Source**: `Deploy from a branch`
   - **Branch**: `main` / 폴더: **`/docs`** → **Save**
5. GitHub 레포 → **Actions → Daily Morning Briefing → Run workflow** 클릭!
   - 약 1분 뒤 텔레그램으로 첫 브리핑 알림과 웹페이지 링크가 도착합니다.
   - 이후부터는 매일 아침 **오전 7시 30분(KST)**마다 자동으로 도착합니다.

---

## 로컬 테스트 명령어

```bash
pip install -r requirements.txt

# 1) API 키 없이 시장 수치 + RSS 수집만 확인
python src/main.py --dry-run

# 2) API 키 없이 샘플 HTML 디자인 미리보기 (docs/index.html 생성)
python src/main.py --sample-html

# 3) Gemini API로 실제 요약 + HTML 생성 (텔레그램 전송은 생략)
GEMINI_API_KEY="내키" python src/main.py --no-telegram
```
