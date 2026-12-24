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

  let topicChart = null;
  let trendChart = null;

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
            ticks: { callback: (v) => v + "%" },
          },
          y: { stacked: true },
        },
        plugins: {
          legend: { position: "top" },
          tooltip: {
            callbacks: {
              label: (ctx) => {
                const raw = ctx.dataset.rawCounts[ctx.dataIndex] || 0;
                return `${ctx.dataset.label}: ${fmtPct(ctx.parsed.x)} (${fmtInt(raw)} ý kiến)`;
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
        borderWidth: 3,
        tension: 0.2,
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
          borderWidth: 1.8,
          borderDash: [4, 3],
          tension: 0.2,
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
          y: {
            beginAtZero: true,
            suggestedMax: 100,
            ticks: { callback: (v) => v + "%" },
            title: { display: true, text: "Tỉ lệ tiêu cực (%)" },
          },
        },
        plugins: {
          legend: { position: "top" },
          tooltip: {
            callbacks: {
              label: (ctx) =>
                ctx.parsed.y === null
                  ? `${ctx.dataset.label}: không có dữ liệu`
                  : `${ctx.dataset.label}: ${fmtPct(ctx.parsed.y)}`,
            },
          },
        },
      },
    });
  }

  return { COLORS, renderTopicStacked, renderSemesterTrend };
})();
