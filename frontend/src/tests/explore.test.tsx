import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, fireEvent, waitFor, within } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";

import { Explore } from "@/features/catalog/pages/Explore";
import { resetExploreListCache } from "@/features/catalog/exploreListCache";
import { explorePostings, hidePosting, smartSearch } from "@/api/postings";
import { fetchRadar, previewRadar } from "@/api/radar";
import { recordSearch } from "@/api/engagement";
import { fetchCompanies } from "@/api/companies";
import type { ExploreResponse } from "@/types/wire";
import type { PostingOut } from "@/types/wire";

vi.mock("@/api/postings", async (importOriginal) => {
  const mod = await importOriginal<typeof import("@/api/postings")>();
  return {
    ...mod,
    explorePostings: vi.fn(),
    smartSearch: vi.fn(),
    hidePosting: vi.fn().mockResolvedValue(undefined),
    fetchPostingSources: vi.fn().mockResolvedValue([
      { key: "synth", connector_key: "synthetic", open_postings: 3 },
    ]),
  };
});

vi.mock("@/api/radar", () => ({
  fetchRadar: vi.fn(),
  previewRadar: vi.fn(),
}));

vi.mock("@/api/companies", () => ({
  fetchCompanies: vi.fn().mockResolvedValue([
    {
      key: "acme",
      name: "Acme Corp",
      status: "active",
      industry_tags: [],
      open_postings: 4,
      has_profile: false,
    },
  ]),
}));

vi.mock("@/api/skills", () => ({
  fetchSkillOntology: vi.fn().mockResolvedValue([
    { key: "programming", label: "Programming", status: "active" },
    { key: "sql", label: "SQL", status: "active" },
  ]),
}));

vi.mock("@/api/stats", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/api/stats")>();
  const pulse = {
    as_of: "2026-10-31T12:00:00Z",
    status_basis: "open" as const,
    new_24h: { count: 0, prev: 0, delta_pct: null, trend: "flat" as const },
    new_7d: { count: 0, prev: 0, delta_pct: null, trend: "flat" as const },
    new_30d: { count: 0, prev: 0, delta_pct: null, trend: "flat" as const },
    open_total: 0,
    sparkline: [],
    freshness: { as_of: "2026-10-31T12:00:00Z", stale_sources: [] },
  };
  return {
    ...actual,
    fetchPostingStatsSummary: vi.fn().mockResolvedValue(pulse),
    fetchPostingStatsSkills: vi.fn().mockResolvedValue({
      ...pulse,
      window: "30d",
      start: null,
      end: "2026-10-31T12:00:00Z",
      top: [],
      rising: [],
      falling: [],
      categories: [],
      levels: [],
      avg_level: null,
      priority: {},
      avg_skills_per_posting: 0,
    }),
    fetchPostingStatsBreakdown: vi.fn().mockResolvedValue({
      as_of: "2026-10-31T12:00:00Z",
      window: "30d",
      status_basis: "open",
      start: null,
      end: "2026-10-31T12:00:00Z",
      dimension: "source",
      total: 0,
      rows: [],
    }),
  };
});

vi.mock("@/api/engagement", async (importOriginal) => {
  const mod = await importOriginal<typeof import("@/api/engagement")>();
  return {
    ...mod,
    fetchSearches: vi.fn().mockResolvedValue([]),
    recordSearch: vi.fn().mockResolvedValue({ id: "s9", saved: true }),
    updateSearch: vi.fn().mockResolvedValue({ id: "s9" }),
    deleteSearch: vi.fn().mockResolvedValue(undefined),
  };
});

class MockIntersectionObserver {
  static latest: MockIntersectionObserver | null = null;
  private callback: IntersectionObserverCallback;
  observe = vi.fn();
  disconnect = vi.fn();
  unobserve = vi.fn();
  constructor(callback: IntersectionObserverCallback) {
    this.callback = callback;
    MockIntersectionObserver.latest = this;
  }
  static triggerIntersecting() {
    MockIntersectionObserver.latest?.callback(
      [{ isIntersecting: true } as unknown as IntersectionObserverEntry],
      MockIntersectionObserver.latest as unknown as IntersectionObserver
    );
  }
}
vi.stubGlobal("IntersectionObserver", MockIntersectionObserver);

const mockExplore = vi.mocked(explorePostings);
const mockSmartSearch = vi.mocked(smartSearch);
const mockRecord = vi.mocked(recordSearch);
const mockCompanies = vi.mocked(fetchCompanies);
const mockFetchRadar = vi.mocked(fetchRadar);
const mockPreviewRadar = vi.mocked(previewRadar);

