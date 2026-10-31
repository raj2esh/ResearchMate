import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import Home from "@/app/page";
import { readPublicEnv } from "@/lib/env";

describe("placeholder page", () => {
  it("renders the product name", () => {
    render(<Home />);
    expect(screen.getByRole("heading", { name: "ResearchMate" })).toBeInTheDocument();
  });
});

describe("readPublicEnv", () => {
  const ok = {
    NEXT_PUBLIC_SUPABASE_URL: "https://x.supabase.co",
    NEXT_PUBLIC_SUPABASE_ANON_KEY: "publishable",
    NEXT_PUBLIC_API_BASE_URL: "http://localhost:8000",
  };

  it("accepts the three public variables", () => {
    expect(readPublicEnv(ok).apiBaseUrl).toBe("http://localhost:8000");
  });

  it("rejects secret-looking public variables", () => {
    expect(() => readPublicEnv({ ...ok, NEXT_PUBLIC_SUPABASE_SERVICE_ROLE_KEY: "x" })).toThrow(/must not be public/);
  });

  it("reports missing variables", () => {
    expect(() => readPublicEnv({})).toThrow(/Missing public env/);
  });
});
