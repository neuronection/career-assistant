import { createHash } from "node:crypto";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

// Brand-kit conformance wall (plan 257): public brand assets are approved
// matte 3D PNG renders and raster derivatives only — no SVG logo, favicon or
// wordmark files ship in assets/ or frontend/public/. assets/ holds the
// canonical raster files; frontend/public/ holds byte-identical copies
// produced by scripts/sync-brand.sh. icon-192.png is the deterministic
// LANCZOS 192x192 RGBA resize of the approved career-512.png. Keep the
// approved hashes in step with the brand kit rather than hand-editing logo
// artwork.
const ROOT = join(__dirname, "..", "..", "..");

const CANONICAL: Record<
  string,
  { file: string; sha256: string }
> = {
  "icon-512.png": {
    file: "icon-512.png",
    sha256: "c4feb9d4fcf2a6fc63bf2c8afaec230ae58065a33b401b35ca1a94774984fb8e",
  },
  "icon-192.png": {
    file: "icon-192.png",
    sha256: "3a3ea5f297da39ae20e922410e54983ad48b2234fde2b7c42a2a02d83dcbac46",
  },
  "icon-32.png": {
    file: "icon-32.png",
    sha256: "55e0b078d1f92b1d5622d360ea727116e32c46735e675c2f21ba6fd4bc08e1b0",
  },
  "icon-16.png": {
    file: "icon-16.png",
    sha256: "5c9fc54e703d3d372a0ed8db69caa60029fb14aaa9da52d7b34483062ece51f6",
  },
  "favicon.ico": {
    file: "favicon.ico",
    sha256: "2c9421bc30a3d37c77f17d917e4e2cc459577e441251e174421510812d1507a7",
  },
  "apple-touch-icon.png": {
    file: "apple-touch-icon.png",
    sha256: "4cb925ddd78cb8180418eea599aea7296b954991d79b1edc6f8ecdee904425f9",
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

function pngInfo(data: Buffer): {
  width: number;
  height: number;
  bitDepth: number;
  colorType: number;
} {
  expect(data.subarray(0, 8)).toEqual(
    Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
  );
  expect(data.subarray(12, 16).toString("ascii")).toBe("IHDR");
  return {
    width: data.readUInt32BE(16),
    height: data.readUInt32BE(20),
    bitDepth: data[24],
    colorType: data[25],
  };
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
  it("vendors the approved canonical raster files byte-for-byte", () => {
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

  it("ships RGBA PNG dimensions/modes for browser and app icons", () => {
    const expected: Record<string, { width: number; height: number }> = {
      "icon-512.png": { width: 512, height: 512 },
      "icon-192.png": { width: 192, height: 192 },
      "icon-32.png": { width: 32, height: 32 },
      "icon-16.png": { width: 16, height: 16 },
      "apple-touch-icon.png": { width: 180, height: 180 },
    };
    for (const [name, size] of Object.entries(expected)) {
      const info = pngInfo(readBuffer(publicPath(name)));
      expect(info, `${name} must be 8-bit RGBA`).toEqual({
        width: size.width,
        height: size.height,
        bitDepth: 8,
        colorType: 6,
      });
    }
  });

  it("ships valid ICO dimensions for the favicon fallback", () => {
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

  it("keeps SVG logo assets out of assets/ and frontend/public/", () => {
    for (const dir of ["assets", "frontend/public"]) {
      const entries = readdirSync(join(ROOT, dir));
      const svgs = entries.filter((name) => name.toLowerCase().endsWith(".svg"));
      expect(svgs, `${dir} must not contain SVG logo assets`).toEqual([]);
    }
    for (const name of ["icon.svg", "icon-light.svg"]) {
      expect(existsSync(canonicalPath(name)), `assets/${name} must not exist`).toBe(false);
      expect(existsSync(publicPath(name)), `frontend/public/${name} must not exist`).toBe(false);
    }
  });

  it("references only local raster brand assets at runtime", () => {
    const files: Record<string, string> = {
      "frontend/index.html": readFileSync(join(ROOT, "frontend", "index.html"), "utf8"),
      "frontend/public/sw.js": readBuffer(publicPath("sw.js")).toString("utf8"),
      "frontend/src/components/Layout.tsx": readFileSync(
        join(ROOT, "frontend", "src", "components", "Layout.tsx"),
        "utf8",
      ),
    };
    for (const [name, contents] of Object.entries(files)) {
      expect(contents, `${name} must not reference SVG logo files`).not.toMatch(
        /icon(?:-light)?\.svg/,
      );
      expect(contents, `${name} must not reference remote URLs`).not.toMatch(/https?:\/\//i);
    }

    expect(files["frontend/index.html"]).toContain('href="/icon-32.png"');
    expect(files["frontend/index.html"]).toContain('sizes="32x32"');
    expect(files["frontend/index.html"]).toContain('href="/icon-16.png"');
    expect(files["frontend/index.html"]).toContain('sizes="16x16"');
    expect(files["frontend/index.html"]).toContain('href="/favicon.ico"');
    expect(files["frontend/index.html"]).toContain('href="/apple-touch-icon.png"');

    expect(files["frontend/public/sw.js"]).toContain('icon: "/icon-192.png"');
    expect(files["frontend/public/sw.js"]).toContain('badge: "/icon-32.png"');

    expect(files["frontend/src/components/Layout.tsx"]).toContain('src="/icon-192.png"');
  });
});