async function pickFromPlaceholder(placeholder: string, query: string, optionName: RegExp | string) {
  const input = screen.getByPlaceholderText(placeholder);
  fireEvent.change(input, { target: { value: query } });
  const option = await screen.findByRole("option", { name: optionName });
  fireEvent.click(option);
}

function posting(overrides: Partial<PostingOut> = {}): PostingOut {
  return {
    id: "p1",
    ref: "P3KX9Q2A",
    source_id: "s1",
    external_id: "ext-1",
    title: "Backend Engineer",
    org: "ACME",
    org_key: "",
    location: { city: "Athens", country: "GR", remote: true },
    url: "https://jobs.example/1",
    seniority: "mid",
    posted_at: "2026-08-20T00:00:00Z",
    status: "mapped",
    fit: 7.5,
    seen: false,
    saved: false,
    notes: "",
    source_key: "synth",
    mapping_reason: "",
    repost_count: 0,
    needs_review: false,
    ...overrides,
  };
}

function exploreResponse(overrides: Partial<ExploreResponse> = {}): ExploreResponse {
  return {
    items: [posting()],
    total: 1,
    next_cursor: null,
    facets: {
      source: { synth: 3 },
      seniority: { mid: 2, senior: 1 },
      remote_policy: { remote: 2 },
      education: { bachelor: 2 },
      posted: { "7d": 1, older: 2 },
      skills: { programming: 2, sql: 1 },
      job: { "software-engineer": 1, "data-analyst": 2 },
      opportunity_type: { internship: 2, graduate_scheme: 1 },
      work_authorization: { none: 1, sponsors: 2 },
      closing: { "7d": 1, "30d": 0, "90d": 0 },
    },
    job_titles: {
      "software-engineer": "Software Engineer",
      "data-analyst": "Data Analyst",
    },
    ...overrides,
  };
}

beforeEach(() => {
  resetExploreListCache();
  mockExplore.mockResolvedValue(exploreResponse());
  mockSmartSearch.mockResolvedValue({
    spec: { seniority: ["junior"], remote_policy: ["remote"], skill_labels: ["programming"], interpreted: "Filtered on remote; junior" },
    interpreted: "Filtered on remote; junior",
    cached: false,
    filters: { seniority: ["junior"], remote_policy: ["remote"], skills: "programming" },
  });
  mockCompanies.mockResolvedValue({
    items: [
    {
      key: "acme",
      name: "Acme Corp",
      status: "active",
      industry_tags: [],
      open_postings: 4,
      has_profile: false,
    },
    ],
    facets: null,
  });
});

function openSection(title: string) {
  fireEvent.click(screen.getByRole("button", { name: new RegExp(`^${title}`) }));
}

function countBadge(testId: string) {
  return screen
    .getByTestId(testId)
    .querySelector('[data-as="filter-rail-count"]');
}

