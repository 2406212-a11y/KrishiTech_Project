# KrishiTech frontend

Next.js 15.5 (App Router) · TypeScript · Tailwind CSS 4 · shadcn/ui-style components (Radix + cva) themed with
KrishiTech tokens · Framer Motion · Recharts · React Hook Form + Zod · next-intl.

```bash
npm install
cp ../.env.example .env.local     # only the frontend section matters: BACKEND_ORIGIN, NEXT_PUBLIC_*
npm run dev                        # http://localhost:3000 (the API must run on BACKEND_ORIGIN)
npm run lint && npm run typecheck && npm test
npm run build && npm run e2e       # e2e starts a fresh local database + API + production build
```

The browser only calls this app; `/api/*` is proxied to FastAPI so session cookies stay first-party.
`/design-system` shows every reusable component.
