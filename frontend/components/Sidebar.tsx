"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState, useSyncExternalStore } from "react";
import {
  Building2,
  ChevronsUpDown,
  ExternalLink,
  LogOut,
  PanelLeftClose,
  PanelLeftOpen,
  UserRound,
} from "lucide-react";
import { mainNav, devNav, type NavItem } from "@/lib/nav";
import { useSession } from "@/components/SessionProvider";
import { ProgressBar } from "@/components/ui";
import { cn } from "@/lib/cn";

function formatCompact(n: number): string {
  if (n < 1000) return String(n);
  return `${(n / 1000).toFixed(1)}k`;
}

function UsageMeter({ label, value, max }: { label: string; value: number; max: number }) {
  return (
    <div className="space-y-1">
      <div className="flex items-baseline justify-between gap-2 text-xs">
        <span className="truncate text-muted">{label}</span>
        <span className="shrink-0 tabular-nums text-muted">
          {formatCompact(value)}/{formatCompact(max)}
        </span>
      </div>
      <ProgressBar value={value} max={max} tone="gray" />
    </div>
  );
}

const COLLAPSE_KEY = "cap:sidebar-collapsed";
const collapseListeners = new Set<() => void>();

function subscribeCollapse(fn: () => void): () => void {
  collapseListeners.add(fn);
  return () => collapseListeners.delete(fn);
}

function getCollapsed(): boolean {
  return window.localStorage.getItem(COLLAPSE_KEY) === "1";
}

function getCollapsedOnServer(): boolean {
  return false;
}

function storeCollapsed(value: boolean): void {
  window.localStorage.setItem(COLLAPSE_KEY, value ? "1" : "0");
  for (const fn of collapseListeners) fn();
}

function isActive(pathname: string, item: NavItem) {
  const base = item.matchPrefix ?? item.href;
  if (base === "/") return pathname === "/";
  return pathname === base || pathname.startsWith(base + "/");
}

function Item({
  item,
  active,
  collapsed,
}: {
  item: NavItem;
  active: boolean;
  collapsed: boolean;
}) {
  const Icon = item.icon;
  const inner = (
    <span
      data-active={active}
      title={collapsed ? item.label : undefined}
      className={cn(
        "nav-item group flex items-center text-xs font-normal text-ink/80 hover:bg-panel hover:text-ink data-[active=true]:font-medium",
        collapsed ? "justify-center px-0 py-2.5" : "gap-3 px-4 py-2",
      )}
    >
      <Icon className="h-[18px] w-[18px] shrink-0" strokeWidth={1.75} />
      {!collapsed && (
        <>
          <span className="flex-1 truncate">{item.label}</span>
          {item.badge && (
            <span className="rounded-sm bg-cyan-soft px-1.5 py-0.5 text-[9px] font-bold uppercase tracking-wide text-brand">
              {item.badge}
            </span>
          )}
          {item.external && (
            <ExternalLink className="h-3.5 w-3.5 text-faint" strokeWidth={2} />
          )}
        </>
      )}
    </span>
  );

  if (item.external) {
    return (
      <a href={item.href} target="_blank" rel="noopener noreferrer">
        {inner}
      </a>
    );
  }
  return <Link href={item.href}>{inner}</Link>;
}

