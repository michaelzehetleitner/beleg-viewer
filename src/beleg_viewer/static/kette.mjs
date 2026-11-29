// Argument-chain page: evidence cards beside justification blocks, conclusion last.
import { mountCards } from "./kette-cards.mjs";
import { blockCards, blockHtml, esc, legendHtml } from "./kette-render.mjs";
import { draftKey, wireFassungen } from "./fassung.mjs";
import { SETTINGS, loadSettings, showsCosts, word } from "./settings.mjs";
import { applyWording } from "./wording.mjs";

const NAME = decodeURIComponent((location.pathname.match(/^\/kette\/([^/]+)/) || [])[1] || "");
const $ = (s) => document.querySelector(s);

function costLine(data) {
  const c = data.cost;
  const n = data.counts;
  return `Gelesen: Aussagewerk ${c.door_calls ? `${c.door_ms} ms (statement show, ${c.door_calls} Aufruf)` : "—"} · `
    + `Warteraum ${c.waiting_calls ? `${c.waiting_ms} ms (${c.waiting_calls} Liste${c.waiting_calls > 1 ? "n" : ""})` : "—"} · `
    + `Belegwerk ${c.text_reads} Text-, ${c.table_reads} Tabellen-, ${c.locate_reads} Seitenlesungen in ${c.check_ms} ms · `
    + `gesamt ${c.total_ms} ms · ${n.rows} Zeilen, ${n.belege} Belege${n.mismatch ? `, ${n.mismatch} abweichend` : ""}. `
    + `Nichts wird gespeichert; jede Ansicht liest neu.`;
}

let DATA = null;
let cards = null;

function render(data) {
  document.title = `${data.title} · ${word("chain")}`;
  $("#k-file").textContent = data.file;
  $("#k-title").textContent = data.title;
  $("#k-origin").textContent = data.origin || "";
  $("#k-warnings").innerHTML = (data.warnings ?? []).map((w) => `<div class="k-warning">${esc(w)}</div>`).join("");
  $("#k-legend").innerHTML = legendHtml(data.families);
  const byKey = Object.fromEntries(data.rows.map((r) => [r.key, r]));
  $("#k-blocks").innerHTML = data.blocks.length
    ? data.blocks.map((b, i) => blockHtml(b, i + 1, byKey, data.conclusion, data.families)).join("")
    : `<p class="k-hint">Die Kette hat keinen Block: keine ihrer Aussagen hat einen eingehenden Übergang, und sie hat keine Folgerung.</p>`;
  $("#k-cost").hidden = !showsCosts(); // the profile's features.embeddings (settings.mjs)
  $("#k-cost").textContent = showsCosts() ? costLine(data) : "";
  const stage = $("#k-stage");
  const toggle = $("#k-toggle-cards");
  cards = mountCards(stage, blockCards(data));
  toggle.disabled = !cards.count;
  toggle.setAttribute("aria-pressed", String(!!cards.count && !stage.classList.contains("no-cards")));
  toggle.title = cards.count ? "Belegkarten neben den Zeilen, mit Linien zu ihrer Zeile" : "Keine Zeile dieser Kette hat Belege";
}

async function load() {
  const res = await fetch(`/api/kette/${encodeURIComponent(NAME)}`);
  const data = await res.json();
  if (!res.ok) throw new Error(data.error ?? `HTTP ${res.status}`);
  return data;
}

// The drafts of the chain its owner may write a new Fassung of: its ref rows and a ref conclusion.
function draftOf(key) {
  const drafts = [...DATA.rows.map((r) => r.draft), DATA.conclusion?.draft].filter(Boolean);
  return drafts.find((d) => draftKey(d) === key);
}

async function boot() {
  try {
    const settings = loadSettings().then(() => applyWording(document, SETTINGS.variant));
    [DATA] = await Promise.all([load(), settings]);
    const stage = $("#k-stage");
    const toggle = $("#k-toggle-cards");
    stage.classList.toggle("no-cards", !window.matchMedia("(min-width: 1100px)").matches);
    toggle.addEventListener("click", () => {
      const on = stage.classList.toggle("no-cards");
      toggle.setAttribute("aria-pressed", String(!on));
      cards?.layout();
    });
    render(DATA);
    wireFassungen($(".k-main"), {
      page: { where: "forschungsbank", name: NAME },
      draftOf,
      rerender: () => render(DATA),
      reload: async () => {
        try {
          DATA = await load();
        } catch (error) {
          $("#k-warnings").insertAdjacentHTML("afterbegin", `<div class="k-warning">Die Kette ließ sich nicht neu lesen: ${esc(error.message)}</div>`);
        }
        render(DATA);
      },
    });
  } catch (error) {
    $("#k-title").textContent = NAME || word("chain");
    document.querySelectorAll("#k-stage, #k-legend, #k-warnings").forEach((el) => { el.hidden = true; });
    const box = $("#k-error");
    box.hidden = false;
    box.textContent = `Die Kette kann nicht gezeigt werden: ${error.message}`;
  }
}

boot();
