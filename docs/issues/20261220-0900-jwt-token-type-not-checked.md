---
id: 20261220-0900-jwt-token-type-not-checked
title: JWT 디코드가 토큰 종류(access/refresh)를 구분하지 않는다
status: done
priority: high
summary: decode_token 이 type 클레임을 보지 않아 며칠짜리 refresh 토큰이 access 토큰으로, access 토큰이 refresh 로 통한다
created: 2026-12-20
external:
---

## 맥락

`backend/services/auth.py` 의 `create_refresh_token` 은 `{"type": "refresh"}` 를 넣지만 `create_access_token` 은 type 이 없고,
`decode_token` 은 `sub` 만 꺼낸다. 그래서:

- refresh 토큰(유효 `jwt_refresh_expire_days` 일)을 `Authorization: Bearer` 에 넣으면 `get_current_user` 가 그대로 통과시킨다 —
  access 토큰의 짧은 만료가 의미를 잃는다.
- 반대로 access 토큰을 `/api/auth/refresh` 에 넣어도 새 access 토큰이 나온다.

이슈 20261215-1527 착수 준비 중 발견(메인 세션, 코드 읽기만 — 미재현).

## 결정: type 없는 기존 access 토큰은 거절한다 (2027-01-01)

`decode_access_token` 은 `type == "access"` 만, `decode_refresh_token` 은 `type == "refresh"` 만 통과시킨다.
type 클레임이 **없는** 토큰(이 수정 전 발급된 access 토큰)은 둘 다에서 거절 → 보호 엔드포인트 401.

근거:
- **호환 허용은 구멍을 남긴다.** "type 없으면 access 로 간주"로 두면, 과거 access 토큰이 만료(`jwt_access_expire_minutes`=60분)될
  때까지 한 시간짜리 유예일 뿐이라 얻는 게 거의 없고, 판정 규칙만 하나 더 생긴다.
- **거절해도 사용자는 끊기지 않는다 — 코드로 확인.** refresh 토큰은 처음부터 `type: "refresh"` 를 갖고 발급됐으므로 새
  `decode_refresh_token` 을 통과한다. 프론트는 모든 인증 요청을 `frontend/lib/api/client.ts` 의 `apiFetch` →
  `lib/api/token-refresh.ts` `authFetch` 로 보낸다: 토큰을 실어 보낸 요청이 401 이면 `/api/auth/refresh` 를 한 번 부르고
  (동시 401 은 하나로 묶음) 새 access 토큰(이제 `type: "access"`)으로 원 요청을 **한 번** 재시도한다(이슈 0010).
  로그인 선택 엔드포인트도 무효 토큰엔 401 을 내므로(이슈 1527) 같은 경로로 복구된다.
- 같은 흐름을 백엔드 테스트 `test_legacy_access_token_recovers_through_refresh` 가 그대로 밟는다(type 없는 토큰 401 →
  refresh 200 → 새 토큰으로 `/me` 200). 프론트 갱신 로직 자체는 `token-refresh.test.ts`(20개) 가 덮는다.
- 남는 영향: refresh 토큰마저 만료된(30일) 사용자는 원래도 재로그인 대상이라 달라지는 것이 없다.

## 완료 조건

- [x] access 토큰에 `type: "access"` 를 넣고, 디코드 시 용도별로 type 을 검사(`decode_access_token` / `decode_refresh_token` 등)
- [x] 이미 발급된 type 없는 access 토큰의 처리 결정(만료가 짧아 거절해도 갱신으로 복구되는지 확인)
- [x] 백엔드 테스트: refresh 토큰으로 보호 엔드포인트 401, access 토큰으로 `/refresh` 401

## 로그

- 2026-12-20: 발견, later 로 기록
- 2027-01-01: 착수(issue 브랜치). `decode_token` 을 `decode_access_token`/`decode_refresh_token` 으로 나누고 deps·`/refresh` 교체, type 없는 토큰은 거절로 결정. pytest 190 passed
- 2027-01-01: 완료 조건 3개 확인(pytest 190 passed, vitest token-refresh 20 passed), done
