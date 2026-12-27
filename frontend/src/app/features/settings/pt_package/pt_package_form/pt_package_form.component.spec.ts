import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { PtPackageForm } from './pt_package_form.component';

describe('PtPackageForm', () => {
  let fixture: ComponentFixture<PtPackageForm>;
  let page: HTMLElement;
  let backend: HttpTestingController; // pretend backend
  let timesSaved: number;

  beforeEach(async () => {
    TestBed.configureTestingModule({ providers: [provideHttpClientTesting()] });
    fixture = TestBed.createComponent(PtPackageForm);
    timesSaved = 0;
    fixture.componentInstance.saved.subscribe(() => timesSaved++);
    page = fixture.nativeElement;
    backend = TestBed.inject(HttpTestingController);
    await fixture.whenStable();
  });

  // Name, sessions and price
  function boxes() {
    return Array.from(page.querySelectorAll('input'));
  }

  function type(...texts: string[]) {
    texts.forEach((text, index) => {
      boxes()[index].value = text;
      boxes()[index].dispatchEvent(new Event('input'));
    });
  }

  function clickAdd() {
    page.querySelector('button')!.click();
  }

  it('adds the package, tells the list and empties the boxes', async () => {
    type(' PT 6 sessions ', '6', '5000');
    clickAdd();
    const request = backend.expectOne('/api/pt-packages');
    const newPackage = { name: 'PT 6 sessions', sessions: 6, price: 5000 };
    expect(request.request.method).toBe('POST');
    expect(request.request.body).toEqual(newPackage);
    request.flush({ ...newPackage, id: 3, price: '5000.00', is_active: true });

    await vi.waitFor(() => expect(page.textContent).toContain('PT 6 sessions was added.'));
    expect(timesSaved).toBe(1);
    expect(boxes().map((box) => box.value)).toEqual(['', '', '']);
    expect(page.querySelector('mat-error')).toBeNull();
  });

  it.each([
    [['  ', '6', '5000'], 'Enter the name'],
    [['PT 6', '', '5000'], 'Enter the sessions'],
    [['PT 6', '0', '5000'], 'At least 1 session'],
    [['PT 6', '501', '5000'], 'At most 500 sessions'],
    [['PT 6', '1.5', '5000'], 'Use a whole number'],
    [['PT 6', '6', ''], 'Enter the price'],
    [['PT 6', '6', '-1'], 'At least ₹0'],
  ])('does not send %j', async (texts, message) => {
    type(...texts);
    clickAdd();
    await fixture.whenStable();
    const errors = Array.from(page.querySelectorAll('mat-error'), (error) => error.textContent);
    expect(errors).toEqual([message]);
    backend.expectNone('/api/pt-packages');
  });

  it('changes a package, starting with its old values', async () => {
    const oldPackage = { id: 2, name: 'PT 24', sessions: 24, price: '16000.00', is_active: true };
    fixture.componentRef.setInput('oldPackage', oldPackage);
    await fixture.whenStable();
    expect(boxes().map((box) => box.value)).toEqual(['PT 24', '24', '16000']);

    type('PT 24', '24', '15000');
    clickAdd();
    const request = backend.expectOne('/api/pt-packages/2');
    expect(request.request.method).toBe('PATCH');
    expect(request.request.body).toEqual({ name: 'PT 24', sessions: 24, price: 15000 });
    request.flush({ ...oldPackage, price: '15000.00' });
    await vi.waitFor(() => expect(timesSaved).toBe(1));
  });

  it('shows why the package was not added, and keeps the text', async () => {
    type('PT 24', '24', '16000');
    clickAdd();
    const detail = "The name 'PT 24' is already used";
    backend.expectOne('/api/pt-packages').flush({ detail }, { status: 409, statusText: 'Error' });
    await vi.waitFor(() => expect(page.querySelector('[role=alert]')!.textContent).toBe(detail));
    expect(boxes()[0].value).toBe('PT 24');
    expect(timesSaved).toBe(0);
  });
});
