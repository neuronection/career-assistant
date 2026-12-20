import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

import { CONNECTED_CLIENTS_PATH, settingsNav } from "@/config/settingsNav";
import { AI_TABS } from "@/pages/settings/AIConfig";
import { TOOLS_TAB_SECTIONS } from "@/pages/settings/ToolsConfig";

// Settings-structure conformance wall (ADR-0033 / plan 27): the settings
// nav in this app must match the family contract vendored at
// contracts/settings-map.json. Placement changes go through the dev
// canonical copy first — never by editing the vendored file (which
// scripts/verify-wiring.sh keeps byte-identical) or the nav arrays alone.
const map = JSON.parse(
  readFileSync(
    join(__dirname, "..", "..", "..", "contracts", "settings-map.json"),
    "utf8",
  ),
) as {
  domains?: {
    id: string;
    title?: string;
    definition: string;
    home?: { tab: string; section: string | null };
    adopters?: Record<string, string>;
  }[];
  products: Record<
    string,
    {
      tabs: {
        id: string;
        group: string;
        admin?: boolean;
        scope?: string;
        domains?: string[];
        note?: string;
        sections?: { id: string; domains: string[]; status?: string }[];
      }[];
    }
  >;
};

const declared = map.products["career-assistant"].tabs;

// Contract tabs are top-level `/settings/<tab>` entries; nested routes such
// as `/settings/tools/connected-clients` live inside a declared tab.
const topLevelNav = settingsNav.filter(
  (item) => item.to.split("/").filter(Boolean).length === 2,
);
const nestedNav = settingsNav.filter(
  (item) => item.to.split("/").filter(Boolean).length > 2,
);
const navIds = topLevelNav.map((item) => item.to.replace("/settings/", ""));
const navAdminFlags = new Map(
  topLevelNav.map((item) => [item.to.replace("/settings/", ""), Boolean(item.adminOnly)]),
);

const declaredSections = (tabId: string) =>
  (declared.find((tab) => tab.id === tabId)?.sections ?? []).map((section) => section.id);

