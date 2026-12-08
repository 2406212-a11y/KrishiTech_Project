import { afterEach, describe, expect, it, vi } from "vitest";

import { api, ApiError, readCookie } from "@/lib/api";

afterEach(() => {
  vi.restoreAllMocks();
  document.cookie = "kt_csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT";
});

describe("api client", () => {
  it("reads cookies", () => {
    expect(readCookie("kt_csrf", "a=1; kt_csrf=abc%3D; b=2")).toBe("abc=");
  });

  it("sends the CSRF header only on unsafe methods", async () => {
    document.cookie = "kt_csrf=tok123";
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async () => new Response(JSON.stringify({ ok: 1 }), { status: 200 }));
    await api("/auth/me");
    await api("/auth/logout", { method: "POST" });
    const [, getInit] = fetchMock.mock.calls[0];
    const [, postInit] = fetchMock.mock.calls[1];
    expect(new Headers(getInit?.headers).get("X-CSRF-Token")).toBeNull();
    expect(new Headers(postInit?.headers).get("X-CSRF-Token")).toBe("tok123");
    expect(fetchMock.mock.calls[0][0]).toBe("/api/v1/auth/me");
  });

  it("turns the error envelope into ApiError", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify({ error: { code: "phone_taken", message: "Taken.", details: {}, request_id: "r1" } }), { status: 409 }),
    );
    await expect(api("/auth/register/farmer", { json: {} })).rejects.toMatchObject({ status: 409, code: "phone_taken", requestId: "r1" });
  });

  it("reports network failures plainly", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("fetch failed"));
    const err = (await api("/x").catch((e: unknown) => e)) as ApiError;
    expect(err).toBeInstanceOf(ApiError);
    expect(err.code).toBe("network_error");
  });
});
