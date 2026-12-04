// Deterministic message routing rules for the before_dispatch hook (no LLM).
// Keep LIST_ALIAS_RE in sync with LIST_ALIASES in bridges/jobsearch_bridge.py.

// job-search's own command verbs (telegram_inbox.parse). Authorization semantics live there.
// A job command is a verb followed by NOTHING BUT shortlist numbers ("apply to 1, 3", "skip 2"), or a bare list verb.
// 2026-11-11: "hayır sana 2 tane dedim ya 20 dakika sonra..." started with "hayır", contained digits, and skipped
// two shortlist items. Ordinary sentences must never reach the job-search bridge.
export const JOB_RE = /^\s*(?:(?:apply|başvur|basvur|select|seç|sec|skip|geç|gec|no|hayır|hayir)(?:\s+to)?\s+\d{1,2}(?:\s*(?:,|ve|and)?\s*\d{1,2})*|list|liste|shortlist)\s*[.!]*\s*$/i;

// Natural requests for the shortlist → routed to the bridge, which maps them to read-only "liste".
export const LIST_ALIAS_RE = new RegExp(
  "^\\s*(jarvis[,\\s]+)?(" +
    "listele|listeyi göster|liste göster|listeyi at|kısa liste(yi)?( göster)?|shortlisti? göster|" +
    "(bugünkü |yeni |son )?(iş )?ilan(lar|ları)?(ı|ını|ları|larını)?( göster| listele| neler| ne var)?|" +
    "(bugün )?hangi ilanlar var|iş listesi(ni)?( göster)?" +
    ")\\s*[.!?]*\\s*$",
  "i",
);

export const REMEMBER_RE = /^\s*(hatırla|hatirla|unutma|remember)\s*[:,\-–]\s*([\s\S]+)$/i;
export const PENDING_RE = /^\s*(jarvis[,\s]*)?(bekleyenler|bekleyen konular|anlat|anlat bakalım|kaldığımız yerden)\s*[.!?]*\s*$/i;
export const AWAY_RE = /(dışarıdayım|disaridayim|dışardayım|sonra konuşalım|sonra konusalim|bilgisayara geç(ince|tiğimde)|mac'?e geç(ince|tiğimde)|şu an müsait değilim)/i;

export const isJobCommand = (body: string) => JOB_RE.test(body) || LIST_ALIAS_RE.test(body);
