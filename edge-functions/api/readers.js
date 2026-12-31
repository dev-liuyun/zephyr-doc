export async function onRequest({ request, env }) {
  const headers = { "Cache-Control": "no-store" };
  const empty = status => new Response(null, { status, headers });
  if (request.method !== "POST") return empty(405);
  if (request.headers.get("Origin") !== "https://zephyr.lyiot.cn" ||
      request.headers.get("Content-Type") !== "application/json") return empty(403);
  const postgres = env.READERS_URL && env.READERS_SECRET_KEY;
  const kv = env.READERS_KV || (typeof READERS_KV !== "undefined" && READERS_KV);
  if (!postgres && !kv) return empty(204);
  if (Number(request.headers.get("Content-Length")) > 2048) return empty(413);

  const data = await request.json().catch(() => null);
  if (!data) return empty(400);
  const { reader, page, section, view } = data;
  if (typeof reader !== "string" || !/^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/.test(reader) ||
      typeof page !== "string" || !/^\d+\.\d+\.\d+\/[\w.+/-]{1,300}$/.test(page) ||
      typeof section !== "string" || section.length > 240 || /[\x00-\x1f]/.test(section) ||
      typeof view !== "boolean") return empty(400);

  try {
    if (!postgres) {
      const stats = await recordKV(kv, reader, page, section, view);
      return new Response(JSON.stringify(stats), {
        headers: { ...headers, "Content-Type": "application/json" }
      });
    }
    const base = env.READERS_URL.replace(/(\/rest\/v1)?\/?$/, "");
    const result = await fetch(base + "/rest/v1/rpc/record_reading", {
      method: "POST",
      headers: { "Content-Type": "application/json", apikey: env.READERS_SECRET_KEY,
        Authorization: "Bearer " + env.READERS_SECRET_KEY },
      body: JSON.stringify({ p_reader: reader, p_page: page, p_section: view ? "" : section, p_view: view })
    });
    if (!result.ok) return empty(503);
    const { online, visits } = await result.json();
    return new Response(JSON.stringify({ online, visits }), {
      headers: { ...headers, "Content-Type": "application/json" }
    });
  } catch {
    return empty(503);
  }
}

// Temporary approximate counters. Edge KV does not provide atomic increments.
async function recordKV(kv, reader, page, section, view) {
  const now = Date.now();
  const day = new Date(now + 8 * 3600000).toISOString().slice(0, 10).replace(/-/g, "");
  const path = page + (view || !section ? "" : "#" + section);
  let shard = 0;
  for (const c of path) shard = (shard * 31 + c.charCodeAt(0)) % 32;
  const bucket = "daily_" + day + "_" + shard;
  const [active, total, daily] = await Promise.all([
    kv.get("active", "json"), kv.get("visits"), kv.get(bucket, "json")
  ]);
  const recent = Object.fromEntries(Object.entries(active || {}).filter(([, seen]) => seen > now - 90000));
  recent[reader] = now;
  const visits = Number(total || 0) + Number(view);
  const counts = daily || {};
  const row = counts[path] || [0, 0];
  row[view ? 0 : 1]++;
  counts[path] = row;
  const writes = [kv.put("active", JSON.stringify(recent)), kv.put(bucket, JSON.stringify(counts))];
  if (view) writes.push(kv.put("visits", String(visits)));
  await Promise.all(writes);
  return { online: Object.keys(recent).length, visits };
}
