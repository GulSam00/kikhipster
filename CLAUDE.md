## 하네스: kikhipster

**목표:** OpenAPI 기반 음악 웹사이트의 전체 기능(아티스트/앨범 검색, 탑스터 제작/공유, 노래 토너먼트, 댓글, 좋아요)을 Next.js + Python(FastAPI) + Tailwind + shadcn/ui로 구현

**트리거:** 기능 구현, 컴포넌트/페이지 개발, API 엔드포인트 작성, DB 설계, 버그 수정, 리팩토링 등 kikhipster 개발 작업 요청 시 `orchestrate-kikhipster` 스킬을 사용하라. 단순 질문은 직접 응답 가능.

---

## 문서 구조

**이 파일에는 작업 로그도 과제 목록도 적지 않는다.** 각각 전용 파일이 있다.

| 파일 | 역할 | 언제 읽나 | 누가 쓰나 |
|------|------|----------|----------|
| `CLAUDE.md` (이 파일) | 하네스 정의, 항구적 규약·함정 | 매 세션 자동 로드 | 규약이 바뀔 때만 |
| **`docs/TASKS.md`** | **할 일의 정본** — 차단 항목, 예정 과제, 현재 구현 범위 | 작업 시작 전 / "뭐 할까" 류 질문 | 과제가 생기거나 끝날 때 |
| **`docs/WORKLOG.md`** | **이력의 정본** — 세션 기록 + 커밋 이력 표 | 과거 판단의 이유를 찾을 때 | 커밋 이력은 hook이 자동, 세션 기록은 수동 |

- 작업을 시작하기 전에 `docs/TASKS.md` 를 읽는다. 과제를 끝냈으면 거기서 지우고 `docs/WORKLOG.md` 세션 기록에 남긴다.
- 커밋 이력 표는 `.claude/hooks/update-changelog.sh` 가 커밋 직후 `docs/WORKLOG.md` 에 자동으로 덧붙인다. 수동으로 채우지 말 것.
- **정본 문서는 Notion.** 큰 작업이 끝나면 갱신한다: https://app.notion.com/p/coding-sham/kikhipster-3af286f3bd70806597c2c64470a644ed
- 이슈 관리는 `issues` 스킬(`.claude/skills/issues/SKILL.md`)을 따른다. 이슈 하나를 착수할 때의 실행 방식은 아래 "이슈 단위 작업" 절.

---

## 이슈 단위 작업 (2026-11-01 확정)

`docs/issues/` 의 이슈 하나를 착수하라는 요청이면("이 이슈 진행해", id 지목, 목록에서 고르기 등) **현재 대화에서 직접 하지 않는다.** 순서는 이렇다.

1. **fresh 컨텍스트의 서브에이전트에 위임한다**(Agent 도구). 프롬프트에는 **이슈 파일 경로 + 이 절의 규칙**만 넘기고 지금까지의 대화 맥락은 넘기지 않는다.
   이슈 파일의 `맥락`·`완료 조건`만으로 일을 시작할 수 있어야 한다 — 부족하면 위임 전에 이슈 파일부터 보강한다.
   구현 작업이면 서브에이전트는 `orchestrate-kikhipster` 스킬 규약과 이 파일의 "작업 시 유의사항"을 따른다.
2. **서브에이전트가 하는 일:** `main` 에서 `issue/<id>` 브랜치를 따고 → `status: doing` + 로그 한 줄 → 작업 → `완료 조건` 체크 → `status: done` + 로그 → 검증 결과 보고.
3. **커밋·푸시는 작업 단위마다 자동이다.** 의미 있는 단위(동작하는 한 덩어리)를 끝낼 때마다 커밋하고 곧바로 `git push -u origin issue/<id>` 한다. 이슈 파일 변경은 관련 코드와 같은 커밋에 넣고, 확인을 다시 묻지 않는다.
   - **푸시는 `issue/<id>` 브랜치에만 한다. `main` 에 직접 푸시하지 않는다.** force push 도 하지 않는다.
   - **PR 은 사용자가 요청할 때만 연다.** 머지도 마찬가지다.
4. **끝나면 메인 세션이 한국어로 요약한다:** 브랜치·커밋, 무엇을 검증했고 **무엇을 못 했는지**(테스트 실패·건너뛴 단계 포함). 서브에이전트가 "완료"라고 해도 근거가 없으면 그대로 옮기지 않는다.

