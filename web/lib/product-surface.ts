import {
  BarChart3,
  BookOpen,
  Bot,
  Brain,
  BriefcaseBusiness,
  ClipboardList,
  Gauge,
  HeartHandshake,
  History,
  House,
  LayoutGrid,
  Library,
  MessagesSquare,
  PenLine,
  Settings,
  type LucideIcon,
} from "lucide-react";

import type { Capability } from "./capability-routes";

export type ProductMode = "deeptutor" | "interviewpilot";

export interface ProductFeatures {
  dashboard: boolean;
  interviewCoach: boolean;
  mockInterview: boolean;
  candidateMaterials: boolean;
  interviewKnowledge: boolean;
  learningProgress: boolean;
  interviewHistory: boolean;
  settings: boolean;
}

export type ProductFeature = keyof ProductFeatures;

export interface ProductNavEntry {
  key: string;
  href: string;
  label: string;
  icon: LucideIcon;
  tooltipKey?: string;
  requires?: Capability;
  feature?: ProductFeature;
  activePrefixes?: string[];
  excludeActivePrefixes?: string[];
}

const DEFAULT_FEATURES: ProductFeatures = {
  dashboard: true,
  interviewCoach: true,
  mockInterview: true,
  candidateMaterials: true,
  interviewKnowledge: true,
  learningProgress: true,
  interviewHistory: true,
  settings: true,
};

export function normalizeProductMode(value?: string): ProductMode {
  return value?.trim().toLowerCase() === "deeptutor"
    ? "deeptutor"
    : "interviewpilot";
}

export function parseProductFeatures(value?: string): ProductFeatures {
  if (!value?.trim()) return { ...DEFAULT_FEATURES };
  try {
    const overrides = JSON.parse(value) as Partial<ProductFeatures>;
    return Object.fromEntries(
      Object.entries(DEFAULT_FEATURES).map(([key, enabled]) => [
        key,
        typeof overrides[key as ProductFeature] === "boolean"
          ? overrides[key as ProductFeature]
          : enabled,
      ]),
    ) as unknown as ProductFeatures;
  } catch {
    return { ...DEFAULT_FEATURES };
  }
}

export const PRODUCT_MODE = normalizeProductMode(
  process.env.NEXT_PUBLIC_PRODUCT_MODE,
);

export const PRODUCT_FEATURES = parseProductFeatures(
  process.env.NEXT_PUBLIC_INTERVIEWPILOT_FEATURES,
);

const DEEPTUTOR_PRIMARY: ProductNavEntry[] = [
  { key: "home", href: "/home", label: "Home", icon: House, requires: "llm" },
  {
    key: "partners",
    href: "/partners",
    label: "Partners",
    icon: HeartHandshake,
    requires: "llm",
  },
  { key: "agents", href: "/agents", label: "My Agents", icon: Bot },
  {
    key: "co-writer",
    href: "/co-writer",
    label: "Co-Writer",
    icon: PenLine,
    requires: "llm",
  },
  { key: "book", href: "/book", label: "Book", icon: Library, requires: "llm" },
  { key: "space", href: "/space", label: "Learning Space", icon: LayoutGrid },
];

const DEEPTUTOR_SECONDARY: ProductNavEntry[] = [
  { key: "memory", href: "/memory", label: "Memory", icon: Brain },
  {
    key: "knowledge",
    href: "/knowledge",
    label: "Knowledge Center",
    icon: BookOpen,
  },
  { key: "settings", href: "/settings", label: "Settings", icon: Settings },
];

const INTERVIEWPILOT_PRIMARY: ProductNavEntry[] = [
  {
    key: "dashboard",
    href: "/dashboard",
    label: "Dashboard",
    icon: Gauge,
    feature: "dashboard",
  },
  {
    key: "coach",
    href: "/coach",
    label: "Interview Coach",
    icon: MessagesSquare,
    requires: "llm",
    feature: "interviewCoach",
  },
  {
    key: "mock-interview",
    href: "/interview/new",
    label: "Mock Interview",
    icon: ClipboardList,
    requires: "llm",
    feature: "mockInterview",
    activePrefixes: ["/interview"],
    excludeActivePrefixes: ["/interview/history"],
  },
  {
    key: "materials",
    href: "/materials",
    label: "Resume & Target Job",
    icon: BriefcaseBusiness,
    feature: "candidateMaterials",
  },
  {
    key: "knowledge",
    href: "/knowledge",
    label: "Knowledge Base",
    icon: BookOpen,
    feature: "interviewKnowledge",
  },
  {
    key: "progress",
    href: "/progress",
    label: "Learning Progress",
    icon: BarChart3,
    feature: "learningProgress",
  },
  {
    key: "history",
    href: "/interview/history",
    label: "Interview History",
    icon: History,
    feature: "interviewHistory",
  },
  {
    key: "settings",
    href: "/settings",
    label: "Settings",
    icon: Settings,
    feature: "settings",
  },
];

export function navigationFor(
  mode: ProductMode = PRODUCT_MODE,
  features: ProductFeatures = PRODUCT_FEATURES,
): { primary: ProductNavEntry[]; secondary: ProductNavEntry[] } {
  if (mode === "deeptutor") {
    return { primary: DEEPTUTOR_PRIMARY, secondary: DEEPTUTOR_SECONDARY };
  }
  return {
    primary: INTERVIEWPILOT_PRIMARY.filter(
      (item) => !item.feature || features[item.feature],
    ),
    secondary: [],
  };
}

export function isNavigationEntryActive(
  item: ProductNavEntry,
  pathname: string,
): boolean {
  const prefixes = item.activePrefixes ?? [item.href];
  const excluded = item.excludeActivePrefixes ?? [];
  return (
    prefixes.some((prefix) => matchesPrefix(pathname, prefix)) &&
    !excluded.some((prefix) => matchesPrefix(pathname, prefix))
  );
}

const INTERVIEWPILOT_ROUTES: Array<{
  prefix: string;
  feature: ProductFeature;
}> = [
  { prefix: "/dashboard", feature: "dashboard" },
  { prefix: "/coach", feature: "interviewCoach" },
  { prefix: "/interview/history", feature: "interviewHistory" },
  { prefix: "/interview", feature: "mockInterview" },
  { prefix: "/materials", feature: "candidateMaterials" },
  { prefix: "/knowledge", feature: "interviewKnowledge" },
  { prefix: "/progress", feature: "learningProgress" },
  { prefix: "/settings", feature: "settings" },
];

const INTERVIEWPILOT_SETTINGS_ROUTES = new Set([
  "/settings",
  "/settings/appearance",
  "/settings/models",
  "/settings/stt",
  "/settings/tts",
]);

function matchesPrefix(pathname: string, prefix: string): boolean {
  return pathname === prefix || pathname.startsWith(`${prefix}/`);
}

export function isProductRouteAllowed(
  pathname: string,
  mode: ProductMode = PRODUCT_MODE,
  features: ProductFeatures = PRODUCT_FEATURES,
): boolean {
  if (mode === "deeptutor") return true;
  if (pathname.startsWith("/settings/")) {
    return features.settings && INTERVIEWPILOT_SETTINGS_ROUTES.has(pathname);
  }
  const rule = INTERVIEWPILOT_ROUTES.find((item) =>
    matchesPrefix(pathname, item.prefix),
  );
  return Boolean(rule && features[rule.feature]);
}

export const PRODUCT_NAME =
  PRODUCT_MODE === "interviewpilot" ? "InterviewPilot" : "DeepTutor";
