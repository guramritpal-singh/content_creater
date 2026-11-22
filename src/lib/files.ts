/** URL of a job's output file, served through this app so the API key stays on the server. */
export function fileUrl(jobId: string, file: string, download = false): string {
  const path = file.split("/").map(encodeURIComponent).join("/");
  return `/api/jobs/${encodeURIComponent(jobId)}/files/${path}${download ? "?download" : ""}`;
}
