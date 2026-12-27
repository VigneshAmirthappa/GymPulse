import { ChatLine } from '../interfaces/chat_line.interface';

// Turns the text received so far into lines
export function readChatLines(text: string): ChatLine[] {
  const lines = text.split('\n').slice(0, -1); // the last part is empty or not complete yet
  return lines.map((line) => JSON.parse(line));
}
