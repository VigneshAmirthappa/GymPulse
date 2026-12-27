// The assistant's reply, from backend/app/ai_agent/chat.py
export interface ChatReply {
  path: 'rules' | 'data' | 'campaign' | 'off_topic' | 'blocked'; // who answered
  answer: string;
  sources: RuleSource[]; // the gym rules behind the answer; often empty
  campaign_id: number | null; // set when the assistant wrote messages to approve
  steps: string[]; // what the assistant did, in order
}

// One gym rule, word for word from the rules PDF
export interface RuleSource {
  rule: string; // its number, such as "4.2"
  section: string;
  page: number;
  text: string;
}

// One line of the stream, from backend/app/ai_agent/chat.py
export type ChatLine =
  | { type: 'step'; step: string } // what the assistant just did
  | { type: 'reply'; reply: ChatReply } // the answer, always the last line
  | { type: 'error'; detail: string }; // what went wrong, instead of an answer

// One message on the chat screen
export interface ChatMessage {
  from: 'user' | 'assistant';
  text: string;
  sources?: RuleSource[]; // the gym rules behind an answer
  steps?: string[]; // what the assistant did for an answer
}
