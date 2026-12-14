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
    if (btn) { const t = btn.textContent; btn.textContent = "copiado ✓"; setTimeout(() => btn.textContent = t, 1500); }
  } catch (e) { alert("não foi possível copiar"); }
}

function fmtCredits(n) { return (n ?? 0).toLocaleString("pt-BR"); }

// tool playground: run a tool call from the web UI (session cookie auth)
async function runTool(slug, outId) {
  const out = document.getElementById(outId);
  let params = {};
  const paramsEl = document.getElementById(outId + "-params");
  if (paramsEl && paramsEl.value.trim()) {
    try { params = JSON.parse(paramsEl.value); }
    catch (e) { out.className = "output err"; out.textContent = "JSON inválido: " + e.message; return; }
  }
  out.style.display = "block";
  out.className = "output"; out.textContent = "executando…";
  const res = await tbPost("/api/v1/tools/" + slug + "/call", { params });
  const data = await res.json();
  if (res.status === 402) {
    out.className = "output p402";
    out.textContent = "⚡ PAYMENT REQUIRED (HTTP 402 — x402)\n" +
      JSON.stringify(data, null, 2) +
      "\n\n→ faça login e compre créditos no dashboard, ou chame POST /api/v1/billing/topup";
    return;
  }
  if (res.ok) {
    out.className = "output ok";
    out.textContent = "✓ OK — custo: " + data.cost_credits + " créditos\n\n" +
      JSON.stringify(data.result, null, 2);
  } else {
    out.className = "output err";
    out.textContent = "✗ HTTP " + res.status + "\n" + JSON.stringify(data, null, 2);
  }
}

// buy a top-up pack (demo mode: instant credits)
async function buyPack(idx, btn) {
  btn.disabled = true; btn.textContent = "processando…";
  const res = await tbPost("/api/v1/billing/topup", { pack_index: idx });
  const data = await res.json();
  if (res.ok) {
    btn.textContent = "✓ +" + fmtCredits(data.credits) + " créditos";
    setTimeout(() => location.reload(), 900);
  } else {
    btn.disabled = false;
    btn.textContent = res.status === 503 ? "pagamentos em breve" : "erro — tente de novo";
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
