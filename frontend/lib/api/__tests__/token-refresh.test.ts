import { describe, expect, it, vi } from 'vitest';

import {
  createAuthFetcher,
  REFRESH_PATH,
  type BuildInit,
  type FetchLike,
  type TokenStore,
} from '@/lib/api/token-refresh';

const BASE = 'http://api.test';
const REFRESH_URL = `${BASE}${REFRESH_PATH}`;
const DATA_URL = `${BASE}/api/topsters/me`;

function memoryStore(access: string | null, refresh: string | null) {
  const state = { access, refresh };
  const store: TokenStore = {
    getAccessToken: () => state.access,
    getRefreshToken: () => state.refresh,
    setAccessToken: (t) => {
      state.access = t;
    },
    clear: () => {
      state.access = null;
      state.refresh = null;
    },
  };
  return { store, state };
}

const json = (status: number, body: unknown = {}) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });

function authHeader(init: RequestInit | undefined): string | undefined {
  const headers = init?.headers;
  if (!headers || headers instanceof Headers || Array.isArray(headers)) return undefined;
  return headers.Authorization;
}

const build: BuildInit = (token) => ({
  headers: token ? { Authorization: `Bearer ${token}` } : undefined,
});

/** 데이터 요청은 `valid` 토큰일 때만 200, 갱신은 `refreshResponse` 를 돌려주는 가짜 서버. */
function fakeServer(opts: { valid: string; refreshResponse: () => Promise<Response> }) {
  const calls: { url: string; init?: RequestInit }[] = [];
  const fetch = vi.fn<FetchLike>(async (url, init) => {
    calls.push({ url, init });
    if (url === REFRESH_URL) return opts.refreshResponse();
    return authHeader(init) === `Bearer ${opts.valid}` ? json(200, { ok: true }) : json(401);
  });
  const refreshCalls = () => calls.filter((c) => c.url === REFRESH_URL);
  return { fetch, calls, refreshCalls };
}

