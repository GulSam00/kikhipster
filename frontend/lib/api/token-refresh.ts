/**
 * 액세스 토큰 만료 시 자동 갱신(`20261027-0010-api-fetch-token-auto-refresh`).
 *
 * `fetch`·저장소·알림을 주입받는 순수 모듈이다 — 브라우저 전역(localStorage·window)에 직접
 * 손대지 않아야 vitest(node 환경)에서 동시 요청·실패 경로를 그대로 재현할 수 있다.
 * 실제 연결은 `lib/api/client.ts` 가 한다.
 *
 * 흐름: 요청 → 401 이고 **토큰을 실어 보냈으면** → `/api/auth/refresh` (동시 401 은 한 번으로 묶음)
 * → 새 토큰으로 원 요청을 **딱 한 번** 재시도. 재시도도 401 이면 그대로 돌려준다(무한 루프 없음).
 * 갱신이 **로그인 종료**로 끝나면(토큰 삭제) GET·HEAD 만 토큰 없이 한 번 더 보낸다(`retryAnonymously`).
 */

/** 같은 탭에서 로그인 상태가 바뀌었음을 알리는 이벤트. `storage` 이벤트는 다른 탭에서만 온다. */
export const AUTH_CHANGE_EVENT = 'kikhipster:auth-change';

export const REFRESH_PATH = '/api/auth/refresh';

export interface TokenStore {
  getAccessToken(): string | null;
  getRefreshToken(): string | null;
  setAccessToken(token: string): void;
  /** 로그인 흔적을 모두 지운다(access·refresh·user_id). */
  clear(): void;
}

export type FetchLike = (input: string, init?: RequestInit) => Promise<Response>;

export interface AuthFetcherDeps {
  fetch: FetchLike;
  baseUrl: string;
  store: TokenStore;
  /** 갱신이 거절돼 토큰을 지운 뒤 부른다. 브라우저에선 `AUTH_CHANGE_EVENT` 발행. */
  onAuthLost: () => void;
}

/** 요청을 토큰별로 다시 만들 수 있어야 재시도 때 새 토큰을 실을 수 있다. */
export type BuildInit = (token: string | null) => RequestInit;

export interface AuthFetcher {
  /** `url` 은 BASE_URL 까지 붙은 완성 주소. */
  authFetch(url: string, buildInit: BuildInit): Promise<Response>;
  /** 새 액세스 토큰, 갱신 못 하면 null. 진행 중인 갱신이 있으면 그 결과를 같이 기다린다. */
  refreshAccessToken(): Promise<string | null>;
}

function readAccessToken(body: unknown): string | null {
  if (typeof body !== 'object' || body === null || !('access_token' in body)) return null;
  const token = body.access_token;
  return typeof token === 'string' && token !== '' ? token : null;
}

export function createAuthFetcher(deps: AuthFetcherDeps): AuthFetcher {
  const { fetch, baseUrl, store, onAuthLost } = deps;
  let inflight: Promise<string | null> | null = null;

  function loseAuth(): null {
    store.clear();
    onAuthLost();
    return null;
  }

  async function doRefresh(): Promise<string | null> {
    const refreshToken = store.getRefreshToken();
    if (!refreshToken) return loseAuth();

    let res: Response;
    try {
      // apiFetch 를 거치지 않고 주입된 fetch 를 바로 쓴다 — 갱신 요청의 401 이 다시 갱신을 부르지 않게.
      res = await fetch(`${baseUrl}${REFRESH_PATH}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ refresh_token: refreshToken }),
      });
    } catch {
      // 네트워크 오류는 refresh 토큰이 무효라는 뜻이 아니다. 로그아웃시키지 않고 원 401 을 돌려준다.
      return null;
    }

    // 400(토큰 누락)·401(무효·만료·없는 유저)만 "로그인이 끝났다"로 본다.
    // 5xx 같은 일시 장애로 로그아웃시키면 서버가 잠깐 흔들릴 때마다 전원이 튕겨 나간다.
    if (res.status === 400 || res.status === 401) return loseAuth();
    if (!res.ok) return null;

    let body: unknown;
    try {
      body = await res.json();
    } catch {
      return null;
    }
    const token = readAccessToken(body);
    if (!token) return null;
    store.setAccessToken(token);
    return token;
  }

  function refreshAccessToken(): Promise<string | null> {
    if (!inflight) {
      inflight = doRefresh().finally(() => {
        inflight = null;
      });
    }
    return inflight;
  }

  /**
   * 로그인이 끝나 토큰이 지워진 뒤 원 요청을 **토큰 없이** 한 번 더 보낼지.
   *
   * 로그인 선택 엔드포인트(댓글 목록·좋아요 상태 등)는 토큰이 무효면 401, 없으면 비로그인으로 답한다
   * (`20261215-1527-optional-auth-expired-token-silent`). refresh 까지 만료된 사용자에게 원 401 을
   * 그대로 올리면 예전엔 게스트 화면이던 곳이 에러로 바뀐다 — 그래서 읽기는 비로그인으로 다시 묻는다.
   *
   * **안전한 메서드(GET·HEAD)만이다.** 쓰기를 토큰 없이 다시 보내면 로그인 사용자의 댓글이
   * 게스트 댓글로 저장되는, 백엔드가 막은 바로 그 일이 프론트에서 재현된다. 쓰기는 401 을 그대로
   * 올리고 호출부가 "로그인이 만료됐다"고 알린다(`isAuthExpired`).
   */
  function retryAnonymously(
    url: string,
    buildInit: BuildInit,
    res: Response,
  ): Promise<Response> | Response {
    const method = (buildInit(null).method ?? 'GET').toUpperCase();
    if (method !== 'GET' && method !== 'HEAD') return res;
    return fetch(url, buildInit(null));
  }

  async function authFetch(url: string, buildInit: BuildInit): Promise<Response> {
    const sent = store.getAccessToken();
    const res = await fetch(url, buildInit(sent));
    // 토큰 없이 보낸 요청의 401 은 "로그인 필요"이지 "만료"가 아니다 — 갱신하지 않는다.
    if (res.status !== 401 || !sent) return res;

    // 이 요청이 나가 있는 사이 다른 요청이 이미 갱신을 끝냈으면 그 토큰으로 바로 재시도한다.
    // 그 사이 토큰이 아예 지워졌으면(갱신 실패·로그아웃) 다시 갱신하지 않는다 — 이벤트가 겹쳐 나간다.
    const current = store.getAccessToken();
    if (!current) return retryAnonymously(url, buildInit, res);
    const next = current !== sent ? current : await refreshAccessToken();
    if (next) return fetch(url, buildInit(next));
    // 갱신 실패. 토큰이 지워졌으면 로그인이 끝난 것이고(400·401), 남아 있으면 일시 장애(5xx·네트워크)다.
    // 일시 장애에 비로그인으로 다시 물으면 로그인 사용자에게 게스트 화면을 보여 주게 된다 — 원 401 을 돌려준다.
    if (store.getAccessToken()) return res;
    return retryAnonymously(url, buildInit, res);
  }

  return { authFetch, refreshAccessToken };
}
