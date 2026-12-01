import { SessionProvider } from "@/components/SessionProvider";

export default function AuthLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <SessionProvider>
      <div className="flex min-h-screen flex-col items-center justify-center bg-canvas px-6 py-12">
        <div className="w-full max-w-md">
          <div className="mb-8 flex items-center justify-center gap-2.5">
            <span className="grid h-9 w-9 place-items-center rounded-md bg-brand font-display text-base font-extrabold text-white">
              M
            </span>
            <span className="font-display text-2xl font-extrabold lowercase tracking-tight text-brand">
              marechal
            </span>
          </div>
          {children}
        </div>
      </div>
    </SessionProvider>
  );
}
