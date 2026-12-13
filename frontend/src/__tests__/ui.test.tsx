import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { MemoryRouter } from "react-router-dom";
import { ApiError, api, setToken } from "../api";
import { ExecutionBars, FactorBars, HistoryStrip, RiskDistribution, ScoreDial } from "../charts";
import { Badge, Confidence, Empty, ErrorBox, Table } from "../ui";

afterEach(() => { vi.restoreAllMocks(); sessionStorage.clear(); });

describe("ui kit", () => {
  it("renders status badges with readable labels", () => {
    render(<Badge value="consistently_failing" />);
    expect(screen.getByText("consistently failing")).toHaveClass("bad");
  });

  it("table shows empty state and supports keyboard row activation", async () => {
    const onRow = vi.fn();
    const { rerender } = render(<Table rowKey={(r: any) => r.id} rows={[]} cols={[{ key: "a", head: "A", cell: (r: any) => r.id }]} empty={<Empty title="Nothing" />} />);
    expect(screen.getByText("Nothing")).toBeInTheDocument();
    rerender(<Table rowKey={(r: any) => r.id} rows={[{ id: "x1" }]} onRow={onRow} cols={[{ key: "a", head: "A", cell: (r: any) => r.id }]} />);
    const row = screen.getByText("x1").closest("tr")!;
    row.focus();
    await userEvent.keyboard("{Enter}");
    expect(onRow).toHaveBeenCalledWith({ id: "x1" });
  });

  it("error box exposes role=alert, correlation id and retry", async () => {
    const retry = vi.fn();
    const e = Object.assign(new Error("boom"), { correlationId: "abc123" });
    render(<ErrorBox error={e} retry={retry} />);
    expect(screen.getByRole("alert")).toHaveTextContent("abc123");
    await userEvent.click(screen.getByText("Retry"));
    expect(retry).toHaveBeenCalled();
  });

  it("confidence explains that it is not a probability", () => {
    render(<Confidence value={0.62} />);
    expect(screen.getByTitle(/not a probability/)).toBeInTheDocument();
  });
});

describe("charts", () => {
  it("history strip has accessible summary", () => {
    render(<HistoryStrip statuses={["passed", "failed", "passed"]} />);
    expect(screen.getByRole("img")).toHaveAttribute("aria-label", "recent results: passed, failed, passed");
  });
  it("dial handles missing data", () => {
    render(<ScoreDial value={null} label="quality" />);
    expect(screen.getByRole("img")).toHaveAttribute("aria-label", "quality: no data");
  });
  it("risk distribution and factor bars render real numbers", () => {
    render(<><RiskDistribution dist={{ critical: 1, high: 2, medium: 0, low: 0 }} />
      <FactorBars factors={[{ factor: "criticality", points: 20, weight: 0.25, value: 0.8, explanation: "declared criticality 5/5" }]} /></>);
    expect(screen.getByText("declared criticality 5/5")).toBeInTheDocument();
    expect(screen.getByRole("img", { name: /1 critical, 2 high/ })).toBeInTheDocument();
  });
  it("execution bars label each execution", () => {
    render(<ExecutionBars items={[{ id: 7, counts: { passed: 3, failed: 1 }, total: 4, trigger: "manual" }]} />);
    expect(screen.getByText("#7")).toBeInTheDocument();
  });
  it("has no automated accessibility violations", async () => {
    const { container } = render(<MemoryRouter><main><h1>t</h1><Badge value="passed" /><HistoryStrip statuses={["passed"]} />
      <Table rowKey={(r: any) => r.id} rows={[{ id: 1 }]} cols={[{ key: "a", head: "A", cell: (r: any) => r.id }]} /></main></MemoryRouter>);
    const res = await axe.run(container, { rules: { "color-contrast": { enabled: false } } });
    expect(res.violations.map((v) => v.id)).toEqual([]);
  });
});

describe("api client", () => {
  it("sends the bearer token and parses the error envelope", async () => {
    setToken("tok-12345678");
    const f = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ error: { code: "validation_error", message: "bad", correlation_id: "cid1", details: [{ field: "name", message: "required" }] } }), { status: 422 }));
    await expect(api("/projects", { method: "POST", body: { a: 1 } })).rejects.toMatchObject({ status: 422, code: "validation_error", correlationId: "cid1", message: expect.stringContaining("name required") });
    const init = f.mock.calls[0][1] as RequestInit;
    expect((init.headers as Record<string, string>).authorization).toBe("Bearer tok-12345678");
    expect(init.method).toBe("POST");
  });
  it("returns json on success and tolerates non-json errors", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(new Response(JSON.stringify({ ok: 1 }), { status: 200 })).mockResolvedValueOnce(new Response("<html>", { status: 502, statusText: "Bad Gateway" }));
    expect(await api("/x")).toEqual({ ok: 1 });
    const err = await api("/y").catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(502);
  });
});
