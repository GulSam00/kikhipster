---
id: 20261220-0900-jwt-token-type-not-checked
title: JWT 디코드가 토큰 종류(access/refresh)를 구분하지 않는다
status: later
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

## 완료 조건

- [ ] access 토큰에 `type: "access"` 를 넣고, 디코드 시 용도별로 type 을 검사(`decode_access_token` / `decode_refresh_token` 등)
- [ ] 이미 발급된 type 없는 access 토큰의 처리 결정(만료가 짧아 거절해도 갱신으로 복구되는지 확인)
- [ ] 백엔드 테스트: refresh 토큰으로 보호 엔드포인트 401, access 토큰으로 `/refresh` 401

## 로그

- 2026-12-20: 발견, later 로 기록
