import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { Auth } from './auth.service';

describe('Auth', () => {
  let auth: Auth;
  let backend: HttpTestingController; // pretend backend

  beforeEach(() => {
    sessionStorage.clear();
    TestBed.configureTestingModule({ providers: [provideHttpClientTesting()] });
    auth = TestBed.inject(Auth);
    backend = TestBed.inject(HttpTestingController);
  });

  it('skips the login page on the live site', async () => {
    const check = auth.checkGoogleSignIn();
    backend.expectOne('/api/auth/me').flush({ id: 2, role: 'manager', branch_id: 1 });
    await check;
    expect(auth.user()).toEqual({ access_token: '', role: 'manager', branch_id: 1 });
    expect(auth.usesGoogle()).toBe(true);
  });

  it('asks for a password on your own computer', async () => {
    const check = auth.checkGoogleSignIn();
    backend.expectOne('/api/auth/me').flush('', { status: 401, statusText: 'Unauthorized' });
    await check;
    expect(auth.user()).toBeNull();
    expect(auth.usesGoogle()).toBe(false);
  });

  it('does not ask again when you are already logged in', async () => {
    auth.user.set({ access_token: 'token', role: 'admin', branch_id: null });
    await auth.checkGoogleSignIn();
    backend.expectNone('/api/auth/me');
  });
});
