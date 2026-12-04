/** Saved planning chats (GET /chats). */
import type { Brief, ChatMessage } from "@/lib/brief";

export interface ChatSummary {
  id: string;
  title: string;
  ready: boolean;
  /** Set once a job was created from this chat. */
  job_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface SavedChat extends ChatSummary {
  messages: ChatMessage[];
  brief: Brief;
}
