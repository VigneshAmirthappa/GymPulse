import { BreakpointObserver } from '@angular/cdk/layout';
import { HttpErrorResponse, provideHttpClient, withInterceptors } from '@angular/common/http';
import { TestBed } from '@angular/core/testing';
import { provideRouter, Router } from '@angular/router';
import { of, throwError } from 'rxjs';
import { App } from './app.component';
import { routes } from './app.routes';
import { Auth } from './shared/services/auth.service';

describe('App', () => {
  // Real pages, but every backend request fails
  beforeEach(() => {
    const backendFails = () => throwError(() => new HttpErrorResponse({ status: 500 }));
    sessionStorage.clear();
    TestBed.configureTestingModule({
      providers: [provideRouter(routes), provideHttpClient(withInterceptors([backendFails]))],
    });
  });

  // Open the app at an address, without a browser
  async function openApp(address: string) {
    const fixture = TestBed.createComponent(App);
    await TestBed.inject(Router).navigateByUrl(address);
    await fixture.whenStable(); // wait until the screen is ready
    return { fixture, page: fixture.nativeElement as HTMLElement };
  }

  function logInAs(role: 'admin' | 'manager') {
    const branch_id = role === 'admin' ? null : 1;
    TestBed.inject(Auth).user.set({ access_token: 'token', role, branch_id });
  }

  it('opens the login page first, without the menu', async () => {
    const { page } = await openApp('/');
    expect(page.querySelector('h1')!.textContent).toContain('GymPulse');
    expect(page.querySelector('app-login')).not.toBeNull();
    expect(page.querySelector('mat-nav-list')).toBeNull();
  });

  it('opens the right page for each menu item', async () => {
    logInAs('admin');
    const { fixture, page } = await openApp('/dashboard');
    const links = page.querySelectorAll<HTMLAnchorElement>('mat-nav-list a');
    expect(links.length).toBe(5);

    for (const link of links) {
      link.click();
      await fixture.whenStable();
      const menuName = link.querySelector('[matListItemTitle]')!.textContent;
      // The dashboard title is the branch name; every other title is the menu name
      const title = menuName === 'Dashboard' ? 'All branches' : menuName;
      expect(page.querySelector('h2')!.textContent).toBe(title);

      // Only the open page is highlighted in the menu
      const highlighted = page.querySelectorAll('.mdc-list-item--activated');
      expect(highlighted.length).toBe(1);
      expect(highlighted[0]).toBe(link);
    }
  });

  it('goes back to the login page after logging out', async () => {
    logInAs('admin');
    const { fixture, page } = await openApp('/dashboard');
    page.querySelector<HTMLButtonElement>('.logout-button')!.click();
    await fixture.whenStable();
    expect(page.querySelector('app-login')).not.toBeNull();
    expect(page.querySelector('mat-nav-list')).toBeNull();
  });

  it('opens the menu with a button on a phone, and closes it after a click', async () => {
    TestBed.overrideProvider(BreakpointObserver, {
      useValue: { observe: () => of({ matches: true }) }, // a small screen
    });
    logInAs('manager');
    const { fixture, page } = await openApp('/dashboard');
    const menu = page.querySelector('mat-sidenav')!;
    expect(menu.classList).not.toContain('mat-drawer-opened');

    page.querySelector<HTMLButtonElement>('.menu-button')!.click();
    await fixture.whenStable();
    expect(menu.classList).toContain('mat-drawer-opened');

    page.querySelectorAll<HTMLAnchorElement>('mat-nav-list a')[1].click(); // Members
    await fixture.whenStable();
    expect(page.querySelector('app-members')).not.toBeNull();
    expect(page.querySelector('.menu-button')!.getAttribute('aria-expanded')).toBe('false');
  });

  it('clears the Google sign-in when you log out on the live site', async () => {
    logInAs('manager');
    const auth = TestBed.inject(Auth);
    auth.usesGoogle.set(true);
    const logoutFromLiveSite = vi.spyOn(auth, 'logoutFromLiveSite').mockImplementation(() => {});
    const { fixture, page } = await openApp('/dashboard');
    page.querySelector<HTMLButtonElement>('.logout-button')!.click();
    await fixture.whenStable();
    expect(logoutFromLiveSite).toHaveBeenCalledOnce();
    expect(page.querySelector('app-login')).toBeNull(); // never the password page
  });

  it('sends you to the login page from every page when you are not logged in', async () => {
    const { fixture, page } = await openApp('/no-such-page');
    expect(page.querySelector('app-login')).not.toBeNull();

    const router = TestBed.inject(Router);
    for (const address of ['/dashboard', '/members', '/ai-assistant', '/campaigns', '/settings']) {
      await router.navigateByUrl(address);
      await fixture.whenStable();
      expect(router.url).toBe('/login');
    }
  });

  it('keeps a manager out of Settings', async () => {
    logInAs('manager');
    const { page } = await openApp('/settings');
    expect(page.querySelector('app-dashboard')).not.toBeNull();
    expect(page.querySelectorAll('mat-nav-list a').length).toBe(4);
    expect(page.querySelector('mat-nav-list')!.textContent).not.toContain('Settings');
  });
});
