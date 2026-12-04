"use server";

import { deleteSavedChat, getSavedChat, listSavedChats, saveChat } from "@/lib/api";
import type { Brief, ChatMessage } from "@/lib/brief";
import type { ChatSummary, SavedChat } from "@/lib/chats";

export interface HistoryResult {
  chats: ChatSummary[];
  /** The id the chat was saved under. */
  id?: string;
}

/** Saves the chat (creating it the first time) and returns the refreshed list. */
export async function saveChatAction(
  id: string | null,
  messages: ChatMessage[],
  brief: Brief,
  ready: boolean,
  jobId?: string,
): Promise<HistoryResult | null> {
  const saved = await saveChat(id, { messages: messages.slice(-100), brief, ready, job_id: jobId });
  if (!saved) return null;
  return { id: saved.id, chats: await listSavedChats() };
}

export async function loadChatAction(id: string): Promise<SavedChat | null> {
  return getSavedChat(id);
}

export async function deleteChatAction(id: string): Promise<HistoryResult> {
  await deleteSavedChat(id);
  return { chats: await listSavedChats() };
}
