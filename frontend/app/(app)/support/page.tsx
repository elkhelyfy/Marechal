import { LifeBuoy, Mail, MessageSquare } from "lucide-react";
import { PageTitle, Card, Button } from "@/components/ui";

export default function SupportPage() {
  return (
    <div className="min-h-full">
      <header className="frosted sticky top-0 z-10 flex h-14 items-center border-b border-line px-8">
        <PageTitle>support + feedback</PageTitle>
      </header>

      <div className="mx-auto max-w-4xl px-8 py-8">
        <p className="text-sm text-muted">
          We&apos;re here to help. Reach out or send us your thoughts.
        </p>

        <div className="mt-6 grid grid-cols-1 gap-4 sm:grid-cols-3">
          {[
            { icon: <MessageSquare className="h-6 w-6" />, title: "Live chat", sub: "Typical reply in minutes" },
            { icon: <Mail className="h-6 w-6" />, title: "Email us", sub: "support@marechal.app" },
            { icon: <LifeBuoy className="h-6 w-6" />, title: "Help center", sub: "Guides & FAQs" },
          ].map((c) => (
            <Card key={c.title} className="card-lift text-center">
              <span className="mx-auto grid h-12 w-12 place-items-center rounded-xl bg-gradient-to-br from-cyan-soft to-brand-soft text-brand">
                {c.icon}
              </span>
              <p className="mt-3 font-display font-bold text-ink">{c.title}</p>
              <p className="text-sm text-muted">{c.sub}</p>
            </Card>
          ))}
        </div>

        <Card className="mt-6">
          <h2 className="font-display text-lg font-bold text-ink">Send feedback</h2>
          <textarea
            rows={5}
            placeholder="What's working, what's not, what would you love to see?"
            className="mt-3 w-full resize-none rounded-lg border border-line-strong bg-white px-3.5 py-3 text-sm placeholder:text-faint focus:border-brand focus:outline-none focus:ring-2 focus:ring-brand/20"
          />
          <div className="mt-3 flex justify-end">
            <Button>Submit feedback</Button>
          </div>
        </Card>
      </div>
    </div>
  );
}
