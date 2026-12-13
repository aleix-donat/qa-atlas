import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { useState } from "react";
import { NAV } from "../App";
import { MemoryRouter } from "react-router-dom";
import { CommandPalette } from "../shell";
import { Dialog, Drawer, Segmented, Table, Tabs, ToastProvider, useConfirm, useToast } from "../ui";

function Harness() {
  const [seg, setSeg] = useState("a");
  const [tab, setTab] = useState("one");
  const [drawer, setDrawer] = useState(false);
  const [confirmed, setConfirmed] = useState("none");
  const { ask, node } = useConfirm();
  const toast = useToast();
  return (
    <div>
      <Segmented label="Mode" value={seg} onChange={setSeg} options={[["a", "Alpha"], ["b", "Beta"]]} />
      <Tabs value={tab} onChange={setTab} tabs={[["one", "One"], ["two", "Two"], ["three", "Three"]]} />
      <p data-testid="state">{seg}/{tab}/{confirmed}</p>
      <button onClick={() => setDrawer(true)}>open drawer</button>
      <button onClick={async () => setConfirmed((await ask({ title: "Delete it?", body: "Cannot be undone", confirm: "Yes, delete", danger: true })) ? "yes" : "no")}>ask</button>
      <button onClick={() => toast.push("Saved it")}>toast</button>
      <Drawer open={drawer} title="Detail" label="Test" onClose={() => setDrawer(false)}><button>inside</button></Drawer>
      {node}
    </div>
  );
}
const setup = () => render(<ToastProvider><Harness /></ToastProvider>);

