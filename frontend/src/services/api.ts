import type {
  ApprovalResponse,
  ArticleResponse,
  ChangeRequestResponse,
  FactCheckResponse,
  HealthResponse,
  ResearchCreatePayload,
  ResearchCreateResponse,
  RunDetail,
  RunListResponse,
  SEOData,
  SourcesResponse,
  StatusResponse,
} from '../types';

export class ApiError extends Error {
  status: number;
  existingRunId: string | null;

  constructor(message: string, status: number, existingRunId: string | null = null) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.existingRunId = existingRunId;
  }
}

async function parseError(response: Response): Promise<ApiError> {
  let message = `Request failed (HTTP ${response.status})`;
  try {
    const data = await response.json();
    if (typeof data?.detail === 'string') {
      message = data.detail;
    } else if (Array.isArray(data?.detail)) {
      message = data.detail
        .map((item: { msg?: string; loc?: unknown[] }) => {
          const loc = Array.isArray(item.loc) ? item.loc.filter((p) => p !== 'body').join('.') : '';
          return loc ? `${loc}: ${item.msg ?? 'Invalid value'}` : item.msg ?? 'Invalid value';
        })
        .join('; ');
    } else if (data?.detail && typeof data.detail === 'object' && 'message' in data.detail) {
      message = String(data.detail.message);
    }
  } catch {
    // keep default message
  }
  return new ApiError(message, response.status, response.headers.get('X-Existing-Run-Id'));
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, {
      ...init,
      headers: {
        Accept: 'application/json',
        ...(init?.body ? { 'Content-Type': 'application/json' } : {}),
        ...(init?.headers ?? {}),
      },
    });
  } catch {
    throw new ApiError(
      'Cannot reach the DevDigest backend. Make sure the FastAPI server is running on http://127.0.0.1:8000.',
      0,
    );
  }
  if (!response.ok) {
    throw await parseError(response);
  }
  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

export const api = {
  health: () => request<HealthResponse>('/api/health'),
  listRuns: (limit = 100) => request<RunListResponse>(`/api/research?limit=${limit}`),
  createResearch: (payload: ResearchCreatePayload) =>
    request<ResearchCreateResponse>('/api/research', { method: 'POST', body: JSON.stringify(payload) }),
  getRun: (runId: string) => request<RunDetail>(`/api/research/${encodeURIComponent(runId)}`),
  getStatus: (runId: string) => request<StatusResponse>(`/api/research/${encodeURIComponent(runId)}/status`),
  getSources: (runId: string) => request<SourcesResponse>(`/api/research/${encodeURIComponent(runId)}/sources`),
  getArticle: (runId: string) => request<ArticleResponse>(`/api/research/${encodeURIComponent(runId)}/article`),
  updateArticle: (runId: string, payload: { markdown: string; title?: string | null }) =>
    request<ArticleResponse>(`/api/research/${encodeURIComponent(runId)}/article`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
  getFactCheck: (runId: string) => request<FactCheckResponse>(`/api/research/${encodeURIComponent(runId)}/fact-check`),
  getSeo: (runId: string) => request<SEOData>(`/api/research/${encodeURIComponent(runId)}/seo`),
  approve: (runId: string, acknowledgeUnverified = false) =>
    request<ApprovalResponse>(`/api/research/${encodeURIComponent(runId)}/approve`, {
      method: 'POST',
      body: JSON.stringify({ acknowledge_unverified: acknowledgeUnverified }),
    }),
  requestChanges: (runId: string, feedback: string) =>
    request<ChangeRequestResponse>(`/api/research/${encodeURIComponent(runId)}/request-changes`, {
      method: 'POST',
      body: JSON.stringify({ feedback }),
    }),
  exportUrl: (runId: string) => `/api/research/${encodeURIComponent(runId)}/export`,
  eventsUrl: (runId: string) => `/api/research/${encodeURIComponent(runId)}/events`,
};

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error) return error.message;
  return 'Something went wrong. Please try again.';
}
