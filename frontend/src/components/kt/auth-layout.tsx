import type { ReactNode } from "react";

import { Brand } from "@/components/layout/brand";

const POINTS = [
  "Plan, sow and record progress for every plot",
  "Compare offers with the latest reported mandi prices",
  "Sell upcoming harvests to verified buyers",
];

/** Split layout from the AuthLogin artboard: brand panel + form column. */
export function AuthLayout({ children }: { children: ReactNode }) {
  return (
    <div className="flex min-h-dvh flex-col lg:flex-row">
      <aside className="flex flex-col justify-between gap-8 bg-forest-950 px-6 py-8 text-white sm:px-10 lg:w-[44%] lg:px-14 lg:py-12">
        <Brand light />
        <div className="hidden flex-col gap-4 lg:flex">
          <p className="max-w-[520px] text-[40px] font-semibold leading-[50px]">From sowing to selling, in one place.</p>
          <p className="max-w-[520px] text-[17px] text-[#b8d3c3]">
            Track your crops, see mandi prices with their reporting dates, and agree sales with verified buyers
            before harvest — on the web or on WhatsApp.
          </p>
          <ul className="mt-4 flex flex-col gap-3.5">
            {POINTS.map((p, i) => (
              <li key={p} className="flex items-center gap-3 text-[15px] text-[#e4efe8]">
                <span className="flex size-7 items-center justify-center rounded-lg bg-white/10 text-sm font-bold text-gold-500">
                  {i + 1}
                </span>
                {p}
              </li>
            ))}
          </ul>
        </div>
        <p className="hidden text-[13px] text-[#9fbfae] lg:block">
          Prices are shown with market, reported date and source. Expected harvests are always labelled estimates.
        </p>
      </aside>
      <main id="main" className="flex flex-1 justify-center px-4 py-8 sm:px-10 lg:py-12">
        <div className="flex w-full max-w-[480px] flex-col gap-6">{children}</div>
      </main>
    </div>
  );
}
