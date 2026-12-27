import { RuleSource } from './chat_reply.interface';

// One message on the chat screen
export interface ChatMessage {
  from: 'user' | 'assistant';
  text: string;
  sources?: RuleSource[]; // the gym rules behind an answer
  steps?: string[]; // what the assistant did for an answer
}
