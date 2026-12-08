const SEARCH_FASTA_KEY = "mrdb:identify-search-fasta";
const JOB_KEY = "mrdb:identify-job";
let currentJobId: string | null = null;

export function storeSearchFasta(query: string): void {
  const text = query.trim();
  try {
    if (!text) sessionStorage.removeItem(SEARCH_FASTA_KEY);
    else sessionStorage.setItem(SEARCH_FASTA_KEY, text.startsWith(">") ? text : `>query\n${text}`);
  } catch {
    // Navigation still works when this tab cannot use session storage.
  }
}

export function takeSearchFasta(): string | null {
  try {
    const fasta = sessionStorage.getItem(SEARCH_FASTA_KEY);
    sessionStorage.removeItem(SEARCH_FASTA_KEY);
    return fasta;
  } catch {
    return null;
  }
}

export function rememberIdentifyJob(id: string): void {
  currentJobId = id;
  try {
    sessionStorage.setItem(JOB_KEY, id);
  } catch {
    // The result can still be opened in this page when storage is unavailable.
  }
}

export function recallIdentifyJob(): string | null {
  if (currentJobId) return currentJobId;
  try {
    return sessionStorage.getItem(JOB_KEY);
  } catch {
    return null;
  }
}
