/* Biểu đồ Chart.js với bảng màu thống nhất và định dạng số tiếng Việt */
window.AppCharts = (function () {
  const COLORS = {
    "Tiêu cực": "#c0392b",
    "Trung tính": "#7f8c8d",
    "Tích cực": "#2e8b57",
  };
  const TOPIC_COLORS = ["#1f4e79", "#c0392b", "#2e8b57", "#8e44ad", "#d35400"];

  const fmtPct = (v) =>
    new Intl.NumberFormat("vi-VN", { minimumFractionDigits: 1, maximumFractionDigits: 1 }).format(v) + "%";
  const fmtInt = (v) => new Intl.NumberFormat("vi-VN").format(v);

  if (typeof Chart !== "undefined") {
    Chart.defaults.font.family = '"Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif';
    Chart.defaults.font.size = 12;
    Chart.defaults.color = "#475569";
  }

  let topicChart = null;
  let trendChart = null;
  const extraCharts = {};

  function renderF1Bar(canvasId, f1Map) {
    const canvas = document.getElementById(canvasId);
    if (!canvas || typeof Chart === "undefined") return;
    if (extraCharts[canvasId]) extraCharts[canvasId].destroy();
    const labels = Object.keys(f1Map || {});
    const values = labels.map((k) => {
      const v = f1Map[k];
      if (v === null || v === undefined) return 0;
      return v <= 1 ? Number((v * 100).toFixed(1)) : Number(v.toFixed(1));
    });
    extraCharts[canvasId] = new Chart(canvas.getContext("2d"), {
      type: "bar",
      data: {
        labels,
        datasets: [{
          label: "F1 (%)",
          data: values,
          backgroundColor: labels.map((l) => COLORS[l] || "#1f4e79"),
          borderRadius: 4,
          barThickness: 26,
        }],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        scales: {
          y: { beginAtZero: true, max: 100, ticks: { callback: (v) => v + "%" }, grid: { color: "rgba(15,23,42,0.06)" } },
          x: { grid: { display: false } },
        },
        plugins: {
          legend: { display: false },
          tooltip: { callbacks: { label: (ctx) => ` F1: ${fmtPct(ctx.parsed.y)}` } },
        },
      },
    });
  }

  function renderConfusionMatrixChart(canvasId, labels, matrix) {
    const canvas = document.getElementById(canvasId);
    if (!canvas || typeof Chart === "undefined") return;
    if (extraCharts[canvasId]) extraCharts[canvasId].destroy();
    const palette = ["#c0392b", "#7f8c8d", "#2e8b57", "#1f4e79", "#8e44ad"];
    const datasets = (labels || []).map((predLabel, colIdx) => ({
      label: `Dự đoán: ${predLabel}`,
      backgroundColor: COLORS[predLabel] || palette[colIdx % palette.length],
      borderRadius: 3,
      data: (matrix || []).map((row) => {
        const val = row && row[colIdx];
        return typeof val === "number" ? val : 0;
      }),
    }));
    extraCharts[canvasId] = new Chart(canvas.getContext("2d"), {
      type: "bar",
      data: { labels: (labels || []).map((l) => `Thực tế: ${l}`), datasets },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        scales: {
          x: { stacked: true, grid: { display: false } },
          y: { stacked: true, beginAtZero: true, grid: { color: "rgba(15,23,42,0.06)" }, title: { display: true, text: "Số câu" } },
        },
        plugins: {
          legend: { position: "top", labels: { usePointStyle: true, boxWidth: 8 } },
          tooltip: { callbacks: { label: (ctx) => ` ${ctx.dataset.label}: ${fmtInt(ctx.parsed.y)} câu` } },
        },
      },
    });
  }

  function renderTopicStacked(canvasId, theoChuDe, labels) {
    const canvas = document.getElementById(canvasId);
    if (!canvas || typeof Chart === "undefined") return;
    if (topicChart) topicChart.destroy();

    const topics = labels.chu_de;
    const sentiments = labels.cam_xuc;
    const totals = topics.map((cd) =>
      sentiments.reduce((acc, cx) => acc + ((theoChuDe[cd] && theoChuDe[cd][cx]) || 0), 0)
    );

    const datasets = sentiments.map((cx) => ({
      label: cx,
      backgroundColor: COLORS[cx] || "#1f4e79",
      borderRadius: 3,
      barThickness: 22,
      data: topics.map((cd, idx) => {
        const count = (theoChuDe[cd] && theoChuDe[cd][cx]) || 0;
        return totals[idx] > 0 ? Number(((count / totals[idx]) * 100).toFixed(1)) : 0;
      }),
      rawCounts: topics.map((cd) => (theoChuDe[cd] && theoChuDe[cd][cx]) || 0),
    }));

    topicChart = new Chart(canvas.getContext("2d"), {
      type: "bar",
      data: { labels: topics, datasets },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        indexAxis: "y",
        scales: {
          x: {
            stacked: true,
            max: 100,
            grid: { color: "rgba(15, 23, 42, 0.06)" },
            ticks: { callback: (v) => v + "%" },
          },
          y: {
            stacked: true,
            grid: { display: false },
          },
        },
        plugins: {
          legend: {
            position: "top",
            labels: { usePointStyle: true, boxWidth: 8, padding: 14 },
          },
          tooltip: {
            padding: 10,
            callbacks: {
              label: (ctx) => {
                const raw = ctx.dataset.rawCounts[ctx.dataIndex] || 0;
                return ` ${ctx.dataset.label}: ${fmtPct(ctx.parsed.x)} (${fmtInt(raw)} ý kiến)`;
              },
            },
          },
        },
      },
    });
  }

  function renderSemesterTrend(canvasId, trendData, topics) {
    const canvas = document.getElementById(canvasId);
    if (!canvas || typeof Chart === "undefined") return;
    if (trendChart) trendChart.destroy();

    const xLabels = trendData.map((d) => d.hoc_ky);
    const datasets = [
      {
        label: "Tổng tỉ lệ tiêu cực",
        data: trendData.map((d) => d.ti_le_tieu_cuc),
        borderColor: "#1f4e79",
        backgroundColor: "#1f4e79",
        borderWidth: 2.8,
        pointRadius: 4,
        pointHoverRadius: 6,
        tension: 0.25,
      },
    ];
    (topics || []).forEach((cd, idx) => {
      const vals = trendData.map((d) =>
        d.theo_chu_de && d.theo_chu_de[cd] !== null && d.theo_chu_de[cd] !== undefined
          ? d.theo_chu_de[cd]
          : null
      );
      if (vals.some((v) => v !== null)) {
        const color = TOPIC_COLORS[(idx + 1) % TOPIC_COLORS.length];
        datasets.push({
          label: cd,
          data: vals,
          borderColor: color,
          backgroundColor: color,
          borderWidth: 1.6,
          borderDash: [4, 3],
          pointRadius: 3,
          tension: 0.25,
          spanGaps: true,
        });
      }
    });

    trendChart = new Chart(canvas.getContext("2d"), {
      type: "line",
      data: { labels: xLabels, datasets },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        scales: {
          x: { grid: { display: false } },
          y: {
            beginAtZero: true,
            suggestedMax: 100,
            grid: { color: "rgba(15, 23, 42, 0.06)" },
            ticks: { callback: (v) => v + "%" },
            title: { display: true, text: "Tỉ lệ tiêu cực (%)" },
          },
        },
        plugins: {
          legend: {
            position: "top",
            labels: { usePointStyle: true, boxWidth: 8, padding: 12 },
          },
          tooltip: {
            padding: 10,
            callbacks: {
              label: (ctx) =>
                ctx.parsed.y === null
                  ? ` ${ctx.dataset.label}: không có dữ liệu`
                  : ` ${ctx.dataset.label}: ${fmtPct(ctx.parsed.y)}`,
            },
          },
        },
      },
    });
  }

  let scaleSentChart = null;
  function renderScaleSentimentChart(canvasId, rows, labels) {
    const canvas = document.getElementById(canvasId);
    if (!canvas || typeof Chart === "undefined") return;
    if (scaleSentChart) scaleSentChart.destroy();
    const sentiments = (labels && labels.cam_xuc) || ["Tiêu cực", "Trung tính", "Tích cực"];
    const xLabels = (rows || []).map((r) => `Mức ${r.diem} (n=${r.tong})`);
    const datasets = sentiments.map((cx) => ({
      label: cx,
      data: (rows || []).map((r) => (r.ti_le && r.ti_le[cx]) || 0),
      backgroundColor: COLORS[cx] || "#1f4e79",
      borderRadius: 4,
      maxBarThickness: 42,
    }));
    scaleSentChart = new Chart(canvas.getContext("2d"), {
      type: "bar",
      data: { labels: xLabels, datasets },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        scales: {
          x: { stacked: true, grid: { display: false } },
          y: {
            stacked: true,
            max: 100,
            ticks: { callback: (v) => v + "%" },
            title: { display: true, text: "Tỉ lệ cảm xúc dự đoán (%)" },
            grid: { color: "rgba(15, 23, 42, 0.06)" },
          },
        },
        plugins: {
          legend: { position: "top", labels: { usePointStyle: true, boxWidth: 8 } },
          tooltip: {
            callbacks: {
              label: (ctx) => {
                const row = (rows || [])[ctx.dataIndex] || {};
                const cnt = (row.dem && row.dem[ctx.dataset.label]) || 0;
                return ` ${ctx.dataset.label}: ${fmtPct(ctx.parsed.y)} (${fmtInt(cnt)} phản hồi)`;
              },
            },
          },
        },
      },
    });
  }

  return {
    COLORS,
    renderTopicStacked,
    renderSemesterTrend,
    renderF1Bar,
    renderConfusionMatrixChart,
    renderScaleSentimentChart,
  };
})();