describe("design system components", () => {
  it("segmented control exposes pressed state and changes value", async () => {
    setup();
    expect(screen.getByRole("button", { name: "Alpha" })).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(screen.getByRole("button", { name: "Beta" }));
    expect(screen.getByRole("button", { name: "Beta" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByTestId("state")).toHaveTextContent("b/one");
  });

  it("tabs follow arrow, Home and End keys", async () => {
    setup();
    screen.getByRole("tab", { name: "One" }).focus();
    await userEvent.keyboard("{ArrowRight}");
    expect(screen.getByTestId("state")).toHaveTextContent("a/two");
    await userEvent.keyboard("{End}");
    expect(screen.getByTestId("state")).toHaveTextContent("a/three");
    await userEvent.keyboard("{Home}");
    expect(screen.getByTestId("state")).toHaveTextContent("a/one");
  });

  it("confirm dialog resolves false on Escape and true on confirm", async () => {
    setup();
    await userEvent.click(screen.getByRole("button", { name: "ask" }));
    expect(screen.getByRole("dialog", { name: "Delete it?" })).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(screen.getByTestId("state")).toHaveTextContent("/no"));
    await userEvent.click(screen.getByRole("button", { name: "ask" }));
    await userEvent.click(screen.getByRole("button", { name: "Yes, delete" }));
    await waitFor(() => expect(screen.getByTestId("state")).toHaveTextContent("/yes"));
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("drawer is a labelled dialog, closes on Escape and restores focus", async () => {
    setup();
    const opener = screen.getByRole("button", { name: "open drawer" });
    await userEvent.click(opener);
    expect(screen.getByRole("dialog", { name: "Detail" })).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).toBeNull();
    await waitFor(() => expect(opener).toHaveFocus());
  });

  it("toast announces politely", async () => {
    setup();
    await userEvent.click(screen.getByRole("button", { name: "toast" }));
    expect(await screen.findByText("Saved it")).toBeInTheDocument();
  });

  it("dialog and toast surfaces have no automated accessibility violations", async () => {
    const { container } = render(
      <ToastProvider>
        <Dialog open title="Confirm" onClose={() => {}} actions={<button>OK</button>}>Body text</Dialog>
      </ToastProvider>,
    );
    const r = await axe.run(document.body, { rules: { "color-contrast": { enabled: false }, region: { enabled: false } } });
    expect(r.violations.map((v) => v.id)).toEqual([]);
    expect(container).toBeTruthy();
  });
});

describe("navigation model", () => {
  it("groups every entry under the six workflow groups with unique routes", () => {
    const groups = NAV.map((g: any) => g.group);
    expect(groups).toEqual(["Workspace", "Quality Intelligence", "Testing", "Investigation", "Quality Assurance", "Administration"]);
    const targets = NAV.flatMap((g: any) => g.items.map((i: any) => i.to));
    expect(new Set(targets).size).toBe(targets.length);
  });
  it("marks only the audit log as admin-only", () => {
    const admin = NAV.flatMap((g: any) => g.items).filter((i: any) => i.admin).map((i: any) => i.label);
    expect(admin).toEqual(["Audit Log"]);
  });
});

describe("instrument shell components", () => {
  it("command palette filters, moves with arrows and runs the selected command", async () => {
    const run = vi.fn(), other = vi.fn(), close = vi.fn();
    render(<MemoryRouter><CommandPalette open onClose={close} commands={[
      { id: "a", group: "Testing", label: "Test Suites", run: other }, { id: "b", group: "Investigation", label: "Flaky Tests", run },
    ]} /></MemoryRouter>);
    await userEvent.type(screen.getByRole("combobox", { name: "Command" }), "test");
    expect(screen.getAllByRole("option")).toHaveLength(2);
    await userEvent.keyboard("{ArrowDown}{Enter}");
    expect(run).toHaveBeenCalled();
    expect(close).toHaveBeenCalled();
  });

  it("palette offers numeric jumps to executions and results", async () => {
    render(<MemoryRouter><CommandPalette open onClose={() => {}} commands={[]} /></MemoryRouter>);
    await userEvent.type(screen.getByRole("combobox", { name: "Command" }), "#42");
    expect(screen.getByText("Open execution #42")).toBeInTheDocument();
    expect(screen.getByText(/failure analysis for result #42/)).toBeInTheDocument();
  });

  it("table sorts a column on header click and exposes aria-sort", async () => {
    const rows = [{ id: "b", n: 2 }, { id: "a", n: 9 }, { id: "c", n: 5 }];
    render(<Table rowKey={(r: any) => r.id} rows={rows} cols={[{ key: "id", head: "Id", cell: (r: any) => r.id, sort: (r: any) => r.id }, { key: "n", head: "N", cell: (r: any) => r.n, sort: (r: any) => r.n }]} />);
    await userEvent.click(screen.getByRole("button", { name: /^N/ }));
    expect(screen.getByRole("columnheader", { name: /N/ })).toHaveAttribute("aria-sort", "ascending");
    expect(screen.getAllByRole("row").slice(1).map((r) => r.textContent)).toEqual(["b2", "c5", "a9"]);
    await userEvent.click(screen.getByRole("button", { name: /^N/ }));
    expect(screen.getAllByRole("row")[1].textContent).toBe("a9");
  });

  it("table arrow keys move the selection when follow is set", async () => {
    const pick = vi.fn();
    render(<Table follow onRow={pick} rowKey={(r: any) => r.id} rows={[{ id: "x" }, { id: "y" }]} cols={[{ key: "id", head: "Id", cell: (r: any) => r.id }]} />);
    screen.getByText("x").closest("tr")!.focus();
    await userEvent.keyboard("{ArrowDown}");
    expect(pick).toHaveBeenCalledWith({ id: "y" });
  });

  it("palette has no automated accessibility violations", async () => {
    render(<MemoryRouter><CommandPalette open onClose={() => {}} commands={[{ id: "a", group: "G", label: "One", run: () => {} }]} /></MemoryRouter>);
    const r = await axe.run(document.body, { rules: { "color-contrast": { enabled: false }, region: { enabled: false } } });
    expect(r.violations.map((v) => v.id)).toEqual([]);
  });
});
