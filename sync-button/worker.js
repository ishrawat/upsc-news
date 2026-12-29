// Free Cloudflare Worker for the "Sync now" button on the site.
// It starts the GitHub Actions workflow without putting a GitHub token in the public page.
// Setup steps are in README.md, section "Sync now button".

const ALLOWED_ORIGIN = "https://ishrawat.github.io";
const REPO = "ishrawat/upsc-news";
const WORKFLOW = "daily.yml";
const COOLDOWN_SECONDS = 180;
let lastAt = 0;

function cors(origin) {
  return {
    "Access-Control-Allow-Origin": ALLOWED_ORIGIN,
    "Access-Control-Allow-Methods": "POST, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type",
    "Access-Control-Max-Age": "86400",
    "Vary": "Origin",
  };
}

function json(body, status, headers) {
  return new Response(JSON.stringify(body), {
    status,
    headers: Object.assign(
      { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" },
      headers
    ),
  });
}

export default {
  async fetch(request, env) {
    const origin = request.headers.get("Origin") || "";
    const headers = cors(origin);
    if (request.method === "OPTIONS") return new Response(null, { status: 204, headers });
    if (request.method !== "POST") return json({ ok: false, error: "Use POST." }, 405, headers);
    if (origin && origin !== ALLOWED_ORIGIN) return json({ ok: false, error: "Origin not allowed." }, 403, headers);
    if (!env.GITHUB_TOKEN) {
      return json({ ok: false, error: "Worker is missing the GITHUB_TOKEN secret." }, 500, headers);
    }
    const wait = COOLDOWN_SECONDS * 1000 - (Date.now() - lastAt);
    if (wait > 0) {
      return json({ ok: false, error: "A sync was just started. Try again in " + Math.ceil(wait / 1000) + " s." }, 429, headers);
    }
    lastAt = Date.now();
    const res = await fetch(
      "https://api.github.com/repos/" + REPO + "/actions/workflows/" + WORKFLOW + "/dispatches",
      {
        method: "POST",
        headers: {
          "Authorization": "Bearer " + env.GITHUB_TOKEN,
          "Accept": "application/vnd.github+json",
          "User-Agent": "upsc-news-sync-button",
          "X-GitHub-Api-Version": "2022-11-28",
        },
        body: JSON.stringify({ ref: "main" }),
      }
    );
    if (res.status === 204) return json({ ok: true }, 200, headers);
    let detail = "";
    try { detail = (await res.json()).message || ""; } catch (e) {}
    return json({ ok: false, error: "GitHub said " + res.status + (detail ? ": " + detail : "") }, 502, headers);
  },
};
