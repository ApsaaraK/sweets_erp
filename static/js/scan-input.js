/**
 * static/js/scan-input.js
 * Reusable barcode-scan input behavior. Include once in base.html.
 */

function initScanInput({ inputId, lookupUrl, onResult, onError }) {
  const input = document.getElementById(inputId);
  if (!input) {
    console.error(`scan-input: no element with id "${inputId}"`);
    return;
  }

  function getCsrfToken() {
    const match = document.cookie.match(/csrftoken=([^;]+)/);
    return match ? match[1] : "";
  }

  input.addEventListener("keydown", function (event) {
    if (event.key !== "Enter") return;
    event.preventDefault();

    const code = input.value.trim();
    input.value = "";
    if (!code) return;

    fetch(lookupUrl, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRFToken": getCsrfToken() },
      body: JSON.stringify({ barcode: code }),
    })
      .then((response) => response.json().then((data) => ({ ok: response.ok, data })))
      .then(({ ok, data }) => {
        if (ok) { onResult(data); } else { (onError || console.error)(data.error || "Barcode not found."); }
      })
      .catch((err) => (onError || console.error)("Network error: " + err))
      .finally(() => input.focus());
  });

  document.addEventListener("click", (e) => {
    if (e.target.id !== inputId) input.focus();
  });

  input.focus();
}