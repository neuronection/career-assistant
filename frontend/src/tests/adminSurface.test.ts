import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import { CONNECTED_CLIENTS_PATH, settingsNav } from "@/config/settingsNav";

// Admin-surface conformance wall (ADR-0082 / plan 88). The vendored contract
// is the family law; the generated route manifest is this product's real
// router extraction. This test is presentational — it reads both JSON files
// and asserts the declaration is complete and honest. It never calls the API.
//
// Placement and resource declarations are edited in the dev canonical copy
// first; `contracts/admin-surface.json` is kept byte-identical by
// `scripts/sync-admin-surface.sh`. The manifest is regenerated from
// `contracts/admin-routes.source.json`, never hand-edited.
const root = join(__dirname, "..", "..", "..");

type CareerConfig = {
  scopes?: string[];
  ui_routes?: Record<string, string>;
  adoption?: {
    status?: string;
    evidence?: { run?: string; command?: string; exit?: number; date?: string };
  };
  safety?: {
    destructive?: string[];
    requires_step_up?: string[];
    step_up?: { mode?: string; test?: string; owner?: string; expiry?: string };
  };
};

type Resource = {
  id: string;
  baseline?: {
    actions?: string[];
    audit?: { actions?: Record<string, string[]>; required?: boolean };
  };
  product_configs?: Record<string, CareerConfig>;
};

type Contract = {
  products: Record<
    string,
    { admin_role?: string; implemented_scopes?: string[]; route_manifest?: string | null }
  >;
  resources: Resource[];
};

type Route = {
  method: string;
  path: string;
  name?: string;
  resource?: string;
  ui_route?: string;
  scope?: string;
  role?: string;
  permission?: string;
  variant?: string;
  common_resource?: string;
  alias_of?: string;
  alias_kind?: string;
  deprecated?: boolean;
  deprecation_id?: string;
  manual_review?: {
    reason?: string;
    owner?: string;
    target_phase?: string;
    expiry?: string;
    baseline_count?: number;
  };
};

type Manifest = { schema: number; product: string; routes: Route[] };

const contract = JSON.parse(
  readFileSync(join(root, "contracts", "admin-surface.json"), "utf8"),
) as Contract;
const manifest = JSON.parse(
  readFileSync(join(root, "contracts", "admin-routes.json"), "utf8"),
) as Manifest;

const product = contract.products["career-assistant"];
const resources = new Map(contract.resources.map((resource) => [resource.id, resource]));
const routes = manifest.routes;

const careerConfig = (resource: Resource): CareerConfig | undefined =>
  resource.product_configs?.["career-assistant"];

const isAdminApiPath = (path: string): boolean =>
  path === "/api/v1/admin" || path.startsWith("/api/v1/admin/");

