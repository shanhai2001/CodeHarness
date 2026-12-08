import { describe, expect, it } from 'vitest';
import openapi from '../../contracts/openapi.json';

describe('OpenAPI contract snapshot', () => {
  it('matches the supported backend version', () => {
    expect(openapi.info.version).toBe('0.4.0');
  });

  it('contains the REST and SSE endpoints used by the client', () => {
    expect(openapi.paths).toHaveProperty('/health');
    expect(openapi.paths).toHaveProperty('/api/workspaces');
    expect(openapi.paths).toHaveProperty('/api/workspaces/{workspace_id}/agent-runs');
    expect(openapi.paths).toHaveProperty('/api/workspaces/{workspace_id}/agent-runs/{run_id}/events');
  });

  it('does not advertise the removed legacy run stream', () => {
    expect(openapi.paths).not.toHaveProperty('/api/workspaces/{workspace_id}/runs/{run_id}/stream');
  });
});
