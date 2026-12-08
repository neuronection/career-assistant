import { describe, expect, it } from "vitest";
import { Briefcase, LayoutDashboard } from "lucide-react";
import { FEATURES, isVisible } from "@/config/features";
import { NAV, resolveActiveId, toNavItem, type AppNavItem } from "@/config/nav";

describe("resolveActiveId", () => {
  it("matches the root only exactly", () => {
    expect(resolveActiveId("/")).toBe("/");
    expect(resolveActiveId("/catalog")).not.toBe("/");
  });

  it("matches prefix entries, including nested paths", () => {
    expect(resolveActiveId("/catalog")).toBe("/catalog");
    expect(resolveActiveId("/catalog/graph")).toBe("/catalog");
    expect(resolveActiveId("/catalog/generate")).toBe("/catalog");
    expect(resolveActiveId("/catalog/universities/42")).toBe("/catalog");
    expect(resolveActiveId("/postings/search")).toBe("/postings");
    expect(resolveActiveId("/applications/offers")).toBe("/applications");
    expect(resolveActiveId("/postings/stats")).toBe("/postings/stats");
    expect(resolveActiveId("/postings/stats/anything/nested")).toBe("/postings/stats");
    expect(resolveActiveId("/profile/assessment")).toBe("/profile");
    expect(resolveActiveId("/profile/experience")).toBe("/profile");
    expect(resolveActiveId("/profile/education")).toBe("/profile");
  });

  it("uses matchPrefix when set", () => {
    expect(resolveActiveId("/settings")).toBe("/settings");
    expect(resolveActiveId("/settings/users")).toBe("/settings");
    expect(resolveActiveId("/settings/anything/nested")).toBe("/settings");
  });

  it("prefers the longest prefix", () => {
    const nav: AppNavItem[] = [
      { to: "/a", labelKey: "nav.a", icon: LayoutDashboard, studentOnly: false },
      { to: "/a/b", labelKey: "nav.b", icon: Briefcase, studentOnly: false },
    ];
    expect(resolveActiveId("/a/b/x", nav)).toBe("/a/b");
    expect(resolveActiveId("/a/z", nav)).toBe("/a");
  });

  it("returns null for unknown paths", () => {
    expect(resolveActiveId("/nowhere")).toBeNull();
  });

  it("resolves the Settings entry and its matchPrefix", () => {
    expect(resolveActiveId("/settings/users")).toBe("/settings");
  });

  it("registry keeps its shape", () => {
    expect(NAV).toHaveLength(18);
    expect(NAV.filter((item) => item.studentOnly).map((item) => item.to)).toEqual(
      []
    );
    expect(NAV.filter((item) => item.section).length).toBeGreaterThan(0);
    // Market stats follows the Companies entry (job-hunt section, the
    // divider lives on the Catalog entry that opens it).
    expect(NAV[6]).toMatchObject({ to: "/postings/stats" });
    expect(NAV[5]).toMatchObject({ to: "/companies" });
    expect(NAV[NAV.length - 1].to).toBe("/settings");
  });

  it("keeps every registry-backed page visible in navigation", () => {
    const visible = NAV.filter((item) => isVisible(item.to)).map((item) => item.to);
    expect(visible).toEqual(NAV.map((item) => item.to));
    expect(FEATURES.map((feature) => feature.key).sort()).toEqual([
      "/",
      "/about",
      "/applications",
      "/applications/offers",
      "/autopilot",
      "/catalog",
      "/catalog/universities",
      "/chat",
      "/companies",
      "/compare",
      "/contacts",
      "/cv",
      "/extensions",
      "/growth",
      "/guides/market",
      "/interviews",
      "/jobs",
      "/notifications",
      "/onboarding",
      "/onboarding/express",
      "/onboarding/setup",
      "/paths",
      "/postings",
      "/postings/capture-help",
      "/postings/stats",
      "/profile",
      "/radar",
      "/rankings",
      "/settings",
      "/settings/audit",
      "/settings/companies",
      "/settings/taxonomy",
      "/settings/tools",
      "/skills",
      "/sources",
    ]);
    // Postings, Companies and the workspace/catalog group are shipped
    // (`on`); the registered beta surfaces stay beta (un-gated
    // 2026-10-21) except the shipped first-run AI setup step; none are
    // hidden. Market stats ships beta with the page (plan 170).
    expect(
      FEATURES.filter((feature) => feature.state === "beta")
        .map((feature) => feature.key)
        .sort()
    ).toEqual(["/autopilot", "/contacts", "/growth", "/interviews", "/paths", "/postings/stats"]);
    expect(FEATURES.every((feature) => feature.state !== "hidden")).toBe(true);
    // Deep links still resolve against the registry.
    expect(resolveActiveId("/postings/search")).toBe("/postings");
    expect(resolveActiveId("/applications/offers")).toBe("/applications");
    expect(resolveActiveId("/postings/stats")).toBe("/postings/stats");
    expect(resolveActiveId("/autopilot")).toBe("/autopilot");
  });
});

describe("toNavItem", () => {
  it("badges the Profile entry only when proposals are pending", () => {
    const t = (key: string) => key;
    const profile = NAV.find((item) => item.to === "/profile")!;
    expect(toNavItem(profile, t, 0).badge).toBeUndefined();
    expect(toNavItem(profile, t, 3).badge).toBe(3);
    const chat = NAV.find((item) => item.to === "/chat")!;
    expect(toNavItem(chat, t, 3).badge).toBeUndefined();
    expect(toNavItem(chat, t).label).toBe("nav.chat");
  });

  it("graduated surfaces carry no beta pill", () => {
    const t = (key: string) => key;
    const postings = NAV.find((item) => item.to === "/postings")!;
    expect(toNavItem(postings, t).badge).toBeUndefined();
    const catalog = NAV.find((item) => item.to === "/catalog")!;
    expect(toNavItem(catalog, t).badge).toBeUndefined();
    const profile = NAV.find((item) => item.to === "/profile")!;
    expect(toNavItem(profile, t).badge).toBeUndefined();
  });
});
