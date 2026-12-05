import { API_BASE_URL, apiHeaders } from "@/lib/api";

/** Streams a job's output file from the backend so the API key stays server-side. */
export async function GET(
  request: Request,
  ctx: RouteContext<"/api/jobs/[id]/files/[...path]">,
) {
  const { id, path } = await ctx.params;
  const url = new URL(request.url);
  const target = `${API_BASE_URL}/jobs/${encodeURIComponent(id)}/files/${path
    .map(encodeURIComponent)
    .join("/")}`;

  const range = request.headers.get("range");
  let upstream: Response;
  try {
    upstream = await fetch(target, {
      headers: await apiHeaders(range ? { Range: range } : {}),
      cache: "no-store",
    });
  } catch {
    return new Response("Backend unreachable", { status: 502 });
  }
  if (!upstream.ok && upstream.status !== 206) {
    return new Response("File not found", { status: upstream.status });
  }

  const headers = new Headers();
  for (const name of [
    "content-type",
    "content-length",
    "content-range",
    "accept-ranges",
  ]) {
    const value = upstream.headers.get(name);
    if (value) headers.set(name, value);
  }
  if (url.searchParams.has("download")) {
    headers.set(
      "content-disposition",
      `attachment; filename="${path[path.length - 1].replace(/"/g, "")}"`,
    );
  }
  return new Response(upstream.body, { status: upstream.status, headers });
}
