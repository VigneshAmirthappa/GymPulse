// Only the ECharts parts we use; add new chart types here
import { LineChart } from 'echarts/charts';
import { GridComponent, LegendComponent, TooltipComponent } from 'echarts/components';
import { use } from 'echarts/core';
import { CanvasRenderer } from 'echarts/renderers';

use([CanvasRenderer, GridComponent, LegendComponent, LineChart, TooltipComponent]);

export { init } from 'echarts/core';
