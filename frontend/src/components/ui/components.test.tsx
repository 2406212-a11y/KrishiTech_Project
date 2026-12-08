import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { EmptyState } from "@/components/kt/states";
import { Button } from "@/components/ui/button";
import { FormField } from "@/components/ui/form-field";
import { Input } from "@/components/ui/input";

describe("design system components", () => {
  it("Button shows a busy state and is disabled while loading", () => {
    render(<Button loading>Save</Button>);
    const b = screen.getByRole("button", { name: "Save" });
    expect(b).toBeDisabled();
    expect(b).toHaveAttribute("aria-busy", "true");
  });

  it("FormField links label, hint and error for screen readers", () => {
    render(
      <FormField id="phone" label="Mobile number" error="Enter a valid mobile number.">
        <Input />
      </FormField>,
    );
    const input = screen.getByLabelText("Mobile number");
    expect(input).toHaveAttribute("aria-invalid", "true");
    expect(input).toHaveAttribute("aria-describedby", "phone-error");
    expect(screen.getByRole("alert")).toHaveTextContent("Enter a valid mobile number.");
  });

  it("EmptyState renders title and action", () => {
    render(<EmptyState title="No crops yet" action={<Button>Add crop</Button>} />);
    expect(screen.getByText("No crops yet")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Add crop" })).toBeInTheDocument();
  });
});
