import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter, Router } from '@angular/router';
import { routes } from '../../app.routes';
import { Auth } from '../../shared/services/auth.service';
import { Login } from './login.component';

describe('Login', () => {
  let fixture: ComponentFixture<Login>;
  let page: HTMLElement;
  let backend: HttpTestingController; // a pretend backend: we decide what it answers

  beforeEach(async () => {
    sessionStorage.clear();
    TestBed.configureTestingModule({
      providers: [provideRouter(routes), provideHttpClientTesting()],
    });
    fixture = TestBed.createComponent(Login);
    page = fixture.nativeElement;
    backend = TestBed.inject(HttpTestingController);
    await fixture.whenStable();
  });

  function clickButton(name: string) {
    const buttons = Array.from(page.querySelectorAll('button'));
    buttons.find((button) => button.textContent!.trim() === name)!.click();
  }

  function type(field: string, text: string) {
    const input = page.querySelector<HTMLInputElement>(`input[type=${field}]`)!;
    input.value = text;
    input.dispatchEvent(new Event('input'));
  }

  it('asks for the email and password when they are empty', async () => {
    clickButton('Log in');
    await fixture.whenStable();
    expect(page.textContent).toContain('Enter your email');
    expect(page.textContent).toContain('Enter your password');
    backend.expectNone('/api/auth/login'); // nothing is sent
  });

  it('logs in with a demo button, remembers the user and opens the dashboard', async () => {
    clickButton('Admin');
    const request = backend.expectOne('/api/auth/login');
    expect(request.request.body.email).toBe('admin@gympulse.example');
    request.flush({ access_token: 'token', role: 'admin', branch_id: null });

    await vi.waitFor(() => expect(TestBed.inject(Router).url).toBe('/dashboard'));
    expect(TestBed.inject(Auth).user()!.role).toBe('admin');
    expect(sessionStorage.getItem('gympulse-user')).toContain('token');
  });

  it('shows a message for a wrong password', async () => {
    type('email', 'admin@gympulse.example');
    type('password', 'wrong');
    clickButton('Log in');
    const request = backend.expectOne('/api/auth/login');
    expect(request.request.body).toEqual({ email: 'admin@gympulse.example', password: 'wrong' });
    request.flush(
      { detail: 'Wrong email or password' },
      { status: 401, statusText: 'Unauthorized' },
    );

    await vi.waitFor(() => expect(page.textContent).toContain('Wrong email or password'));
    expect(TestBed.inject(Auth).user()).toBeNull();
  });

  it('shows a message when the backend is not running', async () => {
    clickButton('Manager');
    backend.expectOne('/api/auth/login').flush('', { status: 500, statusText: 'Server Error' });
    await vi.waitFor(() => expect(page.textContent).toContain('Cannot reach the GymPulse server'));
  });
});
