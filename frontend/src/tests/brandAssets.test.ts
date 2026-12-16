import { createHash } from "node:crypto";
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

// Brand-kit conformance wall (plan 257): assets/ holds the canonical approved
// career-assistant kit files; frontend/public/ holds byte-identical copies
// produced by scripts/sync-brand.sh. Keep the approved hashes in step with the
// brand kit rather than hand-editing logo artwork.
const ROOT = join(__dirname, "..", "..", "..");

const CANONICAL: Record<
  string,
  { file: string; sha256: string }
> = {
  "icon.svg": {
    file: "icon.svg",
    sha256: "177a17c4b7b527d960adaab9fc5c46984989457d8546d2fe315378e65f3fdb78",
  },
  "icon-light.svg": {
    file: "icon-light.svg",
    sha256: "9d4272272905d5a6bb0de325e7fe8b972df750430795e2aa9faceb8a17a03f3a",
  },
  "favicon.ico": {
    file: "favicon.ico",
    sha256: "2c9421bc30a3d37c77f17d917e4e2cc459577e441251e174421510812d1507a7",
  },
  "apple-touch-icon.png": {
    file: "apple-touch-icon.png",
    sha256: "4cb925ddd78cb8180418eea599aea7296b954991d79b1edc6f8ecdee904425f9",
  },
  "icon-512.png": {
    file: "icon-512.png",
    sha256: "c4feb9d4fcf2a6fc63bf2c8afaec230ae58065a33b401b35ca1a94774984fb8e",
  },
};

function canonicalPath(name: string): string {
  return join(ROOT, "assets", name);
}

function publicPath(name: string): string {
  return join(ROOT, "frontend", "public", name);
}

function readBuffer(path: string): Buffer {
  expect(existsSync(path), `missing file: ${path}`).toBe(true);
  return readFileSync(path);
}

function sha256(data: Buffer): string {
  return createHash("sha256").update(data).digest("hex");
}

function pngDimensions(data: Buffer): { width: number; height: number } {
  expect(data.subarray(0, 8)).toEqual(
    Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
  );
  expect(data.subarray(12, 16).toString("ascii")).toBe("IHDR");
  return { width: data.readUInt32BE(16), height: data.readUInt32BE(20) };
}

function icoDimensions(data: Buffer): Array<{ width: number; height: number }> {
  expect(data.readUInt16LE(0)).toBe(0);
  expect(data.readUInt16LE(2)).toBe(1);
  const count = data.readUInt16LE(4);
  const entries: Array<{ width: number; height: number }> = [];
  for (let i = 0; i < count; i += 1) {
    const offset = 6 + i * 16;
    const width = data[offset] === 0 ? 256 : data[offset];
    const height = data[offset + 1] === 0 ? 256 : data[offset + 1];
    entries.push({ width, height });
  }
  return entries;
}

describe("brand kit assets", () => {
  it("vendors the approved canonical files byte-for-byte", () => {
    for (const [name, expected] of Object.entries(CANONICAL)) {
      const bytes = readBuffer(canonicalPath(name));
      expect(sha256(bytes), `assets/${name} hash`).toBe(expected.sha256);
    }
  });

  it("derives byte-identical frontend/public copies", () => {
    for (const name of Object.keys(CANONICAL)) {
      const canonical = readBuffer(canonicalPath(name));
      const derived = readBuffer(publicPath(name));
      expect(derived.equals(canonical), `frontend/public/${name} differs`).toBe(true);
      expect(sha256(derived), `frontend/public/${name} hash`).toBe(sha256(canonical));
    }
  });

  it("keeps both runtime SVGs self-contained with explicit dimensions", () => {
    for (const name of ["icon.svg", "icon-light.svg"]) {
      const svg = readBuffer(publicPath(name)).toString("utf8");
      const canonicalSvg = readBuffer(canonicalPath(name)).toString("utf8");
      expect(canonicalSvg).toBe(svg);
      expect(svg, `${name} must not contain scripts`).not.toMatch(/<script\b/i);
      expect(svg, `${name} must not reference remote href/src`).not.toMatch(
        /\b(?:href|src)\s*=\s*["']\s*https?:\/\//i,
      );
      expect(svg, `${name} must not use remote url() refs`).not.toMatch(
        /url\(\s*["']?\s*https?:\/\//i,
      );
      expect(svg, `${name} must not reference remote images`).not.toMatch(
        /<image\b[^>]*\b(?:href|src)\s*=\s*["']\s*(?:https?:)?\/\//i,
      );
      // The only http(s) URL permitted is the SVG namespace declaration.
      const withoutXmlns = svg.replace(
        /\sxmlns(?::\w+)?\s*=\s*["']https?:\/\/www\.w3\.org\/[^"']*["']/g,
        "",
      );
      expect(withoutXmlns, `${name} must be self-contained`).not.toMatch(/https?:\/\//i);

      const rootTag = svg.match(/<svg\b[^>]*>/i)?.[0] ?? "";
      expect(rootTag, `${name} needs svg root`).not.toBe("");
      expect(rootTag, `${name} needs viewBox`).toMatch(/\bviewBox\s*=\s*["'][^"']+["']/i);
      expect(rootTag, `${name} needs width`).toMatch(/\bwidth\s*=\s*["'][^"']+["']/i);
      expect(rootTag, `${name} needs height`).toMatch(/\bheight\s*=\s*["'][^"']+["']/i);
    }
  });

  it("ships valid PNG and ICO dimensions for browser and app icons", () => {
    expect(pngDimensions(readBuffer(publicPath("icon-512.png")))).toEqual({
      width: 512,
      height: 512,
    });
    expect(pngDimensions(readBuffer(publicPath("apple-touch-icon.png")))).toEqual({
      width: 180,
      height: 180,
    });

    const ico = readBuffer(publicPath("favicon.ico"));
    const entries = icoDimensions(ico);
    const sizes = entries.map(({ width, height }) => {
      expect(width).toBe(height);
      return width;
    });
    for (const expected of [16, 32, 48]) {
      expect(sizes, `favicon.ico must include ${expected}x${expected}`).toContain(expected);
    }
  });
});
