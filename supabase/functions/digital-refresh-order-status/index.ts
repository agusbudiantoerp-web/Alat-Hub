import "jsr:@supabase/functions-js/edge-runtime.d.ts";

const allowedOrigins = new Set([
  "https://alathub.store",
  "https://www.alathub.store",
  "https://agusbudiantoerp-web.github.io",
]);
const env = (name: string) => Deno.env.get(name) ?? "";
const base = () => env("SUPABASE_URL").replace(/\/$/, "");
const cors = (origin: string) => ({
  "Access-Control-Allow-Origin": allowedOrigins.has(origin)
    ? origin
    : "https://alathub.store",
  "Access-Control-Allow-Headers":
    "authorization, x-client-info, apikey, content-type, x-supabase-api-version",
  "Access-Control-Allow-Methods": "POST, OPTIONS",
  "Content-Type": "application/json",
  "Vary": "Origin",
});
const json = (body: unknown, status = 200, origin = "") =>
  new Response(JSON.stringify(body), { status, headers: cors(origin) });

function envKey(mapName: string): string {
  try {
    const value = JSON.parse(env(mapName) || "{}");
    return typeof value.default === "string" ? value.default : "";
  } catch {
    return "";
  }
}
function serviceHeaders() {
  const modern = envKey("SUPABASE_SECRET_KEYS");
  const key = modern || env("SUPABASE_SERVICE_ROLE_KEY");
  return modern
    ? { apikey: key, "Content-Type": "application/json" }
    : {
      apikey: key,
      Authorization: "Bearer " + key,
      "Content-Type": "application/json",
    };
}
async function rest(path: string, init: RequestInit = {}) {
  const response = await fetch(base() + "/rest/v1/" + path, {
    ...init,
    headers: { ...serviceHeaders(), ...(init.headers ?? {}) },
  });
  const raw = await response.text();
  let data: any = null;
  try {
    data = raw ? JSON.parse(raw) : null;
  } catch {
    data = raw;
  }
  if (!response.ok) throw new Error(data?.message || "Database request failed");
  return data;
}
function mapStatus(status: any): string {
  const state = String(status.transaction_status || "").toLowerCase();
  const fraud = String(status.fraud_status || "").toLowerCase();
  if (state === "settlement") return "paid";
  if (state === "capture") {
    return fraud && fraud !== "accept"
      ? "review"
      : "paid";
  }
  if (["deny", "failure"].includes(state)) return "failed";
  if (state === "expire") return "expired";
  if (state === "cancel") return "cancelled";
  if (["refund", "partial_refund"].includes(state)) return "refunded";
  if (state === "pending") return "pending";
  return "review";
}
Deno.serve(async (req: Request) => {
  const origin = req.headers.get("origin") || "";
  if (origin && !allowedOrigins.has(origin)) {
    return new Response("Origin not allowed", { status: 403 });
  }
  if (req.method === "OPTIONS") {
    return new Response("ok", { headers: cors(origin) });
  }
  if (req.method !== "POST") {
    return json({ error: "Method not allowed" }, 405, origin);
  }

  const token = (req.headers.get("authorization") || "").replace(
    /^Bearer\s+/i,
    "",
  );
  const anonKey = envKey("SUPABASE_PUBLISHABLE_KEYS") ||
    env("SUPABASE_ANON_KEY");
  const adminKey = envKey("SUPABASE_SECRET_KEYS") ||
    env("SUPABASE_SERVICE_ROLE_KEY");
  const serverKey = env("MIDTRANS_SERVER_KEY");
  const isProduction = env("MIDTRANS_IS_PRODUCTION").toLowerCase() === "true";
  if (!token) return json({ error: "Silakan login kembali." }, 401, origin);
  if (!base() || !anonKey || !adminKey || !serverKey) {
    return json(
      { error: "Konfigurasi pemeriksaan pembayaran belum lengkap." },
      503,
      origin,
    );
  }

  try {
    const auth = await fetch(base() + "/auth/v1/user", {
      headers: { apikey: anonKey, Authorization: "Bearer " + token },
    });
    if (!auth.ok) {
      return json(
        { error: "Sesi login tidak valid. Silakan login kembali." },
        401,
        origin,
      );
    }
    const user = await auth.json();

    const body = await req.json().catch(() => ({}));
    const requestedId = typeof body.order_id === "string" ? body.order_id : "";
    if (requestedId && !/^[0-9a-f-]{36}$/i.test(requestedId)) {
      return json({ error: "Nomor pesanan tidak valid." }, 400, origin);
    }
    const filter = requestedId
      ? "id=eq." + encodeURIComponent(requestedId) + "&"
      : "";
    const orders = await rest(
      "digital_orders?" + filter + "buyer_user_id=eq." +
        encodeURIComponent(user.id) +
        "&payment_status=in.(pending,review)&select=id,provider_order_id,amount,payment_status&order=created_at.desc&limit=30",
    );

    const apiBase = isProduction
      ? "https://api.midtrans.com"
      : "https://api.sandbox.midtrans.com";
    const results: Array<
      { order_id: string; status: string; updated: boolean; message?: string }
    > = [];
    for (const order of orders || []) {
      const response = await fetch(
        apiBase + "/v2/" + encodeURIComponent(order.provider_order_id) +
          "/status",
        {
          headers: {
            Accept: "application/json",
            "Content-Type": "application/json",
            Authorization: "Basic " + btoa(serverKey + ":"),
          },
        },
      );
      const status = await response.json().catch(() => ({}));
      if (response.status === 404) {
        results.push({
          order_id: order.provider_order_id,
          status: "pending",
          updated: false,
          message: "Transaksi belum ditemukan di Midtrans.",
        });
        continue;
      }
      if (!response.ok || status.order_id !== order.provider_order_id) {
        console.error("Midtrans status lookup failed", {
          http_status: response.status,
          order_id: order.provider_order_id,
        });
        results.push({
          order_id: order.provider_order_id,
          status: "error",
          updated: false,
          message: "Midtrans belum dapat memeriksa transaksi ini.",
        });
        continue;
      }
      const remoteAmount = Math.round(Number(status.gross_amount) * 100);
      const localAmount = Math.round(Number(order.amount) * 100);
      if (!Number.isFinite(remoteAmount) || remoteAmount !== localAmount) {
        console.error("Midtrans amount mismatch", {
          order_id: order.provider_order_id,
        });
        results.push({
          order_id: order.provider_order_id,
          status: "error",
          updated: false,
          message: "Nominal transaksi tidak cocok; status tidak diubah.",
        });
        continue;
      }

      let next = mapStatus(status);
      // Never let an older pending/failed response downgrade an already paid order.
      if (
        order.payment_status === "paid" &&
        ["pending", "failed", "expired", "cancelled"].includes(next)
      ) next = "paid";
      const patch: Record<string, unknown> = {
        payment_status: next,
        midtrans_transaction_id: status.transaction_id || null,
        midtrans_transaction_status: status.transaction_status || null,
        midtrans_payment_type: status.payment_type || null,
        last_payment_event_at: new Date().toISOString(),
        updated_at: new Date().toISOString(),
      };
      if (next === "paid") patch.paid_at = new Date().toISOString();
      await rest(
        "digital_orders?id=eq." + encodeURIComponent(order.id) +
          "&buyer_user_id=eq." + encodeURIComponent(user.id),
        {
          method: "PATCH",
          headers: { Prefer: "return=minimal" },
          body: JSON.stringify(patch),
        },
      );
      results.push({
        order_id: order.provider_order_id,
        status: next,
        updated: true,
      });
    }
    return json(
      {
        success: true,
        checked: results.length,
        paid: results.filter((x) => x.status === "paid").length,
        pending: results.filter((x) => x.status === "pending").length,
        results,
        message: results.length
          ? "Pemeriksaan Midtrans selesai."
          : "Tidak ada pesanan yang perlu diperiksa.",
      },
      200,
      origin,
    );
  } catch (error) {
    console.error("digital-refresh-order-status", error);
    return json(
      {
        error: error instanceof Error
          ? error.message
          : "Pemeriksaan status gagal.",
      },
      500,
      origin,
    );
  }
});
