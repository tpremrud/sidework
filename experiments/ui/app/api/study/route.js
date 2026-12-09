import { randomUUID } from "node:crypto";
import { NextResponse } from "next/server";
import { castBallot, completeTask, layouts, studyState } from "../../../lib/study-store";
import catalog from "../../../catalog.json";

const COOKIE = "room-study";
const views = new Set(layouts);
const productIds = new Set(catalog.products.map(({ id }) => id));

function sessionFrom(request) {
  const id = request.cookies.get(COOKIE)?.value ?? "";
  return /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(id) ? id : null;
}

function reply(data, status = 200) {
  return NextResponse.json(data, { status, headers: { "Cache-Control": "no-store" } });
}

export function GET(request) {
  const view = request.nextUrl.searchParams.get("view") ?? "first";
  if (!views.has(view)) return reply({ message: "Unknown layout." }, 400);
  const existing = sessionFrom(request);
  const session = existing ?? randomUUID();
  const response = reply(studyState(session, view));
  if (!existing) {
    response.cookies.set(COOKIE, session, {
      httpOnly: true, sameSite: "strict", path: "/", maxAge: 60 * 60 * 24 * 30,
    });
  }
  return response;
}

export async function POST(request) {
  const session = sessionFrom(request);
  if (!session) return reply({ message: "Reload to start a study session." }, 400);
  if (!request.headers.get("content-type")?.startsWith("application/json")) {
    return reply({ message: "Expected JSON." }, 415);
  }
  const body = await request.json().catch(() => null);
  if (!body || body.run !== catalog.runId || !views.has(body.view)) {
    return reply({ message: "Unknown study or layout." }, 400);
  }
  if (body.action === "complete" && productIds.has(body.product)) {
    if (!completeTask(session, body.view, body.product)) {
      return reply({ message: "That item does not fit the brief. Keep looking." }, 422);
    }
  } else if (body.action === "vote" && [...views, "either"].includes(body.choice)) {
    if (!castBallot(session, body.choice)) {
      const state = studyState(session, body.view);
      if (!state.ballot) return reply({ message: "Complete the task in both layouts first." }, 409);
      if (state.ballot !== body.choice) return reply({ ...state, message: "Your first vote is already saved." }, 409);
      return reply(state);
    }
  } else {
    return reply({ message: "Unknown action." }, 400);
  }
  return reply(studyState(session, body.view));
}
