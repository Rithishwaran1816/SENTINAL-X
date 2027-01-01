import { describe, expect, it } from "vitest";
import { formatBytes, formatUtcTimestamp, truncateHash } from "../format";

describe("format utilities", () => {
  it("formats UTC ISO timestamps deterministically", () => {
    expect(formatUtcTimestamp("2027-01-01T12:34:56Z")).toBe("2027-01-01 12:34:56 UTC");
    expect(formatUtcTimestamp(null)).toBe("—");
    expect(formatUtcTimestamp("not-a-date")).toBe("Invalid date");
  });

  it("formats byte sizes cleanly", () => {
    expect(formatBytes(512)).toBe("512 B");
    expect(formatBytes(2048)).toBe("2.0 KiB");
    expect(formatBytes(-1)).toBe("—");
  });

  it("truncates long hashes and leaves short strings intact", () => {
    const sha = "a".repeat(64);
    expect(truncateHash(sha)).toBe("aaaaaaaa…aaaaaa");
    expect(truncateHash("short")).toBe("short");
    expect(truncateHash(undefined)).toBe("—");
  });
});
