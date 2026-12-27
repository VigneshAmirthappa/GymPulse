import { ChatReply } from './chat_reply.interface';

// One line of the stream, from backend/app/ai_agent/chat.py
export type ChatLine =
  | { type: 'step'; step: string } // what the assistant just did
  | { type: 'reply'; reply: ChatReply } // the answer, always the last line
  | { type: 'error'; detail: string }; // what went wrong, instead of an answer
