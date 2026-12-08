import { cookies } from "next/headers";
import { getRequestConfig } from "next-intl/server";

// Only English ships in Phase 2. Konkani, Marathi and Hindi catalogues are added later; until a
// catalogue exists the user's preferred language falls back to English.
export const LOCALES = ["en"] as const;
export const DEFAULT_LOCALE = "en";

export default getRequestConfig(async () => {
  const wanted = (await cookies()).get("kt_locale")?.value;
  const locale = (LOCALES as readonly string[]).includes(wanted ?? "") ? (wanted as string) : DEFAULT_LOCALE;
  return { locale, messages: (await import(`../../messages/${locale}.json`)).default };
});
