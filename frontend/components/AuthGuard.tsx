"use client";

import { useEffect } from "react";
import { usePathname, useRouter } from "next/navigation";
import { Loader2, WifiOff } from "lucide-react";
import { useSession } from "@/components/SessionProvider";
import { Button } from "@/components/ui";

export function AuthGuard({ children }: { children: React.ReactNode }) {
  const { status, me, error, reload } = useSession();
  const router = useRouter();
  const pathname = usePathname();

  const mustChangePassword = me?.user.must_change_password ?? false;

  useEffect(() => {
    if (status === "anonymous") {
      const next = encodeURIComponent(pathname);
      router.replace(`/login?next=${next}`);
      return;
    }
    if (status === "authenticated" && mustChangePassword) {
      router.replace("/change-password");
    }
  }, [status, mustChangePassword, pathname, router]);

  if (error !== null && status !== "anonymous") {
    return (
      <div className="grid h-screen w-full place-items-center bg-canvas p-6">
        <div className="max-w-sm text-center">
          <WifiOff className="mx-auto h-7 w-7 text-faint" strokeWidth={1.5} />
          <p className="mt-3 font-bold text-ink">Cannot reach the API</p>
          <p className="mt-1 text-sm text-muted">{error}</p>
          <div className="mt-4">
            <Button variant="outline" onClick={() => void reload()}>
              Try again
            </Button>
          </div>
          <p className="mt-3 text-xs text-faint">
            You are still signed in — this is a connection problem, not a session
            one.
          </p>
        </div>
      </div>
    );
  }

  if (status !== "authenticated" || mustChangePassword) {
    return (
      <div className="grid h-screen w-full place-items-center bg-canvas">
        <Loader2 className="h-6 w-6 animate-spin text-faint" />
      </div>
    );
  }

  return <>{children}</>;
}
