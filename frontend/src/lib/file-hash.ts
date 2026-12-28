/**
 * SHA-256 of a file as lowercase hex, computed in the browser so a duplicate
 * check doesn't send the file. Null where Web Crypto isn't available (pages
 * served over plain http from another machine): the upload then goes ahead
 * and the server reports duplicates afterwards.
 */
export async function sha256Hex(file: Blob): Promise<string | null> {
  if (typeof crypto === "undefined" || !crypto.subtle) return null;
  const digest = await crypto.subtle.digest("SHA-256", await file.arrayBuffer());
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, "0")).join("");
}
