const activeCharts = new Map();

export function destroyAllCharts() {
  for (const chart of activeCharts.values()) {
    chart.destroy();
  }
  activeCharts.clear();
}

export function renderChart(canvasId, config) {
  const canvas = document.getElementById(canvasId);
  if (!canvas || !window.Chart) return null;
  if (activeCharts.has(canvasId)) {
    activeCharts.get(canvasId).destroy();
  }

  const defaults = {
    responsive: true,
    maintainAspectRatio: false,
    plugins: {
      legend: {
        labels: { color: "#CBD5E1", font: { family: "Inter, sans-serif", size: 12 } },
      },
      tooltip: {
        backgroundColor: "rgba(17, 19, 27, 0.95)",
        borderColor: "rgba(139, 92, 246, 0.45)",
        borderWidth: 1,
        titleColor: "#F8FAFC",
        bodyColor: "#CBD5E1",
        padding: 10,
      },
    },
  };

  const mergedOptions = {
    ...defaults,
    ...(config.options || {}),
    plugins: {
      ...defaults.plugins,
      ...((config.options && config.options.plugins) || {}),
    },
  };

  const chart = new window.Chart(canvas.getContext("2d"), {
    type: config.type,
    data: config.data,
    options: mergedOptions,
  });
  activeCharts.set(canvasId, chart);
  return chart;
}

export const PALETTE = [
  "#8B5CF6",
  "#06B6D4",
  "#3B82F6",
  "#EC4899",
  "#10B981",
  "#F59E0B",
  "#6366F1",
  "#14B8A6",
  "#F43F5E",
  "#A855F7",
  "#38BDF8",
];
