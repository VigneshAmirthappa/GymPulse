// One message on the chat screen
export interface ChatMessage {
  from: 'user' | 'assistant';
  text: string;
}
