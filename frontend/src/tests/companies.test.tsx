import userEvent from "@testing-library/user-event";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";

import * as companiesApi from "@/api/companies";
import * as postingsApi from "@/api/postings";
import { CompanyDetail } from "@/features/companies/pages/CompanyDetail";
import { Companies } from "@/features/companies/pages/Companies";
import { resetCompaniesListCache } from "@/features/companies/companiesListCache";
import type { Company, CompanyDetail as CompanyDetailType } from "@/types/wire";
import type { PostingOut } from "@/types/wire";

vi.mock("@/api/stats", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/api/stats")>();
  return {
    ...actual,
    fetchCompanyStatsSummary: vi.fn().mockResolvedValue({
      as_of: "2026-10-31T12:00:00Z",
      window: "30d",
      status_basis: "open",
      start: null,
      end: "2026-10-31T12:00:00Z",
      companies_hiring: 0,
      new_companies: { count: 0, prev: 0, delta_pct: null, trend: "flat" as const },
    }),
    fetchCompanyStatsOverview: vi.fn().mockResolvedValue({
      as_of: "2026-10-31T12:00:00Z",
      window: "30d",
      status_basis: "open",
      start: null,
      end: "2026-10-31T12:00:00Z",
      top_hiring: [],
      industry_mix: [],
      openings_histogram: [],
    }),
  };
});

vi.mock("@/api/companies", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/api/companies")>();
  return {
    ...actual,
    fetchCompanies: vi.fn(),
    fetchCompany: vi.fn(),
  };
});

vi.mock("@/api/postings", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/api/postings")>();
  return {
    ...actual,
    fetchPostings: vi.fn(),
    markPostingsSeen: vi.fn().mockResolvedValue({ marked: 1 }),
    markApplied: vi.fn().mockResolvedValue({}),
    savePosting: vi.fn().mockResolvedValue({}),
    hidePosting: vi.fn().mockResolvedValue({}),
  };
});

const mocked = vi.mocked(companiesApi);
const mockedPostings = vi.mocked(postingsApi);

const COMPANY: Company = {
  key: "acme-cloud",
  name: "Acme Cloud",
  domain: "acme.example",
  status: "active",
  open_postings: 3,
  has_profile: false,
};

const PROPOSED: Company = {
  key: "newborn-works",
  name: "Newborn Works",
  domain: null,
  status: "proposed",
  open_postings: 1,
  has_profile: false,
};

const DETAIL: CompanyDetailType = {
  ...COMPANY,
  aliases: ["Acme Cloud Ltd", "ACME"],
  description: "",
  financials: [],
  links: [],
  needs_review: false,
  derived: {
    open_postings: 3,
    by_seniority: {},
    by_onsite_policy: {},
    top_locations: [],
    latest_posted_at: null,
  },
};

const POSTING = {
  id: "p1",
  ref: "P3KX9Q2A",
  title: "Backend Engineer",
  location: { city: "Athens", country: "GR", remote: true },
  url: "https://jobs.example/1",
  posted_at: "2026-08-20T00:00:00Z",
  status: "mapped",
  saved: false,
  seen: false,
  needs_review: false,
  skills: [],
} as unknown as PostingOut;

function mockCompanyPostings(items: PostingOut[]) {
  mockedPostings.fetchPostings.mockResolvedValue({
    items,
    total: items.length,
    unseen: 0,
  } as unknown as Awaited<ReturnType<typeof postingsApi.fetchPostings>>);
}

