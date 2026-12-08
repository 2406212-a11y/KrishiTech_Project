import type { FieldValues, Path, UseFormSetError } from "react-hook-form";

import { ApiError } from "@/lib/api";

/** Map an API error envelope onto form fields; returns a message for anything not field-specific. */
export function applyServerErrors<T extends FieldValues>(err: unknown, setError: UseFormSetError<T>, known: string[]): string | null {
  if (!(err instanceof ApiError)) return "Something went wrong. Please try again.";
  const fields = err.details.fields ?? [];
  let mapped = false;
  for (const f of fields) {
    const name = f.field.split(".").pop() ?? f.field;
    if (known.includes(name)) {
      setError(name as Path<T>, { message: f.message });
      mapped = true;
    }
  }
  if (err.code === "phone_taken" && known.includes("phone")) {
    setError("phone" as Path<T>, { message: err.message });
    return null;
  }
  if (err.code === "email_taken" && known.includes("email")) {
    setError("email" as Path<T>, { message: err.message });
    return null;
  }
  if (err.code === "weak_password" && known.includes("password")) {
    setError("password" as Path<T>, { message: err.message });
    return null;
  }
  return mapped && err.code === "validation_error" ? null : err.message;
}
