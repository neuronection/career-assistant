import { describe, expect, it } from "vitest";

import {
  countActive,
  DEFAULT_FILTERS,
  filtersFromRecord,
  parseFilters,
  toParams,
  toSearchParams,
} from "@/features/catalog/exploreParams";

describe("explore URL params", () => {
  it("round-trips the full filter vocabulary", () => {
    const search =
      "q=backend&skills=programming:4,sql&skill_mode=any&skill_exclude=java" +
      "&posted_within=7d&salary_min=60000&seniority=mid,senior&seniority_exclude=junior" +
      "&remote_policy=remote&remote_policy_exclude=onsite&source=synth&source_exclude=rss" +
      "&contract=permanent&contract_exclude=internship&travel=none&travel_exclude=frequent" +
      "&schedule=nights&schedule_exclude=weekends&extracted_only=true&saved=true" +
      "&seen_exclude=true&sort=salary&org=Acme%2C+Inc.&org=Cohere";
    const filters = parseFilters(new URLSearchParams(search));
    const canonical = toSearchParams(filters);
    expect(parseFilters(canonical)).toEqual(filters);
    expect(canonical.get("sort")).toBe("salary");
    expect(canonical.getAll("org")).toEqual(["Acme, Inc.", "Cohere"]);
    expect(canonical.get("skills")).toBe("programming:4,sql");
    expect(canonical.get("seniority_exclude")).toBe("junior");
  });

  it("keeps commas inside organization names", () => {
    const filters = parseFilters(new URLSearchParams("org=Acme%2C+Inc.&org=Cohere"));
    expect(filters.orgs).toEqual(["Acme, Inc.", "Cohere"]);
    expect(toParams(filters).org).toEqual(["Acme, Inc.", "Cohere"]);
  });

  it("drops unknown, invalid and out-of-range values instead of failing", () => {
    const filters = parseFilters(
      new URLSearchParams(
        "sort=bogus&posted_within=1y&contract=dream_job&skills=:4,bad:99,good:11,ok:3&salary_min=-5&who=me"
      )
    );
    expect(filters.sort).toBe("fit");
    expect(filters.postedWithin).toBe("");
    expect(filters.contract).toEqual([]);
    expect(filters.skills).toEqual([{ key: "ok", level: 3 }]);
    expect(filters.salaryMin).toBe("");
    expect(toSearchParams(filters).toString()).toBe("skills=ok%3A3");
  });

  it("falls back to fit when relevance has no query", () => {
    expect(parseFilters(new URLSearchParams("sort=relevance")).sort).toBe("fit");
    expect(parseFilters(new URLSearchParams("sort=relevance&q=dev")).sort).toBe("relevance");
  });

  it("accepts the smart sort in the URL state and re-emits it", () => {
    const filters = parseFilters(new URLSearchParams("sort=smart&seen_exclude=true"));
    expect(filters.sort).toBe("smart");
    expect(toSearchParams(filters).get("sort")).toBe("smart");
    expect(parseFilters(new URLSearchParams("sort=bogus")).sort).toBe("fit");
  });

  it("carries the catalog job deep link in the URL state", () => {
    const filters = parseFilters(new URLSearchParams("job=software-developer"));
    expect(filters.job).toEqual(["software-developer"]);
    expect(toSearchParams(filters).get("job")).toBe("software-developer");
    expect(countActive(filters)).toBe(1);
    expect(parseFilters(new URLSearchParams("job=a,b")).job).toEqual(["a", "b"]);
  });

  it("carries the smart-search axes (city, country, employment, family) in the URL state", () => {
    const search =
      "city=Athens&country=Greece&employment_type=full-time,internship&mapped_family=technology";
    const filters = parseFilters(new URLSearchParams(search));
    expect(filters.city).toBe("Athens");
    expect(filters.country).toBe("Greece");
    expect(filters.employmentType).toEqual(["full-time", "internship"]);
    expect(filters.mappedFamily).toEqual(["technology"]);
    const canonical = toSearchParams(filters);
    expect(canonical.get("city")).toBe("Athens");
    expect(canonical.get("employment_type")).toBe("full-time,internship");
    expect(canonical.get("mapped_family")).toBe("technology");
    expect(parseFilters(canonical)).toEqual(filters);
    expect(countActive(filters)).toBe(5);
  });

  it("omits defaults from the URL but keeps the state toggle count", () => {
    expect(toSearchParams(DEFAULT_FILTERS).toString()).toBe("");
    expect(countActive(DEFAULT_FILTERS)).toBe(0);
    const filters = parseFilters(new URLSearchParams("seen_exclude=true&saved=true"));
    expect(countActive(filters)).toBe(2);
    expect(toParams(filters)).toEqual({ saved: true, seen_exclude: true });
  });

  it("treats text booleans honestly", () => {
    for (const value of ["false", "0", "no", "off", ""]) {
      expect(parseFilters(new URLSearchParams(`saved=${value}`)).saved).toBe(false);
    }
    expect(parseFilters(new URLSearchParams("saved=1")).saved).toBe(true);
  });
});

