import { describe, expect, it } from "vitest";

import { loginSchema, registerBuyerSchema, registerFarmerSchema } from "@/schemas/auth";

const farmer = { full_name: "Niraj Naik", phone: "98765 43210", password: "Mango-Harvest-2027", confirm_password: "Mango-Harvest-2027" };

describe("auth schemas", () => {
  it("accepts an Indian mobile in common formats", () => {
    for (const phone of ["9876543210", "98765 43210", "+91 98765-43210"]) {
      expect(registerFarmerSchema.safeParse({ ...farmer, phone }).success).toBe(true);
    }
  });
  it("rejects bad phone, short password and mismatched confirmation", () => {
    expect(registerFarmerSchema.safeParse({ ...farmer, phone: "12345" }).success).toBe(false);
    expect(registerFarmerSchema.safeParse({ ...farmer, password: "short", confirm_password: "short" }).success).toBe(false);
    const r = registerFarmerSchema.safeParse({ ...farmer, confirm_password: "different-123" });
    expect(r.success).toBe(false);
    expect(r.error?.issues[0].path).toEqual(["confirm_password"]);
  });
  it("has no role field to submit", () => {
    const parsed = registerFarmerSchema.parse({ ...farmer, role: "admin" } as never);
    expect("role" in parsed).toBe(false);
  });
  it("validates GSTIN and uppercases it", () => {
    const base = { full_name: "Ana", email: "a@b.co", business_name: "Mandovi", business_type: "retailer", password: "Konkan-Coast-2027", confirm_password: "Konkan-Coast-2027" };
    expect(registerBuyerSchema.parse({ ...base, gstin: "30aabcm1234a1z5" }).gstin).toBe("30AABCM1234A1Z5");
    expect(registerBuyerSchema.safeParse({ ...base, gstin: "BAD" }).success).toBe(false);
    expect(registerBuyerSchema.safeParse({ ...base, gstin: "" }).success).toBe(true);
  });
  it("requires login fields", () => {
    expect(loginSchema.safeParse({ identifier: "", password: "" }).success).toBe(false);
  });
});
