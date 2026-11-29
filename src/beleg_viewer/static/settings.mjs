// What the pages take from the viewer's profile (Contract F), read once from /api/settings and
// from nowhere else: the Werkbank's address, who owns this viewer (`owner_token`, the `by` of
// the owner's Fassungen; `name` for labels), the search modes offered and whether costs are
// shown (`embeddings`), the domain variant. No port, token or name is written here: until the
// answer comes, and when it fails, a page offers no hand-over and lexical search only, shows no
// costs and names nobody. The variant picks the pages' words (wording.mjs); without an answer
// they are the research words.
import { wordOf } from "./wording.mjs";

const NONE = {
  werkbank: null, hand_over: null, owner_token: null, name: null,
  embeddings: "off", modes: ["lexical"], variant: "research",
};

export const SETTINGS = { ...NONE, error: null };

// An answer of /api/settings, taken key by key (an unknown key is ignored, a missing one stays
// as it was before any answer).
export function applySettings(answer = {}) {
  for (const key of Object.keys(NONE)) SETTINGS[key] = answer[key] ?? NONE[key];
  SETTINGS.error = null;
  return SETTINGS;
}

export async function loadSettings(fetchImpl = globalThis.fetch) {
  try {
    const response = await fetchImpl("/api/settings", { headers: { Accept: "application/json" } });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    applySettings(await response.json());
  } catch (error) {
    SETTINGS.error = `Einstellungen des Viewers nicht gelesen: ${error.message}`;
  }
  return SETTINGS;
}

// Costs (tokens, dollars, the pages' cost lines) are shown only where meaning search can spend.
export const showsCosts = () => SETTINGS.embeddings === "openai";

// A word of the page in the profile's domain variant (wording.mjs), looked up when it is shown.
export const word = (key) => wordOf(SETTINGS.variant, key);
