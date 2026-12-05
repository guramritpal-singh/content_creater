import { API_BASE_URL, apiHeaders } from "@/lib/api";

/** A job's log, fetched through this app so the API key stays on the server. */
export async function GET(request: Request, ctx: RouteContext<"/api/jobs/[id]/logs">) {
  const { id } = await ctx.params;
  const incoming = new URL(request.url).searchParams;

  // Only pass on whole numbers; the backend validates the ranges.
  const query = new URLSearchParams();
  for (const name of ["offset", "tail"]) {
    const value = incoming.get(name);
    if (value !== null && /^\d+$/.test(value)) query.set(name, value);
  }

  try {
    const upstream = await fetch(
      `${API_BASE_URL}/jobs/${encodeURIComponent(id)}/logs?${query}`,
      { headers: await apiHeaders(), cache: "no-store" },
    );
    return new Response(upstream.body, {
      status: upstream.status,
      headers: {
        "content-type": upstream.headers.get("content-type") ?? "application/json",
        "cache-control": "no-store",
      },
    });
  } catch {
    return Response.json({ detail: "Backend unreachable" }, { status: 502 });
  }
}
