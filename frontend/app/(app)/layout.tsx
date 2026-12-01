import { Sidebar } from "@/components/Sidebar";
import { ChatBubble } from "@/components/ChatBubble";
import { SessionProvider } from "@/components/SessionProvider";
import { EnvProvider } from "@/components/EnvProvider";
import { AuthGuard } from "@/components/AuthGuard";
import { ActivityProvider } from "@/components/ActivityProvider";
import { ActivityDock } from "@/components/activity/ActivityDock";

export default function AppLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <SessionProvider>
      <AuthGuard>
        <EnvProvider>
          <ActivityProvider>
            <div className="flex h-screen overflow-hidden bg-white">
              <Sidebar />
              <main className="flex-1 overflow-y-auto scroll-thin">
                {children}
              </main>
              <ChatBubble />
              <ActivityDock />
            </div>
          </ActivityProvider>
        </EnvProvider>
      </AuthGuard>
    </SessionProvider>
  );
}
