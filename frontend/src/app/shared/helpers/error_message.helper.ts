import { HttpErrorResponse } from '@angular/common/http';

// The reason sent by the backend, or our own text when there is none
export function errorMessage(error: unknown, ownText: string): string {
  const reason = error instanceof HttpErrorResponse ? error.error?.detail : null;
  return typeof reason === 'string' ? reason : ownText;
}