describe("active count is facets only (plan 2.5)", () => {
  it("keeps the badge at zero for the query, the basis mode, the skill mode and the sort", () => {
    expect(countActive(parseFilters(new URLSearchParams("q=backend")))).toBe(0);
    expect(countActive(parseFilters(new URLSearchParams("basis=all")))).toBe(0);
    expect(countActive(parseFilters(new URLSearchParams("sort=salary")))).toBe(0);
    expect(
      countActive(parseFilters(new URLSearchParams("skills=sql&skill_mode=any")))
    ).toBe(1);
  });

  it("counts one per value, include and exclude separately", () => {
    expect(countActive(parseFilters(new URLSearchParams("seniority=mid")))).toBe(1);
    expect(countActive(parseFilters(new URLSearchParams("seniority_exclude=intern")))).toBe(1);
    expect(
      countActive(parseFilters(new URLSearchParams("seniority=mid&seniority_exclude=intern")))
    ).toBe(2);
  });

  it("counts a bound or a toggle once", () => {
    expect(countActive(parseFilters(new URLSearchParams("posted_within=7d")))).toBe(1);
    expect(countActive(parseFilters(new URLSearchParams("salary_min=40000")))).toBe(1);
    expect(countActive(parseFilters(new URLSearchParams("seen_exclude=true")))).toBe(1);
  });
});

describe("explore basis (plan 195)", () => {
  it("parses all and defaults to open", () => {
    expect(parseFilters(new URLSearchParams("basis=all")).basis).toBe("all");
    expect(parseFilters(new URLSearchParams("")).basis).toBe("open");
    expect(parseFilters(new URLSearchParams("basis=nonsense")).basis).toBe("open");
  });

  it("serializes all only, and does not count the basis mode as a filter", () => {
    expect(toSearchParams({ ...DEFAULT_FILTERS, basis: "all" }).get("basis")).toBe("all");
    expect(toSearchParams(DEFAULT_FILTERS).has("basis")).toBe(false);
    expect(countActive({ ...DEFAULT_FILTERS, basis: "all" })).toBe(0);
    expect(countActive(DEFAULT_FILTERS)).toBe(0);
  });

  it("round-trips through the record bridge (saved searches)", () => {
    expect(filtersFromRecord({ basis: "all" }).basis).toBe("all");
  });
});

describe("opportunity, work authorization and closing (plan 212 S2.1)", () => {
  it("parses stable keys and drops unknown values", () => {
    const filters = parseFilters(
      new URLSearchParams(
        "opportunity_type=internship,graduate_scheme,nonsense&opportunity_type_exclude=unknown&work_authorization=sponsors,case_by_case&work_authorization_exclude=citizens_only&closing_within=30d"
      )
    );
    expect(filters.opportunityType).toEqual(["internship", "graduate_scheme"]);
    expect(filters.opportunityTypeExclude).toEqual(["unknown"]);
    expect(filters.workAuthorization).toEqual(["sponsors", "case_by_case"]);
    expect(filters.workAuthorizationExclude).toEqual(["citizens_only"]);
    expect(filters.closingWithin).toBe("30d");
    expect(parseFilters(new URLSearchParams("closing_within=1y")).closingWithin).toBe("");
  });

  it("round-trips and counts each active value", () => {
    const filters = parseFilters(
      new URLSearchParams(
        "opportunity_type=internship&work_authorization=sponsors&closing_within=7d"
      )
    );
    const canonical = toSearchParams(filters);
    expect(canonical.get("opportunity_type")).toBe("internship");
    expect(canonical.get("work_authorization")).toBe("sponsors");
    expect(canonical.get("closing_within")).toBe("7d");
    expect(parseFilters(canonical)).toEqual(filters);
    expect(countActive(filters)).toBe(3);
  });
});

describe("hidden duplicates (plan 212 S2.2)", () => {
  it("round-trips and counts the toggle", () => {
    const filters = parseFilters(new URLSearchParams("hide_duplicates=true"));
    expect(filters.hideDuplicates).toBe(true);
    expect(toParams(filters)).toEqual({ hide_duplicates: true });
    expect(countActive(filters)).toBe(1);
    expect(parseFilters(new URLSearchParams("hide_duplicates=false")).hideDuplicates).toBe(false);
  });
});
