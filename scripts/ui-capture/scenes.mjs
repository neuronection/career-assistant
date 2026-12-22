/**
 * UI capture scene catalog for Career Assistant (repo-owned; the
 * family-standard sync script never overwrites this file).
 *
 * Captures run against a demo instance (synthetic personas, mock AI —
 * see docs/dev/visual-tour.md for the boot recipe). waitForSelectors use
 * the app's data-testid anchors.
 *
 * Chat scenes drive the mock provider's demo scripts / ops path on
 * purpose: prompts are chosen so answers carry rendered items — job
 * reference chips and HITL proposal cards, not just prose.
 *
 * Visibility: the four beta surfaces (postings, Autopilot, Interviews,
 * Growth) are shot because the feature registry says `beta` — a scene
 * that targets a `hidden` feature throws at import time, so the tour and
 * the app's navigation cannot disagree.
 */
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const registry = JSON.parse(
  readFileSync(join(here, "../../frontend/src/config/features.json"), "utf8")
);

function featureState(path) {
  const clean = String(path).split("?")[0];
  const match = registry.features
    .filter((f) => clean === f.key || clean.startsWith(`${f.key}/`))
    .sort((a, b) => b.key.length - a.key.length)[0];
  return match ? match.state : "on";
}
export const groups = [
  "Authentication",
  "Overview",
  "Career exploration",
  "Working life",
  "Your profile",
  "AI assistant",
  "Settings",
];

