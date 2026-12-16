import { describe, expect, it } from "vitest";
import { plural } from "./format";

describe("plural", () => {
  it("adds s, and turns a consonant + y into ies", () => {
    expect(plural(1, "repository")).toBe("1 repository");
    expect(plural(3, "repository")).toBe("3 repositories");
    expect(plural(2, "day")).toBe("2 days");
    expect(plural(1200, "role")).toBe("1,200 roles");
  });
});
