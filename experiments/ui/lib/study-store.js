import { createHash } from "node:crypto";
import { mkdirSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { DatabaseSync } from "node:sqlite";
import catalog from "../catalog.json";

export const layouts = ["first", "second"];
export const source = process.env.UI_TEST_MODE === "1" ? "automated" : "participant";
const run = catalog.runId;
let database;

function db() {
  if (database) return database;
  const path = resolve(process.env.UI_STUDY_DB || ".study/responses.sqlite");
  mkdirSync(dirname(path), { recursive: true, mode: 0o700 });
  database = new DatabaseSync(path);
  database.exec(`
    PRAGMA busy_timeout = 5000;
    CREATE TABLE IF NOT EXISTS completions (
      run TEXT NOT NULL, source TEXT NOT NULL, session TEXT NOT NULL, view TEXT NOT NULL,
      product TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
      PRIMARY KEY (run, source, session, view)
    );
    CREATE TABLE IF NOT EXISTS ballots (
      run TEXT NOT NULL, source TEXT NOT NULL, session TEXT NOT NULL, choice TEXT NOT NULL,
      created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
      PRIMARY KEY (run, source, session)
    );
  `);
  return database;
}

function orderFor(session) {
  const shapes = ["tiles", "rows"];
  if (createHash("sha256").update(run + session).digest()[0] % 2) shapes.reverse();
  return Object.fromEntries(layouts.map((view, index) => [view, shapes[index]]));
}

export function studyState(session, view) {
  const order = orderFor(session);
  const completions = db().prepare(
    "SELECT view, product FROM completions WHERE run = ? AND source = ? AND session = ? ORDER BY view",
  ).all(run, source, session);
  const ballot = db().prepare(
    "SELECT choice FROM ballots WHERE run = ? AND source = ? AND session = ?",
  ).get(run, source, session);
  return {
    shape: order[view],
    completions: Object.fromEntries(completions.map(({ view, product }) => [view, product])),
    ballot: ballot?.choice ?? null,
    ...(ballot && { layouts: order }),
  };
}

export function completeTask(session, view, product) {
  if (!catalog.answerIds.includes(product)) return false;
  db().prepare(
    "INSERT OR IGNORE INTO completions (run, source, session, view, product) VALUES (?, ?, ?, ?, ?)",
  ).run(run, source, session, view, product);
  return true;
}

export function castBallot(session, choice) {
  return Number(db().prepare(`
    INSERT OR IGNORE INTO ballots (run, source, session, choice)
    SELECT ?, ?, ?, ?
    WHERE (SELECT count(*) FROM completions WHERE run = ? AND source = ? AND session = ?) = 2
  `).run(run, source, session, choice, run, source, session).changes) === 1;
}
