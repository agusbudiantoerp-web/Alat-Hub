import "jsr:@supabase/functions-js/edge-runtime.d.ts";

const cors = { "Access-Control-Allow-Origin": "https://agusbudiantoerp-web.github.io", "Access-Control-Allow-Headers": "authorization, x-client-info, apikey, content-type, x-supabase-api-version", "Access-Control-Allow-Methods": "POST, OPTIONS", "Content-Type": "application/json" };
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: cors });
const env = (name: string) => Deno.env.get(name) ?? "";
const base = () => env("SUPABASE_URL").replace(/\/$/, "");
function keyFromMap(name: string): string {
  try { const parsed = JSON.parse(env(name) || "{}"); return typeof parsed.default === "string" ? parsed.default : ""; }
  catch { return ""; }
}
const publishableKey = () => keyFromMap("SUPABASE_PUBLISHABLE_KEYS") || env("SUPABASE_ANON_KEY");
const secretKey = () => keyFromMap("SUPABASE_SECRET_KEYS") || env("SUPABASE_SERVICE_ROLE_KEY");
function headers(): Record<string, string> {
  const modernSecret = keyFromMap("SUPABASE_SECRET_KEYS");
  const key = modernSecret || env("SUPABASE_SERVICE_ROLE_KEY");
  return modernSecret ? { apikey: key, "Content-Type": "application/json" } : { apikey: key, Authorization: "Bearer " + key, "Content-Type": "application/json" };
}
async function rest(path: string, init: RequestInit = {}) {
  const response = await fetch(base() + "/rest/v1/" + path, { ...init, headers: { ...headers(), ...(init.headers ?? {}) } });
  const body = await response.text(); let data: any = null; try { data = body ? JSON.parse(body) : null; } catch { data = body; }
  if (!response.ok) throw new Error(data?.message || "Database request failed");
  return data;
}
Deno.serve(async (req: Request) => {
  if (req.method === "OPTIONS") return new Response("ok", { headers: cors });
  if (req.method !== "POST") return json({ error: "Method not allowed" }, 405);
  const origin = req.headers.get("origin") || "";
  if (origin && origin !== "https://agusbudiantoerp-web.github.io") return json({ error: "Origin not allowed" }, 403);
  const token = (req.headers.get("authorization") || "").replace(/^Bearer\s+/i, "");
  if (!token) return json({ error: "Login diperlukan" }, 401);
  const anonKey = publishableKey();
  const adminKey = secretKey();
  if (!base() || !anonKey || !adminKey) return json({ error: "Download service belum dikonfigurasi", missing_config: [!base() ? "SUPABASE_URL" : "", !anonKey ? "SUPABASE_PUBLISHABLE_KEYS/SUPABASE_ANON_KEY" : "", !adminKey ? "SUPABASE_SECRET_KEYS/SUPABASE_SERVICE_ROLE_KEY" : ""].filter(Boolean) }, 503);
  try {
    const authRes = await fetch(base() + "/auth/v1/user", { headers: { apikey: anonKey, Authorization: "Bearer " + token } });
    if (!authRes.ok) return json({ error: "Sesi login tidak valid" }, 401);
    const user = await authRes.json();
    const body = await req.json().catch(() => ({}));
    const orderId = String(body.order_id || "");
    if (!/^[0-9a-f-]{36}$/i.test(orderId)) return json({ error: "Pesanan tidak valid" }, 400);
    const orders = await rest("digital_orders?id=eq." + orderId + "&buyer_user_id=eq." + user.id + "&payment_status=eq.paid&select=id,digital_product_asset_id");
    const order = orders?.[0];
    if (!order) return json({ error: "Unduhan hanya tersedia untuk pesanan yang sudah lunas dan milik akun ini" }, 403);
    const assets = await rest("digital_product_assets?id=eq." + order.digital_product_asset_id + "&review_status=eq.approved&select=storage_path,original_filename");
    const asset = assets?.[0];
    if (!asset) return json({ error: "File produk tidak tersedia" }, 404);
    const encodedPath = String(asset.storage_path).split("/").map(encodeURIComponent).join("/");
    const signedRes = await fetch(base() + "/storage/v1/object/sign/digital-products-private/" + encodedPath, {
      method: "POST", headers: headers(), body: JSON.stringify({ expiresIn: 120 }),
    });
    const signed = await signedRes.json().catch(() => ({}));
    if (!signedRes.ok || !signed.signedURL) return json({ error: "Tautan unduhan gagal dibuat" }, 502);
    await rest("digital_order_downloads", {
      method: "POST", headers: { Prefer: "return=minimal" },
      body: JSON.stringify({ order_id: order.id, buyer_user_id: user.id, digital_product_asset_id: order.digital_product_asset_id }),
    });
    const url = String(signed.signedURL).startsWith("http") ? signed.signedURL : base() + "/storage/v1" + signed.signedURL;
    return json({ success: true, download_url: url, filename: asset.original_filename, expires_in_seconds: 120 });
  } catch (error) {
    console.error("digital-download", error);
    return json({ error: error instanceof Error ? error.message : "Download failed" }, 500);
  }
});