**위임하지 않거나, 시작 전에 사용자에게 묻는 경우**
- 사람이 해야 하는 이슈(로그인이 필요한 브라우저 확인, 눈으로 판정하는 항목) — 서브에이전트가 대신할 수 없다.
- 외부 비용·되돌리기 어려운 동작(AWS 리소스 생성, 배포, DB 초기화·삭제, 계정·권한 변경, 비밀값 취급). 자동 푸시 허락은 이슈 브랜치 푸시까지만이고 이쪽은 포함하지 않는다.
- 이슈 한 개를 넘어서는 설계 결정이 필요할 때 — 이슈에 결정 사항을 적고 사용자에게 돌려준다.

**동시에 여러 이슈를 돌릴 때**
- 이슈마다 `isolation: "worktree"` 로 격리한다. 한 작업 트리에서 브랜치를 번갈아 바꾸면 서로의 변경을 덮는다.
- **백엔드 테스트를 도는 이슈는 동시에 하나만.** pytest 가 같은 `kikhipster_test` DB 를 truncate 하므로 두 개가 동시에 돌면 락 교착이 난다(2026-10-09 실제로 겪음).

**작업 중 범위 밖 문제를 발견하면** 고치지 말고 `later` 이슈로 적는다(`issues` 스킬).

---

## 로컬 실행

```
npm run dev     # 루트에서 한 번에: DB 기동 → healthy 대기 → alembic upgrade → 백엔드(:8000) + 프론트(:3300)
```

런처는 `scripts/dev.mjs`(Node 기본 모듈만 사용, 루트 의존성 없음). 부품별로 돌릴 때는:

```
docker compose up -d                                            # Postgres, healthy 확인
cd backend  && ./venv/Scripts/python.exe -m alembic upgrade head
cd backend  && ./venv/Scripts/python.exe -m uvicorn main:app --reload --port 8000
cd frontend && npm run dev                                      # :3300
```

- **테스트는 `cd backend && ./venv/Scripts/python.exe -m pytest` / `cd frontend && pnpm test`.** 백엔드는 **진짜 PostgreSQL**
  (`kikhipster_test` DB 를 자동 생성, 개발 DB 는 안 건드린다)에 붙고 세션 시작마다 `alembic upgrade head` 를 돌리므로 DB 가
  떠 있어야 한다. 접속 주소는 `backend/.env` 의 `DATABASE_URL` 에서 DB 이름만 `_test` 로 바꿔 만든다(`TEST_DATABASE_URL` 로 덮어쓴다).
  프론트는 `lib/domain` 순수 함수만 vitest 로 덮는다. CI 는 `.github/workflows/ci.yml`.
- **`frontend/` 의 패키지는 pnpm 으로 관리한다.** `pnpm-lock.yaml` 만 있고 `package-lock.json` 은 없다. `npm install` 을 쓰면 pnpm 의 `node_modules/.pnpm` 링크 구조를 훑다가 `Cannot read properties of null (reading 'matches')` 로 죽는다(2026-08-31 실제로 겪음). 패키지 추가는 `cd frontend && pnpm add -D <pkg>`. 스크립트 실행(`npm run dev` 등)은 어느 쪽이든 된다.
- **`.env` 를 고치면 백엔드를 반드시 재기동한다.** uvicorn `--reload` 는 `.py` 만 감시해서 `.env` 변경은 반영되지 않는다.
- OAuth Redirect URI는 **백엔드 8000** 이다 — 프론트 3300이 아니다. `http://localhost:8000/api/auth/callback/{google,kakao}`
- Kakao는 `KAKAO_CLIENT_ID` 에 **REST API 키**를 넣고, 사이트 도메인(`http://localhost:8000`)을 먼저 등록해야 Redirect URI 등록이 된다.

---

## 작업 시 유의사항

**실행·구조**
- **백엔드는 `backend/` 를 실행 루트로 고정한다.** `from config import settings` 같은 절대 경로 import를 쓰므로 루트에서 `uvicorn backend.main:app` 을 실행하면 `ModuleNotFoundError` 가 난다.
- **로컬 DB는 루트 `docker-compose.yml`** 로 띄운다 (`docker compose up -d`).

