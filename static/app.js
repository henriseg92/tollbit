// Tollbit front-end helpers
async function tbPost(path, body) {
  const opts = {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
  };
  if (body !== undefined) opts.body = JSON.stringify(body);
  return fetch(path, opts);
}

async function copyText(text, btn) {
  try {
    await navigator.clipboard.writeText(text);
    if (btn) { const t = btn.textContent; btn.textContent = (window.TB_I18N || {}).copied || "✓"; setTimeout(() => btn.textContent = t, 1500); }
  } catch (e) { window.prompt("Ctrl+C", text); }
}

function fmtCredits(n) { return (n ?? 0).toLocaleString(document.documentElement.lang || "en"); }

// tool playground: run a tool call from the web UI (session cookie auth)
async function runTool(slug, outId) {
  const out = document.getElementById(outId);
  let params = {};
  const paramsEl = document.getElementById(outId + "-params");
  if (paramsEl && paramsEl.value.trim()) {
    try { params = JSON.parse(paramsEl.value); }
    catch (e) { out.style.display = "block"; out.className = "output err"; out.textContent = "JSON: " + e.message; return; }
  }
  out.style.display = "block";
  out.className = "output"; out.textContent = "…";
  const res = await tbPost("/api/v1/tools/" + encodeURIComponent(slug) + "/call", { params });
  const data = await res.json().catch(() => ({}));
  if (res.status === 402) {
    out.className = "output p402";
    out.textContent = "⚡ PAYMENT REQUIRED (HTTP 402 — x402)\n" +
      JSON.stringify(data, null, 2) +
      "";
    return;
  }
  if (res.ok) {
    out.className = "output ok";
    out.textContent = "✓ 200 OK · cost_credits: " + data.cost_credits + "\n\n" +
      JSON.stringify(data.result, null, 2);
  } else {
    out.className = "output err";
    out.textContent = "✗ HTTP " + res.status + "\n" + JSON.stringify(data, null, 2);
  }
}

// buy a top-up pack: Stripe -> go to the hosted checkout; demo mode -> instant credits
async function buyPack(idx, btn) {
  btn.disabled = true; btn.textContent = "…";
  const res = await tbPost("/api/v1/billing/topup", { pack_index: idx });
  const data = await res.json();
  if (res.ok && data.checkout_url && data.checkout_url.startsWith("https://checkout.stripe.com/")) {
    location.href = data.checkout_url;
  } else if (res.ok && data.provider === "demo") {
    btn.textContent = "✓ +" + fmtCredits(data.credits + (data.bonus_credits || 0));
    setTimeout(() => location.reload(), 900);
  } else {
    btn.disabled = false;
    btn.textContent = "HTTP " + res.status;
  }
}

// prefill referral code from ?ref=
document.addEventListener("DOMContentLoaded", () => {
  const refInput = document.getElementById("referral_code");
  if (refInput) {
    const m = location.search.match(/[?&]ref=([^&]*)/);
    if (m) refInput.value = decodeURIComponent(m[1]);
  }
});
