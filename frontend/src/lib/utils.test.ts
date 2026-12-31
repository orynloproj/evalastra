import { describe, expect, it } from "vitest";
import { percent } from "./utils";

describe("percent", () => {
  it("formats backend ratios and leaves missing values blank", () => {
    expect(percent(0.5)).toBe("50%");
    expect(percent(null)).toBe("—");
    expect(percent(undefined)).toBe("—");
  });
});
