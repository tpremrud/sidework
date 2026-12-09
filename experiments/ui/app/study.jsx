"use client";

import { useEffect, useRef, useState } from "react";

const names = { first: "Layout A", second: "Layout B", either: "No preference" };
const shapeNames = { tiles: "Photo grid", rows: "Comparison list" };
const views = ["first", "second"];

function readLocation() {
  const query = new URLSearchParams(window.location.search);
  return {
    view: query.get("view") === "second" ? "second" : "first",
    item: query.get("item") || "",
    query: query.get("q") || "",
    run: query.get("run") || "",
  };
}

function href(run, view, query, item = "") {
  const params = new URLSearchParams({ run, view });
  if (query) params.set("q", query);
  if (item) params.set("item", item);
  return `?${params}`;
}

function follow(event, navigate) {
  if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
  event.preventDefault();
  navigate();
}

export default function Study({ runId, task, products }) {
  const [location, setLocation] = useState(null);
  const [search, setSearch] = useState("");
  const [session, setSession] = useState(null);
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);
  const [choice, setChoice] = useState("");
  const [load, setLoad] = useState(0);
  const detailHeading = useRef(null);
  const resultsHeading = useRef(null);
  const returnFocus = useRef("");
  const view = location?.view ?? "first";
  const query = location?.query ?? "";
  const item = products.find(({ id }) => id === location?.item);
  const active = session && {
    ...session.data,
    shape: session.view === view ? session.data.shape : session.data.shape === "tiles" ? "rows" : "tiles",
  };

  useEffect(() => {
    function sync() {
      const next = readLocation();
      setLocation(next);
      setSearch(next.query);
      setError("");
    }
    sync();
    window.addEventListener("popstate", sync);
    return () => window.removeEventListener("popstate", sync);
  }, []);

  const ready = Boolean(location);
  useEffect(() => {
    if (!ready) return;
    const abort = new AbortController();
    async function loadSession() {
      const response = await fetch("/api/study?view=first", { signal: abort.signal });
      if (!response.ok) throw new Error("Could not load the study.");
      setSession({ view: "first", data: await response.json() });
    }
    const request = navigator.locks
      ? navigator.locks.request("room-study-session", { signal: abort.signal }, loadSession)
      : loadSession();
    request.catch((exception) => {
      if (exception.name !== "AbortError") setError("Could not load the study. Try again.");
    });
    return () => abort.abort();
  }, [ready, load]);

  useEffect(() => {
    if (!active) return;
    if (item) {
      detailHeading.current?.focus();
      returnFocus.current = item.id;
    } else if (returnFocus.current) {
      (document.getElementById(`product-${returnFocus.current}`) ?? resultsHeading.current)?.focus();
      returnFocus.current = "";
    }
  }, [active?.shape, item, view]);

  function navigate(next, state = null, replace = false) {
    window.history[replace ? "replaceState" : "pushState"](state, "", next);
    const route = readLocation();
    setLocation(route);
    setSearch(route.query);
    setError("");
  }

  function closeDetail() {
    if (window.history.state?.studyDetail) window.history.back();
    else navigate(href(runId, view, query), null, true);
  }

  async function submit(action, value) {
    setPending(true);
    setError("");
    try {
      const response = await fetch("/api/study", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          action, run: runId, view, ...(action === "vote" ? { choice: value } : { product: value }),
        }),
      });
      const next = await response.json();
      if (next.shape) setSession({ view, data: next });
      if (!response.ok) setError(next.message);
    } catch {
      setError("Could not confirm the save. Try again.");
    } finally {
      setPending(false);
    }
  }

  const terms = query.toLowerCase().split(/[^a-z0-9]+/).filter(Boolean);
  const results = products.filter((product) => {
    const text = `${product.title} ${product.kind} ${product.color} sofa`.toLowerCase();
    return terms.every((term) => text.includes(term));
  });
  const missing = location && ((location.item && !item) || (location.run && location.run !== runId));
  const completed = active?.completions[view];
  const other = view === "first" ? "second" : "first";

  return (
    <main className="shell">
      <header className="masthead">
        <div className="intro">
          <div className="eyebrow">Product search study</div>
          <h1>Room for a sofa</h1>
          <p>{task}</p>
        </div>
        <nav className="switcher" aria-label="Layouts">
          {views.map((key) => (
            <a key={key} href={href(runId, key, query)} aria-current={key === view ? "page" : undefined}
              onClick={(event) => follow(event, () => navigate(href(runId, key, query)))}>
              {names[key]}
            </a>
          ))}
        </nav>
      </header>

      {missing ? (
        <section className="notice">
          <h2>This product link is unavailable</h2>
          <a href={href(runId, view, "")} onClick={(event) => follow(event, () => navigate(href(runId, view, "")))}>
            Browse the current catalog
          </a>
        </section>
      ) : !active ? (
        <section className="notice" aria-live="polite">
          {error || "Loading products…"}
          {error && <button onClick={() => { setError(""); setLoad(load + 1); }}>Try again</button>}
        </section>
      ) : item ? (
        <section className="detail" onKeyDown={(event) => {
          if (event.key === "Escape" && !pending) closeDetail();
        }}>
          <button className="back" onClick={closeDetail}>← Back to results</button>
          <div className="detail-content">
            <ProductPhoto product={item} />
            <div className="detail-copy">
              <p className="eyebrow">{item.kind}</p>
              <h2 ref={detailHeading} tabIndex={-1}>{item.name}</h2>
              <dl className="specs">
                <div><dt>Color</dt><dd>{item.color}</dd></div>
                <div><dt>Width</dt><dd>{item.width} in</dd></div>
              </dl>
              <button className="primary" disabled={pending || Boolean(completed)}
                onClick={() => submit("complete", item.id)}>
                {completed ? "Task completed" : pending ? "Saving…" : "Choose this item"}
              </button>
              {completed && <p role="status">Saved {products.find(({ id }) => id === completed)?.name} for {names[view]}.</p>}
              {error && <p role="alert" className="error">{error}</p>}
              <a className="source-link" href={item.photoSource}>Catalog photo · Amazon.com</a>
            </div>
          </div>
        </section>
      ) : (
        <section aria-labelledby="results-heading">
          <form className="search" onSubmit={(event) => {
            event.preventDefault();
            navigate(href(runId, view, search.trim()));
          }}>
            <label htmlFor="search">Search sofas</label>
            <div className="search-input">
              <input id="search" type="search" value={search} placeholder="Try denim blue"
                onChange={(event) => setSearch(event.target.value)} />
              <button className="primary" type="submit">Search</button>
            </div>
          </form>
          <div className="results-heading">
            <h2 id="results-heading" ref={resultsHeading} tabIndex={-1}>
              {results.length} {results.length === 1 ? "result" : "results"}
            </h2>
            {completed && <span role="status">Task completed</span>}
          </div>
          {results.length ? (
            <ul className={`results ${active.shape}`} data-layout={active.shape}>
              {results.map((product) => {
                const link = href(runId, view, query, product.id);
                return (
                  <li key={product.id}>
                    <a id={`product-${product.id}`} className="product" href={link}
                      aria-label={`View ${product.name}`}
                      onClick={(event) => follow(event, () => navigate(link, { studyDetail: true }))}>
                      <ProductPhoto product={product} />
                      <div className="product-copy">
                        <h3>{product.name}</h3>
                        <p>{product.color}</p>
                      </div>
                      <span className="width">{product.width} in</span>
                      <span className="arrow" aria-hidden="true">↗</span>
                    </a>
                  </li>
                );
              })}
            </ul>
          ) : (
            <div className="notice">
              <p>No sofas match “{query}”.</p>
              <button onClick={() => navigate(href(runId, view, ""))}>Clear search</button>
            </div>
          )}
        </section>
      )}

      {active && !missing && (
        <section className="ballot" aria-labelledby="vote-heading">
          <div>
            <h2 id="vote-heading">Which layout helped you choose?</h2>
            {!active.ballot && <p>Choose an item that fits the brief in both layouts to vote.</p>}
          </div>
          {active.ballot ? (
            <div role="status" className="receipt">
              <strong>Preference saved · {names[active.ballot]}</strong>
              <p>Layout A was the {shapeNames[active.layouts.first].toLowerCase()}. Layout B was the {shapeNames[active.layouts.second].toLowerCase()}. Both were built for the same SideWork study.</p>
            </div>
          ) : active.completions.first && active.completions.second ? (
            <form onSubmit={(event) => { event.preventDefault(); submit("vote", choice); }}>
              <fieldset disabled={pending}>
                <legend className="visually-hidden">Your preference</legend>
                {Object.entries(names).map(([value, name]) => (
                  <label key={value} className="choice">
                    <input type="radio" name="layout" value={value} checked={choice === value}
                      onChange={() => setChoice(value)} required />
                    {name}
                  </label>
                ))}
              </fieldset>
              <button className="primary" disabled={pending || !choice}>{pending ? "Saving…" : "Save preference"}</button>
            </form>
          ) : completed && (
            <a className="next-layout" href={href(runId, other, query)}
              onClick={(event) => follow(event, () => navigate(href(runId, other, query)))}>
              Try {names[other]} →
            </a>
          )}
          {!item && error && <p role="alert" className="error">{error}</p>}
        </section>
      )}
      <footer>
        Images and listings © Amazon.com · <a href="https://amazon-berkeley-objects.s3.amazonaws.com/index.html">Amazon Berkeley Objects</a> ·{" "}
        <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>
      </footer>
    </main>
  );
}

function ProductPhoto({ product }) {
  return (
    <div className="photo">
      <img src={product.photo} alt={`${product.name} in ${product.color.toLowerCase()}`} />
    </div>
  );
}
