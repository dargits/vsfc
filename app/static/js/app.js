/* Ứng dụng web Phân tích phản hồi sinh viên – JavaScript thuần */
(function () {
  const FMT_INT = new Intl.NumberFormat("vi-VN");
  const FMT_DEC1 = new Intl.NumberFormat("vi-VN", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  const FMT_DEC3 = new Intl.NumberFormat("vi-VN", { minimumFractionDigits: 3, maximumFractionDigits: 3 });

  const EXAMPLES = [
    "thầy dạy rất nhiệt tình nhưng phòng học nóng, máy chiếu mờ",
    "môn học hay, tuy nhiên đề thi quá dài và khó",
    "gv ko sửa bài tập cho sv, giảng hơi nhanh",
    "thư viện mới sửa rất đẹp và yên tĩnh",
    "môn này có 3 tín chỉ, học vào thứ hai",
  ];

  const state = {
    view: "dashboard",
    analysisId: null,
    dashboard: null,
    issues: null,
    issueMode: "van_de_noi_bat",
    filters: {
      khoa: "",
      hoc_ky: "",
      giang_vien: "",
      hoc_phan: "",
      chu_de: "",
      cam_xuc: "",
      che_do: "cau",
      dung_nhan_da_sua: false,
    },
    reviewMode: "tat_ca",
    rankTab: "giang_vien",
    rankSort: { key: "ti_le_tieu_cuc_thuc", dir: "desc" },
    rowsPage: { offset: 0, limit: 30, q: "", total: 0 },
    pendingFile: null,
    pendingGSheetUrl: "",
    pollTimer: null,
    history: [],
  };

  const $ = (id) => document.getElementById(id);
  const esc = (s) =>
    String(s ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");

  function chipHtml(label) {
    if (label === "Tiêu cực") return `<span class="chip chip-neg">▼ ${esc(label)}</span>`;
    if (label === "Tích cực") return `<span class="chip chip-pos">▲ ${esc(label)}</span>`;
    if (label === "Trung tính") return `<span class="chip chip-neu">● ${esc(label)}</span>`;
    return `<span class="chip chip-acc">${esc(label)}</span>`;
  }

  function formatDate(iso) {
    if (!iso) return "";
    try {
      return new Date(iso).toLocaleString("vi-VN");
    } catch {
      return iso;
    }
  }

  function showErr(elId, msg) {
    const el = $(elId);
    if (!el) return;
    if (!msg) {
      el.classList.add("hidden");
      el.textContent = "";
    } else {
      el.textContent = msg;
      el.classList.remove("hidden");
    }
  }

  /* Điều hướng */
  const VIEW_TITLES = {
    dashboard: "Tổng quan khảo sát",
    single: "Phân tích một câu",
    upload: "Tải dữ liệu khảo sát",
    issues: "Vấn đề nổi bật & Điểm mạnh",
    reports: "Xuất báo cáo tổng hợp",
    review: "Hàng đợi duyệt & sửa nhãn",
  };

  function switchView(view) {
    state.view = view;
    $("topbar-title").textContent = VIEW_TITLES[view] || "Tổng quan";
    document.querySelectorAll(".nav-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.view === view);
    });
    document.querySelectorAll(".view-section").forEach((s) => {
      s.classList.toggle("hidden", s.id !== `view-${view}`);
    });
    $("sidebar").classList.remove("open");

    if (view === "dashboard" && state.analysisId) {
      refreshDashboard();
    } else if (view === "issues" && state.analysisId) {
      refreshIssues();
    } else if (view === "reports") {
      renderReportsView();
    } else if (view === "review") {
      refreshReviewQueue();
    }
  }

  /* Lịch sử phiên phân tích */
  async function loadHistory(autoSelectFirst) {
    try {
      const data = await API.listAnalyses();
      state.history = data.danh_sach || [];
      renderHistory();
      if (autoSelectFirst && !state.analysisId) {
        const done = state.history.find((h) => h.trang_thai === "hoan_thanh");
        if (done) {
          await selectAnalysis(done.id, false);
        }
      }
    } catch (e) {
      console.error("Không tải được lịch sử:", e);
    }
  }

  function renderHistory() {
    const box = $("history-list");
    if (!state.history.length) {
      box.innerHTML = `<div class="muted" style="color:#9cb4cc;font-size:12px">Chưa có phiên nào</div>`;
      return;
    }
    box.innerHTML = state.history
      .map((item) => {
        const active = item.id === state.analysisId ? "active" : "";
        const tag = item.la_du_lieu_demo ? " [Minh họa]" : "";
        const st =
          item.trang_thai === "hoan_thanh"
            ? `${FMT_INT.format(item.so_dong_hop_le)} ý kiến`
            : item.trang_thai === "loi"
            ? "Lỗi"
            : `Đang xử lý (${FMT_DEC1.format(item.tien_do)}%)`;
        return `<button class="history-item ${active}" data-aid="${esc(item.id)}" title="${esc(item.ten_tep)}">
          <span class="h-name">${esc(item.ten_tep)}${tag}</span>
          <span class="h-meta">${st}</span>
        </button>`;
      })
      .join("");
    box.querySelectorAll(".history-item").forEach((btn) => {
      btn.addEventListener("click", () => selectAnalysis(btn.dataset.aid, true));
    });
  }

  async function selectAnalysis(id, goDashboard) {
    state.analysisId = id;
    state.filters = { khoa: "", hoc_ky: "", giang_vien: "", hoc_phan: "", chu_de: "", cam_xuc: "", che_do: "cau", dung_nhan_da_sua: false };
    if ($("chk-use-corrected")) $("chk-use-corrected").checked = false;
    state.rowsPage.offset = 0;
    state.rowsPage.q = "";
    renderHistory();
    if (goDashboard) {
      switchView("dashboard");
    } else {
      await refreshDashboard();
    }
  }

  /* ================== TỔNG QUAN (DASHBOARD) ================== */
  function syncFilterControls(options) {
    const mapping = [
      ["f-khoa", "khoa", "Tất cả khoa/bộ môn"],
      ["f-hoc-ky", "hoc_ky", "Tất cả học kỳ"],
      ["f-giang-vien", "giang_vien", "Tất cả giảng viên"],
      ["f-hoc-phan", "hoc_phan", "Tất cả học phần"],
      ["f-chu-de", "chu_de", "Tất cả chủ đề"],
      ["f-cam-xuc", "cam_xuc", "Tất cả cảm xúc"],
    ];
    mapping.forEach(([elId, key, placeholder]) => {
      const sel = $(elId);
      if (!sel) return;
      const vals = (options && options[key]) || [];
      const cur = state.filters[key] || "";
      sel.innerHTML =
        `<option value="">${placeholder}</option>` +
        vals.map((v) => `<option value="${esc(v)}">${esc(v)}</option>`).join("");
      sel.value = vals.includes(cur) ? cur : "";
      sel.disabled = vals.length === 0;
    });
    document.querySelectorAll("[data-mode]").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.mode === state.filters.che_do);
    });
  }

  async function refreshDashboard() {
    if (!state.analysisId) {
      $("dash-empty").classList.remove("hidden");
      $("dash-content").classList.add("hidden");
      return;
    }
    $("dash-empty").classList.add("hidden");
    $("dash-content").classList.remove("hidden");
    showErr("dash-err", "");
    try {
      const data = await API.getDashboard(state.analysisId, state.filters);
      state.dashboard = data;
      renderDashboard(data);
      await loadRowsPage();
    } catch (e) {
      showErr("dash-err", e.message);
    }
  }

  function renderDashboard(d) {
    // Banner dữ liệu minh họa
    $("demo-banner").classList.toggle("hidden", !d.la_du_lieu_demo);
    $("dash-file-meta").textContent = `${d.ten_tep} · Phân tích lúc ${formatDate(d.thoi_gian_tao)} (${FMT_DEC1.format(d.thoi_gian_giay)} giây)`;

    syncFilterControls(d.bo_loc_tuy_chon);

    const tq = d.tong_quan;
    const unitLabel = tq.che_do === "y" ? "ý (sau tách câu)" : "ý kiến hợp lệ";
    $("kpi-total").textContent = FMT_INT.format(tq.so_y_kien);
    $("kpi-total-sub").textContent = `${unitLabel} · Bỏ qua: ${FMT_INT.format(tq.so_dong_bo_qua)} · Nhiều ý: ${FMT_INT.format(tq.so_cau_nhieu_y)}`;

    const negL = d.nhan_chuan.cam_xuc[0];
    const neuL = d.nhan_chuan.cam_xuc[1];
    const posL = d.nhan_chuan.cam_xuc[2];
    $("kpi-neg").textContent = FMT_DEC1.format(tq.cam_xuc_ti_le[negL] || 0) + "%";
    $("kpi-neg-sub").textContent = `${FMT_INT.format(tq.cam_xuc_dem[negL] || 0)} ý kiến`;
    $("kpi-neu").textContent = FMT_DEC1.format(tq.cam_xuc_ti_le[neuL] || 0) + "%";
    $("kpi-neu-sub").textContent = `${FMT_INT.format(tq.cam_xuc_dem[neuL] || 0)} ý kiến`;
    $("kpi-pos").textContent = FMT_DEC1.format(tq.cam_xuc_ti_le[posL] || 0) + "%";
    $("kpi-pos-sub").textContent = `${FMT_INT.format(tq.cam_xuc_dem[posL] || 0)} ý kiến`;

    // Biểu đồ chủ đề
    AppCharts.renderTopicStacked("chart-topic", d.theo_chu_de, d.nhan_chuan);

    // Biểu đồ xu hướng học kỳ
    const hasTrend = d.xu_huong_hoc_ky && d.xu_huong_hoc_ky.length >= 2;
    $("trend-card").classList.toggle("hidden", !hasTrend);
    if (hasTrend) {
      AppCharts.renderSemesterTrend("chart-trend", d.xu_huong_hoc_ky, d.nhan_chuan.chu_de);
    }

    // Cảnh báo
    renderAlerts(d.canh_bao, d.nguong);

    // Bảng xếp hạng
    const hasGv = d.xep_hang_giang_vien && d.xep_hang_giang_vien.length > 0;
    const hasHp = d.xep_hang_hoc_phan && d.xep_hang_hoc_phan.length > 0;
    $("rank-card").classList.toggle("hidden", !hasGv && !hasHp);
    if (hasGv || hasHp) {
      if (state.rankTab === "giang_vien" && !hasGv) state.rankTab = "hoc_phan";
      if (state.rankTab === "hoc_phan" && !hasHp) state.rankTab = "giang_vien";
      $("tab-rank-gv").classList.toggle("hidden", !hasGv);
      $("tab-rank-hp").classList.toggle("hidden", !hasHp);
      $("tab-rank-gv").classList.toggle("active", state.rankTab === "giang_vien");
      $("tab-rank-hp").classList.toggle("active", state.rankTab === "hoc_phan");
      $("rank-min-n-note").textContent = `Chỉ xếp hạng đối tượng có tối thiểu ${d.nguong.min_n} ý kiến.`;
      renderRankingTable();
    }
  }

  function renderAlerts(alerts, nguong) {
    const el = $("alerts-list");
    $("alerts-threshold").textContent = `Ngưỡng: ≥ ${FMT_DEC1.format(nguong.ti_le_tieu_cuc_canh_bao)}% tiêu cực hoặc tăng ≥ ${FMT_DEC1.format(nguong.muc_tang_diem_pt_canh_bao)} điểm % so với học kỳ trước (tối thiểu ${nguong.min_n} ý kiến).`;
    if (!alerts || !alerts.length) {
      el.innerHTML = `<div class="muted">Không có cảnh báo nào theo bộ lọc hiện tại.</div>`;
      return;
    }
    el.innerHTML = alerts
      .map((a) => {
        const cls = a.loai_canh_bao === "tang_dot_bien" ? "alert-item spike" : "alert-item";
        return `<div class="${cls}">
          <strong>[${esc(a.loai_doi_tuong)}] ${esc(a.ten)}</strong>
          <div style="font-size:13px;margin-top:2px">${esc(a.ly_do)} · Căn cứ: <b>${FMT_INT.format(a.so_y_kien)}</b> ý kiến (${FMT_INT.format(a.so_tieu_cuc)} tiêu cực).</div>
        </div>`;
      })
      .join("");
  }

  function renderRankingTable() {
    if (!state.dashboard) return;
    const raw =
      state.rankTab === "giang_vien"
        ? state.dashboard.xep_hang_giang_vien || []
        : state.dashboard.xep_hang_hoc_phan || [];
    const { key, dir } = state.rankSort;
    const mul = dir === "asc" ? 1 : -1;

    const sorted = [...raw].sort((a, b) => {
      if (a.du_du_lieu !== b.du_du_lieu) return a.du_du_lieu ? -1 : 1;
      if (key === "ten") return a.ten.localeCompare(b.ten, "vi") * mul;
      return ((a[key] ?? -1) - (b[key] ?? -1)) * mul;
    });

    const tbody = $("rank-tbody");
    tbody.innerHTML = sorted
      .map((r) => {
        if (!r.du_du_lieu) {
          return `<tr class="muted-row">
            <td><strong>${esc(r.ten)}</strong></td>
            <td class="num">${FMT_INT.format(r.so_y_kien)}</td>
            <td colspan="3"><i>${esc(r.ghi_chu)}</i></td>
          </tr>`;
        }
        return `<tr>
          <td><strong>${esc(r.ten)}</strong></td>
          <td class="num">${FMT_INT.format(r.so_y_kien)}</td>
          <td class="num" style="color:var(--pos);font-weight:600">${FMT_DEC1.format(r.ti_le_tich_cuc)}%</td>
          <td class="num" style="color:var(--neg);font-weight:600">${FMT_DEC1.format(r.ti_le_tieu_cuc)}%</td>
          <td>${r.ti_le_tieu_cuc >= state.dashboard.nguong.ti_le_tieu_cuc_canh_bao ? '<span class="chip chip-neg">Cần lưu ý</span>' : '<span class="chip chip-pos">Ổn định</span>'}</td>
        </tr>`;
      })
      .join("");
  }

  async function loadRowsPage() {
    if (!state.analysisId) return;
    const params = {
      ...state.filters,
      q: state.rowsPage.q,
      offset: state.rowsPage.offset,
      limit: state.rowsPage.limit,
    };
    const data = await API.getRows(state.analysisId, params);
    state.rowsPage.total = data.tong;
    const from = data.tong ? data.offset + 1 : 0;
    const to = Math.min(data.offset + data.limit, data.tong);
    $("rows-meta").textContent = `Hiển thị ${FMT_INT.format(from)}–${FMT_INT.format(to)} trên tổng ${FMT_INT.format(data.tong)} mục`;
    $("btn-prev-rows").disabled = data.offset <= 0;
    $("btn-next-rows").disabled = data.offset + data.limit >= data.tong;

    const tbody = $("rows-tbody");
    if (!data.dong.length) {
      tbody.innerHTML = `<tr><td colspan="6" class="muted" style="text-align:center;padding:18px">Không có dòng nào khớp bộ lọc.</td></tr>`;
      return;
    }
    tbody.innerHTML = data.dong
      .map((r) => {
        const metaParts = [r.giang_vien, r.hoc_phan, r.hoc_ky].filter(Boolean);
        const multiHtml =
          r.nhieu_y && r.cac_y && r.cac_y.length
            ? `<div style="margin-top:4px;font-size:12px;color:var(--muted)">
                <span class="chip chip-acc">Nhiều ý (${r.cac_y.length})</span>
                ${r.cac_y.map((c) => `<div style="margin-top:2px">• "${esc(c.van_ban)}" → ${esc(c.cam_xuc)} / ${esc(c.chu_de)}</div>`).join("")}
               </div>`
            : "";
        return `<tr>
          <td>
            <div>${esc(r.y_kien)}</div>
            ${metaParts.length ? `<div class="muted" style="font-size:11.5px;margin-top:2px">${esc(metaParts.join(" · "))}</div>` : ""}
            ${multiHtml}
          </td>
          <td>${chipHtml(r.cam_xuc)}</td>
          <td class="num">${FMT_DEC1.format((r.cam_xuc_do_tin_cay || 0) * 100)}%</td>
          <td>${esc(r.chu_de)}</td>
          <td class="num">${FMT_DEC1.format((r.chu_de_do_tin_cay || 0) * 100)}%</td>
          <td><button class="btn btn-sm explain-row-btn" data-text="${esc(r.y_kien)}">Giải thích</button></td>
        </tr>`;
      })
      .join("");

    tbody.querySelectorAll(".explain-row-btn").forEach((btn) => {
      btn.addEventListener("click", () => openExplainModal(btn.dataset.text));
    });
  }

  /* ================== GIẢI THÍCH OCCLUSION (RENDER + MODAL) ================== */
  function renderOcclusionHtml(items, predictedLabel) {
    if (!items || !items.length) return `<div class="muted">Không có dữ liệu giải thích.</div>`;
    const maxAbs = Math.max(0.05, ...items.map((it) => Math.abs(it.muc_do)));
    const isNeg = predictedLabel === "Tiêu cực";
    const isPos = predictedLabel === "Tích cực";

    const tokensHtml = items
      .map((it) => {
        const norm = Math.min(1, Math.abs(it.muc_do) / maxAbs);
        let bg = "rgba(127, 140, 141, 0.12)";
        if (it.muc_do > 0.002) {
          const alpha = (0.14 + norm * 0.52).toFixed(2);
          bg = isNeg
            ? `rgba(192, 57, 43, ${alpha})`
            : isPos
            ? `rgba(46, 139, 87, ${alpha})`
            : `rgba(31, 78, 121, ${alpha})`;
        } else if (it.muc_do < -0.002) {
          const alpha = (0.12 + norm * 0.42).toFixed(2);
          bg = `rgba(211, 84, 0, ${alpha})`;
        }
        const sign = it.muc_do >= 0 ? "+" : "";
        const title = `Từ: "${it.tu.replace(/_/g, " ")}" | Mức độ ảnh hưởng: ${sign}${FMT_DEC3.format(it.muc_do)} (${it.muc_do >= 0 ? "đẩy về nhãn dự đoán" : "giảm xác suất nhãn dự đoán"})`;
        return `<span class="tok" style="background:${bg}" title="${esc(title)}" tabindex="0">${esc(it.tu.replace(/_/g, " "))}</span>`;
      })
      .join("");

    const posSwatch = isNeg ? "rgba(192,57,43,0.45)" : isPos ? "rgba(46,139,87,0.45)" : "rgba(31,78,121,0.45)";
    return `<div class="token-list">${tokensHtml}</div>
      <div class="explain-legend">
        <span><i class="swatch" style="background:${posSwatch}"></i>Đẩy về nhãn "${esc(predictedLabel)}" (càng đậm càng quan trọng)</span>
        <span><i class="swatch" style="background:rgba(211,84,0,0.35)"></i>Giảm xác suất nhãn dự đoán</span>
        <span>Di chuột lên từng từ để xem mức thay đổi xác suất.</span>
      </div>`;
  }

  async function openExplainModal(text) {
    $("modal-backdrop").classList.remove("hidden");
    $("modal-body").innerHTML = `<div class="muted">Đang tính mức ảnh hưởng của từng từ…</div>`;
    try {
      const r = await API.predictOne({ text, explain: true, split: true });
      const warns = (r.canh_bao || []).map((w) => `<div class="warn-box">${esc(w)}</div>`).join("");
      const clausesHtml =
        r.nhieu_y && r.cac_y.length
          ? `<div style="margin-top:12px"><b>Các ý đã tách (${r.cac_y.length}):</b>
              <div class="clause-list">
                ${r.cac_y.map((c) => `<div class="clause-item"><span>"${esc(c.van_ban)}"</span><span>${chipHtml(c.cam_xuc)} ${chipHtml(c.chu_de)}</span></div>`).join("")}
              </div></div>`
          : "";
      $("modal-body").innerHTML = `
        <div style="margin-bottom:10px"><b>Câu gốc:</b> ${esc(r.cau)}</div>
        <div style="display:flex;gap:12px;flex-wrap:wrap;margin-bottom:12px">
          <span>Cảm xúc: ${chipHtml(r.cam_xuc)}</span>
          <span>Chủ đề: ${chipHtml(r.chu_de)}</span>
          <span class="muted">Thời gian: ${FMT_DEC1.format(r.thoi_gian_ms)} ms</span>
        </div>
        <div style="margin-bottom:6px"><b>Ảnh hưởng từng từ đến nhãn cảm xúc (${esc(r.cam_xuc)}):</b></div>
        ${renderOcclusionHtml(r.giai_thich, r.cam_xuc)}
        ${clausesHtml}
        ${warns}
      `;
    } catch (e) {
      $("modal-body").innerHTML = `<div class="err-box">${esc(e.message)}</div>`;
    }
  }

  /* ================== PHÂN TÍCH MỘT CÂU ================== */
  function renderProbBars(containerId, probs) {
    const el = $(containerId);
    el.innerHTML = Object.entries(probs || {})
      .map(([name, val]) => {
        const pct = val * 100;
        const color = AppCharts.COLORS[name] || "#1f4e79";
        return `<div class="prob-bar">
          <span class="p-name">${esc(name)}</span>
          <span class="p-track"><span class="p-fill" style="width:${pct.toFixed(1)}%;background:${color}"></span></span>
          <span class="p-val">${FMT_DEC1.format(pct)}%</span>
        </div>`;
      })
      .join("");
  }

  async function runSinglePredict() {
    showErr("single-err", "");
    const text = $("single-input").value;
    const btn = $("btn-predict-one");
    btn.disabled = true;
    btn.textContent = "Đang phân tích…";
    try {
      const r = await API.predictOne({
        text,
        explain: $("chk-explain").checked,
        split: $("chk-split").checked,
      });
      $("single-result").classList.remove("hidden");
      $("res-cx-chip").innerHTML = chipHtml(r.cam_xuc);
      $("res-cd-chip").innerHTML = chipHtml(r.chu_de);
      renderProbBars("res-cx-bars", r.cam_xuc_xac_suat);
      renderProbBars("res-cd-bars", r.chu_de_xac_suat);
      $("res-seg").textContent = `Sau tiền xử lý: ${r.sau_tien_xu_ly} · Thời gian: ${FMT_DEC1.format(r.thoi_gian_ms)} ms`;

      const warnEl = $("res-warnings");
      warnEl.innerHTML = (r.canh_bao || []).map((w) => `<div class="warn-box">${esc(w)}</div>`).join("");

      const splitBox = $("res-split-box");
      if (r.nhieu_y && r.cac_y && r.cac_y.length) {
        splitBox.classList.remove("hidden");
        $("res-clauses").innerHTML = r.cac_y
          .map(
            (c) => `<div class="clause-item">
              <span>"${esc(c.van_ban)}"</span>
              <span>${chipHtml(c.cam_xuc)} ${chipHtml(c.chu_de)}</span>
            </div>`
          )
          .join("");
      } else {
        splitBox.classList.add("hidden");
      }

      const expBox = $("res-explain-box");
      if (r.giai_thich && r.giai_thich.length) {
        expBox.classList.remove("hidden");
        $("res-explain-cx").innerHTML = renderOcclusionHtml(r.giai_thich, r.cam_xuc);
      } else {
        expBox.classList.add("hidden");
      }
    } catch (e) {
      showErr("single-err", e.message);
    } finally {
      btn.disabled = false;
      btn.textContent = "Phân tích";
    }
  }

  /* ================== TẢI DỮ LIỆU & TÁC VỤ NỀN ================== */
  function renderInspectMapping(info) {
    $("mapping-card").classList.remove("hidden");
    $("inspect-summary").textContent = `Tệp: ${info.ten_tep} · ${FMT_INT.format(info.so_dong)} dòng · ${info.cac_cot.length} cột`;

    const roles = [
      ["map-y-kien", "y_kien", false],
      ["map-giang-vien", "giang_vien", true],
      ["map-hoc-phan", "hoc_phan", true],
      ["map-khoa", "khoa", true],
      ["map-hoc-ky", "hoc_ky", true],
    ];
    roles.forEach(([elId, role, optional]) => {
      const sel = $(elId);
      sel.innerHTML =
        (optional ? `<option value="">(Không sử dụng)</option>` : "") +
        info.cac_cot.map((c) => `<option value="${esc(c)}">${esc(c)}</option>`).join("");
      sel.value = info.goi_y_cot[role] || "";
    });

    const head = `<tr>${info.cac_cot.map((c) => `<th>${esc(c)}</th>`).join("")}</tr>`;
    const body = info.mau_dong
      .map((row) => `<tr>${info.cac_cot.map((c) => `<td>${esc(row[c])}</td>`).join("")}</tr>`)
      .join("");
    $("preview-table").innerHTML = `<thead>${head}</thead><tbody>${body}</tbody>`;
  }

  async function handleFileSelected(file) {
    showErr("upload-err", "");
    $("mapping-card").classList.add("hidden");
    if (!file) return;
    state.pendingFile = file;
    state.pendingGSheetUrl = "";
    try {
      const info = await API.inspectFile(file);
      renderInspectMapping(info);
    } catch (e) {
      showErr("upload-err", e.message);
    }
  }

  async function handleInspectGSheet() {
    showErr("upload-err", "");
    $("mapping-card").classList.add("hidden");
    const url = ($("gsheet-url").value || "").trim();
    if (!url) {
      showErr("upload-err", "Vui lòng dán liên kết Google Sheets trước.");
      return;
    }
    const btn = $("btn-inspect-gsheet");
    btn.disabled = true;
    btn.textContent = "Đang đọc…";
    try {
      const info = await API.inspectGSheet(url);
      state.pendingFile = null;
      state.pendingGSheetUrl = url;
      renderInspectMapping(info);
    } catch (e) {
      showErr("upload-err", e.message);
    } finally {
      btn.disabled = false;
      btn.textContent = "Đọc Google Sheet";
    }
  }

  function startPolling(aid) {
    if (state.pollTimer) clearInterval(state.pollTimer);
    $("progress-card").classList.remove("hidden");
    $("progress-fill").style.width = "2%";
    $("progress-text").textContent = "Đang khởi tạo tác vụ phân tích…";

    const poll = async () => {
      try {
        const st = await API.getStatus(aid);
        const pct = Math.max(2, st.tien_do || 0);
        $("progress-fill").style.width = `${pct}%`;
        $("progress-text").textContent = `Đã xử lý ${FMT_INT.format(st.so_dong_da_xu_ly)} / ${FMT_INT.format(st.so_dong_hop_le)} ý kiến hợp lệ (${FMT_DEC1.format(st.tien_do)}%)`;
        if (st.trang_thai === "hoan_thanh") {
          clearInterval(state.pollTimer);
          state.pollTimer = null;
          $("progress-card").classList.add("hidden");
          await loadHistory(false);
          await selectAnalysis(aid, true);
        } else if (st.trang_thai === "loi") {
          clearInterval(state.pollTimer);
          state.pollTimer = null;
          $("progress-card").classList.add("hidden");
          showErr("upload-err", st.loi || "Phân tích thất bại.");
        }
      } catch (e) {
        clearInterval(state.pollTimer);
        state.pollTimer = null;
        showErr("upload-err", e.message);
      }
    };
    poll();
    state.pollTimer = setInterval(poll, 600);
  }

  async function startFileAnalysis() {
    showErr("upload-err", "");
    if (!state.pendingFile && !state.pendingGSheetUrl) {
      showErr("upload-err", "Vui lòng chọn tệp CSV/Excel hoặc đọc liên kết Google Sheets trước.");
      return;
    }
    const colMap = {
      y_kien: $("map-y-kien").value,
      giang_vien: $("map-giang-vien").value,
      hoc_phan: $("map-hoc-phan").value,
      khoa: $("map-khoa").value,
      hoc_ky: $("map-hoc-ky").value,
    };
    const btn = $("btn-start-analysis");
    btn.disabled = true;
    try {
      const job = state.pendingGSheetUrl
        ? await API.createGSheetAnalysis(state.pendingGSheetUrl, colMap)
        : await API.createAnalysis(state.pendingFile, colMap);
      startPolling(job.id);
    } catch (e) {
      showErr("upload-err", e.message);
    } finally {
      btn.disabled = false;
    }
  }

  async function startDemoAnalysis() {
    showErr("upload-err", "");
    const btn = $("btn-demo-data");
    btn.disabled = true;
    try {
      const job = await API.startDemo();
      switchView("upload");
      startPolling(job.id);
    } catch (e) {
      showErr("upload-err", e.message);
    } finally {
      btn.disabled = false;
    }
  }

  /* ================== VẤN ĐỀ NỔI BẬT (F2) ================== */
  async function refreshIssues() {
    if (!state.analysisId) {
      $("issues-empty").classList.remove("hidden");
      $("issues-content").classList.add("hidden");
      return;
    }
    $("issues-empty").classList.add("hidden");
    $("issues-content").classList.remove("hidden");
    showErr("issues-err", "");
    try {
      const data = await API.getIssues(state.analysisId, state.filters);
      state.issues = data;
      renderIssues();
    } catch (e) {
      showErr("issues-err", e.message);
    }
  }

  function renderIssues() {
    if (!state.issues) return;
    const activeFilters = Object.entries(state.filters)
      .filter(([k, v]) => v && k !== "che_do")
      .map(([k, v]) => `${k}: ${v}`);
    $("issues-filter-summary").textContent =
      `Đang xét ${FMT_INT.format(state.issues.so_y_kien_xet)} ý kiến` +
      (activeFilters.length ? ` · Bộ lọc: ${activeFilters.join(", ")}` : " · Toàn bộ dữ liệu");

    const map = state.issues[state.issueMode] || {};
    const isNeg = state.issueMode === "van_de_noi_bat";
    const grid = $("issues-grid");
    grid.innerHTML = Object.entries(map)
      .map(([topic, list]) => {
        const body = !list.length
          ? `<div class="muted">Chưa có cụm từ nào xuất hiện từ ${state.issues.nguong_toi_thieu} lần trở lên.</div>`
          : list
              .map(
                (it) => `<div class="issue-item">
                  <div class="issue-head">
                    <span class="issue-term">${esc(it.hien_thi)}</span>
                    <span class="${isNeg ? "chip chip-neg" : "chip chip-pos"}">${FMT_INT.format(it.so_luot_nhac)} lượt · ${FMT_DEC1.format(it.ti_le_phan_tram)}%</span>
                  </div>
                  <ul class="issue-quotes">
                    ${(it.cau_tieu_bieu || [])
                      .map((ex) => `<li>"${esc(ex.y_kien)}" <span class="muted">(${FMT_DEC1.format(ex.xac_suat * 100)}%)</span></li>`)
                      .join("")}
                  </ul>
                </div>`
              )
              .join("");
        return `<div class="card" style="margin-bottom:0">
          <div class="card-header"><h3 class="card-title">${esc(topic)}</h3></div>
          ${body}
        </div>`;
      })
      .join("");
  }

  /* ================== BÁO CÁO (F5) ================== */
  function renderReportsView() {
    if (!state.analysisId || !state.dashboard) {
      $("reports-empty").classList.remove("hidden");
      $("reports-content").classList.add("hidden");
      return;
    }
    $("reports-empty").classList.add("hidden");
    $("reports-content").classList.remove("hidden");
    const d = state.dashboard;
    $("report-file-name").textContent = d.ten_tep + (d.la_du_lieu_demo ? " (Dữ liệu minh họa)" : "");
    $("report-count").textContent = `${FMT_INT.format(d.tong_quan.so_y_kien)} ý kiến (${d.tong_quan.che_do === "y" ? "theo ý" : "theo câu"})`;
    const active = Object.entries(state.filters)
      .filter(([k, v]) => v && k !== "che_do")
      .map(([k, v]) => `${k} = ${v}`);
    $("report-filters").textContent = active.length ? active.join(" · ") : "Không lọc (toàn bộ dữ liệu)";
    $("btn-download-docx").href = API.reportDocxUrl(state.analysisId, state.filters);
    $("btn-download-csv").href = API.exportCsvUrl(state.analysisId, state.filters);
  }

  /* ================== HÀNG ĐỢI DUYỆT (F8) ================== */
  async function refreshReviewQueue() {
    if (!state.analysisId) {
      $("review-empty").classList.remove("hidden");
      $("review-content").classList.add("hidden");
      return;
    }
    $("review-empty").classList.add("hidden");
    $("review-content").classList.remove("hidden");
    showErr("review-err", "");
    try {
      const data = await API.getReviewQueue(state.analysisId, { mode: state.reviewMode, limit: 100 });
      $("review-summary").textContent =
        `Tổng cần duyệt: ${FMT_INT.format(data.tong)} · Chưa sửa: ${FMT_INT.format(data.chua_sua)} · Đã sửa: ${FMT_INT.format(data.da_sua)}`;
      const labels = (state.dashboard && state.dashboard.nhan_chuan) || {
        cam_xuc: ["Tiêu cực", "Trung tính", "Tích cực"],
        chu_de: ["Giảng viên", "Chương trình đào tạo", "Cơ sở vật chất", "Khác"],
      };
      const tbody = $("review-tbody");
      if (!data.danh_sach.length) {
        tbody.innerHTML = `<tr><td colspan="5" class="muted" style="text-align:center;padding:18px">Không có câu nào trong danh sách duyệt theo bộ lọc này.</td></tr>`;
        return;
      }
      tbody.innerHTML = data.danh_sach
        .map((it, idx) => {
          const cxOpts = labels.cam_xuc
            .map((l) => `<option value="${esc(l)}" ${l === it.cam_xuc_sua ? "selected" : ""}>${esc(l)}</option>`)
            .join("");
          const cdOpts = labels.chu_de
            .map((l) => `<option value="${esc(l)}" ${l === it.chu_de_sua ? "selected" : ""}>${esc(l)}</option>`)
            .join("");
          const badge = it.da_sua
            ? `<span class="chip chip-pos">Đã sửa</span>`
            : `<span class="chip chip-neg">Chưa sửa</span>`;
          return `<tr data-ridx="${idx}">
            <td>
              <div>${esc(it.y_kien)}</div>
              <div class="muted" style="font-size:11.5px;margin-top:3px">${badge} · ${esc((it.ly_do || []).join(" · "))}</div>
            </td>
            <td>
              <div>${chipHtml(it.cam_xuc_mo_hinh)} (${FMT_DEC1.format(it.cam_xuc_do_tin_cay * 100)}%)</div>
              <div class="muted" style="font-size:12px;margin-top:3px">${esc(it.chu_de_mo_hinh)} (${FMT_DEC1.format(it.chu_de_do_tin_cay * 100)}%)</div>
            </td>
            <td><select class="rv-cx" aria-label="Cảm xúc sửa">${cxOpts}</select></td>
            <td><select class="rv-cd" aria-label="Chủ đề sửa">${cdOpts}</select></td>
            <td><button type="button" class="btn btn-sm btn-primary rv-save-btn">Lưu</button></td>
          </tr>`;
        })
        .join("");

      tbody.querySelectorAll(".rv-save-btn").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const tr = btn.closest("tr");
          const it = data.danh_sach[Number(tr.dataset.ridx)];
          const cxNew = tr.querySelector(".rv-cx").value;
          const cdNew = tr.querySelector(".rv-cd").value;
          btn.disabled = true;
          btn.textContent = "Đang lưu…";
          try {
            await API.saveCorrection({
              y_kien: it.y_kien,
              cam_xuc_mo_hinh: it.cam_xuc_mo_hinh,
              chu_de_mo_hinh: it.chu_de_mo_hinh,
              cam_xuc_sua: cxNew,
              chu_de_sua: cdNew,
              id_phien: state.analysisId,
              row_id: it.row_id,
            });
            btn.textContent = "✓ Đã lưu";
            await refreshReviewQueue();
          } catch (e) {
            showErr("review-err", e.message);
            btn.disabled = false;
            btn.textContent = "Lưu";
          }
        });
      });
    } catch (e) {
      showErr("review-err", e.message);
    }
  }

  /* ================== KHỞI TẠO SỰ KIỆN ================== */
  async function init() {
    // Điều hướng
    document.querySelectorAll(".nav-btn").forEach((btn) => {
      btn.addEventListener("click", () => switchView(btn.dataset.view));
    });
    $("menu-toggle").addEventListener("click", () => $("sidebar").classList.toggle("open"));

    // Nút chuyển nhanh từ trạng thái rỗng
    document.querySelectorAll("[data-go-upload]").forEach((b) =>
      b.addEventListener("click", () => switchView("upload"))
    );
    document.querySelectorAll("[data-go-demo]").forEach((b) =>
      b.addEventListener("click", startDemoAnalysis)
    );

    // Bộ lọc Dashboard
    const filterMap = [
      ["f-khoa", "khoa"],
      ["f-hoc-ky", "hoc_ky"],
      ["f-giang-vien", "giang_vien"],
      ["f-hoc-phan", "hoc_phan"],
      ["f-chu-de", "chu_de"],
      ["f-cam-xuc", "cam_xuc"],
    ];
    filterMap.forEach(([elId, key]) => {
      $(elId).addEventListener("change", (e) => {
        state.filters[key] = e.target.value;
        state.rowsPage.offset = 0;
        refreshDashboard();
      });
    });
    document.querySelectorAll("[data-mode]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.filters.che_do = btn.dataset.mode;
        state.rowsPage.offset = 0;
        refreshDashboard();
      });
    });
    $("btn-reset-filters").addEventListener("click", () => {
      state.filters = { khoa: "", hoc_ky: "", giang_vien: "", hoc_phan: "", chu_de: "", cam_xuc: "", che_do: "cau", dung_nhan_da_sua: false };
      if ($("chk-use-corrected")) $("chk-use-corrected").checked = false;
      state.rowsPage.offset = 0;
      refreshDashboard();
    });
    if ($("chk-use-corrected")) {
      $("chk-use-corrected").addEventListener("change", (e) => {
        state.filters.dung_nhan_da_sua = e.target.checked;
        state.rowsPage.offset = 0;
        refreshDashboard();
      });
    }
    if ($("review-mode")) {
      $("review-mode").addEventListener("change", (e) => {
        state.reviewMode = e.target.value;
        refreshReviewQueue();
      });
    }

    // Bảng xếp hạng
    $("tab-rank-gv").addEventListener("click", () => {
      state.rankTab = "giang_vien";
      $("tab-rank-gv").classList.add("active");
      $("tab-rank-hp").classList.remove("active");
      renderRankingTable();
    });
    $("tab-rank-hp").addEventListener("click", () => {
      state.rankTab = "hoc_phan";
      $("tab-rank-hp").classList.add("active");
      $("tab-rank-gv").classList.remove("active");
      renderRankingTable();
    });
    document.querySelectorAll("th[data-sort]").forEach((th) => {
      th.addEventListener("click", () => {
        const k = th.dataset.sort;
        if (state.rankSort.key === k) {
          state.rankSort.dir = state.rankSort.dir === "desc" ? "asc" : "desc";
        } else {
          state.rankSort = { key: k, dir: "desc" };
        }
        renderRankingTable();
      });
    });

    // Tìm kiếm & phân trang bảng dòng
    let searchTimer = null;
    $("rows-search").addEventListener("input", (e) => {
      clearTimeout(searchTimer);
      searchTimer = setTimeout(() => {
        state.rowsPage.q = e.target.value;
        state.rowsPage.offset = 0;
        loadRowsPage();
      }, 250);
    });
    $("btn-prev-rows").addEventListener("click", () => {
      state.rowsPage.offset = Math.max(0, state.rowsPage.offset - state.rowsPage.limit);
      loadRowsPage();
    });
    $("btn-next-rows").addEventListener("click", () => {
      state.rowsPage.offset += state.rowsPage.limit;
      loadRowsPage();
    });

    // Phân tích một câu
    $("single-examples").innerHTML = EXAMPLES.map(
      (ex) => `<button type="button" class="example-pill">${esc(ex)}</button>`
    ).join("");
    $("single-examples").querySelectorAll(".example-pill").forEach((b) => {
      b.addEventListener("click", () => {
        $("single-input").value = b.textContent;
        runSinglePredict();
      });
    });
    $("btn-predict-one").addEventListener("click", runSinglePredict);

    // Tải tệp, Google Sheet & Demo
    $("file-input").addEventListener("change", (e) => handleFileSelected(e.target.files[0]));
    if ($("btn-inspect-gsheet")) {
      $("btn-inspect-gsheet").addEventListener("click", handleInspectGSheet);
    }
    $("btn-start-analysis").addEventListener("click", startFileAnalysis);
    $("btn-demo-data").addEventListener("click", startDemoAnalysis);

    // Vấn đề nổi bật
    document.querySelectorAll("[data-issue-mode]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.issueMode = btn.dataset.issueMode;
        document.querySelectorAll("[data-issue-mode]").forEach((x) => x.classList.toggle("active", x === btn));
        renderIssues();
      });
    });

    // Modal giải thích
    $("modal-close").addEventListener("click", () => $("modal-backdrop").classList.add("hidden"));
    $("modal-backdrop").addEventListener("click", (e) => {
      if (e.target === $("modal-backdrop")) $("modal-backdrop").classList.add("hidden");
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") $("modal-backdrop").classList.add("hidden");
    });

    // Tải thông tin mô hình & lịch sử
    try {
      const h = await API.health();
      $("model-info").textContent = `Cảm xúc: ${h.mo_hinh.cam_xuc} · Chủ đề: ${h.mo_hinh.chu_de}`;
    } catch {
      $("model-info").textContent = "Không kết nối được máy chủ";
    }
    await loadHistory(true);
  }

  document.addEventListener("DOMContentLoaded", init);
})();
