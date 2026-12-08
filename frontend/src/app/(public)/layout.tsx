import { AuthLayout } from "@/components/kt/auth-layout";

export default function PublicLayout({ children }: { children: React.ReactNode }) {
  return <AuthLayout>{children}</AuthLayout>;
}