export const scenes = [
  {
    name: "login",
    group: "Authentication",
    caption: "Sign-in screen — cookie-session auth with CSRF double-submit.",
    narration: "Sign in — your career workspace remembers everything you feed it.",
    path: "/",
    auth: false,
    fullPage: false,
    viewports: ["desktop"],
    waitForSelector: "form",
  },
  {
    name: "dashboard",
    group: "Overview",
    caption: "Dashboard — career state at a glance with the assistant launcher.",
    narration: "The dashboard shows your top matches, fresh postings and applications — with the assistant always one click away.",
    path: "/",
    viewports: ["desktop"],
    waitForSelector: "[data-testid='dashboard']",
  },
  {
    name: "onboarding",
    group: "Overview",
    caption: "Onboarding wizard — guided or express start paths.",
    narration: "Onboarding gets you to a useful profile in minutes — guided, or express if you already have a CV.",
    path: "/onboarding",
    viewports: ["desktop"],
    waitForSelector: "[data-testid='onboarding']",
  },
  {
    name: "catalog",
    group: "Career exploration",
    caption: "Job family catalog — the taxonomy tree with AI generation.",
    narration: "The catalog maps the world of jobs into families and skills — extendable with AI.",
    path: "/catalog",
    viewports: ["desktop"],
    waitForSelector: "[data-testid='catalog']",
  },
  {
    name: "rankings",
    group: "Career exploration",
    caption: "Matched rankings — fit scores with the compare tray.",
    narration: "Rankings score every role against your profile — compare the shortlist side by side.",
    path: "/rankings",
    viewports: ["desktop"],
    waitForSelector: "[data-testid='rankings']",
  },
  {
    name: "job-detail",
    group: "Career exploration",
    caption: "Job insights — fit score, AI explanations, skill gaps and university paths for Data Scientist.",
    narration: "Open a role and the insights panel explains the fit — strengths, gaps, prerequisites and the paths that close them.",
    path: "/jobs/data-scientist",
    interactions: [
      { action: "waitFor", selector: "[data-testid='job-score-card']", timeout: 15000 },
      { action: "wait", ms: 2000 },
    ],
    viewports: ["desktop"],
    waitForSelector: "[data-testid='job-detail']",
  },
  {
    name: "postings",
    group: "Career exploration",
    caption: "Search live postings from connected sources — filters over the hiring those companies prove.",
    narration: "Live postings arrive from connected boards, deduplicated and linked to catalog roles — searchable and filterable.",
    path: "/postings",
    viewports: ["desktop"],
    waitForSelector: "[data-testid='explore']",
  },
  {
    name: "posting-detail",
    group: "Career exploration",
    caption: "Posting detail — extracted skills, provenance and fit for a seeded demo posting.",
    narration: "Every posting is parsed: extracted skills, provenance and how it fits you.",
    path: "/postings/DE000001",
    viewports: ["desktop"],
    waitForSelector: "[data-testid='posting-detail']",
  },
  {
    name: "universities",
    group: "Career exploration",
    caption: "Universities and pathways — funding, deadlines and degree-to-job routes.",
    narration: "And when a role needs study first — universities, deadlines and funding, mapped to the job.",
    path: "/catalog/universities",
    viewports: ["desktop"],
    waitForSelector: "[data-testid='universities']",
  },
  {
    name: "companies",
    group: "Career exploration",
    caption: "Companies hiring now — reviewed facts, sourced financials, every open posting.",
    narration: "Research the employer before the application: facts, money with sources, and everything they are hiring for.",
    path: "/companies",
    viewports: ["desktop"],
    waitForSelector: "[data-testid='companies']",
  },
  {
    name: "market-stats",
    group: "Career exploration",
    caption: "Market intelligence — demand, skills and pay across the whole market.",
    narration: "Read the market like a dashboard: demand over time, the skills employers ask for, pay bands and who is hiring — all under one filter bar.",
    path: "/postings/stats",
    interactions: [{ action: "wait", ms: 4000 }],
    viewports: ["desktop"],
    waitForSelector: "[data-testid='market-stats']",
  },
  {
    name: "contacts",
    group: "Applications",
    caption: "Outreach contacts — people around applications with a flat interaction log.",
    narration: "Keep the humans around each application in one place, with a reviewable draft when you need to reach out.",
    path: "/contacts",
    fullPage: false,
    viewports: ["desktop"],
    waitForSelector: "[data-testid=contacts-page]",
  },
  {
    name: "autopilot",
    group: "Working life",
    caption: "Career Autopilot — goal-driven agent searches with budgets.",
    narration: "Career Autopilot runs goal-driven searches in the background — with budgets and explainable shortlists.",
    path: "/autopilot",
    viewports: ["desktop"],
    waitForSelector: "[data-testid='autopilot-page']",
  },
  {
    name: "interviews",
    group: "Working life",
    caption: "Interview prep — posting-grounded mock interviews.",
    narration: "Interview prep runs mock interviews grounded in the actual posting.",
    path: "/interviews",
    viewports: ["desktop"],
    waitForSelector: "[data-testid='interviews-page']",
  },
  {
    name: "growth",
    group: "Working life",
    caption: "Growth toolkit — roadmaps, radar and check-ins.",
    narration: "The growth toolkit keeps the long game visible — roadmaps, near-miss radar and check-ins.",
    path: "/growth",
    viewports: ["desktop"],
    waitForSelector: "[data-testid='growth']",
  },
  {
    name: "career-paths",
    group: "Working life",
    caption: "Career paths — every route to a target job as graph, tree or list.",
    narration: "The career-path explorer shows every route to your target jobs — mark what interests you and dismiss the rest.",
    path: "/paths",
    viewports: ["desktop"],
    waitForSelector: "[data-testid='paths-page']",
  },
  {
    name: "profile-experience",
    group: "Your profile",
    caption: "Experience timeline — quantified achievements from the seeded demo persona.",
    narration: "Your profile holds structured experience — quantified achievements the matching engine can actually read.",
    path: "/profile/experience",
    viewports: ["desktop"],
    waitForSelector: "[data-testid='experience-page']",
  },
  {
    name: "cv-studio",
    group: "Working life",
    caption: "CV Studio — three routes to a CV, versions and exports, with rendered page thumbnails.",
    narration: "CV Studio builds your CV three ways — from your profile, from an import, or with AI variants.",
    path: "/cv",
    interactions: [
      { action: "waitFor", selector: "[data-testid='cv-card-thumbnail'][data-thumbnail-state='ready']", timeout: 30000 },
      { action: "wait", ms: 500 },
    ],
    viewports: ["desktop"],
    waitForSelector: "[data-testid='cv-studio']",
  },
  {
    name: "cv-builder",
    group: "Working life",
    caption: "CV builder — live preview of a modern sidebar CV (profile, skills and languages in the sidepanel) with version history.",
    narration: "The builder shows the live page as you edit — modern sidebar template, version history, one-click export.",
    path: "/cv/{cvId}",
    interactions: [
      { action: "waitFor", selector: "[data-testid='builder-inspector']", timeout: 15000 },
      { action: "wait", ms: 5000 },
    ],
    viewports: ["desktop"],
    waitForSelector: "[data-testid='cv-builder']",
  },
  // Plan 230 U6: the editing surfaces. Two entries because the pane
  // switcher only exists below the workspace's 48rem container breakpoint —
  // `--strict` captures must not click a hidden control.
  {
    name: "cv-builder-edit",
    group: "Working life",
    caption: "CV editing — one item drawer for every field, the Skills manager beside the page.",
    narration: "Edit any item in one drawer — text, dates and bullets for this CV — and include, uncheck or reorder every skill in one list.",
    path: "/cv/{cvId}",
    beats: [
      {
        id: "drawer",
        caption: "The item drawer — title, org, dates, description and bullets, each field marked Profile or This CV only.",
        waitForSelector: "[data-testid='item-drawer']",
        still: true,
        actions: [
          { action: "waitFor", selector: "[data-testid='builder-inspector']", timeout: 20000 },
          { action: "click", selector: "[data-testid^='section-item-'][data-testid*='-edit-']" },
          { action: "waitFor", selector: "[data-testid='item-drawer-input-title']", timeout: 20000 },
          { action: "wait", ms: 800 },
        ],
        holdMs: 2500,
      },
      {
        id: "skills",
        caption: "The Skills manager — every profile skill with include, uncheck and order in one list.",
        actions: [
          { action: "click", selector: "[data-testid='item-drawer-cancel']" },
          { action: "wait", ms: 400 },
          { action: "click", selector: "[data-testid^='skills-handle-']" },
          { action: "wait", ms: 800 },
        ],
      },
      {
        id: "design",
        caption: "The Design tab — the compact template trigger with its rendered page thumbnail.",
        actions: [
          { action: "click", selector: "[data-as='segmented-tabs'] button[role='tab']:last-of-type" },
          { action: "waitFor", selector: "[data-testid='template-picker']", timeout: 20000 },
          { action: "wait", ms: 1200 },
        ],
      },
    ],
    viewports: ["desktop"],
    waitForSelector: "[data-testid='cv-builder']",
  },
  {
    name: "cv-builder-edit-narrow",
    group: "Working life",
    caption: "CV editing at 640×480 and on a phone — the same drawer and Skills manager in the inspector pane.",
    narration: "On a small screen the drawer takes the whole screen — same one editor, same skills list.",
    path: "/cv/{cvId}",
    beats: [
      {
        id: "skills",
        caption: "The Sections outline at a narrow width — Add section and the suggested profile sections.",
        actions: [
          { action: "waitFor", selector: "[data-testid='pane-switcher']", timeout: 20000 },
          { action: "click", selector: "[data-testid='pane-inspector']" },
          { action: "waitFor", selector: "[data-testid='skills-manager']", timeout: 20000 },
          { action: "wait", ms: 800 },
        ],
        holdMs: 2500,
      },
      {
        id: "items",
        caption: "Section item rows — edit, order and remove in one right-aligned cluster that wraps at phone width.",
        actions: [
          { action: "click", selector: "[data-testid^='section-item-'][data-testid*='-handle-']" },
          { action: "wait", ms: 600 },
        ],
      },
      {
        id: "drawer",
        caption: "The item drawer at a narrow width — the one content editor, full screen on a phone.",
        waitForSelector: "[data-testid='item-drawer']",
        still: true,
        actions: [
          { action: "click", selector: "[data-testid^='section-item-'][data-testid*='-edit-']" },
          { action: "waitFor", selector: "[data-testid='item-drawer-input-title']", timeout: 20000 },
          { action: "wait", ms: 800 },
        ],
      },
      {
        id: "design",
        caption: "The Design tab at a narrow width — the compact template trigger with its page thumbnail.",
        actions: [
          { action: "click", selector: "[data-testid='item-drawer-cancel']" },
          { action: "wait", ms: 400 },
          { action: "click", selector: "[data-as='segmented-tabs'] button[role='tab']:last-of-type" },
          { action: "waitFor", selector: "[data-testid='template-picker']", timeout: 20000 },
          { action: "wait", ms: 1200 },
        ],
      },
    ],
    viewports: ["compact", "mobile"],
    waitForSelector: "[data-testid='cv-builder']",
  },
  {
    name: "chat",
    group: "AI assistant",
    caption: "Assistant chat — role-fit answer with job reference chips (mock AI on the demo instance).",
    narration: "Ask which roles fit you — the answer is grounded in your profile and links straight to the roles.",
    path: "/chat",
    interactions: [
      { action: "fill", selector: "[data-as='chat-composer'] textarea", value: "Which roles fit my profile best?" },
      { action: "press", key: "Enter" },
      { action: "wait", ms: 3000 },
    ],
    viewports: ["desktop"],
    waitForSelector: "[data-as='chat-composer'] textarea",
  },
  {
    name: "chat-proposals",
    group: "AI assistant",
    caption: "HITL proposals — the assistant drafts profile edits as review cards with before/after previews.",
    narration: "Ask for an edit and nothing happens silently — the change arrives as a review card you approve or reject.",
    path: "/chat",
    interactions: [
      { action: "fill", selector: "[data-as='chat-composer'] textarea", value: "Expand my first experience description with the stock-count automation result" },
      { action: "press", key: "Enter" },
      { action: "wait", ms: 5000 },
    ],
    viewports: ["desktop"],
    waitForSelector: "[data-testid^='hitl-card-']",
  },
  {
    name: "personas",
    group: "AI assistant",
    caption: "Persona picker — grouped Yours / Organization / Built-in rows with scope, default and current badges.",
    narration: "The persona changes how the assistant replies here — and only uses the tools you already have.",
    path: "/chat",
    beats: [
      {
        id: "picker",
        caption: "The grouped persona picker with search, scope badges and the active row.",
        waitForSelector: "[data-as='persona-picker']",
        still: true,
        actions: [
          { action: "waitFor", selector: "[data-as='chat-composer'] textarea", timeout: 20000 },
          { action: "click", selector: "[data-as='persona-trigger']" },
          { action: "waitFor", selector: "[data-as='persona-picker']", timeout: 20000 },
          { action: "wait", ms: 800 },
        ],
        holdMs: 2500,
      },
      {
        id: "search",
        caption: "Search narrows the same grouped list; no match names the query and offers Clear.",
        actions: [
          { action: "click", selector: "[data-as='persona-search-toggle']" },
          { action: "waitFor", selector: "[data-as='search-input'] input", timeout: 10000 },
          { action: "fill", selector: "[data-as='search-input'] input", value: "coach" },
          { action: "wait", ms: 600 },
        ],
      },
    ],
    viewports: ["desktop", "rail"],
    waitForSelector: "[data-as='chat-composer'] textarea",
  },
  {
    name: "personas-bubble",
    group: "AI assistant",
    caption: "Bubble persona picker — the inline region sits in the transcript so the conversation is never unmounted.",
    narration: "On the bubble the same picker opens inline over the transcript — the reply in progress stays visible.",
    path: "/",
    beats: [
      {
        id: "inline",
        caption: "The inline bubble picker at 320px: readable trigger, capped panel, internal scroll.",
        waitForSelector: "[data-as='persona-picker']",
        still: true,
        actions: [
          { action: "click", selector: "button[aria-label='Open chat assistant']" },
          { action: "waitFor", selector: "[data-as='chat-composer'] textarea", timeout: 20000 },
          { action: "click", selector: "[data-as='persona-trigger']" },
          { action: "waitFor", selector: "[data-as='persona-picker']", timeout: 20000 },
          { action: "wait", ms: 800 },
        ],
        holdMs: 2500,
      },
    ],
    viewports: ["mobile", "rail"],
    waitForSelector: "button[aria-label='Open chat assistant']",
  },
  {
    name: "settings-account",
    group: "Settings",
    caption: "Settings — account pane of the settings shell.",
    narration: "And everything stays yours — settings, export and account controls included.",
    path: "/settings/account",
    viewports: ["desktop"],
    waitForSelector: "[data-testid='account-page']",
  },
  {
    name: "settings-job-radar",
    group: "Settings",
    caption: "Settings — the job radar: configure your search once, preview matches.",
    narration: "Tell it once what you are looking for — locations, work mode, salary floor — and search it everywhere.",
    path: "/radar",
    viewports: ["desktop"],
    waitForSelector: "[data-testid='radar-enabled']",
  },
  // ---- Component captures (plan 48) — element crops for the hub feature rows.
  // `tour: false` keeps them out of the manifest/GIF; `outDir: "components"`
  // writes docs/images/components/<capability-id>.png.
  {
    name: "job-catalog",
    group: "Discovery",
    caption: "The typed relation graph — roles as nodes, relations as typed edges.",
    path: "/catalog",
    interactions: [
      { action: "fill", selector: "input[placeholder*='earch']", value: "data" },
      { action: "wait", ms: 800 },
      { action: "click", selector: "text=Graph" },
      { action: "wait", ms: 2500 },
    ],
    tour: false,
    capture: "element",
    selector: '[data-testid="catalog"]',
    outDir: "components",
    viewports: ["desktop"],
    waitForSelector: '[data-testid="catalog"]',
  },
  {
    name: "cv-studio-panel",
    group: "Working life",
    caption: "A CV card — title, status, dates and the rendered page thumbnail.",
    path: "/cv",
    interactions: [
      { action: "waitFor", selector: "[data-testid='cv-card-thumbnail'][data-thumbnail-state='ready']", timeout: 20000 },
    ],
    tour: false,
    capture: "element",
    selector: ':nth-match([data-capture="cv-studio"], 1)',
    outDir: "components",
    viewports: ["desktop"],
    waitForSelector: '[data-capture="cv-studio"]',
  },
  {
    name: "proposal-card",
    group: "AI assistant",
    caption: "HITL proposal — approve or reject, with a revert row.",
    path: "/chat",
    interactions: [
      { action: "waitFor", selector: "[data-as='chat-composer'] textarea", timeout: 20000 },
      { action: "fill", selector: "[data-as='chat-composer'] textarea", value: "Expand my first experience description with the stock-count automation result" },
      { action: "press", key: "Enter" },
      { action: "waitFor", selector: '[data-capture="proposal-card"]', timeout: 30000 },
      { action: "wait", ms: 800 },
    ],
    tour: false,
    capture: "element",
    selector: '[data-capture="proposal-card"]',
    outDir: "components",
    viewports: ["desktop"],
    waitForSelector: "[data-as='chat-composer'] textarea",
  },
  {
    name: "profile-matching",
    group: "Discovery",
    caption: "Matched rankings — fit score, AI score and your own, side by side.",
    path: "/rankings",
    interactions: [{ action: "wait", ms: 3000 }],
    tour: false,
    capture: "element",
    selector: ':nth-match([data-testid^="ranked-job-"], 1)',
    outDir: "components",
    viewports: ["desktop2x"],
    waitForSelector: '[data-testid^="ranked-job-"]',
  },
];

for (const scene of scenes) {
  if (featureState(scene.path) === "hidden") {
    throw new Error(
      `Scene ${scene.name} targets a hidden feature (${scene.path}) — the demo tour and the feature registry disagree.`
    );
  }
}
