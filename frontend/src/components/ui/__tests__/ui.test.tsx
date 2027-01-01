import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { Badge, Button, Drawer, ErrorState, Input } from "../index";

describe("UI primitives", () => {
  it("renders Button variants and handles clicks", () => {
    const onClick = vi.fn();
    render(
      <Button variant="primary" onClick={onClick}>
        Ingest Evidence
      </Button>
    );
    fireEvent.click(screen.getByRole("button", { name: "Ingest Evidence" }));
    expect(onClick).toHaveBeenCalledTimes(1);
  });

  it("renders Input label and accessible error state", () => {
    render(<Input id="ref" label="Case Reference" error="Required field" />);
    const input = screen.getByLabelText("Case Reference");
    expect(input).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByText("Required field")).toBeInTheDocument();
  });

  it("renders Badge and ErrorState alert role", () => {
    render(
      <>
        <Badge tone="amber">COMPLIANCE</Badge>
        <ErrorState description="Backend unreachable" />
      </>
    );
    expect(screen.getByText("COMPLIANCE")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("Backend unreachable");
  });

  it("closes Drawer on Escape key", () => {
    const onClose = vi.fn();
    render(
      <Drawer open title="Case Detail" onClose={onClose}>
        <p>Body</p>
      </Drawer>
    );
    expect(screen.getByRole("dialog", { name: "Case Detail" })).toBeInTheDocument();
    fireEvent.keyDown(window, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});
