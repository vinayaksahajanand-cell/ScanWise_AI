/**
 * Where to go after signing in. Only same-site relative paths are honoured, which stops
 * `/login?next=https://evil.example` (or `//evil.example`) from becoming an open redirect.
 */
export function safeNext(raw: string | null | undefined): string {
  if (!raw) return "/";
  if (!raw.startsWith("/") || raw.startsWith("//") || raw.startsWith("/\\")) return "/";
  if (/[\u0000-\u001f\u007f]/.test(raw)) return "/"; // control characters (tabs/newlines are stripped by browsers: "/\t/evil.com")
  if (raw === "/login" || raw.startsWith("/login?") || raw === "/signup" || raw.startsWith("/signup?")) return "/";
  return raw;
}
