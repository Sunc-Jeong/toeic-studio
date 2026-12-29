# TOEIC Master PRO LAB — 학습 데이터 영구 저장 & 맞춤형 자동 업데이트 키트

구글 사이트(Google Sites)나 임베드 환경에서 학습 기록이 날아가는 문제를 해결하고, **매일 쌓이는 내 학습 데이터(`study_progress.json`)를 분석해 다음 날 맞춤형 데일리 팩(`daily_pack.json`)을 자동 생성**하는 완전 자동화 키트입니다.

## 작동 구조 (Adaptive Loop)

1. **오늘 공부 끝 → 앱에서 `GitHub 동기화 → GitHub에 지금 저장` 클릭**
   - 내 모든 학습 기록(연속 스트릭, SRS 기억도, 취약 Part 5 유형, 풀이 속도, 오답 노트)이 저장소의 `study_progress.json`에 영구 저장됩니다.
   - 다른 기기나 브라우저에서 열어도 `GitHub에서 불러오기` 한 번이면 100% 복원됩니다.
2. **다음 날 오전 6시(KST) → GitHub Actions 자동 실행**
   - `scripts/generate_daily_pack.py`가 `study_progress.json`을 읽고 취약 문법·단어·속도를 분석해 Gemini API로 **나만의 맞춤형 새 문제**를 `daily_pack.json`에 추가합니다.
3. **다음 날 앱 접속 → 자동으로 오늘의 새 문제 로드!**

## 4단계 설정 방법

1. **GitHub 저장소 생성 및 파일 업로드**: Public 저장소(예: `my-toeic-studio`)를 만들고 이 폴더의 모든 파일(`index.html`, `daily_pack.json`, `study_progress.json`, `scripts/`, `.github/`)을 올립니다.
2. **무료 Gemini API 키 등록**: [Google AI Studio](https://aistudio.google.com/apikey)에서 키를 발급받아 저장소의 **Settings → Secrets and variables → Actions**에 `GEMINI_API_KEY`로 등록합니다.
3. **GitHub Pages 켜기**: **Settings → Pages**에서 Branch를 `main` / `/ (root)`로 설정하고 저장합니다. 이제 구글 사이트 대신 `https://<본인ID>.github.io/<저장소명>/` 주소로 바로 접속하면 브라우저 초기화 없이 안정적으로 공부할 수 있습니다.
4. **앱에서 GitHub 클라우드 동기화 연결 (선택 — 기기 간 영구 동기화 & 맞춤형 출제)**:
   - GitHub 우측 상단 프로필 → **Settings → Developer settings → Personal access tokens → Fine-grained tokens**에서 이 저장소 1개에만 `Contents: Read and write` 권한을 준 토큰을 발급받습니다.
   - 앱 대시보드의 **GitHub 동기화** 버튼에 `본인ID/저장소명`과 토큰을 입력하면 클릭 한 번으로 저장/복원이 됩니다.
