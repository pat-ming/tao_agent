// Starts downloading args.url with the page's login. browser.py's download() polls window.__taoDownload.
const url = new URL(args.url, location.href);
if (url.origin !== location.origin) throw new Error("the file isn't on this tab's site");

const controller = new AbortController();
const job = { state: "loading", abort: () => controller.abort() };
window.__taoDownload = job;

(async () => {
  const tooBig = () => { controller.abort(); throw new Error("too large"); };
  const response = await fetch(url, { credentials: "same-origin", signal: controller.signal });
  if (!response.ok) throw new Error("the site answered " + response.status);
  if (Number(response.headers.get("content-length")) > args.max_bytes) tooBig();

  // Read piece by piece, because content-length can be missing.
  const pieces = [];
  let size = 0;
  for (const reader = response.body.getReader(); ;) {
    const { done, value } = await reader.read();
    if (done) break;
    size += value.length;
    if (size > args.max_bytes) tooBig();
    pieces.push(value);
  }
  const bytes = new Uint8Array(size);
  let at = 0;
  for (const piece of pieces) { bytes.set(piece, at); at += piece.length; }
  Object.assign(job, { state: "done", size, bytes, type: response.headers.get("content-type") || "" });
})().catch((e) => Object.assign(job, { state: "error", error: String((e && e.message) || e) }));
return true;
