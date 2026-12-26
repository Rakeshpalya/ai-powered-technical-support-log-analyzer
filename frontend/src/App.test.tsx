import "@testing-library/jest-dom/vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

vi.mock("./api", () => ({
  api: {
    defaults: { baseURL: "http://localhost:8000" },
    get: vi.fn(() => Promise.resolve({ data: {} })),
  },
  errorMessage: () => "Unexpected error",
}));

import App from "./App";

describe("App", () => {
  it("renders a login screen for an unauthenticated visitor", () => {
    localStorage.clear();
    render(<MemoryRouter><App /></MemoryRouter>);
    expect(screen.getByText("Sign in to your workspace")).toBeInTheDocument();
  });
});
