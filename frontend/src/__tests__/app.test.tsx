import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import App from "../App";
import { Provider } from "../ctx";
import Flaky from "../pages/Flaky";
import Overview from "../pages/Overview";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const project = { id: 1, name: "P", description: "", config: {} };

function route(table: Record<string, unknown>) {
  return vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const url = String(input).replace("/api/v1", "");
    const key = Object.keys(table).find((k) => url.startsWith(k));
    if (!key) return json({ error: { code: "http_404", message: "not found" } }, 404);
    return json(table[key]);
  });
}
const wrap = (ui: React.ReactNode) => render(<MemoryRouter><Provider>{ui}</Provider></MemoryRouter>);

afterEach(() => { vi.restoreAllMocks(); sessionStorage.clear(); });

describe("auth flow", () => {
  it("shows login, rejects a bad token, accepts a good one", async () => {
    const f = vi.spyOn(globalThis, "fetch");
    f.mockResolvedValueOnce(json({ error: { code: "http_401", message: "invalid token" } }, 401));
    wrap(<App />);
    const input = screen.getByLabelText("API token");
    await userEvent.type(input, "bad-token-123");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("invalid token");
    f.mockImplementation(async (u) => json(String(u).endsWith("/me") ? { role: "viewer", actor: "viewer:abc" } : String(u).endsWith("/projects") ? [] : []));
    await userEvent.clear(input);
    await userEvent.type(input, "good-token-123");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByText(/No projects yet/)).toBeInTheDocument();
    expect(screen.getByText("viewer")).toBeInTheDocument();
  });
});

describe("pages use real API data", () => {
  beforeEach(() => sessionStorage.setItem("qa-atlas-token", "tok-12345678"));

  it("overview renders computed quality, failures and demo-data label", async () => {
    route({
      "/me": { role: "engineer", actor: "e" }, "/projects/1/applications": [], "/projects/1/overview": {
        quality_score: 72.5, score_parts: { pass_rate: 80, reliability: 70, accessibility: null }, tests_with_results: 8, tests_total: 14, seed_data_present: true,
        execution_history: [{ id: 1, status: "failed", trigger: "seed", counts: { passed: 12, failed: 2 }, total: 14, at: "2026-01-01" }],
        risk_distribution: { critical: 1, high: 0, medium: 0, low: 0 }, reliability_counts: { flaky: 1 },
        critical_failures: [{ test_id: 3, test: "UI: checkout offers Place order", result_id: 9, status: "failed", category: "element_missing", classification: "application_defect", confidence: 0.77 }],
        recent_changes: [], recommended_actions: [{ kind: "review_failure", text: "Review failure: X", ref: "result:9" }],
      }, "/projects": [project],
    });
    wrap(<Overview />);
    expect(await screen.findByText("UI: checkout offers Place order")).toBeInTheDocument();
    expect(screen.getByText(/seeded demo data/)).toBeInTheDocument();
    expect(screen.getByText("0.77")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Review failure: X" })).toHaveAttribute("href", "/investigation/9");
    expect(screen.getByLabelText("quality: 72.5")).toBeInTheDocument();
  });

  it("flaky page explains verdict limits and expands detail", async () => {
    route({
      "/me": { role: "viewer", actor: "v" }, "/projects/1/applications": [], "/projects/1/flaky": {
        min_runs: 5, counts: { flaky: 1 }, items: [{ test_id: 1, test_name: "API: cart endpoint responds", classification: "flaky", reliability: 31.2, fail_rate: 0.58, flip_rate: 0.7, runs: 12, confidence: "medium",
          details: { history: ["passed", "failed"], explanation: "6 alternations", recommendation: "Investigate", flips: 6, recoveries: 0, mixed_result_versions: ["v1.0.0"], limitations: "limits text", slow: { is_slow: false }, timing: { timing_sensitive: false } } }],
      }, "/projects": [project],
    });
    wrap(<Flaky />);
    expect(await screen.findByText("API: cart endpoint responds")).toBeInTheDocument();
    expect(screen.getByText(/One failure never qualifies/)).toBeInTheDocument();
    await userEvent.click(screen.getByText("API: cart endpoint responds"));
    expect(await screen.findByText(/points away from a code regression/)).toBeInTheDocument();
  });

  it("shows an error state with retry when the API fails", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (u) => String(u).includes("/overview") ? json({ error: { code: "internal_error", message: "internal server error", correlation_id: "zz9" } }, 500)
      : json(String(u).endsWith("/me") ? { role: "viewer", actor: "v" } : String(u).endsWith("/projects") ? [project] : []));
    wrap(<Overview />);
    expect(await screen.findByRole("alert")).toHaveTextContent("internal server error");
    await waitFor(() => expect(screen.getByText("Retry")).toBeInTheDocument());
  });
});
