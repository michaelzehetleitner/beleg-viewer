// Waiting-room wordings, owner edits and guarded hand-over to the Aussagewerk door.
import { SETTINGS, word } from "./settings.mjs";

export const esc = (s) =>
  String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

// A Fassung by this viewer's owner (the profile's owner_token; legacy installations may use mz) is "von dir".
const by = (token) => (token && token === SETTINGS.owner_token ? "von dir"
  : { agent: word("byAgent") }[token] ?? token ?? "?");
const where = (place) => ({ werkbank: "an der Werkbank", viewer: "im Beleg-Viewer",
  forschungsbank: word("inChain"), thread: `im ${word("thread")}` })[place] ?? place;

// "Fassung 3 · von dir · im Beleg-Viewer (Notiz x) · 2026-09-30 12:27:28 UTC", as the Werkbank says it.
export function describe(f) {
  const parts = [`Fassung ${f.wording}`, by(f.by)];
  parts.push(f.where ? `${where(f.where)}${f.where_detail ? ` (${f.where_detail})` : ""}` : "aus der Liste");
  if (f.at) parts.push(f.at.replace("T", " ").replace("Z", " UTC"));
  return parts.join(" · ");
}

export const draftKey = (draft) => `${draft.list}#${draft.label}`;

// Per draft: {open, text, base: {wording, text}, conflict: newer Fassung | null, message, bad, busy}.
export const EDITS = new Map();

// Every Fassung before the current one, oldest first (the list's own first), folded.
export function foldHtml(wordings) {
  const earlier = (wordings ?? []).slice(0, -1);
  if (!earlier.length) return "";
  return `<details class="fz-fold"><summary>Frühere Fassungen (${earlier.length})</summary><ol>${earlier
    .map((f) => `<li><span class="fz-head">${esc(describe(f))}</span><span class="fz-old"${f.text_lang ? ` lang="${esc(f.text_lang)}"` : ""}>${esc(f.text)}</span></li>`)
    .join("")}</ol></details>`;
}

// Save is offered once the text differs from the Fassung it builds on, and not while a newer
// Fassung stands unanswered (the owner first builds on it).
const saveable = (edit) => !edit.busy && !edit.conflict && edit.text.trim() !== "" && edit.text.trim() !== edit.base.text;

// The sentence with its Fassungen. `readHtml` is the sentence as the page shows it (tinted on
// the chain page); an open editor replaces it with a text field. Read-only drafts (entered,
// replaced, closed, or a door without Fassungen) show their state and the fold only.
export function sentenceHtml(draft, readHtml, edits = EDITS) {
  const key = draftKey(draft);
  const edit = edits.get(key);
  const current = (draft.wordings ?? []).at(-1);
  // The current Fassung with who wrote it, where and when, as the Werkbank names it.
  const line = `${esc(draft.state_text ?? "")}${current ? ` · ${esc(describe(current))}` : draft.wording ? ` · Fassung ${draft.wording}` : ""}`;
  const message = edit?.message ? `<div class="fz-msg${edit.bad ? " warn" : ""}" role="status">${esc(edit.message)}</div>` : "";
  const conflict = edit?.conflict
    ? `<div class="fz-conflict" role="status">Inzwischen gibt es eine neuere Fassung, ${esc(describe(edit.conflict))}:
        <div class="fz-newer">${esc(edit.conflict.text)}</div>Nichts gespeichert. Dein Text steht noch im Feld.
        <div><button type="button" class="fz-take">Auf Fassung ${esc(edit.conflict.wording)} aufbauen</button></div></div>` : "";
  if (!draft.editable || !edit?.open) {
    const button = draft.editable ? `<button type="button" class="fz-edit">Satz ändern</button>` : "";
    return `<div class="fz" data-fz="${esc(key)}">${readHtml}<div class="fz-bar"><span class="fz-state">${line}</span>${button}</div>${message}${foldHtml(draft.wordings)}</div>`;
  }
  return `<div class="fz open" data-fz="${esc(key)}"><textarea class="fz-text" rows="3" aria-label="Satz, neue Fassung auf Grundlage von Fassung ${esc(edit.base.wording)}"${draft.text_lang ? ` lang="${esc(draft.text_lang)}"` : ""}>${esc(edit.text)}</textarea>
    <div class="fz-bar"><button type="button" class="fz-save"${saveable(edit) ? "" : " disabled"}>Fassung speichern</button><button type="button" class="fz-cancel">Abbrechen</button><span class="fz-state">auf Grundlage von Fassung ${esc(edit.base.wording)}</span></div>${conflict}${message}${foldHtml(draft.wordings)}</div>`;
}