**과거에 실제로 터진 함정 — 반복하지 말 것**
- **`alembic.ini` 는 ASCII 전용으로 유지한다.** 한글 주석을 넣으면 Python 3.9 alembic이 ini를 OS 로케일(cp949)로 읽어 `UnicodeDecodeError` 가 난다. 한글 설명은 `alembic/env.py` 에.
- **응답 스키마에서 UUID PK를 `id: str` 로 선언하지 않는다.** Pydantic v2가 `UUID` → `str` 변환을 거부해 행이 생기는 순간 전수 500이 된다. `schemas/common.py` 의 `UUIDStr` 을 쓸 것.
- **모든 관계에 `cascade="all, delete-orphan", passive_deletes=True` 를 건다.** 빠뜨리면 부모 삭제 시 자식 FK를 NULL로 UPDATE하려다 `IntegrityError`.
- **iTunes `/lookup`에 앨범 ID + `entity=song`으로 트랙을 조회할 때 `country` 파라미터를 같이 넘기지 않는다.** 실제로 트랙이 0개로 잘리는 걸 확인함(`limit`도 생략하면 마찬가지). `collectionId`는 전역 고유값이라 country 없이도 정확히 찾힌다. `backend/services/music_api.py`의 `get_album_tracks` 참조.
- **iTunes `/search` 에 `country=KR` 을 넘기면 앨범·곡이 0건으로 온다.** 위 함정과 같은 뿌리다 —
  한국에는 iTunes 뮤직 스토어가 없어(Apple Music 은 별개) **KR 스토어프론트의 음악 카탈로그가 비어 있다.**
  2026-09-10 실측: `entity=album|song` + `country=KR` 은 검색어가 한글이든(`아이유`) 영문이든(`IU`)
  전부 0건이고, 같은 검색어가 `US`·`JP`·country 생략에서는 정상이다. `entity=musicArtist` 만
  스토어프론트에 매이지 않아 KR 로도 살아남는다 — **그래서 아티스트 검색만 되고 앨범·곡 검색이
  조용히 빈 목록이 되는 모양으로 터진다**(200 OK + `items: []` 라 에러도 안 난다).
  `music_api.py` 의 `_search_country()` 가 `/search` 에 한해 KR→US 로 바꿔 준다. **`/lookup` 에는
  적용하지 않는다** — lookup 은 KR 로도 정상이다. US·JP 사이에서는 ID 가 같아(`collectionId` 동일)
  검색만 US 로 돌려도 저장된 데이터와 어긋나지 않는다.
  **단 "ID 는 스토어프론트를 타지 않는다"를 일반 법칙으로 믿지 말 것.** 2026-11-13 실측에서
  저우제룬 `范特西` 가 TW 에선 `535739206`, HK·JP 에선 `1721454234` 였고, TW ID 는 **TW lookup 에서만**
  찾힌다(US·JP·HK·country 생략 전부 0건). 지금 폴백(KR → country 생략)으로는 못 찾으므로
  **검색 스토어프론트를 US 밖으로 넓힐 때는 ID 가 그 스토어 전용인지 먼저 실측한다.**
  상세는 이슈 `20261113-0641-i18n-en-ja-zh-support`.
- **`/lookup` 의 `country=KR` 은 반대로 *필요하다* — 이름을 한국어로 주는 유일한 경로다.**
  `Spring Day`→`봄날`, `BTS`→`방탄소년단`, `IU`→`아이유`(`lang=ko_kr` 은 효과 없음).
  그래서 검색은 US, 이름은 **locale 스토어** lookup 인 2단 구조다(`_localized_search_items`,
  2026-12-17 부터 ko=KR · ja=JP · en=US — 매핑은 `music_api.py` 의 `LOCALE_LOOKUP_COUNTRY` 한 곳).
  **단 그 스토어에 없는 앨범은 통째로 안 온다** — 서양권을 섞은 30건 중 2건(비틀즈)이
  KR 에서만 누락됐고, BTS `LOVE YOURSELF 承 'Her'` 는 JP 에 없다. 그래서 `lookup_chain` 이
  **못 찾은 것만 다음 스토어로** 넘긴다: ko = KR→생략, ja = JP→생략→KR, en = US→KR.
  **KR 판 앨범 ID 는 KR lookup 에서만 찾힌다**(aespa Armageddon `1745285216`: JP·US·생략 0건) —
  ja·en 사슬 끝의 KR 을 빼면 그 ID 로 저장된 탑스터 커버가 ja·en 사용자에게만 조용히 사라진다.
  JP lookup 은 한국 곡을 한국어로 주지 않는다(US 와 같은 영문).
  앨범 상세(`get_album_tracks`)만은 `entity=song` 때문에 country 를 못 써서, 이름만 따로
  물어 갈아끼운다(`_localize_names` — `preview_url` 은 절대 덮지 않는다).
  **`market` 과 `locale` 은 다르다** — `market` 은 카탈로그 스토어(상세 ② 단계 등), `locale` 은 이름 표기뿐.
  합쳐서 ② 를 JP 로 보내면 KR 판 앨범이 ja 사용자에게 404 가 된다.
  캐시 키에 locale 이 들어 있다(`album`·`track` 은 `{id}:{locale}`, 상세는 `{id}:{market}:{locale}`).
  **이름 규칙을 바꿀 때는 키 형식도 바꾸거나 `music_cache` 의 해당 행을 지워야 한다** — 30일 TTL 이라
  안 그러면 예전 표기가 그대로 산다.