describe("settings-map contract", () => {
  it("the vendored map declares career-assistant's tabs exactly as shipped", () => {
    expect(declared.map((tab) => tab.id)).toEqual(navIds);
  });

  it("Connected clients is a nested tools route, not a second tab", () => {
    const declaredIds = declared.map((tab) => tab.id);
    for (const item of nestedNav) {
      expect(declaredIds).toContain(item.to.split("/")[2]);
    }
    expect(CONNECTED_CLIENTS_PATH).toBe("/settings/tools/connected-clients");
    const connected = nestedNav.find((item) => item.to === CONNECTED_CLIENTS_PATH);
    expect(connected).toBeDefined();
    expect(connected?.labelKey).toBe("settingsNav.connectedClients.label");
    expect(connected?.sectionKey).toBe("aiTools");
    expect(connected?.adminOnly).toBeFalsy();
  });

  it("admin-only gating matches between the map and the nav registry", () => {
    for (const tab of declared) {
      expect(navAdminFlags.get(tab.id)).toBe(Boolean(tab.admin));
    }
  });

  // Plan 148: the app rail groups tabs into display sections derived from
  // the contract's domain groups (app+user → personal, ai/tools → aiTools,
  // automations, app+admin → administration) and the runs stay contiguous.
  it("rail display sections derive from the contract groups and stay contiguous", () => {
    const expectedSection = (tab: (typeof declared)[number]) => {
      if (tab.group === "ai" || tab.group === "tools") return "aiTools";
      if (tab.group === "automations") return "automation";
      return tab.admin ? "administration" : "personal";
    };
    for (const tab of declared) {
      const item = settingsNav.find((entry) => entry.to === `/settings/${tab.id}`);
      expect(item?.sectionKey, `section for ${tab.id}`).toBe(expectedSection(tab));
    }
    const runs: string[] = [];
    for (const item of settingsNav) {
      if (runs[runs.length - 1] !== item.sectionKey) runs.push(item.sectionKey);
    }
    expect(runs).toEqual(["personal", "aiTools", "automation", "administration"]);
  });

  it("the declared ai tab sections match the app's AI tabs", () => {
    expect(declaredSections("ai")).toEqual([...AI_TABS]);
  });

  it("the declared instance AI tab declares the same ai sections", () => {
    expect(declaredSections("ai-admin")).toEqual([...AI_TABS]);
    const adminTab = declared.find((tab) => tab.id === "ai-admin");
    expect(adminTab?.scope).toBe("system");
    expect(Boolean(adminTab?.admin)).toBe(true);
    expect(declared.find((tab) => tab.id === "ai")?.scope).toBe("user");
  });

  it("the declared tools tab sections match the app's tools sections", () => {
    expect(declaredSections("tools")).toEqual([...TOOLS_TAB_SECTIONS]);
  });

  it("app.storage is aligned for career and hosted by the admin storage tab", () => {
    const storage = map.domains?.find((entry) => entry.id === "app.storage");
    expect(storage).toBeDefined();
    expect(storage!.adopters?.["career-assistant"]).toBe("aligned");

    const tab = declared.find((entry) => entry.id === "storage");
    expect(tab).toBeDefined();
    expect(Boolean(tab!.admin)).toBe(true);

    const item = settingsNav.find((entry) => entry.to === "/settings/storage");
    expect(item?.adminOnly).toBe(true);
    expect(item?.sectionKey).toBe("administration");
  });

  // INV-1/INV-2 (enforced part): aligned sections host only their own
  // group's domains.
  it("the ai tab hosts only ai.* domains (web search never drifts back in)", () => {
    const ai = declared.find((tab) => tab.id === "ai");
    expect(ai).toBeDefined();
    for (const section of ai!.sections ?? []) {
      expect(section.status ?? "aligned").toBe("aligned");
      for (const domain of section.domains) {
        expect(domain.startsWith("ai.")).toBe(true);
      }
    }
  });

  it("tools sections host only tools.* domains", () => {
    const tools = declared.find((tab) => tab.id === "tools");
    expect(tools).toBeDefined();
    for (const section of tools!.sections ?? []) {
      expect(section.status ?? "aligned").toBe("aligned");
      for (const domain of section.domains) {
        expect(domain.startsWith("tools.")).toBe(true);
      }
    }
  });

  // plan 32 Phase 1 (D17): the tools.connectors row broadened to job-source
  // connectors — the nav conformance pins the broadening so the row can
  // never silently shrink back to MCP-only.
  // plan 154 split the connectors domain into the MCP server surface and
  // job-source ingestion; plan 186 split the latter again into
  // tools.job-sources + tools.extensions (one transitional "sources"
  // section keeps INV-7 true until the UI split).
  // Synced T1.1 taxonomy: tools.connectors covers external MCP client
  // instances/connector info; product-as-server MCP is tools.mcp-server.
  // plan 51 Q2 adds tools.retrieval as its own section.
  it("tools connectors, mcp-server, sources and retrieval domains have their declared homes", () => {
    const domains = map.domains ?? [];
    const connectors = domains.find((entry) => entry.id === "tools.connectors");
    expect(connectors).toBeDefined();
    expect(connectors!.title).toMatch(/external MCP clients/i);
    expect(connectors!.definition).toMatch(/external MCP client instances/i);
    expect(connectors!.definition).toMatch(/product-as-server MCP.*tools\.mcp-server/i);
    expect(connectors!.home).toEqual({ tab: "tools", section: "mcp" });
    expect(connectors!.adopters?.["career-assistant"]).toMatch(/external MCP client bridge/i);
    expect(declared.find((tab) => tab.id === "tools")?.sections?.map((section) => section.id)).toContain(
      "mcp",
    );

    const mcpServer = domains.find((entry) => entry.id === "tools.mcp-server");
    expect(mcpServer).toBeDefined();
    expect(mcpServer!.title).toMatch(/connected clients/i);
    expect(mcpServer!.definition).toMatch(/product-as-server MCP/i);
    expect(mcpServer!.definition).toMatch(/pairing\/exchange/i);
    expect(mcpServer!.definition).toMatch(/redacted audit/i);
    expect(mcpServer!.home).toEqual({ tab: "tools", section: "mcp-server" });
    expect(mcpServer!.adopters?.["career-assistant"]).toMatch(/connected clients/i);
    // tools.mcp-server's UI home is the nested Connected clients route under
    // the tools tab; tools.connectors stays the external MCP bridge section.
    expect(CONNECTED_CLIENTS_PATH).toBe("/settings/tools/connected-clients");
    expect(declared.find((tab) => tab.id === "tools")?.sections?.map((section) => section.id)).not.toContain(
      "mcp-server",
    );

    const jobSources = domains.find((entry) => entry.id === "tools.job-sources");
    expect(jobSources).toBeDefined();
    expect(jobSources!.definition).toMatch(/job-source connector/i);
    expect(jobSources!.home?.section).toBe("job-sources");
    expect(jobSources!.adopters?.["career-assistant"]).toMatch(/plan 154/);

    const extensions = domains.find((entry) => entry.id === "tools.extensions");
    expect(extensions).toBeDefined();
    expect(extensions!.definition).toMatch(/extension sources/i);
    expect(extensions!.home?.section).toBe("extensions");
    expect(extensions!.adopters?.["career-assistant"]).toMatch(/plan 186/);
    // The retired combined domain must not come back while the section id
    // stays transitional.
    expect(domains.find((entry) => entry.id === "tools.sources")).toBeUndefined();

    const retrieval = domains.find((entry) => entry.id === "tools.retrieval");
    expect(retrieval).toBeDefined();
    expect(retrieval!.definition).toMatch(/vector-store operations/i);
    expect(retrieval!.home).toEqual({ tab: "tools", section: "retrieval" });
    expect(retrieval!.adopters?.["career-assistant"]).toBe("aligned (plan 51 Q2)");

    // plan 205: tools.mappings is the job-post → job-type mapping console.
    const mappings = domains.find((entry) => entry.id === "tools.mappings");
    expect(mappings).toBeDefined();
    expect(mappings!.definition).toMatch(/job-type mapping/i);
    expect(mappings!.home).toEqual({ tab: "tools", section: "mappings" });
    expect(mappings!.adopters?.["career-assistant"]).toBe("aligned (plan 205)");

    const declaredTools = declared.find((tab) => tab.id === "tools");
    expect(declaredTools!.sections!.map((section) => section.id)).toEqual([
      "web-search",
      "mcp",
      "sources",
      "retrieval",
      "mappings",
      "hygiene",
    ]);
    const sourcesSection = declaredTools!.sections!.find((section) => section.id === "sources");
    expect(sourcesSection!.domains).toEqual(["tools.job-sources", "tools.extensions"]);
    const retrievalSection = declaredTools!.sections!.find(
      (section) => section.id === "retrieval",
    );
    expect(retrievalSection?.domains).toEqual(["tools.retrieval"]);
    const mappingsSection = declaredTools!.sections!.find(
      (section) => section.id === "mappings",
    );
    expect(mappingsSection?.domains).toEqual(["tools.mappings"]);
    const hygieneSection = declaredTools!.sections!.find(
      (section) => section.id === "hygiene",
    );
    expect(hygieneSection?.domains).toEqual(["tools.posting-hygiene"]);
  });

  // Plan 87a: personal and instance personas are two tools tabs over one
  // tools.personas domain; neither may host another group's domains.
  it("declares the persona tabs over the tools.personas domain", () => {
    const domain = map.domains?.find((entry) => entry.id === "tools.personas");
    expect(domain).toBeDefined();
    expect(domain!.home).toEqual({ tab: "tools", section: "personas" });
    expect(domain!.adopters?.["career-assistant"]).toMatch(/aligned.*87a/);

    const personal = declared.find((tab) => tab.id === "personas");
    expect(personal).toMatchObject({
      group: "tools",
      scope: "user",
      domains: ["tools.personas"],
    });
    expect(Boolean(personal?.admin)).toBe(false);

    const admin = declared.find((tab) => tab.id === "personas-admin");
    expect(admin).toMatchObject({
      group: "tools",
      admin: true,
      scope: "system",
      domains: ["tools.personas"],
    });

    const personalNav = settingsNav.find((item) => item.to === "/settings/personas");
    const adminNav = settingsNav.find((item) => item.to === "/settings/personas-admin");
    expect(personalNav?.sectionKey).toBe("aiTools");
    expect(personalNav?.adminOnly).toBeFalsy();
    expect(adminNav?.sectionKey).toBe("aiTools");
    expect(adminNav?.adminOnly).toBe(true);
  });

  it("automations is declared in the automations group", () => {
    const automations = declared.find((tab) => tab.id === "automations");
    expect(automations?.group).toBe("automations");
  });

  // Plan 260 / ADR-0069: the class-D desktop implicit owner sees both AI
  // surfaces; web-only admin pages stay hidden (nav + route guard).
  it("pins desktop-hidden web admin surfaces and keeps desktop-local/owner tabs", () => {
    const hiddenOnDesktop = settingsNav
      .filter((item) => item.desktopHidden)
      .map((item) => item.to);
    expect(hiddenOnDesktop).toEqual([
      "/settings/personas-admin",
      "/settings/users",
      "/settings/storage",
    ]);
    for (const visible of [
      "/settings/ai",
      "/settings/ai-admin",
      "/settings/tools",
      "/settings/taxonomy",
      "/settings/companies",
      "/settings/audit",
    ]) {
      expect(
        settingsNav.find((item) => item.to === visible)?.desktopHidden,
        `${visible} stays reachable on desktop`,
      ).toBeFalsy();
    }
  });
});
