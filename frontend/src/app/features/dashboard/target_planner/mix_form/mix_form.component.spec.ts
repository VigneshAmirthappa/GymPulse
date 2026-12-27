import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Mix } from '../../../../shared/interfaces/dashboard.interface';
import { MixForm } from './mix_form.component';

describe('MixForm', () => {
  let fixture: ComponentFixture<MixForm>;
  let page: HTMLElement;
  let sent: Mix[];

  beforeEach(async () => {
    fixture = TestBed.createComponent(MixForm);
    fixture.componentRef.setInput('mix', { renewals: 40, new_members: 30, pt: 15, upgrades: 15 });
    sent = [];
    fixture.componentInstance.changed.subscribe((mix) => sent.push(mix));
    page = fixture.nativeElement;
    await fixture.whenStable();
  });

  function boxes() {
    return Array.from(page.querySelectorAll('input'));
  }

  async function typeAndSubmit(shares: string[]) {
    boxes().forEach((box, i) => {
      box.value = shares[i];
      box.dispatchEvent(new Event('input'));
    });
    page.querySelector('button')!.click();
    await fixture.whenStable();
  }

  it('starts with the mix of the plan', () => {
    expect(boxes().map((box) => box.value)).toEqual(['40', '30', '15', '15']);
    expect(page.textContent).not.toContain('must add up');
  });

  it('sends the new mix', async () => {
    await typeAndSubmit(['70', '30', '0', '0']);
    expect(sent).toEqual([{ renewals: 70, new_members: 30, pt: 0, upgrades: 0 }]);
  });

  it('accepts decimals that add up to 100', async () => {
    await typeAndSubmit(['33.3', '33.3', '33.4', '0']);
    expect(sent.length).toBe(1);
  });

  it.each([
    [['50', '30', '15', '15'], 'must add up to 100%'],
    [['', '70', '15', '15'], 'Enter a share'],
    [['-10', '80', '15', '15'], 'At least 0'],
    [['110', '0', '0', '0'], 'At most 100'],
  ])('does not send %j', async (shares, message) => {
    await typeAndSubmit(shares);
    expect(page.textContent).toContain(message);
    expect(sent).toEqual([]);
  });
});
