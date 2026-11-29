// The pages' words that differ by domain variant (Contract F §F.5), one table per variant:
// `research` is today's wording, word for word; `legal` the wording for legal casework. The
// variant comes from /api/settings (settings.mjs `word`); until it answers, and when it fails,
// the research words stand. Most entries are the one noun a sentence swaps ("im Paper" → "im
// Dokument"); both nouns take the same article, so the sentence around them stays. Static texts
// of the HTML pages keep their research words in place and carry `data-t="<key>"`
// (applyWording); a key only `legal` has is such a text. Pure: no DOM, no fetch.

export const WORDING = {
  research: {
    paper: "Paper", // "im Paper", "diesem Paper", "das andere Paper", "kein Paper"
    papers: "Papers", // "dieses Papers", "eines Papers"
    work: "Werk", // "Zu Werk 2"
    works: "Werks", // "dieses Werks"
    worksIn: "Werken", // "in anderen Werken"
    library: "der Bibliothek", // "der Text der Bibliothek": what a quote is checked against
    thread: "Thread", // "aus einem Thread übergeben", "im Thread"
    agentNote: "Notiz eines Agenten",
    agentNotes: "Notizen von Agenten",
    agentComment: "Kommentar des Agenten",
    byAgent: "vom Agenten", // who wrote a Fassung
    chain: "Aussagenkette", // the chain page (/kette/<name>)
    agentChain: "Aussagenkette eines Agenten",
    inChain: "in der Forschungsbank", // where a Fassung was written
    noEntry: "kein Werk-Eintrag", // a chain's statement the Aussagewerk does not know
    noNote: "Keine Notiz geöffnet. Ein Agent legt eine JSON-Datei in den Notizordner des Viewers: eigener Text in Boxen, jede Box mit ihren Belegen im Format der Aussagewerk-Ernte (Paper, Zeichenbereich und Zitat, oder Tabellenzelle), und übergibt <code>#notiz=&lt;Dateiname&gt;</code>. Der Viewer prüft jedes Zitat gegen das Paper.",
  },
  legal: {
    paper: "Dokument",
    papers: "Dokuments",
    work: "Dokument",
    works: "Dokuments",
    worksIn: "Dokumenten",
    library: "des Dokuments",
    thread: "Gespräch",
    agentNote: "Notiz",
    agentNotes: "Notizen",
    agentComment: "Kommentar",
    byAgent: "vom Assistenten",
    chain: "Argumentkette",
    agentChain: "Argumentkette",
    inChain: "in der Argumentkette",
    noEntry: "kein Eintrag im Aussagewerk",
    noNote: "Keine Notiz geöffnet. Eine Notiz ist eine JSON-Datei im Notizordner des Viewers: eigener Text in Boxen, jede Box mit ihren Belegen (Dokument, Zeichenbereich und Zitat, oder Tabellenzelle); geöffnet wird sie mit <code>#notiz=&lt;Dateiname&gt;</code>. Der Viewer prüft jedes Zitat gegen das Dokument.",
    // home.html, in place of its research sentence
    "home.multi": "mehrere Dokumente in einem Scroll, etwa die Teile einer Akte",
  },
};

// One word of a variant; a key the variant lacks keeps its research word, an unknown key itself.
export const wordOf = (variant, key) => WORDING[variant]?.[key] ?? WORDING.research[key] ?? key;

// The static texts of a page in the variant's words: every element with `data-t` whose key the
// variant names. The values are this file's own, so they go in as markup.
export function applyWording(root, variant) {
  const table = WORDING[variant] ?? WORDING.research;
  for (const el of root.querySelectorAll("[data-t]")) {
    if (el.dataset.t in table) el.innerHTML = table[el.dataset.t];
  }
}