describe("Explore page", () => {
  it("renders filters, facet counts and results", async () => {
    render(
      <MemoryRouter>
        <Explore />
      </MemoryRouter>
    );
    expect(await screen.findByTestId("explore")).toBeInTheDocument();
    expect(await screen.findByTestId("posting-title")).toHaveTextContent(
      "Backend Engineer"
    );
    openSection("Seniority");
    openSection("Sources");
    // facet counts ride the tri-state chips
    expect(screen.getByTestId("seniority-mid")).toHaveTextContent("Mid-level");
    expect(screen.getByTestId("seniority-mid")).toHaveTextContent("2");
    expect(screen.getByText("programming · 2")).toBeInTheDocument();
    expect(screen.getByTestId("source-synth")).toHaveTextContent("synth");
  });

  it("never invents a source count from the unfiltered open-posting total", async () => {
    const base = exploreResponse();
    mockExplore.mockResolvedValue({ ...base, facets: { ...base.facets, source: {} } });
    render(
      <MemoryRouter>
        <Explore />
      </MemoryRouter>
    );
    expect(await screen.findByTestId("explore")).toBeInTheDocument();
    openSection("Sources");
    const chip = screen.getByTestId("source-synth");
    expect(chip).toHaveTextContent("synth");
    expect(chip).not.toHaveTextContent("· 3");
  });

  it("passes v2 lifestyle filters and the org picker to the API", async () => {
    mockExplore.mockResolvedValue(exploreResponse());
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <Explore />
      </MemoryRouter>
    );
    await screen.findByTestId("explore");

    openSection("Contract");
    openSection("Travel");
    openSection("Schedule");
    openSection("Organization");
    await user.click(screen.getByTestId("contract-internship"));
    await user.click(screen.getByTestId("travel-none"));
    await user.click(screen.getByTestId("schedule-nights"));
    await pickFromPlaceholder("Add organization…", "Acme", /Acme Corp/);

    await waitFor(() => {
      const call = mockExplore.mock.calls[mockExplore.mock.calls.length - 1][0];
      expect(call.contract).toBe("internship");
      expect(call.travel).toBe("none");
      expect(call.schedule).toBe("nights");
      expect(call.org).toEqual(["Acme Corp"]);
    });
  });

  it("applies the q + skills + window filters and loads more pages", async () => {
    const page = (cursor: string | null, ids: string[]) => ({
      items: ids.map((id, i) => posting({ id, ref: `REF${i}0000` })),
      total: 4,
      next_cursor: cursor,
      facets: {},
    });
    mockExplore.mockImplementation(async (params) =>
      (params as { cursor?: string })?.cursor
        ? page(null, ["p3", "p4"])
        : page("abc", ["p1", "p2"])
    );
    render(
      <MemoryRouter>
        <Explore />
      </MemoryRouter>
    );
    await screen.findByTestId("explore");

    fireEvent.change(screen.getByTestId("explore-q"), {
      target: { value: "engineer" },
    });
    await pickFromPlaceholder("Add skill…", "prog", /Programming/);
    fireEvent.change(await screen.findByTestId("skill-level-programming"), {
      target: { value: "4" },
    });
    openSection("Posted");
    fireEvent.click(screen.getByTestId("posted-7d"));

    await waitFor(() =>
      expect(mockExplore).toHaveBeenLastCalledWith(
        expect.objectContaining({
          q: "engineer",
          skills: "programming:4",
          posted_within: "7d",
          sort: "fit",
        })
      )
    );

    // infinite scroll: reaching the sentinel auto-loads the next page —
    // there is no load-more button anymore
    expect(screen.queryByTestId("load-more")).not.toBeInTheDocument();
    MockIntersectionObserver.triggerIntersecting();
    await waitFor(() =>
      expect(mockExplore).toHaveBeenLastCalledWith(
        expect.objectContaining({ cursor: "abc" })
      )
    );
    // page 2 appended: 2 + 2 cards on screen
    expect(screen.getAllByTestId("posting-card")).toHaveLength(4);
  });

  it("inverts a seniority facet into an exclude on the second click", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <Explore />
      </MemoryRouter>
    );
    await screen.findByTestId("explore");

    openSection("Seniority");
    await user.click(screen.getByTestId("seniority-mid"));
    await waitFor(() =>
      expect(mockExplore).toHaveBeenLastCalledWith(
        expect.objectContaining({ seniority: "mid" })
      )
    );
    await user.click(screen.getByTestId("seniority-mid"));
    await waitFor(() =>
      expect(mockExplore).toHaveBeenLastCalledWith(
        expect.objectContaining({ seniority_exclude: "mid" })
      )
    );
    const call = mockExplore.mock.calls[mockExplore.mock.calls.length - 1][0];
    expect(call.seniority).toBeUndefined();

    // third click clears the value entirely (off → include → exclude → off)
    await user.click(screen.getByTestId("seniority-mid"));
    await waitFor(() => {
      const cleared = mockExplore.mock.calls[mockExplore.mock.calls.length - 1][0];
      expect(cleared.seniority).toBeUndefined();
      expect(cleared.seniority_exclude).toBeUndefined();
    });
  });

  it("clears a selected chip from the keyboard", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <Explore />
      </MemoryRouter>
    );
    await screen.findByTestId("explore");
    openSection("Seniority");
    const chip = () => screen.getByTestId("seniority-mid");
    await user.click(chip());
    await waitFor(() => expect(chip()).toHaveAttribute("aria-checked", "true"));
    fireEvent.keyDown(chip(), { key: "Delete" });
    await waitFor(() => {
      const call = mockExplore.mock.calls[mockExplore.mock.calls.length - 1][0];
      expect(call.seniority).toBeUndefined();
      expect(call.seniority_exclude).toBeUndefined();
    });
    expect(chip()).toHaveAttribute("aria-checked", "false");
  });

  it("excludes skills, sources and organizations", async () => {
    render(
      <MemoryRouter>
        <Explore />
      </MemoryRouter>
    );
    await screen.findByTestId("explore");

    openSection("Organization");
    openSection("Sources");
    await pickFromPlaceholder("Exclude skill…", "prog", /Programming/);
    await waitFor(() =>
      expect(mockExplore).toHaveBeenLastCalledWith(
        expect.objectContaining({ skill_exclude: "programming" })
      )
    );

    // excluded from the keyboard (Enter includes, Shift+Enter excludes)
    fireEvent.keyDown(screen.getByTestId("source-synth"), { key: "Enter", shiftKey: true });
    await waitFor(() =>
      expect(mockExplore).toHaveBeenLastCalledWith(
        expect.objectContaining({ source_exclude: "synth" })
      )
    );

    await pickFromPlaceholder("Exclude organization…", "Acme", /Acme Corp/);
    await waitFor(() =>
      expect(mockExplore).toHaveBeenLastCalledWith(
        expect.objectContaining({ org_exclude: ["Acme Corp"] })
      )
    );
  });

  it("renders excluded skills and organizations as excluded chips", async () => {
    render(
      <MemoryRouter
        initialEntries={["/postings?skill_exclude=java&org_exclude=Acme%2C+Inc."]}
      >
        <Explore />
      </MemoryRouter>
    );
    await screen.findByTestId("explore");
    const excludedPickers = document.querySelectorAll(".ca-picker-exclude");
    expect(excludedPickers).toHaveLength(2);
    const skillChip = screen.getByText("java").closest("li");
    expect(skillChip).toHaveTextContent("−java");
    expect(excludedPickers[0]).toContainElement(skillChip as HTMLElement);
    const orgChip = screen.getByText("Acme, Inc.").closest("li");
    expect(orgChip).toHaveTextContent("−Acme, Inc.");
    expect(excludedPickers[1]).toContainElement(orgChip as HTMLElement);
  });

  it("shows the preset bar and saves the current view", async () => {
    render(
      <MemoryRouter>
        <Explore />
        <LocationProbe />
      </MemoryRouter>
    );
    await screen.findByTestId("preset-bar");
    fireEvent.change(await screen.findByTestId("explore-q"), {
      target: { value: "engineer" },
    });
    const save = screen.getByTestId("preset-save");
    await waitFor(() => expect(save).not.toBeDisabled());
    fireEvent.click(save);
    fireEvent.change(await screen.findByTestId("preset-name-input"), {
      target: { value: "Engineer" },
    });
    fireEvent.click(screen.getByTestId("preset-save-confirm"));
    await waitFor(() =>
      expect(mockRecord).toHaveBeenCalledWith(
        expect.objectContaining({
          scope: "postings",
          query: "engineer",
          saved: true,
          name: "Engineer",
          filters: expect.objectContaining({ q: "engineer" }),
        })
      )
    );
    expect(await screen.findByTestId("preset-note")).toHaveTextContent("Preset saved");
  });

  it("clears all filters and the search text", async () => {
    render(
      <MemoryRouter initialEntries={["/?seniority=mid"]}>
        <Explore />
        <LocationProbe />
      </MemoryRouter>
    );
    fireEvent.change(await screen.findByTestId("explore-q"), {
      target: { value: "engineer" },
    });
    await waitFor(() =>
      expect(screen.getByTestId("location-search")).toHaveTextContent("q=engineer")
    );
    fireEvent.click(await screen.findByRole("button", { name: /Clear all/ }));
    expect(screen.getByTestId("explore-q")).toHaveValue("");
    expect(screen.getByTestId("location-search").textContent).toBe("");
  });

  it("labels the job facet with titles and supports multi-select include-only", async () => {
    render(
      <MemoryRouter>
        <Explore />
      </MemoryRouter>
    );
    await screen.findByTestId("explore");
    openSection("Job");
    const software = await screen.findByTestId("job-software-engineer");
    expect(software).toHaveTextContent("Software Engineer");
    expect(software).toHaveAccessibleName(/software-engineer/);
    fireEvent.click(software);
    fireEvent.click(await screen.findByTestId("job-data-analyst"));
    await waitFor(() => {
      const call = mockExplore.mock.calls[mockExplore.mock.calls.length - 1][0];
      expect(String(call.job).split(",")).toEqual([
        "software-engineer",
        "data-analyst",
      ]);
    });
  });

  it("prints no job count when the facet carries none", async () => {
    mockExplore.mockResolvedValue({ ...exploreResponse(), facets: {} });
    render(
      <MemoryRouter initialEntries={["/postings?job=software-engineer"]}>
        <Explore />
      </MemoryRouter>
    );
    await screen.findByTestId("explore");

    const chip = screen.getByTestId("job-software-engineer");
    expect(chip).toHaveTextContent("Software Engineer");
    expect(chip.querySelector("bdi")).toBeNull();
  });

  it("excludes seen postings from the filter rail", async () => {
    render(
      <MemoryRouter>
        <Explore />
      </MemoryRouter>
    );
    await screen.findByTestId("explore");
    const aside = screen.getByTestId("explore-filters");
    expect(aside).toHaveClass("ca-stats-rail");
    expect(aside).toHaveAttribute("data-layout", "rail");
    expect(aside.querySelector('[data-as="filter-rail-body"]')).not.toBeNull();
    expect(mockExplore).toHaveBeenLastCalledWith(
      expect.not.objectContaining({ seen_exclude: expect.anything() })
    );
    fireEvent.click(screen.getByTestId("seen-exclude"));
    await waitFor(() =>
      expect(mockExplore).toHaveBeenLastCalledWith(
        expect.objectContaining({ seen_exclude: true })
      )
    );
    expect(countBadge("explore-filters")).toHaveTextContent("1");
  });

  it("counts no badge for a search, the basis mode or the skill mode", async () => {
    render(
      <MemoryRouter initialEntries={["/postings?q=backend&basis=all&sort=salary"]}>
        <Explore band="compact" />
      </MemoryRouter>
    );
    await screen.findByTestId("explore");
    expect(countBadge("explore-filters")).toBeNull();
    expect(screen.queryByRole("button", { name: /^Filters \(/ })).not.toBeInTheDocument();
  });

  it("counts one per included and excluded value on the badge", async () => {
    render(
      <MemoryRouter initialEntries={["/postings?seniority=mid&seniority_exclude=junior"]}>
        <Explore band="compact" />
      </MemoryRouter>
    );
    await screen.findByTestId("explore");
    expect(screen.getByRole("button", { name: "Filters (2)" })).toBeInTheDocument();
  });

  it("collapses the rail into a toolbar and filter sheet on a narrow page", async () => {
    render(
      <MemoryRouter initialEntries={["/?seniority=mid"]}>
        <Explore band="compact" />
      </MemoryRouter>
    );
    await screen.findByTestId("explore");
    expect(screen.getByTestId("explore-filters")).toHaveAttribute("data-layout", "compact");
    const trigger = screen.getByRole("button", { name: "Filters (1)" });
    expect(trigger).toBeInTheDocument();
    expect(screen.getByTestId("explore-q")).toBeInTheDocument();
    expect(countBadge("explore-filters")).toBeNull();
    expect(screen.queryByTestId("seen-exclude")).not.toBeInTheDocument();
    expect(screen.getByTestId("explore-chip-seniority-mid")).toBeInTheDocument();

    fireEvent.click(trigger);
    const sheet = await screen.findByRole("dialog", { name: "Filters" });
    fireEvent.click(within(sheet).getByTestId("seen-exclude"));
    await waitFor(() =>
      expect(mockExplore).toHaveBeenLastCalledWith(
        expect.objectContaining({ seen_exclude: true })
      )
    );

    // The real server total is the sheet's primary action; it closes the
    // sheet through the library callback and focus returns to the trigger.
    const showResults = within(sheet).getByRole("button", { name: "Show 1 job" });
    fireEvent.click(showResults);
    await waitFor(() =>
      expect(screen.queryByRole("dialog", { name: "Filters" })).not.toBeInTheDocument()
    );
    expect(trigger).toHaveFocus();
  });

  it("withholds facet counts while a refetch is in flight, and after it fails", async () => {
    render(
      <MemoryRouter>
        <Explore />
      </MemoryRouter>
    );

    const readyChip = await screen.findByTestId("posted-7d");
    expect(readyChip).toHaveAccessibleName("last 7 days, 1");

    let reject: ((reason?: unknown) => void) | undefined;
    mockExplore.mockImplementationOnce(
      () =>
        new Promise((_resolve, rejectRequest) => {
          reject = rejectRequest;
        })
    );
    fireEvent.click(screen.getByTestId("seen-exclude"));

    await waitFor(() =>
      expect(screen.getByTestId("posted-facet")).toHaveAttribute("aria-busy", "true")
    );
    expect(screen.getByTestId("posted-7d")).toHaveAccessibleName("last 7 days");

    reject?.(new Error("boom"));

    await waitFor(() =>
      expect(screen.getByTestId("posted-facet")).not.toHaveAttribute("aria-busy")
    );
    // A failed refetch leaves stale numbers unusable: none is rendered.
    expect(screen.getByTestId("posted-7d")).toHaveAccessibleName("last 7 days");
  });

  it("removes an active chip from the sheet's page summary", async () => {
    render(
      <MemoryRouter initialEntries={["/?seniority=mid"]}>
        <Explore band="compact" />
      </MemoryRouter>
    );
    fireEvent.click(await screen.findByTestId("explore-chip-seniority-mid"));
    await waitFor(() =>
      expect(mockExplore).toHaveBeenLastCalledWith(
        expect.not.objectContaining({ seniority: expect.anything() })
      )
    );
    expect(screen.queryByTestId("explore-chip-seniority-mid")).not.toBeInTheDocument();
  });

  it("drops a card from the list once hide refetches without it", async () => {
    vi.mocked(hidePosting).mockImplementation(async () => {
      mockExplore.mockResolvedValue(exploreResponse({ items: [], total: 0 }));
    });
    render(
      <MemoryRouter>
        <Explore />
      </MemoryRouter>
    );
    const card = await screen.findByTestId("posting-card");
    fireEvent.click(within(card).getByTestId("posting-hide"));
    await waitFor(() =>
      expect(screen.queryByTestId("posting-card")).not.toBeInTheDocument()
    );
    expect(vi.mocked(hidePosting)).toHaveBeenCalledWith(posting().id, true);
  });

  it("maps a natural-language query into the URL filters and echoes the interpretation", async () => {
    render(
      <MemoryRouter>
        <Explore />
      </MemoryRouter>
    );
    await screen.findByTestId("explore");

    fireEvent.change(screen.getByTestId("smart-search-input"), {
      target: { value: "remote junior programming roles" },
    });
    fireEvent.click(screen.getByTestId("smart-search-submit"));
    await waitFor(() =>
      expect(mockSmartSearch).toHaveBeenCalledWith("remote junior programming roles")
    );
    await waitFor(() =>
      expect(mockExplore).toHaveBeenLastCalledWith(
        expect.objectContaining({
          seniority: "junior",
          remote_policy: "remote",
          skills: "programming",
        })
      )
    );
    expect(screen.getByTestId("smart-interpreted")).toHaveTextContent("Filtered on remote");
    expect(screen.getByTestId("smart-chip-seniority")).toBeInTheDocument();

    fireEvent.click(screen.getByTestId("smart-chip-remove-seniority"));
    await waitFor(() =>
      expect(mockExplore).toHaveBeenLastCalledWith(
        expect.not.objectContaining({ seniority: "junior" })
      )
    );
    expect(screen.queryByTestId("smart-chip-seniority")).not.toBeInTheDocument();
  });

  it("offers the smart sort and marks the cards while it is active", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <Explore />
      </MemoryRouter>
    );
    await screen.findByTestId("explore");
    expect(screen.queryByTestId("posting-smart-chip")).not.toBeInTheDocument();

    await user.click(screen.getByRole("combobox", { name: "Sort" }));
    await user.click(await screen.findByRole("option", { name: "Smart" }));
    await waitFor(() =>
      expect(mockExplore).toHaveBeenLastCalledWith(
        expect.objectContaining({ sort: "smart" })
      )
    );
    expect(await screen.findByTestId("posting-smart-chip")).toBeInTheDocument();
    expect(screen.getByTestId("explore-sort-wrap")).toHaveAttribute(
      "title",
      expect.stringContaining("interest affinity")
    );
  });

  it("sorts from the results toolbar and offers relevance only with a query", async () => {    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <Explore />
      </MemoryRouter>
    );
    await screen.findByTestId("explore");

    await user.click(screen.getByRole("combobox", { name: "Sort" }));
    expect(screen.queryByRole("option", { name: "Relevance" })).not.toBeInTheDocument();
    await user.click(await screen.findByRole("option", { name: "Highest salary" }));
    await waitFor(() =>
      expect(mockExplore).toHaveBeenLastCalledWith(
        expect.objectContaining({ sort: "salary" })
      )
    );

    fireEvent.change(screen.getByTestId("explore-q"), { target: { value: "engineer" } });
    await user.click(screen.getByRole("combobox", { name: "Sort" }));
    await user.click(await screen.findByRole("option", { name: "Relevance" }));
    await waitFor(() =>
      expect(mockExplore).toHaveBeenLastCalledWith(
        expect.objectContaining({ q: "engineer", sort: "relevance" })
      )
    );

    fireEvent.change(screen.getByTestId("explore-q"), { target: { value: "" } });
    await waitFor(() =>
      expect(mockExplore).toHaveBeenLastCalledWith(
        expect.objectContaining({ sort: "fit" })
      )
    );
  });

  it("replays a pre-plan URL: csv axes, repeated keys and skills=key:level", async () => {
    mockExplore.mockResolvedValue(exploreResponse());
    render(
      <MemoryRouter
        initialEntries={[
          "/postings?skills=sql:3,excel&skill_mode=any&org=Acme%20Corp&org=Globex&source=synth,seed&seniority_exclude=intern&sort=fresh",
        ]}
      >
        <Explore />
      </MemoryRouter>
    );
    await screen.findByTestId("explore");

    // the same request params the pre-plan URL produced
    await waitFor(() =>
      expect(mockExplore).toHaveBeenLastCalledWith(
        expect.objectContaining({
          skills: "sql:3,excel",
          skill_mode: "any",
          org: ["Acme Corp", "Globex"],
          source: "synth,seed",
          seniority_exclude: "intern",
          sort: "fresh",
        })
      )
    );

    // and the same state in the shared rail
    expect(screen.getByTestId("explore-chip-skill-sql")).toBeInTheDocument();
    expect(screen.getByTestId("explore-chip-seniorityExclude-intern")).toBeInTheDocument();
    expect(screen.getByTestId("seniority-intern")).toHaveAttribute("aria-checked", "true");
    expect(screen.getByTestId("seniority-intern")).toHaveAccessibleName(/\(excluded\)$/);
  });

  it("restores sort and filters from the URL on load", async () => {
    render(
      <MemoryRouter
        initialEntries={["/postings?sort=salary&q=engineer&seniority=mid&seen_exclude=true"]}
      >
        <Explore />
      </MemoryRouter>
    );
    await waitFor(() =>
      expect(mockExplore).toHaveBeenLastCalledWith(
        expect.objectContaining({
          sort: "salary",
          q: "engineer",
          seniority: "mid",
          seen_exclude: true,
        })
      )
    );
    expect(screen.getByTestId("explore-q")).toHaveValue("engineer");
    expect(screen.getByTestId("seen-exclude")).toBeChecked();
  });

  it("writes sort and filter changes back to the URL", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={["/postings"]}>
        <Explore />
        <LocationProbe />
      </MemoryRouter>
    );
    await screen.findByTestId("explore");

    fireEvent.click(screen.getByTestId("seen-exclude"));
    await waitFor(() =>
      expect(screen.getByTestId("location-search").textContent).toContain("seen_exclude=true")
    );

    await user.click(screen.getByRole("combobox", { name: "Sort" }));
    await user.click(await screen.findByRole("option", { name: "Newest" }));
    await waitFor(() => {
      const search = screen.getByTestId("location-search").textContent ?? "";
      expect(search).toContain("sort=fresh");
      expect(search).toContain("seen_exclude=true");
    });

    fireEvent.click(screen.getByRole("button", { name: /Clear all/ }));
    await waitFor(() =>
      expect(screen.getByTestId("location-search").textContent).toBe("")
    );
    expect(screen.getByTestId("seen-exclude")).not.toBeChecked();
  });

  it("filters by opportunity type, work authorization and closing window", async () => {
    render(
      <MemoryRouter initialEntries={["/postings"]}>
        <Explore />
        <LocationProbe />
      </MemoryRouter>
    );
    await screen.findByTestId("explore");

    openSection("Opportunity type");
    fireEvent.click(screen.getByTestId("opportunity-internship"));
    await waitFor(() =>
      expect(screen.getByTestId("location-search").textContent).toContain(
        "opportunity_type=internship"
      )
    );
    expect(screen.getByTestId("opportunity-internship")).toHaveTextContent("2");

    openSection("Work authorization");
    fireEvent.click(screen.getByTestId("work-auth-sponsors"));
    await waitFor(() =>
      expect(screen.getByTestId("location-search").textContent).toContain(
        "work_authorization=sponsors"
      )
    );

    openSection("Closing");
    fireEvent.click(screen.getByTestId("closing-7d"));
    await waitFor(() => {
      const search = screen.getByTestId("location-search").textContent ?? "";
      expect(search).toContain("opportunity_type=internship");
      expect(search).toContain("work_authorization=sponsors");
      expect(search).toContain("closing_within=7d");
    });
    expect(mockExplore).toHaveBeenLastCalledWith(
      expect.objectContaining({
        opportunity_type: "internship",
        work_authorization: "sponsors",
        closing_within: "7d",
      })
    );
  });

  it("keeps the capture URL through canonicalization and prefills the dialog", async () => {
    render(
      <MemoryRouter
        initialEntries={[
          "/postings?capture=https%3A%2F%2Fjobs.example%2Froles%2F7%3Futm_source%3Dboard",
        ]}
      >
        <Explore />
        <LocationProbe />
      </MemoryRouter>
    );
    expect(await screen.findByTestId("capture-dialog")).toBeInTheDocument();
    expect(screen.getByTestId("capture-url")).toHaveValue(
      "https://jobs.example/roles/7?utm_source=board"
    );
    await waitFor(() =>
      expect(screen.getByTestId("location-search").textContent).toContain(
        "capture=https%3A%2F%2Fjobs.example%2Froles%2F7%3Futm_source%3Dboard"
      )
    );
  });

  it("toggles the hide-likely-duplicates filter into the URL", async () => {
    render(
      <MemoryRouter initialEntries={["/postings"]}>
        <Explore />
        <LocationProbe />
      </MemoryRouter>
    );
    await screen.findByTestId("explore");
    fireEvent.click(screen.getByTestId("hide-duplicates"));
    await waitFor(() => {
      expect(screen.getByTestId("location-search").textContent).toContain(
        "hide_duplicates=true"
      );
      expect(mockExplore).toHaveBeenLastCalledWith(
        expect.objectContaining({ hide_duplicates: true })
      );
    });
  });

  it("excludes from the card entity menu, refetches and offers undo", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <Explore />
        <LocationProbe />
      </MemoryRouter>
    );
    await screen.findByTestId("explore");
    await screen.findByTestId("posting-title");

    await user.click(screen.getByText("ACME"));
    await user.click(await screen.findByRole("menuitem", { name: /Exclude “ACME”/ }));
    await waitFor(() => {
      const call = mockExplore.mock.calls[mockExplore.mock.calls.length - 1][0];
      expect(call.org_exclude).toEqual(["ACME"]);
      expect(screen.getByTestId("location-search").textContent).toContain("org_exclude=ACME");
    });
    const undo = await screen.findByTestId("explore-undo-exclude");
    expect(undo).toHaveTextContent(/Excluded/);

    fireEvent.click(await screen.findByRole("button", { name: "Undo" }));
    await waitFor(() => {
      const call = mockExplore.mock.calls[mockExplore.mock.calls.length - 1][0];
      expect(call.org_exclude).toBeUndefined();
    });
    expect(screen.queryByTestId("explore-undo-exclude")).not.toBeInTheDocument();
  });

  it("maps a failed refetch to the localized message, never the raw error", async () => {
    render(
      <MemoryRouter>
        <Explore />
      </MemoryRouter>
    );
    await screen.findByTestId("posting-title");
    openSection("Seniority");
    expect(screen.getByTestId("seniority-mid")).toHaveAccessibleName(/, 2$/);

    mockExplore.mockRejectedValue(
      new Error("AxiosError: Request failed with status code 401")
    );
    fireEvent.change(screen.getByTestId("explore-q"), {
      target: { value: "engineer" },
    });

    expect(
      await screen.findByText("Couldn't load postings. Try again.")
    ).toBeInTheDocument();
    expect(screen.queryByText(/AxiosError/)).not.toBeInTheDocument();
    // the old counts no longer describe the query that did not run
    expect(screen.queryByTestId("seniority-mid")).not.toBeInTheDocument();
    expect(screen.getByTestId("explore-result-count")).toHaveTextContent("");
    // the previous results stay on screen as stale context
    expect(screen.getByTestId("posting-title")).toBeInTheDocument();
  });

  it("hides the card entity menu while the radar preview is active", async () => {
    mockFetchRadar.mockResolvedValue({
      keywords: ["data"],
      locations: ["Athens"],
      onsite_policy: null,
      salary_min_annual: null,
      salary_currency: null,
      seniority: [],
      source_keys: [],
      cadence: "off",
      enabled: true,
    } as never);
    mockPreviewRadar.mockResolvedValue(exploreResponse());
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <Explore />
      </MemoryRouter>
    );
    await screen.findByTestId("posting-title");
    await user.click(screen.getByTestId("radar-apply"));
    await screen.findByTestId("radar-clear");
    fireEvent.contextMenu(screen.getByText("ACME"));
    expect(screen.queryByRole("menuitem")).not.toBeInTheDocument();
  });
});

function LocationProbe() {
  const location = useLocation();
  return <span data-testid="location-search">{location.search}</span>;
}
