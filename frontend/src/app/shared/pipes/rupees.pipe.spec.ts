import { registerLocaleData } from '@angular/common';
import indiaFormat from '@angular/common/locales/en-IN';
import { formatShortRupees, RupeesPipe } from './rupees.pipe';

registerLocaleData(indiaFormat);

describe('RupeesPipe', () => {
  const pipe = new RupeesPipe();

  it('writes an amount the Indian way, without paise', () => {
    expect(pipe.transform(1602216)).toBe('₹16,02,216');
    expect(pipe.transform(0)).toBe('₹0');
  });

  it('accepts an amount sent as text', () => {
    expect(pipe.transform('1530000.00')).toBe('₹15,30,000');
  });

  it('has a short way for charts', () => {
    expect(formatShortRupees(1500000)).toBe('₹15L');
  });
});
