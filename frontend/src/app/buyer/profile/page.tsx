"use client";

import { ChangePasswordCard, SessionsCard } from "@/components/kt/account-security";
import { PageHeader } from "@/components/kt/page-header";
import { ProfileForm } from "@/components/kt/profile-form";

export default function ProfilePage() {
  return (
    <>
      <PageHeader title="Profile" description="Your details, password and signed-in devices." />
      <ProfileForm />
      <div className="grid gap-5 lg:grid-cols-2">
        <ChangePasswordCard />
        <SessionsCard />
      </div>
    </>
  );
}
