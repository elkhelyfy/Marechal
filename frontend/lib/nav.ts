import {
  Home,
  Settings,
  MessageSquare,
  BookOpen,
  KeyRound,
  RefreshCw,
  FlaskConical,
  LineChart,
  Microscope,
  type LucideIcon,
} from "lucide-react";

export type NavItem = {
  label: string;
  href: string;
  icon: LucideIcon;
  external?: boolean;
  badge?: string;
  matchPrefix?: string;
};

export const mainNav: NavItem[] = [
  { label: "Home", href: "/", icon: Home },
  {
    label: "Settings",
    href: "/settings/organization",
    icon: Settings,
    matchPrefix: "/settings",
  },
  { label: "Support + Feedback", href: "/support", icon: MessageSquare },
];

export const devNav: NavItem[] = [
  { label: "Docs", href: "/docs", icon: BookOpen },
  { label: "API Keys", href: "/api-keys", icon: KeyRound },
  { label: "Sync Manager", href: "/sync-manager", icon: RefreshCw, badge: "BETA" },
  { label: "Playground", href: "/playground", icon: FlaskConical },
  { label: "Usage & Analytics", href: "/usage-analytics", icon: LineChart, badge: "BETA" },
  { label: "Evaluations", href: "/evaluations", icon: Microscope },
];
