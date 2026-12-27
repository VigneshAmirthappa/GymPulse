import { HttpErrorResponse } from '@angular/common/http';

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
