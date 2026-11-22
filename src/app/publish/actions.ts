"use server";

import { refresh } from "next/cache";
import { headers } from "next/headers";
import { redirect } from "next/navigation";
import {
  createPublications,
  disconnectPlatform,
  retryPublication,
  startConnect,
} from "@/lib/api";

export interface PublishState {
  error: string | null;
}

const VISIBILITY = ["private", "unlisted", "public"] as const;

/** The publish form: queues the upload, then shows the queue so progress can be followed. */
export async function publishVideoAction(
  jobId: string,
  _prev: PublishState,
  formData: FormData,
): Promise<PublishState> {
  const platforms = formData.getAll("platforms").map(String);
  const title = String(formData.get("title") ?? "").trim();
  if (platforms.length === 0) return { error: "Choose at least one platform." };
  if (!title) return { error: "Enter a title." };
  if (title.length > 100) return { error: "The title can be up to 100 characters." };

  const visibility = VISIBILITY.find((v) => v === formData.get("visibility")) ?? "private";
  const tags = String(formData.get("tags") ?? "")
    .split(",")
    .map((t) => t.trim())
    .filter(Boolean)
    .slice(0, 30);

  const { error } = await createPublications(jobId, {
    platforms,
    title,
    description: String(formData.get("description") ?? "").slice(0, 5000),
    tags,
    visibility,
    made_for_kids: formData.get("made_for_kids") === "on",
  });
  if (error) return { error };
  redirect("/publish");
}

export async function retryPublicationAction(id: string): Promise<void> {
  await retryPublication(id);
  refresh();
}

/** Sends the browser to the platform's sign-in page; it comes back to /publish/connections. */
export async function connectPlatformAction(name: string): Promise<void> {
  const h = await headers();
  const proto = h.get("x-forwarded-proto") ?? "http";
  const origin = `${proto}://${h.get("host") ?? "localhost:3000"}`;
  const { data, error } = await startConnect(name, `${origin}/publish/connections`);
  if (error || !data) {
    redirect(`/publish/connections?error=${encodeURIComponent(error ?? "Could not start the sign-in.")}`);
  }
  redirect(data.url);
}

export async function disconnectPlatformAction(name: string): Promise<void> {
  await disconnectPlatform(name);
  refresh();
}
