"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { PageTitle } from "@/components/ui";
import { cn } from "@/lib/cn";

const SECTIONS = [
  { href: "/settings/organization", label: "Organization" },
  { href: "/settings/account", label: "Account" },
];

export default function SettingsLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  const pathname = usePathname();

  return (
    <div className="min-h-full">
      <header className="frosted sticky top-0 z-10 flex h-14 items-end border-b border-line px-8">
        <div className="flex w-full items-center gap-8">
          <PageTitle className="pb-2.5">settings</PageTitle>
          <nav className="flex gap-1">
            {SECTIONS.map((s) => {
              const active = pathname === s.href;
              return (
                <Link
                  key={s.href}
                  href={s.href}
                  className={cn(
                    "relative px-3 pb-3 pt-2 text-sm font-semibold transition-colors",
                    active ? "text-brand" : "text-muted hover:text-ink",
                  )}
                >
                  {s.label}
                  {active && (
                    <span className="absolute inset-x-2 bottom-0 h-0.5 rounded-full bg-brand" />
                  )}
                </Link>
              );
            })}
          </nav>
        </div>
      </header>

      <div className="mx-auto max-w-4xl space-y-10 px-8 py-8">{children}</div>
    </div>
  );
}
