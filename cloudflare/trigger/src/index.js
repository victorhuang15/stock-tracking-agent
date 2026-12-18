// Starts the "Daily market brief" GitHub workflow at exactly 4:45 PM New York time, Monday-Friday.
//
// Cloudflare cron triggers run on UTC, and New York shifts between UTC-5 (winter) and UTC-4 (summer),
// so wrangler.toml schedules both 20:45 and 21:45 UTC and this code only acts on the one that is
// 4:45 PM in New York that day.
//
// Needs: secret GITHUB_TOKEN (fine-grained token for this repo only, "Actions: Read and write"),
//        vars GITHUB_REPO ("owner/name"), WORKFLOW ("daily-brief.yml"), BRANCH ("main").

const TARGET = { hour: 16, minute: 45 };

export function nyTime(date) {
  const parts = Object.fromEntries(
    new Intl.DateTimeFormat("en-US", {
      timeZone: "America/New_York", hour12: false, weekday: "short",
      hour: "2-digit", minute: "2-digit",
    }).formatToParts(date).map((p) => [p.type, p.value]),
  );
  return { weekday: parts.weekday, hour: Number(parts.hour) % 24, minute: Number(parts.minute) };
}

export function shouldRun(date) {
  const t = nyTime(date);
  const weekday = !["Sat", "Sun"].includes(t.weekday);
  // Cron can fire a few seconds late, so match the hour and allow minute 45-50.
  return weekday && t.hour === TARGET.hour && t.minute >= TARGET.minute && t.minute < TARGET.minute + 5;
}

async function dispatch(env) {
  const url = `https://api.github.com/repos/${env.GITHUB_REPO}/actions/workflows/${env.WORKFLOW}/dispatches`;
  const res = await fetch(url, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${env.GITHUB_TOKEN}`,
      Accept: "application/vnd.github+json",
      "X-GitHub-Api-Version": "2022-11-28",
      "User-Agent": "daily-brief-trigger",
    },
    body: JSON.stringify({ ref: env.BRANCH || "main" }),
  });
  if (res.status !== 204) {
    throw new Error(`GitHub dispatch failed: ${res.status} ${await res.text()}`);
  }
}

export default {
  async scheduled(event, env, ctx) {
    const when = new Date(event.scheduledTime);
    if (!shouldRun(when)) {
      console.log(`skip: ${when.toISOString()} is not 4:45 PM on a New York weekday`);
      return;
    }
    await dispatch(env);
    console.log(`started ${env.WORKFLOW} on ${env.BRANCH || "main"}`);
  },

  // Visiting the Worker's URL only reports status; it never starts a run, so the link is safe to open.
  async fetch(request, env) {
    const t = nyTime(new Date());
    return new Response(
      `Daily brief trigger is deployed.\nNew York time now: ${t.weekday} ${String(t.hour).padStart(2, "0")}:${String(t.minute).padStart(2, "0")}\n` +
      `Starts ${env.WORKFLOW} at 16:45 New York time, Mon-Fri.\nToken set: ${env.GITHUB_TOKEN ? "yes" : "NO - add the GITHUB_TOKEN secret"}\n`,
      { headers: { "content-type": "text/plain" } },
    );
  },
};
