# AI Curator

로보틱스 소프트웨어 엔지니어를 위한 데일리 기술 큐레이션 사이트.
AI가 월~금 KST 06:00에 로보틱스/AI 기술 소식을 수집·분류·요약하여 GitHub Pages에 자동 배포합니다.

**→ [jwsung91.github.io/ai-curator](https://jwsung91.github.io/ai-curator)**

## 아키텍처

```
GitHub Actions (월~금 06:00 / 매주 토 09:00 KST)
  └─ scripts/
       ├─ main.py (Daily)      RSS 수집 → Gemini 요약 → reports/daily/ 생성
       └─ weekly_main.py (Weekly) 데일리 데이터 취합 → Gemini 분석 → reports/weekly/ 생성
  └─ npm run build (Astro SSG)
  └─ GitHub Pages 배포
```

## 콘텐츠 구성

리포트는 크게 두 가지 유형으로 제공됩니다.

- **Daily Reports**: 월~금 KST 06:00에 로보틱스/AI 기술 소식을 빠른 operational digest로 발행합니다.
- **Weekly Reports**: 월~금 리포트를 모아 토요일 KST 09:00에 한 주의 흐름과 섹션별 하이라이트를 제공합니다.
- **Monthly Reports**: 자동화하지 않으며, 필요할 때 별도 회고 글로 작성합니다.

| 섹션 | 소스 |
|------|------|
| 🤖 로보틱스 하이라이트 | ROS2 Discourse, ROS2/Gazebo/Nav2/MoveIt2 Releases, DDS/RMW/rosbag2/Open-RMF, Isaac ROS, NVIDIA Developer Blog |
| ✨ AI 도구 하이라이트 | OpenAI News, Google DeepMind, Simon Willison, HackerNews, GitHub (Ollama, LiteLLM, MCP Servers 등) |
| 📈 트렌드 하이라이트 | IEEE Spectrum, The Robot Report, NVIDIA Blog |

## 프로젝트 구조

```
reports/
  daily/            자동 생성된 데일리 리포트 (Markdown + JSON)
  weekly/           자동 생성된 위클리 리포트 (Markdown)

scripts/
  main.py           데일리 파이프라인 진입점
  weekly_main.py    위클리 파이프라인 진입점
  fetcher.py        RSS/Atom 수집 및 필터링
  builder.py        데일리 리포트 생성 로직
  weekly_builder.py 위클리 리포트 생성 로직
  llm_client.py     모델 제공자 선택 (AI_PROVIDER=gemini 기본, claude)
  gemini_client.py  Gemini API 버전·모델·클라이언트 설정 (단일 관리 지점)
  claude_client.py  Claude(Anthropic API) 모델·effort·클라이언트 설정
  smoke_gemini.py   PR CI용 실제 Gemini 호출 스모크 테스트
  seen_links.json   중복 방지용 링크 저장소

src/
  pages/
    index.astro     최신 데일리·위클리 홈 (/)
    search.astro    본문 검색·주제·유형·발행 월 필터
    about.astro     정보 소스·편집 기준·구독 안내
    weekly/
      index.astro   위클리 리포트 아카이브 (/weekly)
      [id].astro    위클리 상세 페이지
    curation/
      [id].astro    데일리 상세 페이지
  layouts/BaseLayout.astro  공통 레이아웃 및 네비게이션
```

## 로컬 실행

```bash
# Python 파이프라인
python3 -m venv .venv && source .venv/bin/activate
pip install -r scripts/requirements.txt
export GEMINI_API_KEY=your_key
python scripts/main.py

# 프론트엔드
npm install
npm run dev
```

## 환경 변수

GitHub Actions에 등록 필요:

| Secret | 설명 |
|--------|------|
| `GEMINI_API_KEY` | [Google AI Studio](https://aistudio.google.com/apikey) 발급 |

같은 `GEMINI_API_KEY`를 **Settings → Secrets and variables → Dependabot**에도 등록해야 합니다. Dependabot PR의 CI는 Actions 시크릿 대신 Dependabot 시크릿을 읽으며, 키가 없으면 Python 의존성(google-genai 등) 업데이트 PR의 Gemini 스모크 테스트가 실패해 자동 머지되지 않습니다. npm 패키지만 바꾸는 Dependabot PR은 Gemini 호출에 영향이 없어 스모크 테스트를 건너뜁니다.

선택 변수 `GEMINI_MODEL_NAMES`(쉼표 구분, 뒤쪽은 400/404 시 폴백)로 모델을 바꿀 수 있습니다. 기본값과 API 버전(`v1beta`)은 `scripts/gemini_client.py`에서 관리합니다.

### Claude로 실행하기

리포트 생성(데일리·위클리)은 Gemini 대신 Claude(Anthropic API)로도 돌릴 수 있습니다. API 키를 저장하지 않고, Actions 작업의 GitHub OIDC 토큰을 Claude Console의 Workload Identity Federation(WIF)으로 짧게 쓰는 Anthropic 토큰과 바꿔 씁니다.

**1. Claude Console** ([Workload identity](https://platform.claude.com/keys/workload-identity) → **Connect workload** → **GitHub Actions**, 조직 관리자 권한 필요)

- Issuer: `https://token.actions.githubusercontent.com` (discovery)
- Rule 조건: subject prefix `repo:jwsung91/ai-curator:ref:refs/heads/main`, audience `https://api.anthropic.com`, claim `repository_owner = jwsung91`
- 대상: 마법사가 만드는 서비스 계정, 리포트를 돌릴 워크스페이스, scope `workspace:developer`

예약 실행과 main에서의 수동 실행은 subject가 `ref:refs/heads/main`이라 이 규칙에 맞습니다. PR이나 포크에서 도는 작업은 맞지 않습니다.

**2. 저장소 변수** (Settings → Secrets and variables → Actions → **Variables**. 비밀값이 아니라 ID라 Secret이 아닌 Variable로 둡니다)

| 이름 | 설명 |
|------|------|
| `AI_PROVIDER` | `claude`로 두면 Claude 사용. 비우거나 `gemini`면 기존대로 Gemini |
| `ANTHROPIC_FEDERATION_RULE_ID` | `fdrl_...` (Console의 federation rule) |
| `ANTHROPIC_ORGANIZATION_ID` | 조직 UUID ([Organization](https://platform.claude.com/settings/organization) 페이지) |
| `ANTHROPIC_SERVICE_ACCOUNT_ID` | (선택) `svac_...` |
| `ANTHROPIC_WORKSPACE_ID` | (선택) `wrkspc_...`. 규칙에 워크스페이스가 여러 개면 필수 |
| `CLAUDE_MODEL_NAMES` | (선택) 쉼표 구분, 뒤쪽은 400/404 시 폴백. 기본 `claude-opus-5-6` |
| `CLAUDE_EFFORT` | (선택) `low`·`medium`·`high`·`xhigh`·`max`. 기본 `medium` |

워크플로는 이미 `permissions: id-token: write`를 갖고 있어 따로 바꿀 것은 없습니다. `scripts/claude_client.py`는 토큰을 교환할 때마다 GitHub OIDC 토큰을 새로 받아 씁니다(GitHub 토큰은 약 5분 뒤 만료되고 한 번만 쓸 수 있음). 교환이 실패하면 `401 Authentication failed`만 나오므로, 원인은 Console의 [인증 기록](https://platform.claude.com/keys/workload-identity?tab=history)에서 확인합니다.

기본 모델 `claude-opus-5-6`은 조직의 데이터 보존 설정이 30일 보존이어야 쓸 수 있습니다(영구 미보존(ZDR) 조직이면 `CLAUDE_MODEL_NAMES`를 `claude-opus-5-5`로). 비용을 줄이려면 `claude-sonnet-5-6`이나 `claude-haiku-5-5`로 바꿀 수 있습니다. 안전 분류기가 요청을 거절하면 API가 분류에 맞는 다른 모델로 자동 재시도합니다(`fallbacks: "default"`). 로컬에서는 `ant auth login`(또는 `ANTHROPIC_API_KEY` 설정, [ant CLI](https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart)) 뒤 `AI_PROVIDER=claude`로 같은 명령을 실행합니다. 프롬프트 비교(`compare_prompts.py`, `evaluate_quality.py`)와 PR 스모크 테스트는 계속 Gemini를 씁니다.

## 의존성 관리

- Python 의존성은 `scripts/requirements.in`에 직접 의존성만 적고, `pip-compile`로 고정한 `scripts/requirements.txt`를 CI가 설치합니다. 수정 후 `cd scripts && pip-compile requirements.in`으로 다시 생성하세요.
- 업그레이드는 Dependabot이 매주 월요일 PR로 올립니다. 모든 PR은 CI(단위 테스트·사이트 빌드·실제 Gemini 스모크 테스트)를 통과해야 하며, Dependabot PR은 셋 다 통과한 경우에만 자동 머지됩니다(npm만 바꾸는 PR은 스모크 테스트 생략).

## 기술 스택

- **Python**: feedparser, google-genai
- **Frontend**: Astro 7, Tailwind CSS v4, @tailwindcss/typography
- **CI/CD**: GitHub Actions, stefanzweifel/git-auto-commit-action

## 탐색과 편집 기준

- `/search/`: 기존 데일리·위클리의 제목, 본문, 출처를 검색합니다. 주제·리포트 유형·발행 월 필터를 함께 적용할 수 있으며, 검색 조건은 URL에 보존됩니다. 결과는 12개씩 표시합니다.
- 주제는 본문 키워드로 자동 분류하는 보조 탐색 수단입니다. 뉴스별 수동 분류나 완전한 기술 분류 체계를 의미하지 않습니다.
- 데일리와 해당 기간의 위클리는 서로 연결됩니다. 아직 위클리가 없는 날짜에는 링크를 표시하지 않습니다.
- `/about/`에서 출처 유형, 자동 요약의 범위, 발행 일정과 RSS 구독 방법을 안내합니다.
- 수집 시 HTML을 정리한 최대 1,200자의 요약과 원문 발행·수정일을 보존합니다. 댓글 링크만 있는 요약은 빈 근거로 취급하고, 모델에 제목 기반임을 표시하도록 지시합니다. 이후 공개 원문에서 최대 12,000자의 본문 발췌를 추가로 확보합니다. 원문 접근 실패·본문 추출 실패는 항목에 기록하고 피드 근거로 계속 처리합니다.
- GitHub 릴리스는 제목 대신 URL의 태그로 프리릴리스를 판별하고, 피드 내 다음 안정판 후보를 탐색합니다. 원문 보강 단계에서는 GitHub Releases API의 본문·발행 시각·prerelease 플래그도 보존합니다. API 접근이 실패하면 피드의 태그 기반 정보가 유지됩니다.
- 관찰·주간 흐름의 인용도 본문과 함께 검증·재번호화합니다. 원문 발행일을 모르면 리포트 날짜로 대체하지 않습니다.
- 새 데일리 JSON은 원시 `items`와 함께 편집 결과 `report`, 인용된 원시 항목 `selectedItems`를 저장합니다. `citationIndex`는 `report`에서 사용한 원래 `items`의 1부터 시작하는 번호입니다. 화면용 Markdown은 등장 순서로 다시 번호를 매깁니다. 기존 JSON은 재생성하지 않으며 주간 파이프라인과 호환됩니다.

## 검증

```bash
python3 -m pytest -q
node --experimental-strip-types --test tests/discovery.test.ts
npm run build
```

Python 테스트 실행에는 개발 환경에 `pytest`가 필요합니다. 테스트는 실제 Gemini API를 호출하지 않습니다. 실제 호출 확인은 `GEMINI_API_KEY`를 설정하고 `python scripts/smoke_gemini.py`로 합니다(PR CI에서 자동 실행).

## 프롬프트 편집 기준

데일리·위클리는 `scripts/quality_pipeline.py`에서 **선별·근거 추출 → 작성 → 원문 대조·수정**의 세 단계로 생성합니다. 단계별로 별도 모델 호출을 사용합니다. 원문에 있는 근거 구절을 추출하고, 모든 입력의 선정·제외 이유를 남깁니다. 유용한 기능 설명과 튜토리얼을 보존하기 위해 섹션별 항목 수 상한을 두지 않습니다.

작성 근거에는 수집 시각을 전달하지 않습니다. 출력의 사건 날짜는 인용한 원문에 있는 ISO 날짜인지 검사하며, 최종 검토에서 선정 항목을 제거하면 이유가 필요합니다. 날짜·형식·근거 구절 검증 실패는 한 번 재요청하고, 재차 실패하거나 검토 미완료이면 발행을 중단합니다.

데일리 JSON과 새 위클리 JSON에 `qualityAudit`으로 선정 계획·초안·검토 수정 내역·단계별 원본 응답을 보존합니다. 원문의 진실성이나 모든 문장의 의미적 일치를 자동 검증만으로 보장하지는 않습니다. 위클리는 당시 저장한 데일리 근거를 재사용하며 과거 기사 원문을 새로 수집해 끼워 넣지 않습니다.

`build_prompt` 등 이전 단일 호출용 함수는 평가 호환을 위해 남아 있으며 운영 생성 경로는 위의 세 단계 파이프라인입니다.

구체적인 변경 이유, 검토 시나리오와 검증 범위는 [프롬프트 검토 기록](docs/prompt-review.md)을 참고하세요.
