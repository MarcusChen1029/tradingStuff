import { afterEach, describe, expect, it, vi } from 'vitest';
import { api } from './client';

function mockFetch(body: unknown, ok = true) {
  const fn = vi.fn().mockResolvedValue({ ok, status: ok ? 200 : 500, json: async () => body });
  vi.stubGlobal('fetch', fn);
  return fn;
}

afterEach(() => vi.unstubAllGlobals());

describe('api client', () => {
  it('listModels GETs /api/models', async () => {
    const fn = mockFetch([{ id: 1, name: 'm', ticker: 'TSLA', bar_resolution: '15Min', status: 'draft', current_version: 0, threshold: 0.5 }]);
    const r = await api.listModels();
    expect(fn).toHaveBeenCalledWith('/api/models');
    expect(r[0].id).toBe(1);
  });

  it('createModel POSTs JSON', async () => {
    const fn = mockFetch({ id: 5 });
    await api.createModel({ name: 'x', ticker: 'TSLA', bar_resolution: '15Min' });
    const [url, opts] = fn.mock.calls[0];
    expect(url).toBe('/api/models');
    expect(opts.method).toBe('POST');
    expect(JSON.parse(opts.body).ticker).toBe('TSLA');
  });

  it('throws on non-ok response', async () => {
    mockFetch({}, false);
    await expect(api.listModels()).rejects.toThrow('HTTP 500');
  });
});
