import { z } from "zod";

// Mirrors the backend rules (API_SPECIFICATION.md §2, ARCHITECTURE.md §8). The server stays the
// source of truth: it also rejects common passwords and passwords containing the phone/email.

const indianMobile = z
  .string()
  .trim()
  .transform((v) => v.replace(/[\s-]/g, ""))
  .refine((v) => /^(\+91)?[6-9]\d{9}$/.test(v) || /^\+[1-9]\d{7,14}$/.test(v), {
    message: "Enter a valid mobile number, e.g. 98765 43210.",
  });

export const password = z
  .string()
  .min(8, { message: "Use at least 8 characters." })
  .max(128, { message: "Use at most 128 characters." });

export const loginSchema = z.object({
  identifier: z.string().trim().min(3, { message: "Enter your email or mobile number." }),
  password: z.string().min(1, { message: "Enter your password." }),
});

export const registerFarmerSchema = z
  .object({
    full_name: z.string().trim().min(2, { message: "Enter your full name." }).max(120),
    phone: indianMobile,
    email: z.union([z.literal(""), z.email({ message: "Enter a valid email or leave it empty." })]).optional(),
    password,
    confirm_password: z.string(),
    state_id: z.string().optional(),
    district_id: z.string().optional(),
    village: z.string().trim().max(120).optional(),
  })
  .refine((v) => v.password === v.confirm_password, {
    path: ["confirm_password"],
    message: "Passwords do not match.",
  });

export const BUSINESS_TYPES = [
  ["trader", "Trader / commission agent"],
  ["processor", "Processor"],
  ["retailer", "Retailer or retail chain"],
  ["exporter", "Exporter"],
  ["hotel_restaurant", "Hotel or restaurant"],
  ["fpo", "Farmer producer organisation (FPO)"],
  ["institution", "Institution"],
  ["other", "Other"],
] as const;

export const registerBuyerSchema = z
  .object({
    full_name: z.string().trim().min(2, { message: "Enter the contact person's name." }).max(120),
    email: z.email({ message: "Enter a valid email." }),
    phone: z.union([z.literal(""), indianMobile]).optional(),
    business_name: z.string().trim().min(2, { message: "Enter the business name." }).max(160),
    business_type: z.enum(BUSINESS_TYPES.map(([v]) => v) as [string, ...string[]]),
    gstin: z
      .string()
      .trim()
      .toUpperCase()
      .refine((v) => v === "" || /^[0-9]{2}[A-Z0-9]{10}[0-9A-Z]Z[0-9A-Z]$/.test(v), {
        message: "Enter a valid 15-character GSTIN or leave it empty.",
      })
      .optional(),
    password,
    confirm_password: z.string(),
    state_id: z.string().optional(),
    district_id: z.string().optional(),
  })
  .refine((v) => v.password === v.confirm_password, {
    path: ["confirm_password"],
    message: "Passwords do not match.",
  });

export const forgotSchema = z.object({
  identifier: z.string().trim().min(3, { message: "Enter your email or mobile number." }),
});

export const resetSchema = z
  .object({ new_password: password, confirm_password: z.string() })
  .refine((v) => v.new_password === v.confirm_password, {
    path: ["confirm_password"],
    message: "Passwords do not match.",
  });

export type LoginValues = z.infer<typeof loginSchema>;
export type RegisterFarmerValues = z.input<typeof registerFarmerSchema>;
export type RegisterBuyerValues = z.input<typeof registerBuyerSchema>;
