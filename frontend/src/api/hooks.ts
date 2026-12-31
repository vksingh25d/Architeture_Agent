import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from './client';
import type {
  Adapters, Agent, Approval, Architecture, AuditEntry, Dashboard, Evaluation, Finding, Page, Rule, Standard, Template, User, Waiver,
} from './types';

const get = async <T,>(url: string, params?: Record<string, unknown>) => (await api.get<T>(url, { params })).data;
const clean = (p: Record<string, unknown>) => Object.fromEntries(Object.entries(p).filter(([, v]) => v !== '' && v !== undefined && v !== null));

export const useMe = (enabled = true) => useQuery({ queryKey: ['me'], queryFn: () => get<User>('/auth/me'), enabled });
export const useAdapters = () => useQuery({ queryKey: ['adapters'], queryFn: () => get<Adapters>('/system/adapters'), staleTime: 60_000 });
export const useDemoUsers = () => useQuery({ queryKey: ['demo-users'], queryFn: () => get<{ email: string; display_name: string; roles: string[] }[]>('/auth/demo-users') });
export const useDashboard = (domain?: string) =>
  useQuery({ queryKey: ['dashboard', domain], queryFn: () => get<Dashboard>('/dashboard', clean({ domain })), refetchInterval: 15_000 });

export interface ListParams { page?: number; page_size?: number; sort?: string; search?: string; [k: string]: unknown }
export const useArchitectures = (p: ListParams) =>
  useQuery({ queryKey: ['architectures', p], queryFn: () => get<Page<Architecture>>('/architectures', clean(p)), placeholderData: keepPreviousData });
export const useArchitecture = (id?: string) =>
  useQuery({ queryKey: ['architecture', id], queryFn: () => get<Architecture>(`/architectures/${id}`), enabled: !!id });
export const useEvaluations = (p: ListParams) =>
  useQuery({ queryKey: ['evaluations', p], queryFn: () => get<Page<Evaluation>>('/evaluations', clean(p)), placeholderData: keepPreviousData });
export const useEvaluation = (id?: string, live = false) =>
  useQuery({
    queryKey: ['evaluation', id],
    queryFn: () => get<Evaluation>(`/evaluations/${id}`),
    enabled: !!id,
    refetchInterval: (q) => (live && q.state.data && ['queued', 'running'].includes(q.state.data.status) ? 2000 : false),
  });
export const useFindings = (evaluationId: string | undefined, p: ListParams) =>
  useQuery({
    queryKey: ['findings', evaluationId, p],
    queryFn: () => get<Page<Finding>>(`/evaluations/${evaluationId}/findings`, clean(p)),
    enabled: !!evaluationId,
    placeholderData: keepPreviousData,
  });
export const useFinding = (id?: string) => useQuery({ queryKey: ['finding', id], queryFn: () => get<Finding>(`/findings/${id}`), enabled: !!id });
export const useCompare = (a?: string, b?: string) =>
  useQuery({ queryKey: ['compare', a, b], queryFn: () => get<any>(`/evaluations/${a}/compare/${b}`), enabled: !!a && !!b && a !== b });
export const usePendingReviews = () => useQuery({ queryKey: ['pending-reviews'], queryFn: () => get<Evaluation[]>('/reviews/pending') });
export const useApprovals = () => useQuery({ queryKey: ['approvals'], queryFn: () => get<Page<Approval>>('/approvals', { page_size: 100 }) });
export const useWaivers = (status?: string) =>
  useQuery({ queryKey: ['waivers', status], queryFn: () => get<Page<Waiver>>('/waivers', clean({ status, page_size: 100 })) });
export const useTemplates = () => useQuery({ queryKey: ['templates'], queryFn: () => get<Template[]>('/templates') });
export const useStandards = (domain?: string) => useQuery({ queryKey: ['standards', domain], queryFn: () => get<Standard[]>('/standards', clean({ domain })) });
export const useStandard = (id?: string) => useQuery({ queryKey: ['standard', id], queryFn: () => get<Standard>(`/standards/${id}`), enabled: !!id });
export const useRules = () => useQuery({ queryKey: ['rules'], queryFn: () => get<Rule[]>('/rules') });
export const useAgents = () => useQuery({ queryKey: ['agents'], queryFn: () => get<Agent[]>('/agents') });
export const useAudit = (p: ListParams) =>
  useQuery({ queryKey: ['audit', p], queryFn: () => get<Page<AuditEntry>>('/audit-logs', clean(p)), placeholderData: keepPreviousData });
export const useNotifications = () =>
  useQuery({ queryKey: ['notifications'], queryFn: () => get<{ unread: number; items: any[] }>('/notifications'), refetchInterval: 20_000 });
export const useKnowledgeSearch = (q: string, domain?: string) =>
  useQuery({ queryKey: ['kb', q, domain], queryFn: () => get<any>('/knowledge/search', clean({ q, domain, top_k: 8 })), enabled: q.trim().length > 2 });

/** POST/PATCH helper that invalidates the given query keys on success. */
export function useApiMutation<TBody = unknown, TResult = any>(
  method: 'post' | 'patch' | 'delete',
  url: (body: TBody) => string,
  invalidate: string[][],
  toPayload: (body: TBody) => unknown = (b) => b,
) {
  const qc = useQueryClient();
  return useMutation<TResult, unknown, TBody>({
    mutationFn: async (body) => (await api.request<TResult>({ method, url: url(body), data: toPayload(body) })).data,
    onSuccess: () => invalidate.forEach((k) => qc.invalidateQueries({ queryKey: k })),
  });
}
