import Link from "next/link";

import { Button } from "@/components/ui/button";

export default function NotFound() {
  return (
    <main id="main" className="mx-auto flex min-h-dvh max-w-md flex-col items-center justify-center gap-4 p-6 text-center">
      <p className="text-sm font-semibold text-forest-700">404</p>
      <h1 className="text-2xl font-semibold">This page doesn&apos;t exist</h1>
      <p className="text-charcoal-600">The link may be old, or the page may arrive in a later phase.</p>
      <Button asChild>
        <Link href="/">Go to KrishiTech</Link>
      </Button>
    </main>
  );
}