describe("admin-surface contract conformance (plan 88)", () => {
  it("ships the career product's schema-1 route manifest", () => {
    expect(manifest.schema).toBe(1);
    expect(manifest.product).toBe("career-assistant");
    expect(manifest.routes.length).toBeGreaterThan(0);
    expect(product.route_manifest).toBe("contracts/admin-routes.json");
  });

  it("every declared route maps to a declared resource or an owned manual_review", () => {
    for (const route of routes) {
      const where = `${route.method} ${route.path}`;
      expect(route.method, `${where}: method`).toMatch(/^[A-Z]+$/);
      expect(route.path.startsWith("/"), `${where}: path must be absolute`).toBe(true);

      if (route.resource) {
        const resource = resources.get(route.resource);
        expect(resource, `${where}: unknown resource ${route.resource}`).toBeDefined();
        const config = careerConfig(resource as Resource);
        expect(config, `${where}: resource ${route.resource} has no career config`).toBeDefined();
        expect(
          config?.adoption?.status,
          `${where}: resource ${route.resource} is n/a for career`,
        ).not.toBe("n/a");
        expect(config?.scopes, `${where}: scope ${route.scope} not declared`).toContain(
          route.scope,
        );
        if (route.ui_route) {
          expect(
            Object.values(config?.ui_routes ?? {}),
            `${where}: ui_route ${route.ui_route} not declared for ${route.resource}`,
          ).toContain(route.ui_route);
        }
        // A mapped route carries the product's declared permission source.
        expect(
          Boolean(route.role || route.permission),
          `${where}: mapped route needs a role or permission`,
        ).toBe(true);
        if (route.role) {
          expect(route.role, `${where}: role must be the declared admin_role`).toBe(
            product.admin_role,
          );
        }
      } else {
        const review = route.manual_review;
        expect(
          review,
          `${where}: route has neither a resource nor a manual_review`,
        ).toBeDefined();
        expect(review?.reason, `${where}: manual_review.reason`).toBeTruthy();
        expect(review?.owner, `${where}: manual_review.owner`).toBe("career");
        if (review?.target_phase === "89-3") {
          // Plan-89 common tool surfaces have no admin-surface resource; the
          // owned debt is bounded to the plan-89 compatibility window.
          expect(review?.expiry, `${where}: manual_review.expiry`).toBe("2027-06-30");
        } else {
          expect(review?.target_phase, `${where}: manual_review.target_phase`).toBe("4");
          expect(review?.expiry, `${where}: manual_review.expiry`).toBe("2027-02-01");
        }
        expect(
          Number.isInteger(review?.baseline_count) && (review?.baseline_count ?? 0) > 0,
          `${where}: manual_review.baseline_count must be a positive integer`,
        ).toBe(true);
      }
    }
  });

  it("every career admin ui_route is covered by a resource-mapped route", () => {
    for (const resource of contract.resources) {
      const config = careerConfig(resource);
      if (!config || config.adoption?.status === "n/a") continue;
      // A `user` ui_route is a settings-map surface (plan 87a's personal
      // persona page), not an admin route; only the system/tenant surfaces
      // can be covered by the admin manifest.
      for (const [scope, uiRoute] of Object.entries(config.ui_routes ?? {})) {
        if (scope === "user") continue;
        const covered = routes.some(
          (route) => route.resource === resource.id && route.ui_route === uiRoute,
        );
        expect(
          covered,
          `${resource.id} declares ${uiRoute} but no manifest route maps it`,
        ).toBe(true);
      }
    }
  });

  it("declares the password step-up mechanism for user administration", () => {
    const users = resources.get("app.users");
    expect(users).toBeDefined();
    const config = careerConfig(users as Resource);
    expect(config?.safety?.step_up?.mode).toBe("mechanism");
    expect(config?.safety?.step_up?.test).toBe(
      "backend/tests/test_step_up.py::test_role_change_requires_a_fresh_password_proof",
    );
  });

  it("maps the reference resources app.users, ai.tasks and app.audit", () => {
    for (const id of ["app.users", "ai.tasks", "app.audit"]) {
      expect(resources.has(id), `${id} missing from the contract`).toBe(true);
      expect(
        routes.some((route) => route.resource === id),
        `${id} has no mapped manifest route`,
      ).toBe(true);
    }
  });

  it("maps the plan-89 tool canonical paths and their aliases", () => {
    const tuples = routes.map((route) => `${route.method} ${route.path}`);
    for (const tuple of [
      "GET /api/v1/admin/tools/connectors/status",
      "GET /api/v1/ai/mcp/status",
      "GET /api/v1/admin/tools/web-search",
      "GET /api/v1/ai/web",
      "GET /api/v1/tools/catalog",
      "GET /api/v1/ai/tools",
      "GET /api/v1/tools/skills",
      "GET /api/v1/ai/skill-packs",
    ]) {
      expect(tuples, `${tuple} not in the route manifest`).toContain(tuple);
    }

    const connectorAliases = routes.filter(
      (route) => route.path.startsWith("/api/v1/ai/mcp/") && route.alias_of,
    );
    expect(connectorAliases.length).toBeGreaterThan(0);
    for (const route of connectorAliases) {
      expect(route.common_resource, `${route.path}: common resource`).toBe(
        "tools.connectors",
      );
      expect(route.deprecated, `${route.path}: deprecated`).toBe(true);
      expect(route.deprecation_id, `${route.path}: registered`).toBe("route-career-mcp");
      expect(route.role, `${route.path}: admin`).toBe(product.admin_role);
      expect(route.scope, `${route.path}: system scope`).toBe("system");
    }

    // The external MCP bridge stays product-specific (owned manual_review).
    const bridge = routes.filter((route) =>
      route.path.startsWith("/api/v1/ai/mcp/servers"),
    );
    expect(bridge.length).toBeGreaterThan(0);
    for (const route of bridge) {
      expect(route.manual_review, `${route.path}: manual_review`).toBeDefined();
      expect(route.alias_of, `${route.path}: must not be a connector alias`).toBeUndefined();
    }
  });

  it("maps the product admin MCP server surface to tools.mcp-server", () => {
    const tuples = routes.map((route) => `${route.method} ${route.path}`);
    const expected = [
      "GET /api/v1/admin/mcp-server/status",
      "GET /api/v1/admin/mcp-server/settings",
      "PUT /api/v1/admin/mcp-server/settings",
      "GET /api/v1/admin/mcp-server/tools",
      "GET /api/v1/admin/mcp-server/clients",
      "DELETE /api/v1/admin/mcp-server/clients/{binding_id}",
      "POST /api/v1/admin/mcp-server/clients/{binding_id}/rotate",
      "GET /api/v1/admin/mcp-server/legacy-tokens",
      "DELETE /api/v1/admin/mcp-server/legacy-tokens/{binding_id}",
      "POST /api/v1/admin/mcp-server/legacy-tokens/{binding_id}/rotate",
      "GET /api/v1/admin/mcp-server/audit",
    ];
    for (const tuple of expected) {
      expect(tuples, `${tuple} not in the route manifest`).toContain(tuple);
    }
    const mcpServerRoutes = routes.filter((route) =>
      route.path.startsWith("/api/v1/admin/mcp-server/"),
    );
    expect(mcpServerRoutes).toHaveLength(expected.length);
    for (const route of mcpServerRoutes) {
      expect(route.resource, `${route.path}: resource`).toBe("tools.mcp-server");
      expect(route.common_resource, `${route.path}: common resource`).toBe("tools.mcp-server");
      expect(route.ui_route, `${route.path}: ui route`).toBe(CONNECTED_CLIENTS_PATH);
      expect(route.variant, `${route.path}: variant`).toBe("admin");
      expect(route.scope, `${route.path}: scope`).toBe("system");
      expect(route.role, `${route.path}: admin`).toBe(product.admin_role);
    }
    const mcpServerConfig = careerConfig(resources.get("tools.mcp-server") as Resource);
    expect(mcpServerConfig?.ui_routes?.system).toBe(CONNECTED_CLIENTS_PATH);
    expect(
      settingsNav.some((item) => item.to === CONNECTED_CLIENTS_PATH),
      `${CONNECTED_CLIENTS_PATH} is missing from the settings nav`,
    ).toBe(true);
  });

  it("declares tools.personas and maps every instance persona admin route", () => {
    const resource = resources.get("tools.personas");
    expect(resource, "tools.personas missing from the contract").toBeDefined();
    const config = careerConfig(resource as Resource);
    expect(config, "tools.personas has no career config").toBeDefined();
    expect(config?.adoption?.status).not.toBe("n/a");
    expect(config?.ui_routes).toEqual({
      system: "/settings/personas-admin",
      user: "/settings/personas",
    });
    expect(config?.scopes).toEqual(expect.arrayContaining(["system", "user"]));

    // The destructive + step-up surface is declared, even while the resource
    // stays pending: publish/default/lock/delete are the audited writes.
    expect(config?.safety?.destructive).toContain("delete");
    expect(config?.safety?.requires_step_up).toEqual(
      expect.arrayContaining(["publish", "default", "lock", "delete"]),
    );

    const auditActions = resource?.baseline?.audit?.actions?.["career-assistant"] ?? [];
    expect(auditActions).toEqual(
      expect.arrayContaining([
        "persona.create",
        "persona.update",
        "persona.publish",
        "persona.archive",
        "persona.duplicate",
        "persona.default.set",
        "persona.default.lock",
      ]),
    );
    expect(resource?.baseline?.audit?.required).toBe(true);

    const personaRoutes = routes.filter((route) => route.resource === "tools.personas");
    expect(personaRoutes).toHaveLength(88);

    const userRoutes = personaRoutes.filter((route) => route.variant === "user");
    const adminRoutes = personaRoutes.filter((route) => route.variant === "admin-tenant");
    expect(userRoutes).toHaveLength(46);
    expect(adminRoutes).toHaveLength(42);

    const canonicalUser = [
      "GET /api/v1/personas",
      "POST /api/v1/personas",
      "POST /api/v1/personas/localize",
      "POST /api/v1/personas/media",
      "GET /api/v1/personas/media/{asset_id}",
      "GET /api/v1/personas/media/{asset_id}/thumb",
      "GET /api/v1/personas/bootstrap",
      "GET /api/v1/personas/default",
      "PUT /api/v1/personas/default",
      "DELETE /api/v1/personas/{persona_id}",
      "GET /api/v1/personas/{persona_id}",
      "PATCH /api/v1/personas/{persona_id}",
      "POST /api/v1/personas/{persona_id}/duplicate",
      "GET /api/v1/personas/{persona_id}/locales",
      "PUT /api/v1/personas/{persona_id}/locales",
      "POST /api/v1/personas/{persona_id}/preview",
      "GET /api/v1/personas/{persona_id}/skills",
      "PUT /api/v1/personas/{persona_id}/skills",
      "GET /api/v1/personas/{persona_id}/tools",
      "PUT /api/v1/personas/{persona_id}/tools",
    ];
    const canonicalAdmin = [
      "GET /api/v1/admin/personas",
      "POST /api/v1/admin/personas",
      "POST /api/v1/admin/personas/localize",
      "GET /api/v1/admin/personas/default",
      "PUT /api/v1/admin/personas/default",
      "PUT /api/v1/admin/personas/default/lock",
      "GET /api/v1/admin/personas/{persona_id}",
      "PATCH /api/v1/admin/personas/{persona_id}",
      "POST /api/v1/admin/personas/{persona_id}/archive",
      "POST /api/v1/admin/personas/{persona_id}/preview",
      "POST /api/v1/admin/personas/{persona_id}/publish",
      "GET /api/v1/admin/personas/{persona_id}/versions",
      "GET /api/v1/admin/personas/{persona_id}/versions/{version}/diff",
      "POST /api/v1/admin/personas/{persona_id}/versions/{version}/restore",
    ];
    const hasRoute = (method: string, path: string): boolean =>
      personaRoutes.some((route) => route.method === method && route.path === path);
    for (const tuple of [...canonicalUser, ...canonicalAdmin]) {
      const [method, path] = tuple.split(" ") as [string, string];
      expect(hasRoute(method, path), `${tuple} not mapped to tools.personas`).toBe(true);
      expect(
        personaRoutes.find((route) => route.method === method && route.path === path)?.alias_of,
        `${tuple} must be canonical (no alias_of)`,
      ).toBeUndefined();
    }

    // Canonical user rows are the personal settings surface; canonical admin
    // rows stay on the admin surface with the declared admin role.
    for (const route of userRoutes.filter((row) => !row.alias_of)) {
      expect(route.path.startsWith("/api/v1/personas"), route.path).toBe(true);
      expect(route.ui_route, `${route.method} ${route.path}: ui route`).toBe(
        "/settings/personas",
      );
      expect(route.scope, `${route.method} ${route.path}: scope`).toBe("user");
      expect(route.permission, `${route.method} ${route.path}: permission`).toMatch(
        /^persona:(read|write)$/,
      );
    }
    for (const route of adminRoutes.filter((row) => !row.alias_of)) {
      expect(route.path.startsWith("/api/v1/admin/personas"), route.path).toBe(true);
      expect(route.role, `${route.method} ${route.path}: must be admin`).toBe(
        product.admin_role,
      );
      expect(route.scope, `${route.method} ${route.path}: scope`).toBe("system");
      expect(route.ui_route, `${route.method} ${route.path}: ui route`).toBe(
        "/settings/personas-admin",
      );
    }

    // The deprecated aliases stay mounted: the whole /ai prefixes and the two
    // old default nouns. Each points at a canonical path and is registered.
    const aliasRoutes = personaRoutes.filter((route) => route.alias_of);
    expect(aliasRoutes).toHaveLength(49);
    for (const route of aliasRoutes) {
      expect(route.deprecated, `${route.method} ${route.path}: deprecated`).toBe(true);
      expect(route.alias_kind, `${route.method} ${route.path}: alias_kind`).toMatch(
        /^(prefix|route)$/,
      );
      expect(route.deprecation_id, `${route.method} ${route.path}: register`).toBeTruthy();
      expect(route.common_resource, `${route.method} ${route.path}: common`).toBe(
        "tools.personas",
      );
      const canonicalPaths = [...canonicalUser, ...canonicalAdmin].map(
        (entry) => entry.split(" ")[1],
      );
      expect(
        canonicalPaths.includes(route.alias_of ?? ""),
        `${route.alias_of} is not a canonical path`,
      ).toBe(true);
      if (route.alias_kind === "prefix") {
        expect(route.alias_of, `${route.method} ${route.path}: prefix alias`).toBe(
          route.path.startsWith("/api/v1/ai/admin/")
            ? "/api/v1/admin/personas"
            : "/api/v1/personas",
        );
      }
    }

    const deprecatedAliases = [
      "GET /api/v1/ai/admin/personas",
      "POST /api/v1/ai/admin/personas",
      "GET /api/v1/ai/admin/personas/{persona_id}",
      "PATCH /api/v1/ai/admin/personas/{persona_id}",
      "POST /api/v1/ai/admin/personas/{persona_id}/preview",
      "POST /api/v1/ai/admin/personas/{persona_id}/publish",
      "POST /api/v1/ai/admin/personas/{persona_id}/archive",
      "GET /api/v1/ai/admin/personas/{persona_id}/versions",
      "GET /api/v1/ai/admin/personas/{persona_id}/versions/{version}/diff",
      "POST /api/v1/ai/admin/personas/{persona_id}/versions/{version}/restore",
      "GET /api/v1/ai/admin/persona-defaults",
      "PUT /api/v1/ai/admin/persona-defaults",
      "PUT /api/v1/ai/admin/persona-defaults/lock",
    ];
    for (const tuple of deprecatedAliases) {
      const [method, path] = tuple.split(" ") as [string, string];
      expect(
        personaRoutes.some(
          (route) =>
            route.method === method &&
            route.path === path &&
            route.deprecated === true &&
            route.deprecation_id,
        ),
        `${tuple} not mapped as a registered alias`,
      ).toBe(true);
    }

    const evidence = config?.adoption?.evidence;
    expect(evidence?.command).toContain("adminSurface");
    expect(evidence?.exit).toBe(0);
    expect(evidence?.date).toMatch(/^\d{4}-\d{2}-\d{2}$/);
  });

  it("no undeclared /admin route ships", () => {
    const adminRoutes = routes.filter((route) => isAdminApiPath(route.path));
    expect(adminRoutes.length).toBeGreaterThan(0);
    for (const route of adminRoutes) {
      expect(
        Boolean(route.resource || route.manual_review),
        `undeclared admin route ${route.method} ${route.path}`,
      ).toBe(true);
    }
  });

  it("every admin-only settings nav entry resolves to a declared contract route", () => {
    const declaredUI = new Set<string>();
    for (const resource of contract.resources) {
      const config = careerConfig(resource);
      if (!config || config.adoption?.status === "n/a") continue;
      for (const uiRoute of Object.values(config.ui_routes ?? {})) declaredUI.add(uiRoute);
    }
    for (const item of settingsNav) {
      if (!item.adminOnly) continue;
      expect(
        declaredUI.has(item.to),
        `admin nav entry ${item.to} has no admin-surface resource route`,
      ).toBe(true);
    }
  });
});
