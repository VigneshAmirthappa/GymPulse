// Takes only the parts of the ECharts library that we use, to keep the download small.
// A new kind of chart, such as bars, must be added to this list first
import { LineChart } from 'echarts/charts';
import { GridComponent, LegendComponent, TooltipComponent } from 'echarts/components';
import { use } from 'echarts/core';
import { CanvasRenderer } from 'echarts/renderers';

use([CanvasRenderer, GridComponent, LegendComponent, LineChart, TooltipComponent]);

export { init } from 'echarts/core';
