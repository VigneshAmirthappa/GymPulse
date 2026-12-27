import { HttpErrorResponse, HttpResourceRequest } from '@angular/common/http';
import { ChatLine } from '../interfaces/chat.interface';

// Adds ?branch_id=2 to the address; null adds nothing
export function branchRequest(url: string, branchId: number | null): HttpResourceRequest {
  return branchId === null ? { url } : { url, params: { branch_id: branchId } };
}

// The reason sent by the backend, or our own text when there is none
export function errorMessage(error: unknown, ownText: string): string {
  const reason = error instanceof HttpErrorResponse ? readBody(error.error)?.detail : null;
  return typeof reason === 'string' ? reason : ownText;
}

// A request that asks for text also gets its error as text
function readBody(body: any) {
  if (typeof body !== 'string') return body;
  try {
    return JSON.parse(body);
  } catch {
    return null; // not JSON, such as an HTML error page
  }
}

// Turns the text received so far into lines
export function readChatLines(text: string): ChatLine[] {
  const lines = text.split('\n').slice(0, -1); // the last part is empty or not complete yet
  return lines.map((line) => JSON.parse(line));
}
