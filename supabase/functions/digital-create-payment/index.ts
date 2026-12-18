import "jsr:@supabase/functions-js/edge-runtime.d.ts";

const cors = {
  "Access-Control-Allow-Origin": "https://agusbudiantoerp-web.github.io",
  "Access-Control-Allow-Headers": "authorization, x-client-info, apikey, content-type, x-supabase-api-version",
  "Access-Control-Allow-Methods": "POST, OPTIONS",
  "Content-Type": "application/json",
};
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: cors });
const env = (name: string) => Deno.env.get(name) ?? "";
const base = () => env("SUPABASE_URL").replace(/\/$/, "");

function keyFromMap(name: string): string {
  try {
    const parsed = JSON.parse(env(name) || "{}");
    return typeof parsed.default === "string" ? parsed.default : "";
  } catch {
    return "";
  }
}
const publishableKey = () => keyFromMap("SUPABASE_PUBLISHABLE_KEYS") || env("SUPABASE_ANON_KEY");
const secretKey = () => keyFromMap("SUPABASE_SECRET_KEYS") || env("SUPABASE_SERVICE_ROLE_KEY");

function serviceHeaders(): Record<string, string> {
  const modernSecret = keyFromMap("SUPABASE_SECRET_KEYS");
  const key = modernSecret || env("SUPABASE_SERVICE_ROLE_KEY");
  // New Supabase secret API keys are not JWTs: send them only as apikey.
  // Legacy service_role keys remain JWTs and also require Authorization.
  return modernSecret
    ? { apikey: key, "Content-Type": "application/json" }
    : { apikey: key, Authorization: "Bearer " + key, "Content-Type": "application/json" };
}

async function rest(path: string, init: RequestInit = {}) {
  const response = await fetch(base() + "/rest/v1/" + path, {
    ...init,
    headers: { ...serviceHeaders(), ...(init.headers ?? {}) },
  });
  const body = await response.text();
  let data: any = null;
  try { data = body ? JSON.parse(body) : null; } catch { data = body; }
  if (!response.ok) throw new Error(data?.message || data?.hint || "Database request failed");
  return data;
}

