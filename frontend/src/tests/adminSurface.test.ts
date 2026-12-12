import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import { settingsNav } from "@/config/settingsNav";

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
        expect(review?.target_phase, `${where}: manual_review.target_phase`).toBe("4");
        expect(review?.expiry, `${where}: manual_review.expiry`).toBe("2027-02-01");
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

  it("maps the reference resources app.users, ai.tasks and app.audit", () => {
    for (const id of ["app.users", "ai.tasks", "app.audit"]) {
      expect(resources.has(id), `${id} missing from the contract`).toBe(true);
      expect(
        routes.some((route) => route.resource === id),
        `${id} has no mapped manifest route`,
      ).toBe(true);
    }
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
    expect(personaRoutes.length).toBeGreaterThanOrEqual(12);
    for (const route of personaRoutes) {
      expect(route.path.startsWith("/api/v1/ai/admin/"), route.path).toBe(true);
      expect(route.role, `${route.method} ${route.path}: must be admin`).toBe(
        product.admin_role,
      );
      expect(route.scope, `${route.method} ${route.path}: scope`).toBe("system");
      expect(route.ui_route, `${route.method} ${route.path}: ui route`).toBe(
        "/settings/personas-admin",
      );
    }

    const expected = [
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
    for (const tuple of expected) {
      const [method, path] = tuple.split(" ") as [string, string];
      expect(
        personaRoutes.some((route) => route.method === method && route.path === path),
        `${tuple} not mapped to tools.personas`,
      ).toBe(true);
    }

    // A persona route must never be mapped through the user surface.
    expect(
      routes.some(
        (route) =>
          route.resource === "tools.personas" && route.ui_route === "/settings/personas",
      ),
    ).toBe(false);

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
