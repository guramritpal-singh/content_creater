"use server";

import { chatBrief } from "@/lib/api";
import type { Brief, ChatMessage, ChatResult } from "@/lib/brief";

/** Server-side so the API key and backend address never reach the browser. */
export async function sendBriefMessage(
  messages: ChatMessage[],
  brief: Brief,
): Promise<ChatResult> {
  return chatBrief(messages, brief);
}
