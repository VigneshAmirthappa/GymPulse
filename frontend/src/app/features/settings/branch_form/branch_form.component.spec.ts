import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { BranchForm } from './branch_form.component';

describe('BranchForm', () => {
  let fixture: ComponentFixture<BranchForm>;
  let page: HTMLElement;
  let backend: HttpTestingController; // pretend backend
  let timesSaved: number;

  beforeEach(async () => {
    TestBed.configureTestingModule({ providers: [provideHttpClientTesting()] });
    fixture = TestBed.createComponent(BranchForm);
    timesSaved = 0;
    fixture.componentInstance.saved.subscribe(() => timesSaved++);
    page = fixture.nativeElement;
    backend = TestBed.inject(HttpTestingController);
    await fixture.whenStable();
  });

  // The name box, then the city box
  function boxes() {
    return Array.from(page.querySelectorAll('input'));
  }

  function type(name: string, city: string) {
    [name, city].forEach((text, index) => {
      boxes()[index].value = text;
      boxes()[index].dispatchEvent(new Event('input'));
    });
  }

  function clickAdd() {
    page.querySelector('button')!.click();
  }

  it('adds the branch, tells the list and empties the boxes', async () => {
    type(' Adyar ', 'Chennai');
    clickAdd();
    const request = backend.expectOne('/api/branches');
    expect(request.request.method).toBe('POST');
    expect(request.request.body).toEqual({ name: 'Adyar', city: 'Chennai' });
    request.flush({ id: 5, name: 'Adyar', city: 'Chennai' });

    await vi.waitFor(() => expect(page.textContent).toContain('Adyar was added.'));
    expect(timesSaved).toBe(1);
    expect(boxes().map((box) => box.value)).toEqual(['', '']);
    expect(page.textContent).not.toContain('Enter the name');
  });

  it('sends no city when it is left empty', () => {
    type('Adyar', ' ');
    clickAdd();
    expect(backend.expectOne('/api/branches').request.body).toEqual({ name: 'Adyar', city: null });
  });

  it.each(['', '   '])('does not send the name "%s"', async (name) => {
    type(name, 'Chennai');
    clickAdd();
    await fixture.whenStable();
    expect(page.querySelector('mat-error')!.textContent).toBe('Enter the name');
    backend.expectNone('/api/branches');
  });

  it('changes a branch, starting with its old name and city', async () => {
    fixture.componentRef.setInput('oldBranch', { id: 2, name: 'Velachery', city: 'Chennai' });
    await fixture.whenStable();
    expect(page.querySelector('.form-title')!.textContent).toBe('Change Velachery');
    expect(boxes().map((box) => box.value)).toEqual(['Velachery', 'Chennai']);

    type('Velachery West', '');
    clickAdd();
    const request = backend.expectOne('/api/branches/2');
    expect(request.request.method).toBe('PATCH');
    expect(request.request.body).toEqual({ name: 'Velachery West', city: null });
    request.flush({ id: 2, name: 'Velachery West', city: null });
    await vi.waitFor(() => expect(timesSaved).toBe(1));
  });

  it('shows why the branch was not added, and keeps the text', async () => {
    type('Adyar', 'Chennai');
    clickAdd();
    const reason = "The name 'Adyar' is already used";
    backend
      .expectOne('/api/branches')
      .flush({ detail: reason }, { status: 409, statusText: 'Error' });
    await vi.waitFor(() => expect(page.querySelector('[role=alert]')!.textContent).toBe(reason));
    expect(boxes()[0].value).toBe('Adyar');
    expect(timesSaved).toBe(0);
  });
});
