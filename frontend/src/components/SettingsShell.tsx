import { useContext, useEffect, useRef } from "react";
import { Navigate, Outlet, useLocation, useNavigate } from "react-router-dom";
import {
  DESKTOP_SETTINGS_FALLBACK,
  isDesktopHiddenSettingsPath,
  settingsNav,
  type SettingsNavItem,
} from "@/config/settingsNav";
import { isDesktop } from "@/lib/desktop";
import { SettingsReturnContext } from "@/lib/settingsReturn";
import { useAuthStore } from "@/stores/authStore";
import {
  SettingsShell as LibrarySettingsShell,
  type SettingsNavItem as LibraryNavItem,
} from "@neuronection/assistant-ui";
import { useTranslation } from "react-i18next";
import type { TFunction } from "i18next";

/** Registry rows → library nav items (pure: unit-tested without the
 * library runtime — the section labels ride the additive `section`
 * prop, which older published bundles ignore gracefully). */
export function toLibraryNav(
  items: SettingsNavItem[],
  t: TFunction
): LibraryNavItem[] {
  return items.map(({ to, icon, labelKey, descriptionKey, sectionKey }) => ({
    id: to,
    icon,
    label: t(labelKey),
    description: descriptionKey ? t(descriptionKey) : undefined,
    section: t(`settingsNav.section.${sectionKey}`),
  }));
}

function isSettingsPath(path: string): boolean {
  return path === "/settings" || path.startsWith("/settings/");
}

/**
 * Two-pane settings shell: sticky left nav + right content outlet.
 * Route/role glue over the library `SettingsShell` (adminOnly entries
 * hidden for non-admins; nav grouped into rail sections — plan 148;
 * focused single-menu chrome + history-aware Back to app — plan 251).
 */
export function SettingsShell() {
  const { t } = useTranslation();
  const user = useAuthStore((s) => s.user);
  const navigate = useNavigate();
  const location = useLocation();
  const returnPath = useContext(SettingsReturnContext);
  const shellRef = useRef<HTMLDivElement>(null);
  const desktop = isDesktop();
  const hiddenOnDesktop = desktop && isDesktopHiddenSettingsPath(location.pathname);
  const visibleNav = settingsNav.filter(
    (item) =>
      (!item.adminOnly || user?.is_admin) &&
      !(desktop && item.desktopHidden)
  );

  const items = toLibraryNav(visibleNav, t);

  // Exact-or-subpath match; longest id wins so nested routes highlight right.
  const active =
    items
      .filter((item) => location.pathname === item.id || location.pathname.startsWith(item.id + "/"))
      .sort((a, b) => b.id.length - a.id.length)[0]?.id ?? items[0]!.id;

  const stateFrom = (location.state as { from?: unknown } | null)?.from;
  const backTarget =
    typeof stateFrom === "string" && stateFrom.startsWith("/") && !isSettingsPath(stateFrom)
      ? stateFrom
      : returnPath && !isSettingsPath(returnPath)
        ? returnPath
        : "/";

  useEffect(() => {
    const root = shellRef.current;
    const target =
      root?.querySelector<HTMLElement>(
        '[data-as="settings-shell-navitem"][aria-current="page"]',
      ) ??
      root?.querySelector<HTMLElement>('[data-as="settings-shell-back"]');
    target?.focus({ preventScroll: true });
    // Focus moves into the focused shell on enter (plan 251). The shell stays
    // mounted between settings sections, so only the initial enter (or a
    // desktop-hidden deep link redirecting to its fallback) moves it.
  }, [hiddenOnDesktop]);

  // Desktop-hidden surfaces are web-only: a hand-written deep link never
  // mounts the page (the shell guard mirrors the nav filter).
  if (hiddenOnDesktop) {
    return <Navigate to={DESKTOP_SETTINGS_FALLBACK} replace />;
  }

  return (
    <div className="ca-settings-shell" ref={shellRef}>
      <LibrarySettingsShell
        nav={items}
        active={active}
        onNavigate={(id) => {
          navigate(id);
          document
            .getElementById("main")
            ?.scrollTo({ top: 0, behavior: "instant" as ScrollBehavior });
        }}
        header={{ title: t("nav.settings") }}
        back={{
          label: t("shell.backToApp"),
          onBack: () => navigate(backTarget, { state: { focusReturn: true } }),
        }}
        navAriaLabel={t("shell.settingsNavLabel")}
        navTestId="settings-nav"
        navClassName="lg:top-0 lg:max-h-[calc(100vh-3.5rem)] lg:overflow-y-auto"
      >
        <Outlet />
      </LibrarySettingsShell>
    </div>
  );
}
