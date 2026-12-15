import {useCallback, useRef, useState} from 'react';
import {mutnovsky} from './article.mjs';
import {ExaRateLimit, fetchContents, storedContents} from './article-store.mjs';
import {summarize} from './article-summary.mjs';

// Requests belong to the reviewed source, even when the user selects another row.
export function useArticleRequests() {
  const [contents, setContents] = useState();
  const [fetchState, setFetchState] = useState({note: '', limited: false});
  const [summaryState, setSummaryState] = useState('idle');
  const inFlight = useRef(false);

  const reload = useCallback(() => {
    const current = storedContents(mutnovsky.url);
    setContents(current);
    return current;
  }, []);

  async function retrieve() {
    if (inFlight.current || contents || fetchState.limited) return;
    inFlight.current = true;
    setFetchState({note: 'Getting text from Exa…', pending: true});
    try {
      setContents(await fetchContents(mutnovsky.url));
      setFetchState({note: ''});
      setSummaryState('idle');
    } catch (error) {
      setFetchState({note: error.message, limited: error instanceof ExaRateLimit});
    } finally {
      inFlight.current = false;
    }
  }

  async function makeSummary() {
    if (inFlight.current || !contents || contents.summary) return;
    inFlight.current = true;
    setSummaryState('pending');
    try {
      await summarize(contents);
      setSummaryState('idle');
    } catch {
      setSummaryState('failed');
    } finally {
      reload();
      inFlight.current = false;
    }
  }

  function readerUpdate(opened) {
    if (opened.url !== mutnovsky.url) return '';
    if (!opened.reading) return contents ? 'Text ready · Esc then Enter' : fetchState.note;
    if (opened.reading.summary) return '';
    if (contents?.summary) return 'Summary ready · Esc then Enter';
    if (summaryState === 'pending') return 'Summary pending · Local';
    if (summaryState === 'failed') return 'No summary · Esc to retry';
    return '';
  }

  const pending = fetchState.pending || summaryState === 'pending';
  return {
    contents, reload, readerUpdate, retrieve, makeSummary, summaryState, pending,
    canRequest: !pending && !fetchState.limited,
    fetchNote: fetchState.note,
  };
}
