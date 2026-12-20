import type { LucideIcon } from "lucide-react";
import {
  Bell,
  Bot,
  Building2,
  CalendarClock,
  CircleUser,
  Cpu,
  HardDrive,
  KeyRound,
  ListTree,
  ScrollText,
  Settings2,
  ShieldCheck,
  Users,
  Wrench,
} from "lucide-react";

export interface SettingsNavItem {
  to: string;
  icon: LucideIcon;
  labelKey: string;
  descriptionKey?: string;
  /** When true, only admins see the entry. */
  adminOnly?: boolean;
  /** Hidden in the desktop shell (a web/deployment-only surface).
   * `SettingsShell` filters these from the nav AND redirects direct URLs
   * (including subroute deep links) to `DESKTOP_SETTINGS_FALLBACK`.
   * Local-owner admin surfaces (tools, taxonomy, companies, audit) and the
   * class-D system AI surface (`/settings/ai-admin`) are NOT hidden on
   * desktop — ADR-0069 / plan 260: the implicit desktop owner sees both
   * personal and system AI config while multi-user web admin pages
   * (`/settings/users`, `/settings/personas-admin`) and web-only deployment
   * storage (`/settings/storage`) stay web-only. */
  desktopHidden?: boolean;
  /** Rail group label (library `SettingsNavItem.section`): the tab list
   * renders as contiguous runs — Personal, AI & tools, Automation,
   * Administration. Derived from the settings-map contract groups
   * (app+user → personal, ai/tools → aiTools, automations, app+admin →
   * administration); settingsMap.test.ts pins the alignment. */
  sectionKey: "personal" | "aiTools" | "automation" | "administration";
}

/** The settings landing surface (plan 82 H2): `/settings` redirects here. */
export const SETTINGS_HOME = "/settings/general";

/** Safe fallback for desktop-hidden routes (also the Storage page guard). */
export const DESKTOP_SETTINGS_FALLBACK = "/settings/account";

/** Connected clients (plan 258 T3.3c): the single `tools.mcp-server`
 * settings surface (user page; admin policy sections live on the same page
 * under `tools.mcp-server`'s `/settings/tools/connected-clients` UI route). */
export const CONNECTED_CLIENTS_PATH = "/settings/tools/connected-clients";

/** Settings sections — add future general settings here. */
export const settingsNav: SettingsNavItem[] = [
  {
    to: SETTINGS_HOME,
    icon: Settings2,
    labelKey: "settingsNav.general.label",
    descriptionKey: "settingsNav.general.description",
    sectionKey: "personal",
  },
  {
    to: "/settings/account",
    icon: CircleUser,
    labelKey: "settingsNav.account.label",
    descriptionKey: "settingsNav.account.description",
    sectionKey: "personal",
  },
  {
    to: "/settings/notifications",
    icon: Bell,
    labelKey: "settingsNav.notifications.label",
    descriptionKey: "settingsNav.notifications.description",
    sectionKey: "personal",
  },
  {
    to: "/settings/ai",
    icon: Cpu,
    labelKey: "settingsNav.ai.label",
    descriptionKey: "settingsNav.ai.description",
    sectionKey: "aiTools",
  },
  {
    to: "/settings/ai-admin",
    icon: ShieldCheck,
    labelKey: "settingsNav.aiAdmin.label",
    descriptionKey: "settingsNav.aiAdmin.description",
    adminOnly: true,
    sectionKey: "aiTools",
  },
  {
    to: "/settings/tools",
    icon: Wrench,
    labelKey: "settingsNav.tools.label",
    descriptionKey: "settingsNav.tools.description",
    adminOnly: true,
    sectionKey: "aiTools",
  },
  {
    to: CONNECTED_CLIENTS_PATH,
    icon: KeyRound,
    labelKey: "settingsNav.connectedClients.label",
    descriptionKey: "settingsNav.connectedClients.description",
    sectionKey: "aiTools",
  },
  {
    to: "/settings/personas",
    icon: Bot,
    labelKey: "settingsNav.personas.label",
    descriptionKey: "settingsNav.personas.description",
    sectionKey: "aiTools",
  },
  {
    to: "/settings/personas-admin",
    icon: ShieldCheck,
    labelKey: "settingsNav.personasAdmin.label",
    descriptionKey: "settingsNav.personasAdmin.description",
    adminOnly: true,
    /** Instance personas are a multi-user web admin surface; the desktop
     * app is single-owner (ADR-0069 / plan 260). */
    desktopHidden: true,
    sectionKey: "aiTools",
  },
  {
    to: "/settings/automations",
    icon: CalendarClock,
    labelKey: "settingsNav.automations.label",
    descriptionKey: "settingsNav.automations.description",
    sectionKey: "automation",
  },
  {
    to: "/settings/taxonomy",
    icon: ListTree,
    labelKey: "settingsNav.taxonomy.label",
    descriptionKey: "settingsNav.taxonomy.description",
    adminOnly: true,
    sectionKey: "administration",
  },
  {
    to: "/settings/companies",
    icon: Building2,
    labelKey: "settingsNav.companies.label",
    descriptionKey: "settingsNav.companies.description",
    adminOnly: true,
    sectionKey: "administration",
  },
  {
    to: "/settings/users",
    icon: Users,
    labelKey: "settingsNav.users.label",
    descriptionKey: "settingsNav.users.description",
    adminOnly: true,
    /** Account/role management is a multi-user web admin surface; the
     * desktop app is single-owner (ADR-0069 / plan 260). */
    desktopHidden: true,
    sectionKey: "administration",
  },
  {
    to: "/settings/storage",
    icon: HardDrive,
    labelKey: "settingsNav.storage.label",
    descriptionKey: "settingsNav.storage.description",
    adminOnly: true,
    /** Deployment object storage is web-only (plan 55 P4b2); desktop is
     * always local storage. */
    desktopHidden: true,
    sectionKey: "administration",
  },
  {
    to: "/settings/audit",
    icon: ScrollText,
    labelKey: "settingsNav.audit.label",
    descriptionKey: "settingsNav.audit.description",
    adminOnly: true,
    sectionKey: "administration",
  },
];

/** True when `pathname` targets a settings entry hidden in the desktop
 * shell (exact or any nested subroute). Used by the shell route guard so a
 * hand-written deep link cannot mount a web-only admin page on desktop. */
export function isDesktopHiddenSettingsPath(pathname: string): boolean {
  return settingsNav.some(
    (item) =>
      item.desktopHidden === true &&
      (pathname === item.to || pathname.startsWith(`${item.to}/`)),
  );
}