- **shadcn 프리미티브의 색·크기를 덮을 때는 variant 까지 똑같이 써야 한다.** `cn()` 은
  `twMerge` 라 **variant 가 다르면 다른 그룹**으로 보고 둘 다 남긴다. 그러면 속성 선택자가
  붙은 기본값이 specificity 에서 이긴다. `SelectTrigger` 에 `h-11 bg-primary` 를 얹었더니
  기본값 `data-[size=default]:h-8` 과 `dark:bg-input/30` 이 이겨서 **클래스는 붙었는데
  높이 32px·회색인 채**로 렌더된 적이 있다(2026-08-27). 이 앱은 `<html class="dark">` 고정이라
  `dark:` variant 가 **항상** 적용된다는 걸 특히 잊지 말 것 — 덮으려면
  `data-[size=default]:h-11`, `dark:bg-primary` 처럼 같은 variant 로 다시 쓴다.
  **SSR HTML 에 클래스가 보이는 것은 적용됐다는 증거가 아니다.** 기본값이 사라졌는지를 본다.
- **다른 프리미티브를 버튼처럼 보이게 할 때는 `buttonVariants` 를 통째로 얹는다.** 색·높이만
  따로 맞추면 `border` 유무와 패딩이 어긋나 결국 다른 크기가 된다(`SelectTrigger` 로 실제로 겪음).
  덮을 것은 그 프리미티브 고유의 동작뿐이다 — select 라면 `justify-between` 정도.

**판단 기준**
- **화면만 보고 정상 동작을 판단하지 않는다.** (2026-08-20 이전엔 프론트가 호출 실패를 전부 `catch` 로 삼켜 에러 없이 빈 화면으로 렌더링됐다 — Server Component는 `app/error.tsx` 경계, Client Component는 `sonner` 토스트로 정리됨. 새 코드에서 같은 패턴을 반복하지 않는다.) 화면이 정상으로 보여도 `curl` 이나 백엔드 로그로 한 번 더 확인한다.
- **프론트 UI는 shadcn/ui 위에서 조립한다.** raw `<button>` + Tailwind로 새로 만들지 말고 `@/components/ui/*` 를 먼저 찾는다. 색상은 하드코딩(`bg-zinc-900`, `text-amber-400`) 대신 시맨틱 토큰(`bg-card`, `text-primary`, `text-muted-foreground`, `bg-accent`)을 쓴다. 토큰 정의·레퍼런스 근거는 `DESIGN.md`, 컴포넌트 조립 컨벤션은 `kikhipster-frontend` 스킬.

---

## 배포 원칙 (2026-08-14 확정)

**1차 목적은 서비스 상시 공개가 아니라 AWS 아키텍처 실습이다.** 두 가지 원칙이 따라온다:

- **부품을 우회하지 않는다.** ALB·ACM·보안그룹 체인은 우회 가능하지만(Cloudflare Tunnel 등으로 월 ~$20 절감) 그게 배우려는 대상이라 정공법으로 간다.
- **상시 구동하지 않는다.** `terraform apply` → 실습 → `terraform destroy` 사이클. **RDS "중지"는 최대 7일 후 자동 재시작되고 스토리지 과금도 계속되므로 의존하지 말 것.**

스택: 프론트 **Vercel Hobby**, 백엔드 **ECS Fargate**(퍼블릭 서브넷 + 공인 IP, **NAT 미사용**) + **ALB**, DB **RDS PostgreSQL** `db.t4g.micro`, 리전 **`us-east-1`**. 상시 월 ~$48이지만 실습 단위(주 2회 × 4시간)로는 **월 ~$2~4**. 전체 근거·비용표·주의점·로드맵은 Notion §11.

실습 단계별 과제는 `docs/TASKS.md` T4.

---

<!-- omd:start v=1 hash=a0905ab87d60 -->
# Design System (oh-my-design)

Read the standalone design contract at **@./DESIGN.md** before any UI,
styling, microcopy, or motion work. When a valid adopted Core v2
`.omd/system/manifest.json` declares `profile: portable-core` and binds exact
graph/projection hashes, the System Graph is machine authority and DESIGN.md is
its standalone projection. A migration candidate is never adopted authority.

Preference log (pending corrections): @./.omd/preferences.md

Precedence: pending explicit preference corrections > adopted Bound System
graph/standalone DESIGN.md > your defaults. Fold pending corrections into the
graph and regenerate the projection before clearing them.
<!-- omd:end -->