describe('createAuthFetcher', () => {
  it('401 이면 한 번 갱신하고 새 토큰으로 원 요청을 재시도한다', async () => {
    const { store, state } = memoryStore('old', 'r1');
    const server = fakeServer({
      valid: 'new',
      refreshResponse: async () => json(200, { access_token: 'new', token_type: 'bearer' }),
    });
    const onAuthLost = vi.fn();
    const { authFetch } = createAuthFetcher({
      fetch: server.fetch,
      baseUrl: BASE,
      store,
      onAuthLost,
    });

    const res = await authFetch(DATA_URL, build);

    expect(res.status).toBe(200);
    expect(state.access).toBe('new');
    expect(server.refreshCalls()).toHaveLength(1);
    // 백엔드 계약: POST JSON `{ refresh_token }` (backend/routers/auth.py)
    const refreshInit = server.refreshCalls()[0].init;
    expect(refreshInit?.method).toBe('POST');
    expect(refreshInit?.body).toBe(JSON.stringify({ refresh_token: 'r1' }));
    expect(server.calls.map((c) => authHeader(c.init))).toEqual([
      'Bearer old',
      undefined,
      'Bearer new',
    ]);
    expect(onAuthLost).not.toHaveBeenCalled();
  });

  it('401 이 아니면 갱신하지 않는다', async () => {
    const { store } = memoryStore('ok', 'r1');
    const server = fakeServer({ valid: 'ok', refreshResponse: async () => json(500) });
    const { authFetch } = createAuthFetcher({
      fetch: server.fetch,
      baseUrl: BASE,
      store,
      onAuthLost: vi.fn(),
    });

    expect((await authFetch(DATA_URL, build)).status).toBe(200);
    expect(server.refreshCalls()).toHaveLength(0);
  });

  it('동시에 여러 요청이 401 이어도 갱신은 한 번이다', async () => {
    const { store } = memoryStore('old', 'r1');
    let release: () => void = () => {};
    const gate = new Promise<void>((resolve) => {
      release = resolve;
    });
    const server = fakeServer({
      valid: 'new',
      // 갱신 응답을 붙잡아 두어 나머지 401 들이 "갱신 진행 중"에 도착하게 만든다.
      refreshResponse: async () => {
        await gate;
        return json(200, { access_token: 'new' });
      },
    });
    const { authFetch } = createAuthFetcher({
      fetch: server.fetch,
      baseUrl: BASE,
      store,
      onAuthLost: vi.fn(),
    });

    const pending = [1, 2, 3, 4, 5].map(() => authFetch(DATA_URL, build));
    await vi.waitFor(() => expect(server.refreshCalls()).toHaveLength(1));
    release();
    const results = await Promise.all(pending);

    expect(results.map((r) => r.status)).toEqual([200, 200, 200, 200, 200]);
    expect(server.refreshCalls()).toHaveLength(1);
  });

  it('다른 요청이 이미 갱신을 끝냈으면 갱신 없이 새 토큰으로 재시도한다', async () => {
    const { store, state } = memoryStore('old', 'r1');
    const server = fakeServer({ valid: 'new', refreshResponse: async () => json(500) });
    // 첫 응답(401)이 돌아오기 전에 저장소 토큰이 바뀐 상황.
    const fetch = vi.fn<FetchLike>(async (url, init) => {
      const res = await server.fetch(url, init);
      state.access = 'new';
      return res;
    });
    const { authFetch } = createAuthFetcher({ fetch, baseUrl: BASE, store, onAuthLost: vi.fn() });

    expect((await authFetch(DATA_URL, build)).status).toBe(200);
    expect(server.refreshCalls()).toHaveLength(0);
  });

  it('갱신이 거절(401)되면 토큰을 지우고 onAuthLost 를 한 번 부르고 원 401 을 돌려준다', async () => {
    const { store, state } = memoryStore('old', 'bad');
    const server = fakeServer({ valid: 'new', refreshResponse: async () => json(401) });
    const onAuthLost = vi.fn();
    const { authFetch } = createAuthFetcher({
      fetch: server.fetch,
      baseUrl: BASE,
      store,
      onAuthLost,
    });

    const results = await Promise.all([authFetch(DATA_URL, build), authFetch(DATA_URL, build)]);

    expect(results.map((r) => r.status)).toEqual([401, 401]);
    expect(state).toEqual({ access: null, refresh: null });
    expect(onAuthLost).toHaveBeenCalledTimes(1);
    expect(server.refreshCalls()).toHaveLength(1);
    // 데이터 요청 2 + 갱신 1 + 토큰 없는 재시도 2(GET 이라). 이 가짜 서버는 로그인 필수 엔드포인트라
    // 토큰 없는 재시도도 401 이다. 갱신 요청의 401 이 다시 갱신을 부르지 않는다.
    expect(server.calls).toHaveLength(5);
    expect(server.calls.slice(3).map((c) => authHeader(c.init))).toEqual([undefined, undefined]);
  });

  it('refresh 토큰이 없으면 갱신 요청 없이 로그아웃 처리한다', async () => {
    const { store, state } = memoryStore('old', null);
    const server = fakeServer({ valid: 'new', refreshResponse: async () => json(200) });
    const onAuthLost = vi.fn();
    const { authFetch } = createAuthFetcher({
      fetch: server.fetch,
      baseUrl: BASE,
      store,
      onAuthLost,
    });

    expect((await authFetch(DATA_URL, build)).status).toBe(401);
    expect(server.refreshCalls()).toHaveLength(0);
    expect(state.access).toBeNull();
    expect(onAuthLost).toHaveBeenCalledTimes(1);
  });

  it('토큰 없이 보낸 요청의 401 은 갱신하지 않는다', async () => {
    const { store } = memoryStore(null, 'r1');
    const server = fakeServer({ valid: 'new', refreshResponse: async () => json(200) });
    const onAuthLost = vi.fn();
    const { authFetch } = createAuthFetcher({
      fetch: server.fetch,
      baseUrl: BASE,
      store,
      onAuthLost,
    });

    expect((await authFetch(DATA_URL, build)).status).toBe(401);
    expect(server.calls).toHaveLength(1);
    expect(onAuthLost).not.toHaveBeenCalled();
  });

  it('재시도도 401 이면 더 갱신하지 않고 그대로 돌려준다', async () => {
    const { store } = memoryStore('old', 'r1');
    // 갱신은 성공하지만 새 토큰도 서버가 거절하는 경우.
    const server = fakeServer({
      valid: 'never',
      refreshResponse: async () => json(200, { access_token: 'new' }),
    });
    const { authFetch } = createAuthFetcher({
      fetch: server.fetch,
      baseUrl: BASE,
      store,
      onAuthLost: vi.fn(),
    });

    expect((await authFetch(DATA_URL, build)).status).toBe(401);
    expect(server.refreshCalls()).toHaveLength(1);
    expect(server.calls).toHaveLength(3);
  });

  it('갱신이 일시 장애(5xx·네트워크)면 토큰을 지우지 않고 원 401 을 돌려준다', async () => {
    for (const refreshResponse of [
      async () => json(503),
      async (): Promise<Response> => {
        throw new TypeError('Failed to fetch');
      },
    ]) {
      const { store, state } = memoryStore('old', 'r1');
      const server = fakeServer({ valid: 'new', refreshResponse });
      const onAuthLost = vi.fn();
      const { authFetch } = createAuthFetcher({
        fetch: server.fetch,
        baseUrl: BASE,
        store,
        onAuthLost,
      });

      expect((await authFetch(DATA_URL, build)).status).toBe(401);
      expect(state).toEqual({ access: 'old', refresh: 'r1' });
      expect(onAuthLost).not.toHaveBeenCalled();
      // 일시 장애에는 토큰 없이 다시 묻지 않는다 — 로그인 사용자에게 게스트 화면이 보이게 된다.
      expect(server.calls.filter((c) => c.url === DATA_URL)).toHaveLength(1);
    }
  });

  it('갱신 응답에 access_token 이 없으면 저장하지 않는다', async () => {
    const { store, state } = memoryStore('old', 'r1');
    const server = fakeServer({ valid: 'new', refreshResponse: async () => json(200, {}) });
    const { authFetch } = createAuthFetcher({
      fetch: server.fetch,
      baseUrl: BASE,
      store,
      onAuthLost: vi.fn(),
    });

    expect((await authFetch(DATA_URL, build)).status).toBe(401);
    expect(state.access).toBe('old');
  });

  describe('갱신이 로그인 종료로 끝났을 때 (20261215-1527)', () => {
    /**
     * 로그인 선택 엔드포인트 흉내: 토큰이 없으면 비로그인으로 200, `valid` 면 200, 그 밖의 토큰은 401.
     * 백엔드 `get_optional_user` 의 계약이다(헤더 없음 → None, 무효 토큰 → 401).
     */
    function optionalAuthServer(refreshStatus: number) {
      const calls: { url: string; init?: RequestInit }[] = [];
      const fetch = vi.fn<FetchLike>(async (url, init) => {
        calls.push({ url, init });
        if (url === REFRESH_URL) return json(refreshStatus);
        const auth = authHeader(init);
        if (auth === undefined) return json(200, { viewer: 'guest' });
        return auth === 'Bearer valid' ? json(200, { viewer: 'me' }) : json(401);
      });
      const dataCalls = () => calls.filter((c) => c.url !== REFRESH_URL);
      return { fetch, calls, dataCalls };
    }

    const withMethod =
      (method: string | undefined): BuildInit =>
      (token) => ({ ...build(token), method });

    it.each(['GET', 'HEAD', undefined])('%s 는 토큰 없이 한 번 더 보낸다', async (method) => {
      const { store, state } = memoryStore('expired', 'expired-refresh');
      const server = optionalAuthServer(401);
      const onAuthLost = vi.fn();
      const { authFetch } = createAuthFetcher({
        fetch: server.fetch,
        baseUrl: BASE,
        store,
        onAuthLost,
      });

      const res = await authFetch(DATA_URL, withMethod(method));

      expect(res.status).toBe(200);
      expect(await res.json()).toEqual({ viewer: 'guest' });
      expect(state).toEqual({ access: null, refresh: null });
      expect(onAuthLost).toHaveBeenCalledTimes(1);
      expect(server.dataCalls().map((c) => authHeader(c.init))).toEqual([
        'Bearer expired',
        undefined,
      ]);
    });

    it.each(['POST', 'PUT', 'PATCH', 'DELETE', 'post'])(
      '%s 는 토큰 없이 다시 보내지 않고 401 을 올린다 — 게스트로 저장되지 않게',
      async (method) => {
        const { store } = memoryStore('expired', 'expired-refresh');
        const server = optionalAuthServer(401);
        const { authFetch } = createAuthFetcher({
          fetch: server.fetch,
          baseUrl: BASE,
          store,
          onAuthLost: vi.fn(),
        });

        const res = await authFetch(DATA_URL, withMethod(method));

        expect(res.status).toBe(401);
        expect(server.dataCalls()).toHaveLength(1);
      },
    );

    it('refresh 토큰이 아예 없을 때도(400 과 같은 로그인 종료) GET 은 토큰 없이 다시 보낸다', async () => {
      const { store } = memoryStore('expired', null);
      const server = optionalAuthServer(200);
      const { authFetch } = createAuthFetcher({
        fetch: server.fetch,
        baseUrl: BASE,
        store,
        onAuthLost: vi.fn(),
      });

      expect((await authFetch(DATA_URL, build)).status).toBe(200);
      expect(server.calls.filter((c) => c.url === REFRESH_URL)).toHaveLength(0);
    });

    it('응답을 기다리는 사이 다른 요청이 로그인을 끝냈으면 GET 은 갱신 없이 토큰 없이 다시 보낸다', async () => {
      const { store, state } = memoryStore('expired', 'r1');
      const server = optionalAuthServer(200);
      const fetch = vi.fn<FetchLike>(async (url, init) => {
        const res = await server.fetch(url, init);
        state.access = null; // 첫 응답이 돌아오기 전에 다른 요청의 갱신이 실패해 토큰이 지워짐.
        return res;
      });
      const { authFetch } = createAuthFetcher({ fetch, baseUrl: BASE, store, onAuthLost: vi.fn() });

      expect((await authFetch(DATA_URL, build)).status).toBe(200);
      expect(server.calls.filter((c) => c.url === REFRESH_URL)).toHaveLength(0);
      expect(server.dataCalls()).toHaveLength(2);

      // 같은 상황의 POST 는 다시 보내지 않는다.
      state.access = 'expired';
      server.calls.length = 0;
      expect((await authFetch(DATA_URL, withMethod('POST'))).status).toBe(401);
      expect(server.dataCalls()).toHaveLength(1);
    });
  });
});