describe("Companies browsing (plan 135)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    resetCompaniesListCache();
  });

  it("shows the proposed badge for posting-born companies", async () => {
    mocked.fetchCompanies.mockResolvedValue({ items: [COMPANY, PROPOSED], facets: null });
    render(
      <MemoryRouter>
        <Companies />
      </MemoryRouter>
    );
    expect(await screen.findByTestId("company-card-acme-cloud")).toBeInTheDocument();
    expect(await screen.findByTestId("company-proposed-newborn-works")).toBeInTheDocument();
    expect(screen.queryByTestId("company-proposed-acme-cloud")).not.toBeInTheDocument();
  });

  it("lists the resolved aliases on the detail page", async () => {
    mocked.fetchCompany.mockResolvedValue(DETAIL);
    mockCompanyPostings([POSTING]);
    render(
      <MemoryRouter initialEntries={["/companies/acme-cloud"]}>
        <Routes>
          <Route path="/companies/:key" element={<CompanyDetail />} />
        </Routes>
      </MemoryRouter>
    );
    expect(await screen.findByTestId("company-aliases")).toHaveTextContent(
      "Acme Cloud Ltd · ACME"
    );
  });

  it("hides the aliases row and the badge when absent", async () => {
    mocked.fetchCompany.mockResolvedValue({ ...DETAIL, aliases: [] });
    mockCompanyPostings([]);
    render(
      <MemoryRouter initialEntries={["/companies/acme-cloud"]}>
        <Routes>
          <Route path="/companies/:key" element={<CompanyDetail />} />
        </Routes>
      </MemoryRouter>
    );
    expect(await screen.findByTestId("company-detail")).toBeInTheDocument();
    expect(screen.queryByTestId("company-aliases")).not.toBeInTheDocument();
    expect(screen.queryByTestId("company-proposed-badge")).not.toBeInTheDocument();
  });

  it("the New filter shows only posting-born companies", async () => {
    mocked.fetchCompanies.mockResolvedValue({ items: [COMPANY, PROPOSED], facets: null });
    render(
      <MemoryRouter>
        <Companies />
      </MemoryRouter>
    );
    await screen.findByTestId("company-card-acme-cloud");
    fireEvent.click(screen.getByTestId("company-filter-new"));
    expect(screen.queryByTestId("company-card-acme-cloud")).not.toBeInTheDocument();
    expect(screen.getByTestId("company-card-newborn-works")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("company-filter-all"));
    expect(screen.getByTestId("company-card-acme-cloud")).toBeInTheDocument();
  });

  it("company postings render the /postings card: in-app open + source link", async () => {
    mocked.fetchCompany.mockResolvedValue(DETAIL);
    mockCompanyPostings([POSTING]);
    render(
      <MemoryRouter initialEntries={["/companies/acme-cloud"]}>
        <Routes>
          <Route path="/companies/:key" element={<CompanyDetail />} />
          <Route
            path="/postings/:ref"
            element={<div data-testid="posting-page-stub" />}
          />
        </Routes>
      </MemoryRouter>
    );
    expect(await screen.findByTestId("posting-card")).toBeInTheDocument();
    expect(mockedPostings.fetchPostings).toHaveBeenCalledWith(
      expect.objectContaining({ company: "acme-cloud", sort: "fresh" })
    );
    const apply = screen.getByTestId("posting-apply");
    expect(apply).toHaveAttribute("href", "https://jobs.example/1");
    expect(apply).toHaveAttribute("target", "_blank");
    expect(apply).toHaveAttribute("rel", "noopener noreferrer");
    fireEvent.click(screen.getByTestId("posting-details"));
    expect(await screen.findByTestId("posting-page-stub")).toBeInTheDocument();
  });

  it("a closed company posting renders in the closed state", async () => {
    mocked.fetchCompany.mockResolvedValue(DETAIL);
    mockCompanyPostings([
      { ...POSTING, status: "mapped", expires_at: "2020-01-01T00:00:00Z" } as PostingOut,
    ]);
    render(
      <MemoryRouter initialEntries={["/companies/acme-cloud"]}>
        <Routes>
          <Route path="/companies/:key" element={<CompanyDetail />} />
        </Routes>
      </MemoryRouter>
    );
    const card = await screen.findByTestId("posting-card");
    expect(card).toHaveAttribute("data-state", "closed");
    expect(screen.getByTestId("posting-closed")).toBeInTheDocument();
  });

  it("reports how many companies the page holds, never a corpus count", async () => {
    mocked.fetchCompanies.mockResolvedValue({ items: [COMPANY, PROPOSED], facets: null });
    render(
      <MemoryRouter initialEntries={["/companies"]}>
        <Companies />
      </MemoryRouter>
    );
    await screen.findByTestId("company-card-acme-cloud");
    const count = screen.getByTestId("company-count");
    expect(count).toHaveTextContent("2 shown");
    expect(count).not.toHaveTextContent(/companies/i);
  });

  it("sorts the directory and keeps the sort in the URL", async () => {
    mocked.fetchCompanies.mockResolvedValue({ items: [COMPANY], facets: null });
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={["/companies"]}>
        <Companies />
        <LocationProbe />
      </MemoryRouter>
    );
    await screen.findByTestId("company-card-acme-cloud");
    // the default order is omitted (the endpoint's own default)
    const calls = mocked.fetchCompanies.mock.calls;
    expect(calls[calls.length - 1]?.[0]?.sort).toBeUndefined();

    await user.click(screen.getByRole("combobox", { name: "Sort" }));
    await user.click(await screen.findByRole("option", { name: "Recently hiring" }));
    await waitFor(() =>
      expect(screen.getByTestId("location-search").textContent).toContain("sort=recent")
    );
    await waitFor(() =>
      expect(mocked.fetchCompanies).toHaveBeenLastCalledWith(
        expect.objectContaining({ sort: "recent" })
      )
    );
  });

  it("restores the directory sort from the URL", async () => {
    mocked.fetchCompanies.mockResolvedValue({ items: [COMPANY], facets: null });
    render(
      <MemoryRouter initialEntries={["/companies?sort=name"]}>
        <Companies />
      </MemoryRouter>
    );
    await screen.findByTestId("company-card-acme-cloud");
    await waitFor(() =>
      expect(mocked.fetchCompanies).toHaveBeenLastCalledWith(
        expect.objectContaining({ sort: "name" })
      )
    );
  });

  it("keeps the directory filters in the URL", async () => {
    mocked.fetchCompanies.mockResolvedValue({ items: [COMPANY], facets: null });
    render(
      <MemoryRouter initialEntries={["/companies"]}>
        <Companies />
        <LocationProbe />
      </MemoryRouter>
    );
    await screen.findByTestId("company-card-acme-cloud");
    const aside = screen.getByTestId("company-filters");
    expect(aside).toHaveClass("ca-stats-rail");
    expect(aside).toHaveAttribute("data-layout", "rail");
    expect(aside.querySelector('[data-as="filter-rail-body"]')).not.toBeNull();

    fireEvent.change(screen.getByTestId("company-search"), { target: { value: "acme" } });
    await waitFor(() =>
      expect(screen.getByTestId("location-search").textContent).toContain("q=acme")
    );
    fireEvent.change(screen.getByTestId("company-filter-location"), {
      target: { value: "Athens" },
    });
    await waitFor(() =>
      expect(screen.getByTestId("location-search").textContent).toContain("location=Athens")
    );
    fireEvent.change(screen.getByTestId("company-filter-min-open"), {
      target: { value: "5" },
    });
    await waitFor(() =>
      expect(screen.getByTestId("location-search").textContent).toContain("min_open=5")
    );
    fireEvent.click(screen.getByTestId("company-filter-new"));
    await waitFor(() =>
      expect(screen.getByTestId("location-search").textContent).toContain("status=new")
    );

    fireEvent.click(screen.getByRole("button", { name: /Clear all/ }));
    await waitFor(() => expect(screen.getByTestId("location-search").textContent).toBe(""));
  });

  it("collapses the rail into a toolbar and filter sheet on a narrow page", async () => {
    mocked.fetchCompanies.mockResolvedValue({ items: [COMPANY], facets: null });
    render(
      <MemoryRouter initialEntries={["/companies?location=Athens"]}>
        <Companies band="compact" />
      </MemoryRouter>
    );
    await screen.findByTestId("company-card-acme-cloud");
    expect(screen.getByTestId("company-filters")).toHaveAttribute("data-layout", "compact");
    expect(screen.getByTestId("company-search")).toBeInTheDocument();
    expect(screen.queryByTestId("company-filter-location")).not.toBeInTheDocument();
    expect(screen.getByTestId("company-chip-location")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Filters (1)" }));
    expect(await screen.findByRole("dialog", { name: "Filter by active hiring" })).toBeInTheDocument();
    expect(screen.getByTestId("company-filter-location")).toHaveValue("Athens");
  });

  it("does not invent a result count in the sheet footer", async () => {
    mocked.fetchCompanies.mockResolvedValue({ items: [COMPANY, PROPOSED], facets: null });
    render(
      <MemoryRouter>
        <Companies band="compact" />
      </MemoryRouter>
    );
    await screen.findByTestId("company-card-acme-cloud");
    fireEvent.click(screen.getByRole("button", { name: "Filters" }));
    const sheet = await screen.findByRole("dialog", { name: "Filter by active hiring" });
    expect(within(sheet).getByRole("button", { name: "Done" })).toBeInTheDocument();
    expect(screen.getByTestId("company-filters")).not.toHaveTextContent("Show");
  });

  it("withholds facet counts while a refetch is in flight, and after it fails", async () => {
    mocked.fetchCompanies.mockResolvedValueOnce({
      items: [COMPANY],
      facets: {
        work_mode: {},
        seniority: {},
        employment: {},
        industries: { fintech: 2 },
        truncated: false,
      },
    });
    render(
      <MemoryRouter>
        <Companies />
      </MemoryRouter>
    );

    const readyChip = await screen.findByTestId("company-industries-fintech");
    expect(readyChip).toHaveAccessibleName("fintech, 2");

    let reject: ((reason?: unknown) => void) | undefined;
    mocked.fetchCompanies.mockImplementationOnce(
      () =>
        new Promise((_resolve, rejectRequest) => {
          reject = rejectRequest;
        })
    );
    fireEvent.click(readyChip);

    await waitFor(() =>
      expect(screen.getByTestId("company-industries-facet")).toHaveAttribute(
        "aria-busy",
        "true"
      )
    );
    expect(screen.getByTestId("company-industries-fintech")).toHaveAccessibleName("fintech");

    // The chip goes busy as soon as the filter changes; the debounced request
    // is the one that must reject.
    await waitFor(() => expect(mocked.fetchCompanies).toHaveBeenCalledTimes(2));
    reject?.(new Error("boom"));

    await waitFor(() =>
      expect(screen.getByTestId("company-industries-facet")).not.toHaveAttribute("aria-busy")
    );
    expect(screen.getByTestId("company-industries-fintech")).toHaveAccessibleName("fintech");
  });

  it("cycles an industry chip through include, exclude and clear", async () => {
    mocked.fetchCompanies.mockResolvedValue({
      items: [COMPANY],
      facets: {
        work_mode: {},
        seniority: {},
        employment: {},
        industries: { fintech: 2 },
        truncated: false,
      },
    });
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={["/companies"]}>
        <Companies />
        <LocationProbe />
      </MemoryRouter>
    );
    await screen.findByTestId("company-card-acme-cloud");
    fireEvent.click(screen.getByText("Industries"));

    await user.click(screen.getByTestId("company-industries-fintech"));
    await waitFor(() =>
      expect(screen.getByTestId("location-search").textContent).toContain("industry=fintech")
    );
    await waitFor(() =>
      expect(mocked.fetchCompanies).toHaveBeenLastCalledWith(
        expect.objectContaining({ industry: ["fintech"] })
      )
    );

    await user.click(screen.getByTestId("company-industries-fintech"));
    await waitFor(() => {
      const search = screen.getByTestId("location-search").textContent ?? "";
      expect(search).toContain("industry_exclude=fintech");
      expect(search).not.toContain("industry=fintech");
    });
    await waitFor(() =>
      expect(mocked.fetchCompanies).toHaveBeenLastCalledWith(
        expect.objectContaining({ industry_exclude: ["fintech"] })
      )
    );

    await user.click(screen.getByTestId("company-industries-fintech"));
    await waitFor(() => {
      const search = screen.getByTestId("location-search").textContent ?? "";
      expect(search).not.toContain("industry");
    });
  });

  it("replays a pre-plan URL: csv axes and their exclude variants", async () => {
    mocked.fetchCompanies.mockResolvedValue({ items: [COMPANY], facets: null });
    render(
      <MemoryRouter
        initialEntries={[
          "/companies?work_mode=remote,hybrid&work_mode_exclude=onsite&industry=fintech&industry_exclude=health&min_open=5",
        ]}
      >
        <Companies />
      </MemoryRouter>
    );
    await screen.findByTestId("company-card-acme-cloud");

    await waitFor(() =>
      expect(mocked.fetchCompanies).toHaveBeenLastCalledWith(
        expect.objectContaining({
          work_mode: ["remote", "hybrid"],
          work_mode_exclude: ["onsite"],
          industry: ["fintech"],
          industry_exclude: ["health"],
          min_open: 5,
        })
      )
    );

    expect(screen.getByTestId("company-work_mode-remote")).toHaveAttribute(
      "aria-checked",
      "true"
    );
    expect(screen.getByTestId("company-work_mode-onsite")).toHaveAccessibleName(
      /\(excluded\)$/
    );
    expect(screen.getByTestId("company-industries-fintech")).toHaveAttribute(
      "aria-checked",
      "true"
    );
    // facets: null — no chip may invent a number
    expect(screen.getByTestId("company-work_mode-remote").querySelector("bdi")).toBeNull();
    expect(
      screen.getByTestId("company-industries-fintech").querySelector("bdi")
    ).toBeNull();
  });

  it("restores directory filters from the URL", async () => {
    mocked.fetchCompanies.mockResolvedValue({
      items: [COMPANY, PROPOSED],
      facets: null,
    });
    render(
      <MemoryRouter
        initialEntries={["/companies?q=acme&location=Athens&min_open=5&work_mode=remote&status=new"]}
      >
        <Companies />
      </MemoryRouter>
    );
    await screen.findByTestId("company-card-newborn-works");
    expect(screen.queryByTestId("company-card-acme-cloud")).not.toBeInTheDocument();
    await waitFor(() =>
      expect(mocked.fetchCompanies).toHaveBeenLastCalledWith(
        expect.objectContaining({
          q: "acme",
          location: "Athens",
          min_open: 5,
          work_mode: ["remote"],
        })
      )
    );
    expect(screen.getByTestId("company-filter-new")).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByTestId("company-search")).toHaveValue("acme");
  });

  it("explains missing counts but keeps a selected value removable when facets are null", async () => {
    mocked.fetchCompanies.mockResolvedValue({ items: [COMPANY], facets: null });
    render(
      <MemoryRouter initialEntries={["/companies?work_mode=remote"]}>
        <Companies />
        <LocationProbe />
      </MemoryRouter>
    );
    await screen.findByTestId("company-card-acme-cloud");

    // one honest line per facet section, shown even while collapsed
    expect(screen.getAllByTestId("company-facets-unavailable")).toHaveLength(4);
    expect(screen.getAllByTestId("company-facets-unavailable")[0]).toHaveTextContent(
      "Counts aren't available for this many companies. Filters still apply."
    );

    const chip = screen.getByTestId("company-work_mode-remote");
    expect(chip).toHaveAttribute("aria-checked", "true");
    expect(chip).not.toBeDisabled();
    expect(chip.querySelector("bdi")).toBeNull();

    // the removal lives in the shared pill row, one click, one value
    fireEvent.click(screen.getByTestId("company-chip-work_mode-remote"));
    await waitFor(() =>
      expect(screen.getByTestId("location-search").textContent).not.toContain("work_mode")
    );
  });

  it("keeps a selected value the facet payload omits", async () => {
    mocked.fetchCompanies.mockResolvedValue({
      items: [COMPANY],
      facets: {
        work_mode: { onsite: 1 },
        seniority: {},
        employment: {},
        industries: {},
        locations: {},
        truncated: false,
      },
    });
    render(
      <MemoryRouter initialEntries={["/companies?work_mode=remote"]}>
        <Companies />
        <LocationProbe />
      </MemoryRouter>
    );
    await screen.findByTestId("company-card-acme-cloud");

    const chip = screen.getByTestId("company-work_mode-remote");
    expect(chip).toHaveAttribute("aria-checked", "true");
    expect(chip).not.toBeDisabled();
    // the omitted value carries NO number; the payload's value carries its own
    expect(chip.querySelector("bdi")).toBeNull();
    expect(screen.getByTestId("company-work_mode-onsite")).toHaveAccessibleName(/, 1$/);

    fireEvent.click(screen.getByTestId("company-chip-work_mode-remote"));
    await waitFor(() =>
      expect(screen.getByTestId("location-search").textContent).not.toContain("work_mode")
    );
  });

  it("says the facet list is cut when the payload is truncated", async () => {
    mocked.fetchCompanies.mockResolvedValue({
      items: [COMPANY],
      facets: {
        work_mode: {},
        seniority: {},
        employment: {},
        industries: { fintech: 2, health: 1 },
        locations: {},
        truncated: true,
      },
    });
    render(
      <MemoryRouter>
        <Companies />
      </MemoryRouter>
    );
    await screen.findByTestId("company-card-acme-cloud");
    expect(screen.getByTestId("company-facets-truncated")).toHaveTextContent(
      "Showing the most common 2."
    );
  });

  it("drops stale facet counts and never shows Show N after a failed refetch", async () => {
    mocked.fetchCompanies.mockResolvedValue({
      items: [COMPANY],
      facets: {
        work_mode: { remote: 3 },
        seniority: {},
        employment: {},
        industries: {},
        locations: {},
        truncated: false,
      },
    });
    render(
      <MemoryRouter initialEntries={["/companies?work_mode=remote"]}>
        <Companies band="compact" />
      </MemoryRouter>
    );
    await screen.findByTestId("company-card-acme-cloud");
    fireEvent.click(screen.getByRole("button", { name: "Filters (1)" }));
    expect(
      await screen.findByRole("dialog", { name: "Filter by active hiring" })
    ).toBeInTheDocument();
    expect(screen.getByTestId("company-work_mode-remote")).toHaveAccessibleName(/, 3$/);

    mocked.fetchCompanies.mockRejectedValue(new Error("network down"));
    fireEvent.change(screen.getByTestId("company-search"), {
      target: { value: "acme" },
    });

    expect(await screen.findByText("Could not load companies.")).toBeInTheDocument();
    // the previous list is kept as stale context
    expect(screen.getByTestId("company-card-acme-cloud")).toBeInTheDocument();
    expect(screen.queryByText(/Show \d+ jobs/)).not.toBeInTheDocument();
    const chip = screen.getByTestId("company-work_mode-remote");
    expect(chip).toHaveTextContent("remote");
    expect(chip).not.toBeDisabled();
    expect(chip.querySelector("bdi")).toBeNull();
    expect(screen.getAllByTestId("company-facets-unavailable")).toHaveLength(4);

    const sheet = screen.getByRole("dialog", { name: "Filter by active hiring" });
    expect(within(sheet).getByRole("button", { name: "Done" })).toBeInTheDocument();
    expect(within(sheet).queryByRole("button", { name: /Show \d+ jobs?/ })).not.toBeInTheDocument();
  });
});

function LocationProbe() {
  const location = useLocation();
  return <span data-testid="location-search">{location.search}</span>;
}