export function Sidebar() {
  const pathname = usePathname();
  const router = useRouter();
  const { me, signOut } = useSession();
  const [userOpen, setUserOpen] = useState(false);
  const collapsed = useSyncExternalStore(
    subscribeCollapse,
    getCollapsed,
    getCollapsedOnServer,
  );

  function toggle() {
    storeCollapsed(!collapsed);
  }

  return (
    <aside
      className={cn(
        "flex h-full shrink-0 flex-col border-r border-line bg-white transition-[width] duration-200 ease-in-out",
        collapsed ? "w-16" : "w-64",
      )}
    >
      <div
        className={cn(
          "flex h-14 items-center border-b border-line",
          collapsed ? "justify-center px-0" : "gap-2.5 px-4",
        )}
      >
        <span className="grid h-7 w-7 shrink-0 place-items-center rounded-md bg-brand font-display text-sm font-extrabold text-white">
          M
        </span>
        {!collapsed && (
          <span className="font-display text-lg font-extrabold lowercase tracking-tight text-brand">
            marechal
          </span>
        )}
      </div>

      <button
        onClick={toggle}
        title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
        aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
        className={cn(
          "mx-2 mb-1 flex items-center rounded-md py-2 text-xs font-semibold text-muted transition-colors hover:bg-panel hover:text-ink cursor-pointer",
          collapsed ? "justify-center px-0" : "gap-2 px-2",
        )}
      >
        {collapsed ? (
          <PanelLeftOpen className="h-[18px] w-[18px]" strokeWidth={1.75} />
        ) : (
          <>
            <PanelLeftClose className="h-[18px] w-[18px]" strokeWidth={1.75} />
            <span>Collapse</span>
          </>
        )}
      </button>

      <nav className="flex-1 space-y-0.5 overflow-y-auto overflow-x-hidden px-2 py-2 scroll-thin">
        {mainNav.map((item) => (
          <Item
            key={item.href}
            item={item}
            active={isActive(pathname, item)}
            collapsed={collapsed}
          />
        ))}

        {collapsed ? (
          <div className="my-3 border-t border-line" />
        ) : (
          <div className="mt-3 border-t border-line pt-3">
            <p className="px-4 pb-1 text-[10px] font-bold uppercase tracking-widest text-faint">
              Developers
            </p>
          </div>
        )}

        {devNav.map((item) => (
          <Item
            key={item.href}
            item={item}
            active={isActive(pathname, item)}
            collapsed={collapsed}
          />
        ))}
      </nav>

      {!collapsed && (
        <div className="space-y-2.5 border-t border-line px-3 py-2.5">
          <UsageMeter label="Indexing" value={0} max={500} />
          <UsageMeter label="Queries" value={0} max={1000} />
        </div>
      )}

      <div className="relative space-y-1 border-t border-line p-2">
        <Link
          href="/settings/organization"
          title={collapsed ? "Organization" : undefined}
          className={cn(
            "flex w-full items-center rounded-md py-2 text-left transition-colors hover:bg-panel cursor-pointer",
            collapsed ? "justify-center px-0" : "gap-3 px-2",
          )}
        >
          <span className="grid h-8 w-8 shrink-0 place-items-center rounded-md bg-panel text-muted">
            <Building2 className="h-4 w-4" strokeWidth={1.75} />
          </span>
          {!collapsed && (
            <>
              <span className="min-w-0 flex-1">
                <span className="block truncate font-mono text-[11px] font-bold text-ink">
                  {me ? me.org_id.slice(0, 8) : "…"}
                </span>
                <span className="block text-[11px] text-muted">
                  Organization · {me?.role ?? "…"}
                </span>
              </span>
              <ChevronsUpDown className="h-4 w-4 text-faint" />
            </>
          )}
        </Link>

        {userOpen && !collapsed && (
          <div className="absolute inset-x-2 bottom-full mb-1 overflow-hidden rounded-lg border border-line bg-white shadow-lg">
            <Link
              href="/settings/account"
              onClick={() => setUserOpen(false)}
              className="flex items-center gap-2.5 px-3 py-2.5 text-sm font-semibold text-ink hover:bg-panel"
            >
              <UserRound className="h-4 w-4 text-muted" strokeWidth={1.75} />
              Account settings
            </Link>
            <button
              onClick={async () => {
                setUserOpen(false);
                await signOut();
                router.replace("/login");
              }}
              className="flex w-full items-center gap-2.5 border-t border-line px-3 py-2.5 text-left text-sm font-semibold text-ink hover:bg-panel cursor-pointer"
            >
              <LogOut className="h-4 w-4 text-muted" strokeWidth={1.75} />
              Sign out
            </button>
          </div>
        )}

        <button
          onClick={() => setUserOpen((v) => !v)}
          title={collapsed ? (me?.user.email ?? "Account") : undefined}
          className={cn(
            "flex w-full items-center rounded-md py-2 text-left transition-colors hover:bg-panel cursor-pointer",
            collapsed ? "justify-center px-0" : "gap-3 px-2",
          )}
        >
          <span className="grid h-8 w-8 shrink-0 place-items-center overflow-hidden rounded-md bg-gradient-to-br from-cyan to-brand text-[11px] font-bold text-white">
            {me ? (me.user.name ?? me.user.email).slice(0, 2).toUpperCase() : "…"}
          </span>
          {!collapsed && (
            <>
              <span className="min-w-0 flex-1">
                <span className="block truncate text-xs font-bold text-ink">
                  {me?.user.name ?? me?.user.email ?? "…"}
                </span>
                <span className="block truncate text-[11px] text-muted">
                  {me?.user.email ?? ""}
                </span>
              </span>
              <ChevronsUpDown className="h-4 w-4 text-faint" />
            </>
          )}
        </button>
      </div>
    </aside>
  );
}
