import { HttpClient, provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideRouter, Router } from '@angular/router';
import { routes } from '../../app.routes';
import { Auth } from '../services/auth.service';
import { authInterceptor } from './auth.interceptor';

describe('authInterceptor', () => {
  let http: HttpClient;
  let backend: HttpTestingController; // a pretend backend: we decide what it answers
  let auth: Auth;

  beforeEach(() => {
    sessionStorage.clear();
    TestBed.configureTestingModule({
      providers: [
        provideRouter(routes),
        provideHttpClient(withInterceptors([authInterceptor])),
        provideHttpClientTesting(),
      ],
    });
    http = TestBed.inject(HttpClient);
    backend = TestBed.inject(HttpTestingController);
    auth = TestBed.inject(Auth);
  });

  function logIn() {
    auth.user.set({ access_token: 'my-token', role: 'admin', branch_id: null });
  }

  // Send a request, and return what reached the pretend backend
  function send(address: string) {
    http.get(address).subscribe({ error: () => {} });
    return backend.expectOne(address);
  }

  it('adds the token when you are logged in', () => {
    logIn();
    const sent = send('/api/members');
    expect(sent.request.headers.get('Authorization')).toBe('Bearer my-token');
  });

  it('adds nothing when you are not logged in', () => {
    const sent = send('/api/members');
    expect(sent.request.headers.has('Authorization')).toBe(false);
  });

  it('does not give the token to other websites', () => {
    logIn();
    const sent = send('https://example.com/data');
    expect(sent.request.headers.has('Authorization')).toBe(false);
  });

  it('logs you out and opens the login page when the token has expired', async () => {
    logIn();
    send('/api/members').flush('', { status: 401, statusText: 'Unauthorized' });
    expect(auth.user()).toBeNull();
    await vi.waitFor(() => expect(TestBed.inject(Router).url).toBe('/login'));
  });

  it('keeps you logged in after other errors', () => {
    logIn();
    send('/api/members').flush('', { status: 403, statusText: 'Forbidden' });
    expect(auth.user()).not.toBeNull();
  });
});
