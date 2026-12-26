import { formatDate } from '@angular/common';
import type { EChartsCoreOption } from 'echarts/core';
import { ForecastMonth } from '../../../shared/interfaces/revenue_forecast_reply.interface';
import { formatRupees, formatShortRupees } from '../../../shared/pipes/rupees.pipe';

const BLUE = '#005cbb'; // the main color of our theme
const TEXT = '#44474e';
const GRID_LINE = '#e0e2ec';

const LINE_NAME = 'Most likely';
const RANGE_NAME = 'Low to high range';

// Chart settings: a line for the likely amount, a pale band for the range
export function forecastChart(months: ForecastMonth[]): EChartsCoreOption {
  const names = months.map((month) => formatDate(month.month, 'MMM yyyy', 'en-IN'));

  return {
    textStyle: { fontFamily: 'Roboto, sans-serif' },
    grid: { left: 8, right: 24, top: 40, bottom: 8 },
    legend: {
      data: [LINE_NAME, { name: RANGE_NAME, icon: 'rect' }],
      top: 0,
      left: 0,
      selectedMode: false, // clicking a name does not hide it
      textStyle: { color: TEXT },
    },
    xAxis: {
      type: 'category',
      data: names,
      boundaryGap: false,
      axisLabel: { color: TEXT, alignMinLabel: 'left', alignMaxLabel: 'right' },
      axisLine: { lineStyle: { color: GRID_LINE } },
      axisTick: { show: false },
    },
    yAxis: {
      type: 'value',
      axisLabel: { color: TEXT, formatter: formatShortRupees },
      splitLine: { lineStyle: { color: GRID_LINE } },
    },
    // Box shown when hovering over a month
    tooltip: {
      trigger: 'axis',
      formatter: (points: { dataIndex: number }[]) => {
        const index = points[0].dataIndex;
        const { guess, low, high } = months[index];
        return `${names[index]}<br><b>${formatRupees(guess)}</b> most likely<br>${formatRupees(low)} to ${formatRupees(high)}`;
      },
    },
    series: [
      // Band = invisible area up to low, plus a pale area up to high
      {
        type: 'line',
        stack: 'range',
        data: months.map((month) => month.low),
        lineStyle: { opacity: 0 },
        symbol: 'none',
        silent: true,
      },
      {
        name: RANGE_NAME,
        type: 'line',
        stack: 'range',
        data: months.map((month) => month.high - month.low),
        lineStyle: { opacity: 0 },
        areaStyle: { color: BLUE, opacity: 0.12 },
        itemStyle: { color: BLUE, opacity: 0.25 }, // the small box in the legend
        symbol: 'none',
        silent: true,
      },
      {
        name: LINE_NAME,
        type: 'line',
        data: months.map((month) => month.guess),
        lineStyle: { color: BLUE, width: 2 },
        itemStyle: { color: BLUE },
        symbol: 'circle',
        symbolSize: 8,
      },
    ],
  };
}