Deno.serve(async (req: Request) => {
  if (req.method === "OPTIONS") return new Response("ok", { headers: cors });
  if (req.method !== "POST") return json({ error: "Method not allowed" }, 405);
  const origin = req.headers.get("origin") || "";
  if (origin && origin !== "https://agusbudiantoerp-web.github.io") return json({ error: "Origin not allowed" }, 403);
  const token = (req.headers.get("authorization") || "").replace(/^Bearer\s+/i, "");
  if (!token) return json({ error: "Login diperlukan" }, 401);

  const supabaseUrl = base();
  const anonKey = publishableKey();
  const adminKey = secretKey();
  const serverKey = env("MIDTRANS_SERVER_KEY");
  const missingConfig = [
    !supabaseUrl ? "SUPABASE_URL" : "",
    !anonKey ? "SUPABASE_PUBLISHABLE_KEYS/SUPABASE_ANON_KEY" : "",
    !adminKey ? "SUPABASE_SECRET_KEYS/SUPABASE_SERVICE_ROLE_KEY" : "",
    !serverKey ? "MIDTRANS_SERVER_KEY" : "",
  ].filter(Boolean);
  if (missingConfig.length) {
    console.error("digital-create-payment missing configuration:", missingConfig.join(", "));
    return json({
      error: "Konfigurasi pembayaran belum lengkap.",
      detail: "Secret yang belum tersedia: " + missingConfig.join(", "),
      missing_config: missingConfig,
    }, 503);
  }

  let createdOrderId: string | null = null;
  try {
    const authRes = await fetch(supabaseUrl + "/auth/v1/user", {
      headers: { apikey: anonKey, Authorization: "Bearer " + token },
    });
    if (!authRes.ok) return json({ error: "Sesi login tidak valid" }, 401);
    const user = await authRes.json();
    const body = await req.json().catch(() => ({}));
    const listingId = String(body.listing_id || "");
    if (!/^[0-9a-f-]{36}$/i.test(listingId)) return json({ error: "Produk tidak valid" }, 400);

    const profiles = await rest("profiles?id=eq." + user.id + "&select=id,role");
    const role = profiles?.[0]?.role;
    if (!["buyer", "supplier"].includes(role)) return json({ error: "Akun ini tidak dapat melakukan pembelian" }, 403);

    const listings = await rest("listings?id=eq." + listingId + "&category=eq.Produk%20Digital&status=eq.published&select=id,company_id,title,price,description");
    const listing = listings?.[0];
    if (!listing) return json({ error: "Produk tidak ditemukan atau belum tersedia" }, 404);
    const assets = await rest("digital_product_assets?listing_id=eq." + listingId + "&review_status=eq.approved&select=id,file_format,short_contents");
    if (!assets?.length) return json({ error: "File produk belum lolos pemeriksaan" }, 409);
    const sellers = await rest("companies?id=eq." + listing.company_id + "&verification_status=eq.verified&select=id,name");
    if (!sellers?.length) return json({ error: "Supplier tidak lagi terverifikasi" }, 409);
    const amount = Number(listing.price);
    if (!Number.isSafeInteger(amount) || amount < 1000) return json({ error: "Harga produk harus berupa Rupiah bulat minimal Rp1.000" }, 409);

    const orderUuid = crypto.randomUUID();
    const providerOrderId = "ALD-" + orderUuid.replaceAll("-", "");
    const inserted = await rest("digital_orders", {
      method: "POST",
      headers: { Prefer: "return=representation" },
      body: JSON.stringify({
        provider_order_id: providerOrderId,
        buyer_user_id: user.id,
        seller_company_id: listing.company_id,
        listing_id: listing.id,
        digital_product_asset_id: assets[0].id,
        amount,
        currency: "IDR",
        payment_status: "pending",
        expires_at: new Date(Date.now() + 24 * 60 * 60 * 1000).toISOString(),
      }),
    });
    const order = inserted?.[0];
    if (!order?.id) throw new Error("Order could not be created");
    createdOrderId = String(order.id);

    const isProduction = env("MIDTRANS_IS_PRODUCTION").toLowerCase() === "true";
    const snapBase = isProduction ? "https://app.midtrans.com" : "https://app.sandbox.midtrans.com";
    const auth = btoa(serverKey + ":");
    const snapRes = await fetch(snapBase + "/snap/v1/transactions", {
      method: "POST",
      headers: { Accept: "application/json", "Content-Type": "application/json", Authorization: "Basic " + auth },
      body: JSON.stringify({
        transaction_details: { order_id: providerOrderId, gross_amount: amount },
        item_details: [{ id: listing.id, price: amount, quantity: 1, name: String(listing.title).slice(0, 50) }],
        customer_details: { email: user.email },
        callbacks: { finish: "https://agusbudiantoerp-web.github.io/Alat-Hub/#digital" },
        page_expiry: { duration: 24, unit: "hours" },
      }),
    });
    const snap = await snapRes.json().catch(() => ({}));
    if (!snapRes.ok || !snap.token || !snap.redirect_url) {
      await rest("digital_orders?id=eq." + order.id, {
        method: "PATCH",
        body: JSON.stringify({ payment_status: "failed", updated_at: new Date().toISOString() }),
      });
      return json({
        error: "Midtrans gagal membuat halaman pembayaran",
        detail: snap.error_messages?.join("; ") || "Periksa konfigurasi Midtrans.",
      }, 502);
    }
    await rest("digital_orders?id=eq." + order.id, {
      method: "PATCH",
      body: JSON.stringify({ snap_token: snap.token, redirect_url: snap.redirect_url, updated_at: new Date().toISOString() }),
    });
    return json({
      success: true,
      order_id: order.id,
      provider_order_id: providerOrderId,
      redirect_url: snap.redirect_url,
      snap_token: snap.token,
      amount,
    });
  } catch (error) {
    console.error("digital-create-payment", error);
    // Do not leave a misleading pending order if Snap or a later DB update fails.
    if (createdOrderId) {
      try {
        await rest("digital_orders?id=eq." + createdOrderId, {
          method: "PATCH",
          body: JSON.stringify({ payment_status: "failed", updated_at: new Date().toISOString() }),
        });
      } catch (cleanupError) {
        console.error("digital-create-payment order cleanup failed", cleanupError);
      }
    }
    return json({ error: error instanceof Error ? error.message : "Payment creation failed" }, 500);
  }
});
