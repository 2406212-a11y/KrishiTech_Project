import "@fontsource-variable/inter";
import "./globals.css";

import type { Metadata, Viewport } from "next";
import { NextIntlClientProvider } from "next-intl";
import { getLocale } from "next-intl/server";

import { Toaster } from "@/components/ui/toaster";
import { AuthProvider } from "@/lib/auth";

export const metadata: Metadata = {
  title: { default: "KrishiTech", template: "%s · KrishiTech" },
  description: "Crop tracking, mandi prices and pre-harvest selling for farmers and buyers in Goa, Maharashtra and Karnataka.",
};

export const viewport: Viewport = { themeColor: "#0B2A20", width: "device-width", initialScale: 1 };

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  const locale = await getLocale();
  return (
    <html lang={locale}>
      <body className="min-h-dvh antialiased">
        <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-[60] focus:rounded-lg focus:bg-surface focus:px-4 focus:py-2">
          Skip to content
        </a>
        <NextIntlClientProvider>
          <AuthProvider>{children}</AuthProvider>
          <Toaster />
        </NextIntlClientProvider>
      </body>
    </html>
  );
}
