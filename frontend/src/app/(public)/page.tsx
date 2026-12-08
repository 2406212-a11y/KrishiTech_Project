import Link from "next/link";

import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";

export default function Landing() {
  return (
    <>
      <Card className="gap-4 p-6 sm:p-8">
        <h1 className="text-[28px] font-semibold leading-9">Welcome to KrishiTech</h1>
        <p className="text-[15px] text-charcoal-600">
          Farmers track crops and sell upcoming harvests. Verified buyers plan procurement. Everyone sees mandi prices with
          their source and reporting date.
        </p>
        <div className="flex flex-col gap-3 sm:flex-row">
          <Button asChild block>
            <Link href="/login">Sign in</Link>
          </Button>
          <Button asChild variant="secondary" block>
            <Link href="/register/farmer">Register as farmer</Link>
          </Button>
        </div>
        <Link href="/register/buyer" className="text-sm font-semibold text-forest-700">
          Registering a business that buys produce? Create a buyer account
        </Link>
      </Card>
    </>
  );
}
