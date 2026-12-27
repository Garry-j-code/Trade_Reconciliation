import type {
  ApprovalRequest,
  ApprovalResponse,
  BreakDetailResponse,
  BreaksQuery,
  HealthResponse,
  BreakInvestigateAccepted,
  ChatTurn,
  BreakInvestigateJob,
  InvestigateStatusResponse,
  OverrideRequest,
  PaginatedBreaks,
  PaginatedMatches,
  ReconRunRequest,
  ReconRunResponse,
  SummaryResponse,
} from "./types";
import { bearerToken, clearTokens } from "../auth/session";

const BASE = (import.meta.env.VITE_API_BASE ?? "").replace(/\/$/, "");

export class ApiError extends Error {
  status: number;
  detail: string;

  constructor(status: number, detail: string) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

function apiUrl(path: string): string {
  return `${BASE}${path}`;
}

function looksLikeHtml(text: string): boolean {
  const trimmed = text.trim();
  return /^<!doctype html/i.test(trimmed) || /<html[\s>]/i.test(trimmed);
}

function cdnGatewayMessage(status: number, text: string): string | null {
  const html = looksLikeHtml(text);
  const fromCloudFront =
    /cloudfront/i.test(text) || /the request could not be satisfied/i.test(text);
  if (status === 504 || (html && /gateway timeout|\b504\b/i.test(text))) {
    return "Gateway timeout: the API did not respond in time. Wait a moment and try again, then refresh the dashboard.";
  }
  if (status === 502 || (html && /\b502\b/i.test(text))) {
    return "Bad gateway: the API origin is unreachable. Try again in a moment.";
  }
  if (html && (fromCloudFront || status >= 500)) {
    return "The CDN returned an HTML error instead of JSON. Try again in a moment.";
  }
  return null;
}

async function readDetail(res: Response): Promise<string> {
  const text = await res.text();
  if (!text) return res.statusText || `HTTP ${res.status}`;
  const cdn = cdnGatewayMessage(res.status, text);
  if (cdn) return cdn;
  try {
    const body: unknown = JSON.parse(text);
    if (body && typeof body === "object" && "detail" in body) {
      const detail = (body as { detail: unknown }).detail;
      if (typeof detail === "string") return detail;
      if (Array.isArray(detail)) {
        return detail
          .map((item) => {
            if (item && typeof item === "object" && "msg" in item) {
              return String((item as { msg: unknown }).msg);
            }
            return JSON.stringify(item);
          })
          .join("; ");
      }
      return JSON.stringify(detail);
    }
    return text;
  } catch {
    if (looksLikeHtml(text)) {
      return `HTTP ${res.status}: the API returned an HTML error page instead of JSON.`;
    }
    return text;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const headers: Record<string, string> = {
    Accept: "application/json",
    ...(init?.body ? { "Content-Type": "application/json" } : {}),
  };
  const token = path === "/health" ? null : bearerToken();
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }
  Object.assign(headers, init?.headers ?? {});

  let res: Response;
  try {
    res = await fetch(apiUrl(path), {
      ...init,
      headers,
    });
  } catch (err) {
    const message = err instanceof Error ? err.message : "Network error";
    throw new ApiError(
      0,
      `Cannot reach API at ${BASE || "the Vite proxy (http://127.0.0.1:8000)"}. ${message}. Is \`uv run serve-api\` running?`,
    );
  }
  if (res.status === 401 && path !== "/health") {
    clearTokens();
    window.dispatchEvent(new Event("auth:unauthorized"));
  }
  if (!res.ok) {
    throw new ApiError(res.status, await readDetail(res));
  }
  if (res.status === 204) {
    return undefined as T;
  }
  return (await res.json()) as T;
}

function queryString(params: Record<string, string | number | undefined>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === "") continue;
    search.set(key, String(value));
  }
  const qs = search.toString();
  return qs ? `?${qs}` : "";
}

export function getHealth(): Promise<HealthResponse> {
  return request<HealthResponse>("/health");
}

export function getSummary(query: { from_date?: string; to_date?: string } = {}): Promise<SummaryResponse> {
  return request<SummaryResponse>(
    `/api/summary${queryString({
      from_date: query.from_date,
      to_date: query.to_date,
    })}`,
  );
}

export function getBreaks(query: BreaksQuery = {}): Promise<PaginatedBreaks> {
  return request<PaginatedBreaks>(
    `/api/breaks${queryString({
      desk: query.desk,
      symbol: query.symbol,
      break_type: query.break_type,
      date: query.trade_date,
      from_date: query.from_date,
      to_date: query.to_date,
      date_from: query.date_from,
      date_to: query.date_to,
      status: query.status,
      sort: query.sort,
      order: query.order,
      page: query.page,
      page_size: query.page_size,
    })}`,
  );
}

export function getBreak(id: string): Promise<BreakDetailResponse> {
  return request<BreakDetailResponse>(`/api/breaks/${id}`);
}

export function getMatches(page = 1, pageSize = 25): Promise<PaginatedMatches> {
  return request<PaginatedMatches>(
    `/api/matches${queryString({ page, page_size: pageSize })}`,
  );
}

export function runRecon(body: ReconRunRequest = { mode: "rematch" }): Promise<ReconRunResponse> {
  return request<ReconRunResponse>("/api/recon/run", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function getInvestigateStatus(
  jobId?: string | null,
): Promise<InvestigateStatusResponse> {
  return request<InvestigateStatusResponse>(
    `/api/recon/investigate-status${queryString({ job_id: jobId ?? undefined })}`,
  );
}

export function approveBreak(
  id: string,
  body: ApprovalRequest = {},
): Promise<ApprovalResponse> {
  return request<ApprovalResponse>(`/api/breaks/${id}/approve`, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function rejectBreak(
  id: string,
  body: OverrideRequest,
): Promise<ApprovalResponse> {
  return request<ApprovalResponse>(`/api/breaks/${id}/reject`, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function overrideBreak(
  id: string,
  body: OverrideRequest,
): Promise<ApprovalResponse> {
  return request<ApprovalResponse>(`/api/breaks/${id}/override`, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function startBreakInvestigate(
  id: string,
  message = "",
  history: ChatTurn[] = [],
): Promise<BreakInvestigateAccepted> {
  return request<BreakInvestigateAccepted>(`/api/breaks/${id}/investigate`, {
    method: "POST",
    body: JSON.stringify({ message, history }),
  });
}

export function getBreakInvestigateJob(
  breakId: string,
  jobId: string,
): Promise<BreakInvestigateJob> {
  return request<BreakInvestigateJob>(
    `/api/breaks/${breakId}/investigate-jobs/${jobId}`,
  );
}
