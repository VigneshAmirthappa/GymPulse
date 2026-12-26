import { HttpResourceRequest } from '@angular/common/http';

// Adds ?branch_id=2 to the address; null adds nothing
export function branchRequest(url: string, branchId: number | null): HttpResourceRequest {
  return branchId === null ? { url } : { url, params: { branch_id: branchId } };
}
