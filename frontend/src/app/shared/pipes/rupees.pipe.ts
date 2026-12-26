import { formatCurrency } from '@angular/common';
import { Pipe, PipeTransform } from '@angular/core';

// 1602216 becomes ₹16,02,216.
// Use this function in TypeScript, where a pipe cannot be used, such as in a chart
export function formatRupees(amount: number): string {
  return formatCurrency(amount, 'en-IN', '₹', 'INR', '1.0-0');
}

// 1500000 becomes ₹15L (15 lakh). For small places, such as the side of a chart
export function formatShortRupees(amount: number): string {
  return shortFormat.format(amount);
}

const shortFormat = new Intl.NumberFormat('en-IN', {
  style: 'currency',
  currency: 'INR',
  notation: 'compact',
});

// Use this pipe in the HTML: {{ amount | rupees }}
@Pipe({ name: 'rupees' })
export class RupeesPipe implements PipeTransform {
  // The backend sends some amounts as text, such as "245500.00", so both are allowed
  transform(amount: number | string): string {
    return formatRupees(Number(amount));
  }
}
