/** Minimal typed client for the FastAPI backend (same-origin via the /api proxy).
 *  - sends cookies, and X-CSRF-Token (from the readable kt_csrf cookie) on state-changing requests
 *  - turns the error envelope {error:{code,message,details,request_id}} into ApiError
 */

export type FieldError = { field: string; message: string };

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public details: { fields?: FieldError[]; [k: string]: unknown } = {},
    public requestId?: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export function readCookie(name: string, source: string = typeof document === "undefined" ? "" : document.cookie) {
  const match = source.split("; ").find((c) => c.startsWith(`${name}=`));
  return match ? decodeURIComponent(match.slice(name.length + 1)) : undefined;
}

const UNSAFE = new Set(["POST", "PUT", "PATCH", "DELETE"]);

export async function api<T>(path: string, init: RequestInit & { json?: unknown } = {}): Promise<T> {
  const method = (init.method ?? (init.json !== undefined ? "POST" : "GET")).toUpperCase();
  const headers = new Headers(init.headers);
  headers.set("Accept", "application/json");
  if (init.json !== undefined) headers.set("Content-Type", "application/json");
  if (UNSAFE.has(method)) {
    const csrf = readCookie("kt_csrf");
    if (csrf) headers.set("X-CSRF-Token", csrf);
  }
  let res: Response;
  try {
    res = await fetch(`/api/v1${path}`, {
      ...init,
      method,
      headers,
      credentials: "same-origin",
      body: init.json !== undefined ? JSON.stringify(init.json) : init.body,
    });
  } catch {
    throw new ApiError(0, "network_error", "Can't reach KrishiTech right now. Check your connection and try again.");
  }
  if (res.status === 204) return undefined as T;
  const body = await res.json().catch(() => null);
  if (!res.ok) {
    const e = body?.error;
    throw new ApiError(
      res.status,
      e?.code ?? "http_error",
      e?.message ??
        (res.status >= 500 ? "Something went wrong on our side. Please try again." : "Request failed."),
      e?.details ?? {},
      e?.request_id,
    );
  }
  return body as T;
}

// ---------------------------------------------------------------- shared types (API_SPECIFICATION.md §2)
export type Role = "farmer" | "buyer" | "admin";

export type Me = {
  id: string;
  role: Role;
  full_name: string;
  email: string | null;
  phone: string | null;
  status: string;
  preferred_language: string;
  farmer: null | {
    state_id: number | null;
    district_id: number | null;
    village: string | null;
    taluka: string | null;
    farming_experience_years: number | null;
    share_village_with_buyers: boolean;
  };
  buyer: null | {
    id: string;
    business_name: string;
    business_type: string;
    gstin: string | null;
    verification_status: "unsubmitted" | "pending" | "verified" | "rejected" | "suspended";
    can_contact_farmers: boolean;
  };
  whatsapp: { linked: boolean; available: boolean };
};

export type StateRef = { id: number; name: string; code: string; is_active: boolean };
export type DistrictRef = { id: number; state_id: number; name: string; former_names: string[] };

export const homeFor = (role: Role) => `/${role}`;
