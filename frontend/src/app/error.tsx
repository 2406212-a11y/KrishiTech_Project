"use client";

import { ErrorState } from "@/components/kt/states";

export default function GlobalError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return (
    <main id="main" className="mx-auto flex min-h-dvh max-w-lg flex-col justify-center p-6">
      <ErrorState message="Something went wrong while showing this page." requestId={error.digest} onRetry={reset} />
    </main>
  );
}
