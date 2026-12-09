/** The main site and its GitHub Pages mirror use the same identification server. */
export const IDENTIFY_API_ORIGIN: string | null = "https://microrhododb.org";

export function resolveIdentifyApiOrigin(override?: string): string | null {
  if (!override || /[\x00-\x20\x7f\s]/.test(override) || !/^https?:\/\/[^/?#@\\]+\/?$/i.test(override)) return IDENTIFY_API_ORIGIN;
  try {
    const url = new URL(override);
    // Use the same serialized origin in fetch URLs and CSP. Restrict host characters
    // so the origin can be inserted directly into the CSP meta tag.
    if (url.protocol === "https:" && /^(?:[a-z0-9.-]+|\[[a-f0-9:.]+\])$/i.test(url.hostname)) return url.origin;
    if (/^http:\/\/(?:localhost|127\.0\.0\.1)(?::\d+)?\/?$/i.test(override)) return url.origin;
  } catch {
    // Ignore an invalid override and use the committed origin.
  }
  return IDENTIFY_API_ORIGIN;
}

/** The server uses token_urlsafe(24), which always has 32 URL-safe characters. */
export function isIdentifyJobId(id: string): boolean {
  return id.length === 32 && !/[^A-Za-z0-9_-]/.test(id);
}
