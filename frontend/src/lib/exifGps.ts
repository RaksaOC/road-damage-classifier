import type { LatLng } from "./maps";

/**
 * Where a photo was taken, from its EXIF GPS tags (JPEG only: phones and dashcams write it there).
 * Read in the browser from the file as chosen; null when the photo has no position or anything is unexpected.
 */
export async function photoGps(file: Blob): Promise<LatLng | null> {
  try {
    // EXIF sits in the APP1 segment near the start of the file
    const v = new DataView(await file.slice(0, 256 * 1024).arrayBuffer());
    if (v.byteLength < 4 || v.getUint16(0) !== 0xffd8) return null;
    for (let o = 2; o + 4 <= v.byteLength; ) {
      if (v.getUint8(o) !== 0xff) return null;
      const marker = v.getUint8(o + 1), len = v.getUint16(o + 2);
      if (marker === 0xda || marker === 0xd9) return null; // image data starts: no EXIF
      if (marker === 0xe1 && v.getUint32(o + 4) === 0x45786966) return readTiff(v, o + 10); // "Exif\0\0"
      o += 2 + len;
    }
  } catch {
    /* a truncated or odd file: no position */
  }
  return null;
}

function readTiff(v: DataView, t: number): LatLng | null {
  const le = v.getUint16(t) === 0x4949; // "II" = little-endian
  const u16 = (o: number) => v.getUint16(t + o, le), u32 = (o: number) => v.getUint32(t + o, le);
  const tag = (ifd: number, id: number) => {
    const n = u16(ifd);
    for (let i = 0; i < n; i++) {
      const e = ifd + 2 + i * 12;
      if (u16(e) === id) return e;
    }
    return -1;
  };
  const gpsEntry = tag(u32(4), 0x8825); // the GPS IFD pointer in IFD0
  if (gpsEntry < 0) return null;
  const gps = u32(gpsEntry + 8);
  const ref = (id: number) => { const e = tag(gps, id); return e < 0 ? "" : String.fromCharCode(v.getUint8(t + e + 8)); };
  const dms = (id: number) => {
    const e = tag(gps, id);
    if (e < 0 || u16(e + 2) !== 5 || u32(e + 4) !== 3) return NaN; // 3 unsigned rationals: degrees, minutes, seconds
    const at = u32(e + 8), r = (k: number) => { const d = u32(at + k * 8 + 4); return d ? u32(at + k * 8) / d : NaN; };
    return r(0) + r(1) / 60 + r(2) / 3600;
  };
  const lat = dms(2) * (ref(1) === "S" ? -1 : 1), lng = dms(4) * (ref(3) === "W" ? -1 : 1);
  if (!Number.isFinite(lat) || !Number.isFinite(lng) || Math.abs(lat) > 90 || Math.abs(lng) > 180) return null;
  if (lat === 0 && lng === 0) return null; // "no fix" on some cameras
  return { lat, lng };
}
