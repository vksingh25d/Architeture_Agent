import { beforeEach, describe, expect, it } from 'vitest';
import { useAuth } from '../store/auth';

describe('auth store RBAC helper', () => {
  beforeEach(() => useAuth.getState().logout());
  it('checks permissions from the signed-in user', () => {
    useAuth.getState().setSession('t', { id: '1', email: 'a@demo.local', display_name: 'A', roles: ['ARB Reviewer'], permissions: ['approval:decide'], is_demo: true });
    expect(useAuth.getState().can('approval:decide')).toBe(true);
    expect(useAuth.getState().can('admin:manage')).toBe(false);
  });
  it('treats admin as all permissions and clears on logout', () => {
    useAuth.getState().setSession('t', { id: '1', email: 'x', display_name: 'X', roles: [], permissions: ['admin'], is_demo: true });
    expect(useAuth.getState().can('template:manage')).toBe(true);
    useAuth.getState().logout();
    expect(useAuth.getState().can('template:manage')).toBe(false);
  });
});
