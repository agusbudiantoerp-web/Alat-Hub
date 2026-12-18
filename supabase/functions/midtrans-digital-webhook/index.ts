import "jsr:@supabase/functions-js/edge-runtime.d.ts";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const env = (name: string) => Deno.env.get(name) ?? "";
const base = () => env("SUPABASE_URL").replace(/\/$/, "");
function secretKey(): string {
  try { const parsed = JSON.parse(env("SUPABASE_SECRET_KEYS") || "{}"); if (typeof parsed.default === "string") return parsed.default; }
  catch { /* use legacy key below */ }
  return env("SUPABASE_SERVICE_ROLE_KEY");
}
function serviceHeaders(): Record<string, string> {
  const modernSecret = (() => { try { const p = JSON.parse(env("SUPABASE_SECRET_KEYS") || "{}"); return typeof p.default === "string" ? p.default : ""; } catch { return ""; } })();
  const key = modernSecret || env("SUPABASE_SERVICE_ROLE_KEY");
  return modernSecret ? { apikey: key, "Content-Type": "application/json" } : { apikey: key, Authorization: "Bearer " + key, "Content-Type": "application/json" };
}
async function rest(path: string, init: RequestInit = {}) {
  const response = await fetch(base() + "/rest/v1/" + path, { ...init, headers: { ...serviceHeaders(), ...(init.headers ?? {}) } });
  const body = await response.text(); let data: any = null;
  try { data = body ? JSON.parse(body) : null; } catch { data = body; }
  if (!response.ok) throw new Error(data?.message || "Database request failed");
  return data;
}
async function sha512(value: string) {
  const bytes = new TextEncoder().encode(value);
  const digest = await crypto.subtle.digest("SHA-512", bytes);
  return [...new Uint8Array(digest)].map(x => x.toString(16).padStart(2, "0")).join("");
}
function equal(a: string, b: string) {
  if (a.length !== b.length) return false;
  let diff = 0; for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}
Deno.serve(async (req: Request) => {
  if (req.method !== "POST") return json({ error: "Method not allowed" }, 405);
  const serverKey = env("MIDTRANS_SERVER_KEY"), signatureSecret = env("MIDTRANS_SIGNATURE_KEY"), adminKey = secretKey();
  if (!serverKey || !signatureSecret || !base() || !adminKey) return json({ error: "Webhook belum dikonfigurasi", missing_config: [!serverKey ? "MIDTRANS_SERVER_KEY" : "", !signatureSecret ? "MIDTRANS_SIGNATURE_KEY" : "", !base() ? "SUPABASE_URL" : "", !adminKey ? "SUPABASE_SECRET_KEYS/SUPABASE_SERVICE_ROLE_KEY" : ""].filter(Boolean) }, 503);
  try {
    const notice = await req.json();
    const required = ["order_id", "status_code", "gross_amount", "signature_key", "transaction_status"];
    if (required.some(k => notice[k] === undefined || notice[k] === null)) return json({ error: "Invalid notification" }, 400);
    const expected = await sha512(String(notice.order_id) + String(notice.status_code) + String(notice.gross_amount) + signatureSecret);
    if (!equal(expected.toLowerCase(), String(notice.signature_key).toLowerCase())) return json({ error: "Invalid signature" }, 401);

    const isProduction = env("MIDTRANS_IS_PRODUCTION").toLowerCase() === "true";
    const apiBase = isProduction ? "https://api.midtrans.com" : "https://api.sandbox.midtrans.com";
    const statusRes = await fetch(apiBase + "/v2/" + encodeURIComponent(String(notice.order_id)) + "/status", {
      headers: { Accept: "application/json", Authorization: "Basic " + btoa(serverKey + ":") },
    });
    const status = await statusRes.json().catch(() => ({}));
    if (!statusRes.ok || status.order_id !== notice.order_id) return json({ error: "Midtrans status verification failed" }, 502);

    const orders = await rest("digital_orders?provider_order_id=eq." + encodeURIComponent(String(notice.order_id)) + "&select=id,amount,payment_status");
    const order = orders?.[0];
    if (!order) return json({ error: "Order not found" }, 404);
    const cents = (v: unknown) => Math.round(Number(v) * 100);
    if (cents(status.gross_amount) !== cents(order.amount)) return json({ error: "Payment amount mismatch" }, 409);

    const transactionStatus = String(status.transaction_status || "");
    const fraud = String(status.fraud_status || "").toLowerCase();
    let next = "pending";
    if (["settlement", "capture"].includes(transactionStatus)) next = fraud && fraud !== "accept" ? "review" : "paid";
    else if (["deny", "failure"].includes(transactionStatus)) next = "failed";
    else if (transactionStatus === "expire") next = "expired";
    else if (transactionStatus === "cancel") next = "cancelled";
    else if (["refund", "partial_refund"].includes(transactionStatus)) next = "refunded";
    else if (transactionStatus === "pending") next = "pending";

    const eventPayload = {
      transaction_status: transactionStatus, payment_type: status.payment_type || null,
      status_code: status.status_code || null, gross_amount: status.gross_amount || null,
      fraud_status: status.fraud_status || null,
    };
    await rest("midtrans_notification_events", {
      method: "POST", headers: { Prefer: "resolution=ignore-duplicates,return=minimal" },
      body: JSON.stringify({
        provider_order_id: notice.order_id, transaction_id: status.transaction_id || null,
        transaction_status: transactionStatus, signature_valid: true, payload: eventPayload,
      }),
    });
    if (order.payment_status === "paid" && ["pending", "failed", "expired", "cancelled"].includes(next)) next = "paid";
    const patch: Record<string, unknown> = {
      payment_status: next, midtrans_transaction_id: status.transaction_id || null,
      midtrans_transaction_status: transactionStatus, midtrans_payment_type: status.payment_type || null,
      last_payment_event_at: new Date().toISOString(), updated_at: new Date().toISOString(),
    };
    if (next === "paid") patch.paid_at = new Date().toISOString();
    await rest("digital_orders?provider_order_id=eq." + encodeURIComponent(String(notice.order_id)), { method: "PATCH", body: JSON.stringify(patch) });
    return json({ success: true, order_id: notice.order_id, payment_status: next });
  } catch (error) {
    console.error("midtrans-digital-webhook", error);
    return json({ error: error instanceof Error ? error.message : "Webhook processing failed" }, 500);
  }
});