// What the page posts; the server adds by: <owner token> and where_detail, and checks that its
// note or chain names this draft.
export function requestBody(draft, edit, page) {
  const body = { list: draft.list, label: draft.label, based_on: edit.base.wording, text: edit.text.trim(), where: page.where };
  if (draft.text_lang) body.text_lang = draft.text_lang;
  body[page.where === "viewer" ? "note" : "chain"] = page.name;
  return body;
}

// The door's answer (or the server's refusal) as the page takes it.
export function outcome(status, body) {
  const state = body?.state;
  if (status === 200 && state === "written") return { kind: "written", current: body.current, message: `Gespeichert als Fassung ${body.current.wording}; die frühere steht im Verlauf.` };
  if (status === 200 && state === "unchanged") return { kind: "unchanged", message: "Unverändert: der Satz gleicht der aktuellen Fassung; nichts gespeichert." };
  if (state === "conflict" && body.current) return { kind: "conflict", current: body.current, message: "" };
  const why = (body?.problems ?? []).join("; ") || body?.error || `HTTP ${status}`;
  // An entered, replaced or closed draft, or a list gone: the page reads it again and shows so.
  return { kind: "failed", message: `Nicht gespeichert: ${why}`, reload: state === "refused" || state === "missing" };
}

// Events on `root` (delegated, wired once): open, type, save, cancel, build on a newer Fassung.
// `draftOf(key)` gives the draft as last loaded; `rerender()` draws the page from its data and
// EDITS; `reload()` reads the page's data again after a Fassung was written.
export function wireFassungen(root, { page, draftOf, rerender, reload, fetchImpl = fetch }) {
  if (root.dataset.fzWired) return;
  root.dataset.fzWired = "1";
  const keyOf = (el) => el.closest("[data-fz]")?.dataset.fz;
  const focus = (key) => requestAnimationFrame(() => {
    const field = root.querySelector(`[data-fz="${CSS.escape(key)}"] .fz-text`);
    if (field) { field.focus(); field.setSelectionRange(field.value.length, field.value.length); }
  });
  root.addEventListener("input", (e) => {
    if (!e.target.matches(".fz-text")) return;
    const edit = EDITS.get(keyOf(e.target));
    if (!edit) return;
    edit.text = e.target.value;
    const save = e.target.closest(".fz").querySelector(".fz-save");
    if (save) save.disabled = !saveable(edit);
  });
  root.addEventListener("click", async (e) => {
    const button = e.target.closest(".fz-edit, .fz-cancel, .fz-save, .fz-take");
    if (!button) return;
    e.stopPropagation();
    const key = keyOf(button);
    const draft = draftOf(key);
    if (!draft) return;
    if (button.matches(".fz-edit")) {
      EDITS.set(key, { open: true, text: draft.text ?? "", base: { wording: draft.wording, text: draft.text ?? "" }, conflict: null, message: "", bad: false });
      rerender();
      focus(key);
      return;
    }
    const edit = EDITS.get(key);
    if (!edit) return;
    if (button.matches(".fz-cancel")) {
      EDITS.delete(key);
      rerender();
      return;
    }
    if (button.matches(".fz-take")) {
      edit.base = { wording: edit.conflict.wording, text: edit.conflict.text };
      edit.conflict = null;
      edit.message = `Grundlage jetzt Fassung ${edit.base.wording}; speichere erneut.`;
      edit.bad = false;
      rerender();
      focus(key);
      return;
    }
    edit.busy = true;
    button.disabled = true;
    let result;
    try {
      const res = await fetchImpl("/api/fassung", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Beleg-Viewer": "1" },
        body: JSON.stringify(requestBody(draft, edit, page)),
      });
      result = outcome(res.status, await res.json().catch(() => ({})));
    } catch (error) {
      result = { kind: "failed", message: `Nicht gespeichert: ${error.message}` };
    }
    edit.busy = false;
    if (result.kind === "written" || result.kind === "unchanged") {
      EDITS.set(key, { open: false, text: "", base: edit.base, conflict: null, message: result.message, bad: false });
      if (result.kind === "written") await reload();
      else rerender();
      return;
    }
    edit.conflict = result.kind === "conflict" ? result.current : null;
    edit.message = result.message;
    edit.bad = result.kind === "failed";
    if (result.reload) await reload();
    else rerender();
  });
}
