export type ChatRole = 'user' | 'assistant';

export interface ChatMessage {
  role: ChatRole;
  content: string;
}

/** A message as shown in the UI: the API fields plus display-only metadata. */
export interface UiMessage extends ChatMessage {
  timestamp: number;
  feedback?: 'up' | 'down';
}

export interface Conversation {
  id: string;
  title: string;
  updatedAt: number;
  messages: UiMessage[];
}

export interface ChatRequest {
  message: string;
  history: ChatMessage[];
}

export interface ChatResponse {
  reply: string;
  model: string;
  stopReason?: string;
  inputTokens: number;
  outputTokens: number;
}
