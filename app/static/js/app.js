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

  const FILTER_LABELS = {
    khoa: "Khoa/Bộ môn",
    hoc_ky: "Học kỳ",
    giang_vien: "Giảng viên",
    hoc_phan: "Học phần",
    chu_de: "Chủ đề",
    cam_xuc: "Cảm xúc",
  };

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
    reviewFocusIdx: 0,
    reviewLabels: {
      cam_xuc: ["Tiêu cực", "Trung tính", "Tích cực"],
      chu_de: ["Giảng viên", "Chương trình đào tạo", "Cơ sở vật chất", "Khác"],
    },
    rankTab: "giang_vien",
    rankSort: { key: "ti_le_tieu_cuc_thuc", dir: "desc" },
    rowsPage: { offset: 0, limit: 30, q: "", total: 0 },
    pendingFile: null,
    pendingGSheetUrl: "",
    showAllAlerts: false,
    pollTimer: null,
    activeJobId: null,
    queue: [],
    history: [],
    auth: { da_dang_nhap: false, role: "guest", la_admin: false, co_the_tao_form: false, gforms_da_ket_noi: false, oauth_san_sang: false, user: null },
    gformsSchema: null,
    gformsSyncs: [],
    builderQuestions: [],
    importTargetFormId: null,
    healthTimer: null,
  };

  const $ = (id) => document.getElementById(id);
  const esc = (s) =>
    String(s ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");

  function setLoading(on) {
    const el = $("top-loader");
    if (el) el.classList.toggle("hidden", !on);
  }

  function toast(msg, type = "info") {
    const box = $("toast-container");
    if (!box) return;
    const el = document.createElement("div");
    el.className = `toast ${type}`;
    el.textContent = msg;
    box.appendChild(el);
    setTimeout(() => {
      el.style.opacity = "0";
      el.style.transition = "opacity 0.25s";
      setTimeout(() => el.remove(), 260);
    }, 3200);
  }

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

  /* Điều hướng & Mobile Sidebar */
  const VIEW_TITLES = {
    dashboard: "Tổng quan khảo sát",
    single: "Phân tích một câu",
    upload: "Tải dữ liệu khảo sát",
    issues: "Vấn đề nổi bật & Điểm mạnh",
    compare: "So sánh 2 phiên phân tích",
    reports: "Xuất báo cáo tổng hợp",
    review: "Hàng đợi duyệt & sửa nhãn",
    model: "Về mô hình & kết quả đánh giá",
    gforms: "Đồng bộ Google Forms",
    forms: "Biểu mẫu khảo sát",
    admin: "Quản trị & Cấu hình hệ thống",
  };

  function closeSidebar() {
    $("sidebar").classList.remove("open");
    $("sidebar-backdrop").classList.remove("open");
  }

  function switchView(view) {
    if (view === "gforms" && !state.auth.da_dang_nhap) {
      toast("Đăng nhập tài khoản Google để kết nối và đồng bộ Google Forms.", "info");
      return;
    }
    if (view === "forms" && !state.auth.co_the_tao_form) {
      toast(state.auth.da_dang_nhap ? "Chỉ tài khoản Quản trị hoặc Giảng viên mới dùng được Biểu mẫu khảo sát." : "Đăng nhập để dùng Biểu mẫu khảo sát.", "info");
      return;
    }
    if (view === "admin" && !state.auth.la_admin) {
      toast(state.auth.da_dang_nhap ? "Chỉ tài khoản Quản trị mới dùng được mục Quản trị." : "Đăng nhập để dùng Quản trị.", "info");
      return;
    }
    state.view = view;
    $("topbar-title").textContent = VIEW_TITLES[view] || "Tổng quan";
    document.querySelectorAll(".nav-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.view === view);
    });
    document.querySelectorAll(".view-section").forEach((s) => {
      s.classList.toggle("hidden", s.id !== `view-${view}`);
    });
    closeSidebar();

    if (view !== "admin" && state.healthTimer) {
      clearInterval(state.healthTimer);
      state.healthTimer = null;
      if ($("chk-srv-auto")) $("chk-srv-auto").checked = false;
    }

    if (view === "dashboard" && state.analysisId) {
      refreshDashboard();
    } else if (view === "issues" && state.analysisId) {
      refreshIssues();
    } else if (view === "compare") {
      refreshCompareView();
    } else if (view === "reports") {
      renderReportsView();
    } else if (view === "review") {
      refreshReviewQueue();
    } else if (view === "model") {
      refreshModelInfoView();
    } else if (view === "gforms") {
      refreshGFormsView();
    } else if (view === "forms") {
      refreshFormsView();
    } else if (view === "admin") {
      refreshAdminView();
    }
  }

  /* Lịch sử phiên phân tích & Hàng đợi */
  async function loadHistory(autoSelectFirst) {
    try {
      const data = await API.listAnalyses();
      state.history = data.danh_sach || [];
      state.queue = data.hang_doi || [];
      renderHistory();
      renderQueueUI(state.queue);
      if (state.queue.length > 0 && !state.pollTimer) {
        startQueueMonitor(state.activeJobId || state.queue[0].id);
      }
      if (autoSelectFirst && !state.analysisId) {
        const done = state.auth.demo_mode
          ? state.history.find((h) => h.trang_thai === "hoan_thanh" && h.la_du_lieu_demo) ||
            state.history.find((h) => h.trang_thai === "hoan_thanh")
          : state.history.find((h) => h.trang_thai === "hoan_thanh");
        if (done) {
          await selectAnalysis(done.id, false);
        } else if (state.auth.demo_mode && state.queue.length === 0) {
          await startDemoAnalysis(true);
        }
      }
    } catch (e) {
      console.error("Không tải được lịch sử:", e);
    }
  }

  function renderHistory() {
    const box = $("history-list");
    if ($("history-count")) $("history-count").textContent = String(state.history.length);
    if (!state.history.length) {
      box.innerHTML = `<div class="muted" style="color:#8ca8c4;font-size:12px">Chưa có phiên nào</div>`;
      return;
    }
    box.innerHTML = state.history
      .map((item) => {
        const active = item.id === state.analysisId ? "active" : "";
        const tag = item.la_du_lieu_demo ? " · Minh họa" : "";
        const dotCls =
          item.trang_thai === "hoan_thanh"
            ? ""
            : item.trang_thai === "loi"
            ? "err"
            : item.trang_thai === "dang_cho"
            ? "queued"
            : "running";
        const st =
          item.trang_thai === "hoan_thanh"
            ? `${FMT_INT.format(item.so_dong_hop_le)} ý kiến${tag}`
            : item.trang_thai === "loi"
            ? "Lỗi xử lý"
            : item.trang_thai === "dang_cho"
            ? `Chờ lượt (#${item.vi_tri_hang_doi || 1})`
            : `Đang chạy (${FMT_DEC1.format(item.tien_do)}%)`;
        const busy = item.trang_thai === "dang_xu_ly" || item.trang_thai === "dang_cho";
        const readOnlyDemo = state.auth.demo_mode && !state.auth.la_admin;
        return `<div class="history-row">
          <button class="history-item ${active}" data-aid="${esc(item.id)}" title="${esc(item.ten_tep)}">
            <span class="h-name"><span class="status-dot ${dotCls}"></span>${esc(item.ten_tep)}</span>
            <span class="h-meta">${st}</span>
          </button>
          ${busy || readOnlyDemo ? "" : `<button type="button" class="history-del" data-del-aid="${esc(item.id)}" title="Xóa phiên này khỏi lịch sử" aria-label="Xóa phiên">×</button>`}
        </div>`;
      })
      .join("");
    box.querySelectorAll(".history-item").forEach((btn) => {
      btn.addEventListener("click", () => selectAnalysis(btn.dataset.aid, true));
    });
    box.querySelectorAll(".history-del").forEach((btn) => {
      btn.addEventListener("click", async (e) => {
        e.stopPropagation();
        const aid = btn.dataset.delAid;
        if (!confirm("Xóa phiên phân tích này khỏi lịch sử của bạn?")) return;
        try {
          await API.deleteOwnAnalysis(aid);
          toast("Đã xóa phiên khỏi lịch sử", "ok");
          if (state.analysisId === aid) {
            state.analysisId = null;
            state.dashboard = null;
            refreshDashboard();
          }
          await loadHistory(false);
        } catch (err) {
          toast(err.message, "err");
        }
      });
    });
  }

  function renderQueueUI(queue) {
    const gqBar = $("global-queue-bar");
    const progCard = $("progress-card");
    const qListEl = $("queue-list");
    if (!queue || !queue.length) {
      if (gqBar) gqBar.classList.add("hidden");
      if (progCard) progCard.classList.add("hidden");
      if (qListEl) qListEl.classList.add("hidden");
      return;
    }

    const running = queue.find((q) => q.trang_thai === "dang_xu_ly") || queue[0];
    const waiting = queue.filter((q) => q.id !== running.id);
    const pct = Math.max(2, running.tien_do || 0);
    const timeNote = running.da_chay_giay > 0 ? ` · ${FMT_DEC1.format(running.da_chay_giay)}s` : "";
    const statusLine =
      running.trang_thai === "dang_xu_ly"
        ? `Đang phân tích ${running.ten_tep}: ${FMT_DEC1.format(running.tien_do)}% (${FMT_INT.format(running.so_dong_da_xu_ly)} / ${FMT_INT.format(running.so_dong_hop_le)} ý kiến${timeNote})`
        : `Đang chuẩn bị xử lý ${running.ten_tep} (${FMT_INT.format(running.so_dong_hop_le)} ý kiến)…`;

    if (gqBar) {
      gqBar.classList.remove("hidden");
      $("gq-text").textContent = statusLine;
      $("gq-fill").style.width = `${pct}%`;
      const wb = $("gq-waiting-badge");
      if (waiting.length > 0) {
        wb.textContent = `+${waiting.length} tệp trong hàng đợi`;
        wb.classList.remove("hidden");
      } else {
        wb.classList.add("hidden");
      }
    }

    if (progCard) {
      progCard.classList.remove("hidden");
      if ($("progress-title")) $("progress-title").textContent = `Đang xử lý: ${running.ten_tep}`;
      if ($("progress-badge")) {
        $("progress-badge").textContent =
          waiting.length > 0 ? `Đang chạy · ${waiting.length} chờ` : `${FMT_DEC1.format(running.tien_do)}%`;
      }
      $("progress-fill").style.width = `${pct}%`;
      $("progress-text").textContent = statusLine;
    }

    if (qListEl) {
      if (waiting.length > 0) {
        qListEl.classList.remove("hidden");
        qListEl.innerHTML =
          `<div class="muted" style="font-weight:600">Hàng đợi chờ xử lý (${waiting.length}):</div>` +
          waiting
            .map(
              (w, idx) => `<div class="queue-row">
                <span><b>#${w.vi_tri_hang_doi || idx + 1}</b> · ${esc(w.ten_tep)} <span class="muted">(${FMT_INT.format(w.so_dong_hop_le)} ý kiến)</span></span>
                <span class="chip chip-acc">Đang chờ lượt</span>
              </div>`
            )
            .join("");
      } else {
        qListEl.classList.add("hidden");
        qListEl.innerHTML = "";
      }
    }
  }

  async function selectAnalysis(id, goDashboard) {
    const item = state.history.find((h) => h.id === id);
    if (item && (item.trang_thai === "dang_xu_ly" || item.trang_thai === "dang_cho")) {
      state.activeJobId = id;
      renderHistory();
      switchView("upload");
      startQueueMonitor(id);
      toast(
        item.trang_thai === "dang_cho"
          ? `Phiên này đang ở vị trí #${item.vi_tri_hang_doi || 1} trong hàng đợi.`
          : "Phiên này đang được phân tích, vui lòng theo dõi tiến độ.",
        "info"
      );
      return;
    }
    if (item && item.trang_thai === "loi") {
      toast("Phiên phân tích này đã gặp lỗi trước đó.", "err");
      return;
    }
    state.analysisId = id;
    state.filters = {
      khoa: "", hoc_ky: "", giang_vien: "", hoc_phan: "",
      chu_de: "", cam_xuc: "", che_do: "cau", dung_nhan_da_sua: false,
    };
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
    renderActiveFilterPills();
  }

  function renderActiveFilterPills() {
    const box = $("active-filters");
    if (!box) return;
    const pills = Object.entries(FILTER_LABELS)
      .filter(([k]) => state.filters[k])
      .map(([k, lbl]) => ({ key: k, label: lbl, val: state.filters[k] }));
    if (state.filters.dung_nhan_da_sua) {
      pills.push({ key: "dung_nhan_da_sua", label: "Nguồn nhãn", val: "Có áp dụng nhãn đã sửa" });
    }
    if (!pills.length) {
      box.classList.add("hidden");
      box.innerHTML = "";
      return;
    }
    box.classList.remove("hidden");
    box.innerHTML = pills
      .map(
        (p) => `<span class="filter-pill">${esc(p.label)}: ${esc(p.val)} <button type="button" data-rm-filter="${esc(p.key)}" aria-label="Bỏ lọc ${esc(p.label)}">×</button></span>`
      )
      .join("");
    box.querySelectorAll("[data-rm-filter]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const k = btn.dataset.rmFilter;
        if (k === "dung_nhan_da_sua") {
          state.filters.dung_nhan_da_sua = false;
          if ($("chk-use-corrected")) $("chk-use-corrected").checked = false;
        } else {
          state.filters[k] = "";
        }
        state.rowsPage.offset = 0;
        refreshDashboard();
      });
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
    setLoading(true);
    try {
      const data = await API.getDashboard(state.analysisId, state.filters);
      state.dashboard = data;
      renderDashboard(data);
      await loadRowsPage();
    } catch (e) {
      showErr("dash-err", e.message);
    } finally {
      setLoading(false);
    }
  }

  function renderDashboard(d) {
    $("demo-banner").classList.toggle("hidden", !d.la_du_lieu_demo);
    const fixedNote = d.tong_quan.so_dong_da_sua ? ` · Đã áp dụng ${FMT_INT.format(d.tong_quan.so_dong_da_sua)} bản sửa nhãn` : "";
    $("dash-file-meta").textContent = `${d.ten_tep} · Phân tích lúc ${formatDate(d.thoi_gian_tao)} (${FMT_DEC1.format(d.thoi_gian_giay)} giây)${fixedNote}`;

    const sumBox = $("dash-auto-summary");
    if (sumBox && $("dash-auto-summary-text")) {
      const txt = d.tom_tat_tu_dong || "";
      $("dash-auto-summary-text").textContent = txt;
      sumBox.classList.toggle("hidden", !txt);
    }

    syncFilterControls(d.bo_loc_tuy_chon);

    const tq = d.tong_quan;
    const unitLabel = tq.che_do === "y" ? "ý (sau tách câu)" : "ý kiến hợp lệ";
    $("kpi-total").textContent = FMT_INT.format(tq.so_y_kien);
    $("kpi-total-sub").textContent = `${unitLabel} · Bỏ qua: ${FMT_INT.format(tq.so_dong_bo_qua)} · Nhiều ý: ${FMT_INT.format(tq.so_cau_nhieu_y)}`;

    const negL = d.nhan_chuan.cam_xuc[0];
    const neuL = d.nhan_chuan.cam_xuc[1];
    const posL = d.nhan_chuan.cam_xuc[2];
    const negPct = tq.cam_xuc_ti_le[negL] || 0;
    const neuPct = tq.cam_xuc_ti_le[neuL] || 0;
    const posPct = tq.cam_xuc_ti_le[posL] || 0;

    $("kpi-neg").textContent = FMT_DEC1.format(negPct) + "%";
    $("kpi-neg-sub").textContent = `${FMT_INT.format(tq.cam_xuc_dem[negL] || 0)} ý kiến`;
    $("kpi-neu").textContent = FMT_DEC1.format(neuPct) + "%";
    $("kpi-neu-sub").textContent = `${FMT_INT.format(tq.cam_xuc_dem[neuL] || 0)} ý kiến`;
    $("kpi-pos").textContent = FMT_DEC1.format(posPct) + "%";
    $("kpi-pos-sub").textContent = `${FMT_INT.format(tq.cam_xuc_dem[posL] || 0)} ý kiến`;

    $("ratio-neg").style.width = `${negPct}%`;
    $("ratio-neu").style.width = `${neuPct}%`;
    $("ratio-pos").style.width = `${posPct}%`;

    const qStrip = $("quality-strip");
    if (qStrip) {
      const nLow = tq.so_can_xem_lai || 0;
      const nNoAcc = tq.so_khong_dau || 0;
      const thrPct = Math.round(((d.nguong && d.nguong.nguong_tin_cay) || 0.6) * 100);
      qStrip.classList.toggle("hidden", nLow === 0 && nNoAcc === 0);
      if ($("btn-go-review-low")) {
        $("btn-go-review-low").textContent = `Cần xem lại (< ${thrPct}%): ${FMT_INT.format(nLow)} câu → Mở hàng đợi duyệt`;
        $("btn-go-review-low").classList.toggle("hidden", nLow === 0);
      }
      if ($("chip-unaccented")) {
        $("chip-unaccented").textContent = `Câu không dấu: ${FMT_INT.format(nNoAcc)}`;
        $("chip-unaccented").classList.toggle("hidden", nNoAcc === 0);
      }
    }

    AppCharts.renderTopicStacked("chart-topic", d.theo_chu_de, d.nhan_chuan);

    const hasTrend = d.xu_huong_hoc_ky && d.xu_huong_hoc_ky.length >= 2;
    $("trend-card").classList.toggle("hidden", !hasTrend);
    if ($("charts-grid")) $("charts-grid").classList.toggle("single-col", !hasTrend);
    if (hasTrend) {
      AppCharts.renderSemesterTrend("chart-trend", d.xu_huong_hoc_ky, d.nhan_chuan.chu_de);
    }

    state.showAllAlerts = false;
    renderAlerts(d.canh_bao, d.nguong);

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
      $("rank-min-n-note").textContent = `Chỉ xếp hạng đối tượng có tối thiểu ${d.nguong.min_n} ý kiến · Bấm vào một dòng để lọc nhanh.`;
      renderRankingTable();
    }

    renderDashboardGFormsStats(d);
  }

  function renderDashboardGFormsStats(d) {
    const sec = $("dash-gforms-section");
    if (!sec) return;
    const gf = d.gforms_stats;
    if (!gf) {
      sec.classList.add("hidden");
      return;
    }
    sec.classList.remove("hidden");
    $("dash-gf-meta").textContent = `Biểu mẫu: ${gf.form_title || gf.form_id} · Tổng lượt trả lời đã ẩn danh: ${FMT_INT.format(gf.so_luot_tra_loi || 0)}`;

    const negL = d.nhan_chuan.cam_xuc[0];
    const neuL = d.nhan_chuan.cam_xuc[1];
    const posL = d.nhan_chuan.cam_xuc[2];

    const perQ = gf.per_question_stats || [];
    const perQBox = $("dash-gf-per-q");
    if (perQ.length > 0) {
      perQBox.classList.remove("hidden");
      $("dash-gf-per-q-tbody").innerHTML = perQ
        .map(
          (q) => `<tr>
            <td><strong>${esc(q.cau_hoi)}</strong></td>
            <td class="num">${FMT_INT.format(q.so_y_kien)}</td>
            <td class="num" style="color:var(--neg);font-weight:700">${FMT_DEC1.format((q.cam_xuc_ti_le || {})[negL] || 0)}%</td>
            <td class="num">${FMT_DEC1.format((q.cam_xuc_ti_le || {})[neuL] || 0)}%</td>
            <td class="num" style="color:var(--pos);font-weight:700">${FMT_DEC1.format((q.cam_xuc_ti_le || {})[posL] || 0)}%</td>
          </tr>`
        )
        .join("");
    } else {
      perQBox.classList.add("hidden");
    }

    const cbs = gf.checkbox_stats || [];
    const cbBox = $("dash-gf-checkbox");
    if (cbs.length > 0) {
      cbBox.classList.remove("hidden");
      $("dash-gf-checkbox-list").innerHTML = cbs
        .map(
          (c) => `<div class="issue-item" style="margin-bottom:0">
            <div style="font-weight:700;margin-bottom:6px">${esc(c.title)} <span class="muted">(${FMT_INT.format(c.tong_tra_loi)} lượt chọn)</span></div>
            ${(c.lua_chon || [])
              .map(
                (o) => `<div class="prob-bar" style="margin:4px 0">
                  <span class="p-name" style="width:180px">${esc(o.nhan)}</span>
                  <span class="p-track"><span class="p-fill" style="width:${Math.min(100, o.ti_le || 0)}%;background:var(--acc)"></span></span>
                  <span class="p-val">${FMT_DEC1.format(o.ti_le || 0)}%</span>
                </div>`
              )
              .join("")}
          </div>`
        )
        .join("");
    } else {
      cbBox.classList.add("hidden");
    }

    const scales = gf.scale_vs_sentiment || [];
    const scaleStats = gf.scale_stats || [];
    const scBox = $("dash-gf-scale");
    if (scales.length > 0) {
      scBox.classList.remove("hidden");
      const sel = $("dash-gf-scale-select");
      sel.innerHTML = scales.map((s, i) => `<option value="${i}">${esc(s.title)}</option>`).join("");
      const renderSelectedScale = () => {
        const idx = Number(sel.value) || 0;
        const sc = scales[idx];
        const st = scaleStats.find((x) => x.question_id === sc.question_id) || {};
        const meanTxt = st.trung_binh != null ? `Điểm TB: ${FMT_DEC1.format(st.trung_binh)}/${st.high || 5} (n=${FMT_INT.format(st.so_luot || 0)})` : "";
        const spTxt =
          sc.spearman_rho != null
            ? `Spearman ρ = ${FMT_DEC3.format(sc.spearman_rho)} (p = ${FMT_DEC3.format(sc.spearman_p)}, n = ${FMT_INT.format(sc.so_cap_ghep)}) · ${sc.dien_giai}`
            : sc.dien_giai;
        $("dash-gf-spearman-note").textContent = [meanTxt, spTxt].filter(Boolean).join(" · ");
        AppCharts.renderScaleSentimentChart("chart-scale-sentiment", sc.phan_bo_theo_diem || [], d.nhan_chuan);
      };
      sel.onchange = renderSelectedScale;
      renderSelectedScale();
    } else {
      scBox.classList.add("hidden");
    }
  }

  function renderAlerts(alerts, nguong) {
    const el = $("alerts-list");
    const toggleBtn = $("btn-toggle-alerts");
    $("alerts-threshold").textContent = `Ngưỡng: ≥ ${FMT_DEC1.format(nguong.ti_le_tieu_cuc_canh_bao)}% tiêu cực hoặc tăng ≥ ${FMT_DEC1.format(nguong.muc_tang_diem_pt_canh_bao)} điểm % so với học kỳ trước (tối thiểu ${nguong.min_n} ý kiến).`;
    if (!alerts || !alerts.length) {
      el.innerHTML = `<div class="muted">Không có cảnh báo nào theo bộ lọc hiện tại.</div>`;
      if (toggleBtn) toggleBtn.classList.add("hidden");
      return;
    }
    const maxVisible = 4;
    const shown = state.showAllAlerts ? alerts : alerts.slice(0, maxVisible);
    if (toggleBtn) {
      if (alerts.length > maxVisible) {
        toggleBtn.classList.remove("hidden");
        toggleBtn.textContent = state.showAllAlerts ? "Thu gọn" : `Xem tất cả (${alerts.length})`;
      } else {
        toggleBtn.classList.add("hidden");
      }
    }
    el.innerHTML = shown
      .map((a) => {
        const isSpike = a.loai_canh_bao === "tang_dot_bien";
        const cls = isSpike ? "alert-item spike" : "alert-item";
        const tag = isSpike ? `<span class="chip chip-acc">Tăng mạnh</span>` : `<span class="chip chip-neg">${FMT_DEC1.format(a.ti_le_tieu_cuc)}% tiêu cực</span>`;
        return `<div class="${cls}">
          <div class="alert-head">
            <span class="alert-name">[${esc(a.loai_doi_tuong)}] ${esc(a.ten)}</span>
            ${tag}
          </div>
          <div class="alert-desc">${esc(a.ly_do)} · Căn cứ: <b>${FMT_INT.format(a.so_y_kien)}</b> ý kiến.</div>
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
          return `<tr class="muted-row clickable-row" data-rank-name="${esc(r.ten)}">
            <td><strong>${esc(r.ten)}</strong></td>
            <td class="num">${FMT_INT.format(r.so_y_kien)}</td>
            <td colspan="4"><i>${esc(r.ghi_chu)}</i></td>
          </tr>`;
        }
        const neuPct = Math.max(0, 100 - r.ti_le_tich_cuc - r.ti_le_tieu_cuc);
        return `<tr class="clickable-row" data-rank-name="${esc(r.ten)}" title="Bấm để lọc dashboard theo ${esc(r.ten)}">
          <td><strong>${esc(r.ten)}</strong></td>
          <td class="num">${FMT_INT.format(r.so_y_kien)}</td>
          <td>
            <div class="mini-bar" title="Tích cực ${FMT_DEC1.format(r.ti_le_tich_cuc)}% · Trung tính ${FMT_DEC1.format(neuPct)}% · Tiêu cực ${FMT_DEC1.format(r.ti_le_tieu_cuc)}%">
              <div class="mb-pos" style="width:${r.ti_le_tich_cuc}%"></div>
              <div class="mb-neu" style="width:${neuPct}%"></div>
              <div class="mb-neg" style="width:${r.ti_le_tieu_cuc}%"></div>
            </div>
          </td>
          <td class="num" style="color:var(--pos);font-weight:700">${FMT_DEC1.format(r.ti_le_tich_cuc)}%</td>
          <td class="num" style="color:var(--neg);font-weight:700">${FMT_DEC1.format(r.ti_le_tieu_cuc)}%</td>
          <td>${r.ti_le_tieu_cuc >= state.dashboard.nguong.ti_le_tieu_cuc_canh_bao ? '<span class="chip chip-neg">Cần lưu ý</span>' : '<span class="chip chip-pos">Ổn định</span>'}</td>
        </tr>`;
      })
      .join("");

    tbody.querySelectorAll("tr[data-rank-name]").forEach((tr) => {
      tr.addEventListener("click", () => {
        const name = tr.dataset.rankName;
        const fieldKey = state.rankTab === "giang_vien" ? "giang_vien" : "hoc_phan";
        state.filters[fieldKey] = state.filters[fieldKey] === name ? "" : name;
        state.rowsPage.offset = 0;
        toast(
          state.filters[fieldKey]
            ? `Đã lọc theo ${FILTER_LABELS[fieldKey]}: ${name}`
            : `Đã bỏ lọc ${FILTER_LABELS[fieldKey]}`,
          "info"
        );
        refreshDashboard();
      });
    });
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
      tbody.innerHTML = `<tr><td colspan="6" class="muted" style="text-align:center;padding:22px">Không có dòng nào khớp bộ lọc.</td></tr>`;
      return;
    }
    tbody.innerHTML = data.dong
      .map((r) => {
        const metaParts = [r.giang_vien, r.hoc_phan, r.hoc_ky].filter(Boolean);
        const multiHtml =
          r.nhieu_y && r.cac_y && r.cac_y.length
            ? `<div style="margin-top:5px;font-size:12px;color:var(--muted)">
                <span class="chip chip-acc">Nhiều ý (${r.cac_y.length})</span>
                ${r.cac_y.map((c) => `<div style="margin-top:2px">• "${esc(c.van_ban)}" → ${esc(c.cam_xuc)} / ${esc(c.chu_de)}</div>`).join("")}
               </div>`
            : "";
        const flags = [];
        if (r.can_xem_lai) flags.push(`<span class="chip" style="background:#fffbeb;color:#854d0e;border:1px solid #f0cf7b">${esc(r.nhan_kiem_tra || "Cần xem lại")}</span>`);
        if (r.khong_dau) flags.push(`<span class="chip chip-neu">Không dấu</span>`);
        return `<tr>
          <td>
            <div>${esc(r.y_kien)}</div>
            ${metaParts.length ? `<div class="muted" style="font-size:11.5px;margin-top:2px">${esc(metaParts.join(" · "))}</div>` : ""}
            ${flags.length ? `<div style="margin-top:4px;display:flex;gap:5px;flex-wrap:wrap">${flags.join("")}</div>` : ""}
            ${multiHtml}
          </td>
          <td>${chipHtml(r.cam_xuc)}</td>
          <td class="num">${FMT_DEC1.format((r.cam_xuc_do_tin_cay || 0) * 100)}%</td>
          <td>${esc(r.chu_de)}</td>
          <td class="num">${FMT_DEC1.format((r.chu_de_do_tin_cay || 0) * 100)}%</td>
          <td><button class="btn btn-sm btn-soft explain-row-btn" data-text="${esc(r.y_kien)}">Giải thích</button></td>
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

    const topPos = [...items]
      .filter((x) => x.muc_do > 0.005)
      .sort((a, b) => b.muc_do - a.muc_do)
      .slice(0, 3);
    const summaryHtml = topPos.length
      ? `<div class="muted" style="margin-bottom:8px">Từ ảnh hưởng mạnh nhất: ${topPos
          .map((t) => `<b>"${esc(t.tu.replace(/_/g, " "))}"</b> (+${FMT_DEC3.format(t.muc_do)})`)
          .join(", ")}</div>`
      : "";

    const tokensHtml = items
      .map((it) => {
        const norm = Math.min(1, Math.abs(it.muc_do) / maxAbs);
        let bg = "rgba(127, 140, 141, 0.1)";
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
    return `${summaryHtml}<div class="token-list">${tokensHtml}</div>
      <div class="explain-legend">
        <span><i class="swatch" style="background:${posSwatch}"></i>Đẩy về nhãn "${esc(predictedLabel)}" (càng đậm càng quan trọng)</span>
        <span><i class="swatch" style="background:rgba(211,84,0,0.35)"></i>Giảm xác suất nhãn dự đoán</span>
        <span>Di chuột lên từng từ để xem số liệu.</span>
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
          ? `<div style="margin-top:14px"><b>Các ý đã tách (${r.cac_y.length}):</b>
              <div class="clause-list">
                ${r.cac_y.map((c) => `<div class="clause-item"><span>"${esc(c.van_ban)}"</span><span>${chipHtml(c.cam_xuc)} ${chipHtml(c.chu_de)}</span></div>`).join("")}
              </div></div>`
          : "";
      $("modal-body").innerHTML = `
        <div style="margin-bottom:10px;font-size:14.5px"><b>Câu gốc:</b> ${esc(r.cau)}</div>
        <div style="display:flex;gap:12px;flex-wrap:wrap;align-items:center;margin-bottom:14px">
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
    setLoading(true);
    try {
      const r = await API.predictOne({
        text,
        explain: $("chk-explain").checked,
        split: $("chk-split").checked,
      });
      $("single-result").classList.remove("hidden");
      const lowBadge = r.can_xem_lai ? ` <span class="chip" style="background:#fffbeb;color:#854d0e;border:1px solid #f0cf7b">${esc(r.nhan_kiem_tra || "Cần xem lại")}</span>` : "";
      $("res-cx-chip").innerHTML = chipHtml(r.cam_xuc) + lowBadge;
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
      btn.textContent = "Phân tích ngay";
      setLoading(false);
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
    $("mapping-card").scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  async function handleFileSelected(file) {
    showErr("upload-err", "");
    $("mapping-card").classList.add("hidden");
    if (!file) return;
    state.pendingFile = file;
    state.pendingGSheetUrl = "";
    const selBadge = $("dropzone-selected");
    if (selBadge) {
      selBadge.textContent = `${file.name} (${(file.size / 1024).toFixed(1)} KB)`;
      selBadge.classList.remove("hidden");
    }
    setLoading(true);
    try {
      const info = await API.inspectFile(file);
      renderInspectMapping(info);
      toast(`Đã đọc tệp ${info.ten_tep} (${FMT_INT.format(info.so_dong)} dòng)`, "ok");
    } catch (e) {
      showErr("upload-err", e.message);
    } finally {
      setLoading(false);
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
    setLoading(true);
    try {
      const info = await API.inspectGSheet(url);
      state.pendingFile = null;
      state.pendingGSheetUrl = url;
      renderInspectMapping(info);
      toast(`Đã đọc Google Sheet (${FMT_INT.format(info.so_dong)} dòng)`, "ok");
    } catch (e) {
      showErr("upload-err", e.message);
    } finally {
      btn.disabled = false;
      btn.textContent = "Đọc Sheet";
      setLoading(false);
    }
  }

  function startQueueMonitor(focusAid) {
    if (focusAid) state.activeJobId = focusAid;
    if (state.pollTimer) return;

    const tick = async () => {
      try {
        const listData = await API.listAnalyses();
        state.history = listData.danh_sach || [];
        state.queue = listData.hang_doi || [];
        renderHistory();
        renderQueueUI(state.queue);

        if (state.activeJobId) {
          const tracked = state.history.find((h) => h.id === state.activeJobId);
          if (tracked && tracked.trang_thai === "hoan_thanh") {
            const doneId = state.activeJobId;
            state.activeJobId = null;
            toast(`Hoàn tất phân tích ${tracked.ten_tep} (${FMT_INT.format(tracked.so_dong_hop_le)} ý kiến)!`, "ok");
            if (state.view === "upload" || !state.analysisId) {
              await selectAnalysis(doneId, true);
            }
          } else if (tracked && tracked.trang_thai === "loi") {
            const st = await API.getStatus(state.activeJobId);
            state.activeJobId = null;
            showErr("upload-err", st.loi || "Phân tích thất bại.");
            toast(`Phân tích ${tracked.ten_tep} thất bại`, "err");
          }
        }

        if (!state.queue.length) {
          clearInterval(state.pollTimer);
          state.pollTimer = null;
        }
      } catch (e) {
        clearInterval(state.pollTimer);
        state.pollTimer = null;
        console.error("Lỗi theo dõi hàng đợi:", e);
      }
    };

    tick();
    state.pollTimer = setInterval(tick, 900);
  }

  function notifyJobStarted(job) {
    const pos = job.vi_tri_hang_doi || 0;
    const qLen = (job.hang_doi || []).length;
    const name = job.ten_tep || "tệp khảo sát";
    const n = FMT_INT.format(job.so_dong_hop_le || 0);
    if (pos > 0 && qLen > 1) {
      toast(`Đã thêm ${name} (${n} ý kiến) vào hàng đợi vị trí #${pos}.`, "info");
    } else {
      toast(`Đã bắt đầu phân tích ${name} (${n} ý kiến)…`, "ok");
    }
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
      $("mapping-card").classList.add("hidden");
      notifyJobStarted(job);
      startQueueMonitor(job.id);
    } catch (e) {
      showErr("upload-err", e.message);
    } finally {
      setTimeout(() => { btn.disabled = false; }, 1000);
    }
  }

  async function startDemoAnalysis(stayOnDashboard = false) {
    showErr("upload-err", "");
    const btn = $("btn-demo-data");
    if (btn) btn.disabled = true;
    try {
      const job = await API.startDemo();
      if (!stayOnDashboard) switchView("upload");
      notifyJobStarted(job);
      startQueueMonitor(job.id);
    } catch (e) {
      showErr("upload-err", e.message);
    } finally {
      setTimeout(() => { if (btn) btn.disabled = false; }, 1000);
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
    setLoading(true);
    try {
      const data = await API.getIssues(state.analysisId, state.filters);
      state.issues = data;
      renderIssues();
    } catch (e) {
      showErr("issues-err", e.message);
    } finally {
      setLoading(false);
    }
  }

  function renderIssues() {
    if (!state.issues) return;
    const activeFilters = Object.entries(FILTER_LABELS)
      .filter(([k]) => state.filters[k])
      .map(([k, lbl]) => `${lbl}: ${state.filters[k]}`);
    $("issues-filter-summary").textContent =
      `Đang xét ${FMT_INT.format(state.issues.so_y_kien_xet)} ý kiến` +
      (activeFilters.length ? ` · Bộ lọc: ${activeFilters.join(", ")}` : " · Toàn bộ dữ liệu");

    const map = state.issues[state.issueMode] || {};
    const isNeg = state.issueMode === "van_de_noi_bat";
    const barColor = isNeg ? "var(--neg)" : "var(--pos)";
    const grid = $("issues-grid");
    grid.innerHTML = Object.entries(map)
      .map(([topic, list]) => {
        const maxPct = Math.max(10, ...list.map((it) => it.ti_le_phan_tram || 0));
        const body = !list.length
          ? `<div class="muted">Chưa có cụm từ nào xuất hiện từ ${state.issues.nguong_toi_thieu} lần trở lên.</div>`
          : list
              .map((it) => {
                const w = Math.min(100, (it.ti_le_phan_tram / maxPct) * 100);
                return `<div class="issue-item">
                  <div class="issue-head">
                    <span class="issue-term">${esc(it.hien_thi)}</span>
                    <span class="${isNeg ? "chip chip-neg" : "chip chip-pos"}">${FMT_INT.format(it.so_luot_nhac)} lượt · ${FMT_DEC1.format(it.ti_le_phan_tram)}%</span>
                  </div>
                  <div class="issue-bar"><div style="width:${w.toFixed(1)}%;background:${barColor}"></div></div>
                  <ul class="issue-quotes">
                    ${(it.cau_tieu_bieu || [])
                      .map((ex) => {
                        const meta = [ex.giang_vien, ex.hoc_phan, ex.hoc_ky].filter(Boolean).join(" · ");
                        return `<li>"${esc(ex.y_kien)}" <span class="muted">(${FMT_DEC1.format(ex.xac_suat * 100)}%${meta ? ` · ${esc(meta)}` : ""})</span></li>`;
                      })
                      .join("")}
                  </ul>
                </div>`;
              })
              .join("");
        return `<div class="card" style="margin-bottom:0">
          <div class="card-header"><h3 class="card-title">${esc(topic)}</h3></div>
          ${body}
        </div>`;
      })
      .join("");
  }

  /* ================== SO SÁNH 2 PHIÊN PHÂN TÍCH ================== */
  function refreshCompareView() {
    showErr("cmp-err", "");
    const done = (state.history || []).filter((h) => h.trang_thai === "hoan_thanh");
    const sel1 = $("cmp-id1");
    const sel2 = $("cmp-id2");
    if (!sel1 || !sel2) return;

    if (done.length < 2) {
      $("cmp-empty").classList.remove("hidden");
      $("cmp-result").classList.add("hidden");
      sel1.innerHTML = `<option value="">(Cần ít nhất 2 phiên)</option>`;
      sel2.innerHTML = `<option value="">(Cần ít nhất 2 phiên)</option>`;
      if ($("btn-run-compare")) $("btn-run-compare").disabled = true;
      return;
    }

    $("cmp-empty").classList.add("hidden");
    if ($("btn-run-compare")) $("btn-run-compare").disabled = false;
    const prev1 = sel1.value;
    const prev2 = sel2.value;
    const opts = done
      .map((h) => `<option value="${esc(h.id)}">${esc(h.ten_tep)} (${FMT_INT.format(h.so_dong_hop_le)} ý kiến · ${formatDate(h.thoi_gian_tao)})</option>`)
      .join("");
    sel1.innerHTML = opts;
    sel2.innerHTML = opts;
    sel1.value = done.some((h) => h.id === prev1) ? prev1 : done[1].id;
    sel2.value = done.some((h) => h.id === prev2) ? prev2 : done[0].id;
    if (sel1.value === sel2.value) {
      sel1.value = done[1].id;
      sel2.value = done[0].id;
    }
    runCompare();
  }

  async function runCompare() {
    showErr("cmp-err", "");
    const id1 = $("cmp-id1") ? $("cmp-id1").value : "";
    const id2 = $("cmp-id2") ? $("cmp-id2").value : "";
    if (!id1 || !id2) return;
    if (id1 === id2) {
      showErr("cmp-err", "Vui lòng chọn 2 phiên phân tích khác nhau để so sánh.");
      return;
    }
    setLoading(true);
    try {
      const d = await API.compareAnalyses(id1, id2);
      $("cmp-result").classList.remove("hidden");
      $("cmp-meta").textContent = `Phiên A: ${d.phien_1.ten_tep} (${FMT_INT.format(d.phien_1.so_y_kien)} ý kiến)  →  Phiên B: ${d.phien_2.ten_tep} (${FMT_INT.format(d.phien_2.so_y_kien)} ý kiến)`;

      const negL = d.nhan_chuan.cam_xuc[0];
      const posL = d.nhan_chuan.cam_xuc[2];
      const rows = [...(d.theo_chu_de || []), d.tong_cong];
      $("cmp-tbody").innerHTML = rows
        .map((r, idx) => {
          const isTotal = idx === rows.length - 1;
          const diff = Number(r.chenh_lech_tieu_cuc || 0);
          const diffCls = diff > 0 ? "diff-up" : diff < 0 ? "diff-down" : "diff-flat";
          const sign = diff > 0 ? "+" : "";
          const style = isTotal ? ' style="background:#f8fafc;font-weight:700"' : "";
          return `<tr${style}>
            <td><strong>${esc(r.chu_de)}</strong></td>
            <td class="num">${FMT_INT.format(r.so_y_kien_1)}</td>
            <td class="num">${FMT_DEC1.format((r.ti_le_1 || {})[negL] || 0)}%</td>
            <td class="num">${FMT_DEC1.format((r.ti_le_1 || {})[posL] || 0)}%</td>
            <td class="num">${FMT_INT.format(r.so_y_kien_2)}</td>
            <td class="num">${FMT_DEC1.format((r.ti_le_2 || {})[negL] || 0)}%</td>
            <td class="num">${FMT_DEC1.format((r.ti_le_2 || {})[posL] || 0)}%</td>
            <td class="num ${diffCls}">${sign}${FMT_DEC1.format(diff)} điểm %</td>
          </tr>`;
        })
        .join("");

      const newList = d.van_de_moi_xuat_hien || [];
      const box = $("cmp-new-issues");
      if (!newList.length) {
        box.innerHTML = `<div class="muted">Không có cụm vấn đề mới nổi bật nào ở phiên sau so với phiên trước.</div>`;
      } else {
        box.innerHTML = newList
          .map((it) => {
            const quote = (it.cau_tieu_bieu && it.cau_tieu_bieu[0]) ? `<div class="muted" style="margin-top:4px;font-size:12.5px">“${esc(it.cau_tieu_bieu[0].y_kien)}”</div>` : "";
            return `<div class="issue-item">
              <div class="issue-head">
                <div><span class="chip chip-acc" style="margin-right:6px">${esc(it.chu_de)}</span><span class="issue-term">${esc(it.hien_thi)}</span></div>
                <span class="chip chip-neg">${FMT_INT.format(it.so_luot_nhac)} lượt · ${FMT_DEC1.format(it.ti_le_phan_tram)}%</span>
              </div>
              ${quote}
            </div>`;
          })
          .join("");
      }
    } catch (e) {
      showErr("cmp-err", e.message);
    } finally {
      setLoading(false);
    }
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
    const active = Object.entries(FILTER_LABELS)
      .filter(([k]) => state.filters[k])
      .map(([k, lbl]) => `${lbl} = ${state.filters[k]}`);
    if (state.filters.dung_nhan_da_sua) active.push("Áp dụng nhãn đã sửa");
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
    setLoading(true);
    try {
      const data = await API.getReviewQueue(state.analysisId, { mode: state.reviewMode, limit: 100 });
      $("review-summary").textContent =
        `Tổng cần duyệt: ${FMT_INT.format(data.tong)} · Chưa sửa: ${FMT_INT.format(data.chua_sua)} · Đã sửa: ${FMT_INT.format(data.da_sua)}`;
      const labels = (state.dashboard && state.dashboard.nhan_chuan) || state.reviewLabels;
      state.reviewLabels = labels;
      const tbody = $("review-tbody");
      if (!data.danh_sach.length) {
        tbody.innerHTML = `<tr><td colspan="5" class="muted" style="text-align:center;padding:22px">Không có câu nào trong danh sách duyệt theo bộ lọc này.</td></tr>`;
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
              <div class="muted" style="font-size:11.5px;margin-top:4px">${badge} · ${esc((it.ly_do || []).join(" · "))}</div>
            </td>
            <td>
              <div>${chipHtml(it.cam_xuc_mo_hinh)} (${FMT_DEC1.format(it.cam_xuc_do_tin_cay * 100)}%)</div>
              <div class="muted" style="font-size:12px;margin-top:4px">${esc(it.chu_de_mo_hinh)} (${FMT_DEC1.format(it.chu_de_do_tin_cay * 100)}%)</div>
            </td>
            <td><select class="rv-cx" aria-label="Cảm xúc sửa" style="padding:5px 8px;border:1px solid var(--line);border-radius:6px">${cxOpts}</select></td>
            <td><select class="rv-cd" aria-label="Chủ đề sửa" style="padding:5px 8px;border:1px solid var(--line);border-radius:6px">${cdOpts}</select></td>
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
            toast("Đã lưu bản sửa nhãn vào corrections.csv", "ok");
            await refreshReviewQueue();
          } catch (e) {
            showErr("review-err", e.message);
            btn.disabled = false;
            btn.textContent = "Lưu";
          }
        });
      });
      tbody.querySelectorAll("tr[data-ridx]").forEach((tr) => {
        tr.addEventListener("click", () => setReviewFocusRow(Number(tr.dataset.ridx)));
      });
      setReviewFocusRow(Math.min(state.reviewFocusIdx, Math.max(0, data.danh_sach.length - 1)));
    } catch (e) {
      showErr("review-err", e.message);
    } finally {
      setLoading(false);
    }
  }

  function setReviewFocusRow(idx) {
    const rows = Array.from(document.querySelectorAll("#review-tbody tr[data-ridx]"));
    if (!rows.length) {
      state.reviewFocusIdx = 0;
      return;
    }
    const clamped = ((idx % rows.length) + rows.length) % rows.length;
    state.reviewFocusIdx = clamped;
    rows.forEach((tr, i) => tr.classList.toggle("review-active-row", i === clamped));
    rows[clamped].scrollIntoView({ block: "nearest" });
  }

  function handleReviewShortcut(e) {
    if (state.view !== "review") return;
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    if (!$("modal-backdrop").classList.contains("hidden")) return;
    if ($("review-content").classList.contains("hidden")) return;
    const tag = (document.activeElement && document.activeElement.tagName) || "";
    if (tag === "INPUT" || tag === "TEXTAREA") return;

    const rows = Array.from(document.querySelectorAll("#review-tbody tr[data-ridx]"));
    if (!rows.length) return;
    const tr = rows[state.reviewFocusIdx] || rows[0];
    const key = (e.key || "").toLowerCase();

    const cxMap = { "1": 0, "2": 1, "3": 2 };
    const cdMap = { q: 0, w: 1, e: 2, r: 3 };
    if (key in cxMap) {
      const val = state.reviewLabels.cam_xuc[cxMap[key]];
      const sel = tr.querySelector(".rv-cx");
      if (sel && val) {
        e.preventDefault();
        sel.value = val;
      }
    } else if (key in cdMap) {
      const val = state.reviewLabels.chu_de[cdMap[key]];
      const sel = tr.querySelector(".rv-cd");
      if (sel && val) {
        e.preventDefault();
        sel.value = val;
      }
    } else if (e.key === "Enter") {
      const btn = tr.querySelector(".rv-save-btn");
      if (btn && !btn.disabled) {
        e.preventDefault();
        btn.click();
      }
    } else if (key === "n") {
      e.preventDefault();
      setReviewFocusRow(state.reviewFocusIdx + 1);
    }
  }

  /* ================== VỀ MÔ HÌNH ================== */
  function _fmtMetric(v) {
    if (v === null || v === undefined || v === "") return "Chưa cập nhật";
    const num = Number(v);
    if (Number.isNaN(num)) return String(v);
    return num <= 1 ? `${FMT_DEC1.format(num * 100)}%` : `${FMT_DEC1.format(num)}%`;
  }

  async function refreshModelInfoView() {
    setLoading(true);
    try {
      const data = await API.modelInfo();
      const info = data.thong_tin || {};
      const active = data.mo_hinh_dang_chay || {};
      if ($("model-not-filled")) $("model-not-filled").classList.toggle("hidden", !!data.da_dien_so_lieu);
      $("mi-active").textContent = `Cảm xúc: ${active.cam_xuc || "—"} · Chủ đề: ${active.chu_de || "—"}`;
      $("mi-dataset").textContent = info.du_lieu_huan_luyen || "—";
      $("mi-date").textContent = info.ngay_huan_luyen || "Chưa cập nhật";

      const cx = info.cam_xuc || {};
      const cd = info.chu_de || {};
      $("mi-cx-acc").textContent = _fmtMetric(cx.accuracy);
      $("mi-cx-f1").textContent = _fmtMetric(cx.macro_f1);
      $("mi-cd-acc").textContent = _fmtMetric(cd.accuracy);
      $("mi-cd-f1").textContent = _fmtMetric(cd.macro_f1);

      AppCharts.renderF1Bar("chart-f1-cx", cx.f1_tung_lop || {});
      AppCharts.renderF1Bar("chart-f1-cd", cd.f1_tung_lop || {});
      AppCharts.renderConfusionMatrixChart("chart-cm-cx", cx.nhan || [], cx.ma_tran_nham_lan || []);
      AppCharts.renderConfusionMatrixChart("chart-cm-cd", cd.nhan || [], cd.ma_tran_nham_lan || []);

      const limEl = $("mi-limits");
      const limits = info.gioi_han_da_biet || [];
      limEl.innerHTML = limits.map((s) => `<li style="margin-bottom:6px">${esc(s)}</li>`).join("");
    } catch (e) {
      toast(e.message, "err");
    } finally {
      setLoading(false);
    }
  }

  /* ================== XÁC THỰC GOOGLE OAUTH & QUẢN TRỊ (ADMIN) ================== */
  async function loadAuth() {
    try {
      state.auth = await API.authMe();
    } catch {
      state.auth = { da_dang_nhap: false, la_admin: false, oauth_san_sang: false, user: null };
    }
    renderAuthUI();
  }

  function renderAuthUI() {
    const box = $("auth-box");
    const gformsBtn = $("nav-btn-gforms");
    const lockGforms = $("lock-gforms");
    const formsBtn = $("nav-btn-forms");
    const adminBtn = $("nav-btn-admin");
    const lockForms = $("lock-forms");
    const lockAdmin = $("lock-admin");
    const demoBanner = $("demo-mode-banner");
    if (demoBanner) demoBanner.classList.toggle("hidden", !state.auth.demo_mode);

    const canGforms = !!state.auth.da_dang_nhap;
    const canForms = !!state.auth.co_the_tao_form;
    const canAdmin = !!state.auth.la_admin;
    if (gformsBtn) {
      gformsBtn.classList.toggle("locked", !canGforms);
      gformsBtn.title = canGforms ? "Google Forms" : "Đăng nhập để dùng";
    }
    if (lockGforms) lockGforms.classList.toggle("hidden", canGforms);
    if (formsBtn) {
      formsBtn.classList.toggle("locked", !canForms);
      formsBtn.title = canForms ? "Biểu mẫu khảo sát" : "Đăng nhập để dùng";
    }
    if (lockForms) lockForms.classList.toggle("hidden", canForms);
    if (adminBtn) {
      adminBtn.classList.toggle("locked", !canAdmin);
      adminBtn.title = canAdmin ? "Quản trị" : "Đăng nhập để dùng";
    }
    if (lockAdmin) lockAdmin.classList.toggle("hidden", canAdmin);
    if (!box) return;

    if (state.auth.da_dang_nhap && state.auth.user) {
      const u = state.auth.user;
      const initial = esc((u.name || u.email || "U").charAt(0).toUpperCase());
      const avatar = u.picture
        ? `<img class="user-avatar" src="${esc(u.picture)}" alt="" referrerpolicy="no-referrer">`
        : `<span class="user-avatar">${initial}</span>`;
      const roleLabel =
        u.role === "admin"
          ? `<span class="chip chip-acc">Admin</span>`
          : u.role === "giang_vien"
          ? `<span class="chip chip-pos">Giảng viên</span>`
          : `<span class="chip chip-neu">Người dùng</span>`;
      box.innerHTML = `
        <span class="user-pill" title="${esc(u.email)}">${avatar}<span>${esc(u.name || u.email)}</span>${roleLabel}</span>
        <button type="button" class="btn btn-sm" id="btn-logout">Đăng xuất</button>
      `;
      $("btn-logout").addEventListener("click", async () => {
        await API.logout();
        toast("Đã đăng xuất tài khoản Google", "info");
        await loadAuth();
        state.analysisId = null;
        state.dashboard = null;
        await loadHistory(true);
        if (state.view === "admin" || state.view === "forms") switchView("dashboard");
      });
    } else {
      const gIcon = `<svg width="14" height="14" viewBox="0 0 24 24"><path fill="#4285F4" d="M23.49 12.27c0-.79-.07-1.54-.19-2.27H12v4.51h6.47a5.54 5.54 0 0 1-2.4 3.63v3h3.88c2.27-2.09 3.54-5.17 3.54-8.87z"/><path fill="#34A853" d="M12 24c3.24 0 5.95-1.08 7.93-2.91l-3.88-3c-1.08.72-2.45 1.16-4.05 1.16-3.12 0-5.77-2.11-6.72-4.96H1.29v3.09A12 12 0 0 0 12 24z"/><path fill="#FBBC05" d="M5.28 14.29a7.2 7.2 0 0 1 0-4.58V6.62H1.29a12 12 0 0 0 0 10.76l3.99-3.09z"/><path fill="#EA4335" d="M12 4.75c1.77 0 3.35.61 4.6 1.8l3.42-3.42C17.95 1.19 15.24 0 12 0A12 12 0 0 0 1.29 6.62l3.99 3.09C6.23 6.86 8.88 4.75 12 4.75z"/></svg>`;
      box.innerHTML = `<a href="/api/auth/google/login" class="btn btn-sm">${gIcon}<span>Đăng nhập Google</span></a>`;
    }
  }

  /* ================== ĐỒNG BỘ GOOGLE FORMS ================== */
  const GF_ROLE_OPTIONS = [
    ["van_ban", "Văn bản → Đưa vào mô hình cảm xúc/chủ đề"],
    ["khoa", "Cột lọc: Khoa / Bộ môn"],
    ["hoc_ky", "Cột lọc: Học kỳ"],
    ["giang_vien", "Cột lọc: Giảng viên"],
    ["hoc_phan", "Cột lọc: Học phần"],
    ["checkbox_thong_ke", "Hộp kiểm → Thống kê tỉ lệ chọn (không đưa vào mô hình)"],
    ["thang_do", "Thang đo / Lưới → Trung bình & Tương quan Spearman"],
    ["bo_qua", "Bỏ qua"],
  ];

  async function refreshGFormsView() {
    showErr("gf-err", "");
    setLoading(true);
    try {
      const st = await API.gformsStatus();
      const connected = !!st.da_ket_noi;
      const badge = $("gf-conn-badge");
      if (badge) {
        badge.className = connected ? "chip chip-pos" : "chip chip-neu";
        badge.textContent = connected ? "Đã kết nối (chỉ đọc)" : "Chưa kết nối";
      }
      if ($("btn-gf-connect")) $("btn-gf-connect").textContent = connected ? "Cấp lại quyền Google Forms" : "Kết nối Google Forms";
      if ($("btn-gf-disconnect")) $("btn-gf-disconnect").classList.toggle("hidden", !connected);
      if ($("gf-workspace")) $("gf-workspace").classList.toggle("hidden", !connected);
      state.gformsSyncs = st.danh_sach_dong_bo || [];
      renderGFormsSyncsTable();
    } catch (e) {
      showErr("gf-err", e.message);
    } finally {
      setLoading(false);
    }
  }

  function renderGFormsSyncsTable() {
    const tbody = $("gf-syncs-tbody");
    if (!tbody) return;
    if (!state.gformsSyncs.length) {
      tbody.innerHTML = `<tr><td colspan="5" class="muted" style="text-align:center;padding:18px">Chưa có Google Form nào được đồng bộ. Hãy chọn từ Drive hoặc dán link sửa form ở trên.</td></tr>`;
      return;
    }
    tbody.innerHTML = state.gformsSyncs
      .map((s) => {
        const hrs = Number(s.auto_sync_hours || 0);
        const schedOpts = [0, 1, 6, 12, 24]
          .map((h) => `<option value="${h}" ${hrs === h ? "selected" : ""}>${h === 0 ? "Tắt" : `Mỗi ${h} giờ`}</option>`)
          .join("");
        return `<tr>
          <td>
            <div><b>${esc(s.form_title || s.form_id)}</b></div>
            <div class="muted" style="font-size:11.5px">ID: <code>${esc(s.form_id)}</code></div>
          </td>
          <td class="num"><b>${FMT_INT.format(s.response_count || 0)}</b></td>
          <td class="muted">${formatDate(s.last_sync_at)}</td>
          <td><select class="gf-sched-sel" data-sid="${esc(s.id)}" style="padding:4px 8px;border:1px solid var(--line);border-radius:6px">${schedOpts}</select></td>
          <td>
            <div class="btn-row">
              ${s.last_analysis_id ? `<button type="button" class="btn btn-sm btn-soft gf-open-dash" data-aid="${esc(s.last_analysis_id)}">Mở Tổng quan</button>` : ""}
              <button type="button" class="btn btn-sm btn-primary gf-resync-btn" data-sid="${esc(s.id)}">Đồng bộ lại</button>
              <button type="button" class="btn btn-sm btn-danger gf-del-btn" data-sid="${esc(s.id)}">Xóa</button>
            </div>
          </td>
        </tr>`;
      })
      .join("");

    tbody.querySelectorAll(".gf-open-dash").forEach((b) => {
      b.addEventListener("click", () => selectAnalysis(b.dataset.aid, true));
    });
    tbody.querySelectorAll(".gf-sched-sel").forEach((sel) => {
      sel.addEventListener("change", async () => {
        try {
          await API.gformsUpdateSchedule(sel.dataset.sid, Number(sel.value));
          toast("Đã cập nhật lịch tự đồng bộ Google Form", "ok");
        } catch (e) {
          showErr("gf-err", e.message);
        }
      });
    });
    tbody.querySelectorAll(".gf-resync-btn").forEach((b) => {
      b.addEventListener("click", async () => {
        showErr("gf-err", "");
        b.disabled = true;
        b.textContent = "Đang đồng bộ…";
        try {
          const res = await API.gformsResync(b.dataset.sid);
          toast(`Đã đồng bộ (+${FMT_INT.format(res.so_phan_hoi_moi)} phản hồi mới, tổng ${FMT_INT.format(res.tong_phan_hoi)})`, "ok");
          notifyJobStarted(res.job);
          startQueueMonitor(res.job.id);
          await refreshGFormsView();
        } catch (e) {
          showErr("gf-err", e.message);
        } finally {
          b.disabled = false;
          b.textContent = "Đồng bộ lại";
        }
      });
    });
    tbody.querySelectorAll(".gf-del-btn").forEach((b) => {
      b.addEventListener("click", async () => {
        if (!confirm("Xóa cấu hình đồng bộ biểu mẫu này? (Các phiên phân tích cũ vẫn giữ nguyên)")) return;
        try {
          await API.gformsDeleteSync(b.dataset.sid);
          toast("Đã xóa cấu hình đồng bộ", "ok");
          await refreshGFormsView();
        } catch (e) {
          showErr("gf-err", e.message);
        }
      });
    });
  }

  async function inspectGFormByUrl(urlOrId) {
    showErr("gf-err", "");
    setLoading(true);
    try {
      const schema = await API.gformsInspect(urlOrId);
      state.gformsSchema = schema;
      $("gf-mapping-card").classList.remove("hidden");
      $("gf-map-title").textContent = `Ánh xạ câu hỏi: ${schema.title}`;
      const qs = schema.questions || [];
      $("gf-map-sub").textContent = `${qs.length} câu hỏi · Tự đề xuất theo kiểu câu hỏi, bạn có thể chỉnh lại trước khi đồng bộ.`;
      const prevMap = (schema.dong_bo_truoc_do && schema.dong_bo_truoc_do.mapping) || schema.goi_y_anh_xa || {};
      if ($("gf-auto-hours") && schema.dong_bo_truoc_do) {
        $("gf-auto-hours").value = String(schema.dong_bo_truoc_do.auto_sync_hours || 0);
      }
      $("gf-map-tbody").innerHTML = qs
        .map((q) => {
          const cur = prevMap[q.question_id] || q.vai_tro_goi_y || "bo_qua";
          const opts = GF_ROLE_OPTIONS.map(
            ([val, lbl]) => `<option value="${val}" ${val === cur ? "selected" : ""}>${esc(lbl)}</option>`
          ).join("");
          return `<tr data-qid="${esc(q.question_id)}">
            <td><strong>${esc(q.title)}</strong></td>
            <td><span class="chip chip-neu">${esc(q.loai_hien_thi)}</span></td>
            <td><select class="gf-role-sel" style="padding:5px 8px;border:1px solid var(--line);border-radius:6px;max-width:340px;width:100%">${opts}</select></td>
          </tr>`;
        })
        .join("");
      $("gf-mapping-card").scrollIntoView({ behavior: "smooth", block: "nearest" });
    } catch (e) {
      showErr("gf-err", e.message);
    } finally {
      setLoading(false);
    }
  }

  /* ================== BIỂU MẪU KHẢO SÁT (GOOGLE FORM) ================== */
  function renderQuestionBuilder() {
    const box = $("form-questions-builder");
    if (!box) return;
    if (!state.builderQuestions.length) {
      state.builderQuestions.push({ qtype: "paragraph", label: "Ý kiến đóng góp của bạn về học phần / giảng viên", required: true, options: [], is_feedback: true });
    }
    box.innerHTML = state.builderQuestions
      .map((q, idx) => {
        const needsOpts = q.qtype === "multiple_choice" || q.qtype === "checkboxes";
        const optsVal = (q.options || []).join("\n");
        return `<div class="q-builder-item" data-qidx="${idx}">
          <div class="q-builder-top">
            <div class="field">
              <label>Câu hỏi #${idx + 1}</label>
              <input type="text" class="qb-label" value="${esc(q.label)}" placeholder="Nhập nội dung câu hỏi…">
            </div>
            <div class="field">
              <label>Loại câu hỏi</label>
              <select class="qb-type">
                <option value="paragraph" ${q.qtype === "paragraph" ? "selected" : ""}>Đoạn văn (Ý kiến)</option>
                <option value="short_text" ${q.qtype === "short_text" ? "selected" : ""}>Trả lời ngắn</option>
                <option value="multiple_choice" ${q.qtype === "multiple_choice" ? "selected" : ""}>Trắc nghiệm (1 chọn)</option>
                <option value="checkboxes" ${q.qtype === "checkboxes" ? "selected" : ""}>Hộp kiểm (nhiều chọn)</option>
                <option value="rating" ${q.qtype === "rating" ? "selected" : ""}>Đánh giá 1–5 sao</option>
              </select>
            </div>
            <button type="button" class="btn btn-sm btn-danger qb-del" ${state.builderQuestions.length <= 1 ? "disabled" : ""}>Xóa</button>
          </div>
          ${needsOpts ? `<div class="field" style="margin-bottom:8px"><label>Các lựa chọn (mỗi dòng 1 lựa chọn)</label><textarea class="qb-opts" rows="3" placeholder="Rất hài lòng&#10;Hài lòng&#10;Chưa hài lòng">${esc(optsVal)}</textarea></div>` : ""}
          <div class="btn-row">
            <label class="toggle-pill"><input type="checkbox" class="qb-req" ${q.required ? "checked" : ""}> Bắt buộc</label>
            <label class="toggle-pill"><input type="checkbox" class="qb-fb" ${q.is_feedback ? "checked" : ""}> Dùng làm văn bản phân tích cảm xúc AI</label>
          </div>
        </div>`;
      })
      .join("");

    box.querySelectorAll(".q-builder-item").forEach((el) => {
      const idx = Number(el.dataset.qidx);
      el.querySelector(".qb-label").addEventListener("input", (e) => { state.builderQuestions[idx].label = e.target.value; });
      el.querySelector(".qb-type").addEventListener("change", (e) => {
        state.builderQuestions[idx].qtype = e.target.value;
        state.builderQuestions[idx].is_feedback = e.target.value === "paragraph" || e.target.value === "short_text";
        if ((e.target.value === "multiple_choice" || e.target.value === "checkboxes") && !state.builderQuestions[idx].options.length) {
          state.builderQuestions[idx].options = ["Rất tốt", "Tốt", "Bình thường", "Cần cải thiện"];
        }
        renderQuestionBuilder();
      });
      const optsEl = el.querySelector(".qb-opts");
      if (optsEl) {
        optsEl.addEventListener("input", (e) => {
          state.builderQuestions[idx].options = e.target.value.split("\n").map((x) => x.trim()).filter(Boolean);
        });
      }
      el.querySelector(".qb-req").addEventListener("change", (e) => { state.builderQuestions[idx].required = e.target.checked; });
      el.querySelector(".qb-fb").addEventListener("change", (e) => { state.builderQuestions[idx].is_feedback = e.target.checked; });
      el.querySelector(".qb-del").addEventListener("click", () => {
        state.builderQuestions.splice(idx, 1);
        renderQuestionBuilder();
      });
    });
  }

  async function refreshFormsView() {
    if (!state.auth.co_the_tao_form) {
      switchView("dashboard");
      toast("Chỉ tài khoản Quản trị hoặc Giảng viên mới được quản lý biểu mẫu.", "err");
      return;
    }
    showErr("forms-err", "");
    renderQuestionBuilder();
    setLoading(true);
    try {
      const data = await API.listForms();
      const list = data.danh_sach || [];
      const tbody = $("forms-tbody");
      if (!list.length) {
        tbody.innerHTML = `<tr><td colspan="4" class="muted" style="text-align:center;padding:20px">Chưa có biểu mẫu nào. Hãy tạo biểu mẫu mới ở phía trên.</td></tr>`;
        return;
      }
      tbody.innerHTML = list
        .map((f) => {
          const shareUrl = `${window.location.origin}/form/${f.slug}`;
          const meta = [f.giang_vien, f.hoc_phan, f.khoa, f.hoc_ky].filter(Boolean).join(" · ");
          const openChip = f.status === "dang_mo" ? `<span class="chip chip-pos">Đang mở</span>` : `<span class="chip chip-neu">Đã đóng</span>`;
          return `<tr>
            <td>
              <div><b>${esc(f.title)}</b></div>
              ${meta ? `<div class="muted" style="font-size:12px">${esc(meta)}</div>` : ""}
              <div class="muted" style="font-size:11.5px;margin-top:2px">Link: <a href="/form/${esc(f.slug)}" target="_blank">${esc(shareUrl)}</a></div>
            </td>
            <td>${openChip}</td>
            <td class="num"><b>${FMT_INT.format(f.so_phan_hoi)}</b></td>
            <td>
              <div class="btn-row">
                <button type="button" class="btn btn-sm btn-soft fm-copy" data-url="${esc(shareUrl)}">Copy link</button>
                <button type="button" class="btn btn-sm btn-primary fm-analyze" data-fid="${esc(f.id)}" ${f.so_phan_hoi ? "" : "disabled"}>Phân tích AI</button>
                <a class="btn btn-sm" href="${API.formExportCsvUrl(f.id)}" download>Xuất CSV</a>
                <button type="button" class="btn btn-sm fm-import" data-fid="${esc(f.id)}">Nhập file</button>
                <button type="button" class="btn btn-sm fm-toggle" data-fid="${esc(f.id)}" data-st="${esc(f.status)}">${f.status === "dang_mo" ? "Đóng" : "Mở lại"}</button>
                <button type="button" class="btn btn-sm btn-danger fm-del" data-fid="${esc(f.id)}">Xóa</button>
              </div>
            </td>
          </tr>`;
        })
        .join("");

      tbody.querySelectorAll(".fm-copy").forEach((b) => {
        b.addEventListener("click", async () => {
          try {
            await navigator.clipboard.writeText(b.dataset.url);
            toast("Đã sao chép đường dẫn biểu mẫu!", "ok");
          } catch {
            prompt("Sao chép đường dẫn biểu mẫu:", b.dataset.url);
          }
        });
      });
      tbody.querySelectorAll(".fm-toggle").forEach((b) => {
        b.addEventListener("click", async () => {
          const next = b.dataset.st === "dang_mo" ? "da_dong" : "dang_mo";
          await API.updateForm(b.dataset.fid, { status: next });
          toast(next === "dang_mo" ? "Đã mở lại biểu mẫu" : "Đã đóng biểu mẫu", "info");
          await refreshFormsView();
        });
      });
      tbody.querySelectorAll(".fm-del").forEach((b) => {
        b.addEventListener("click", async () => {
          if (!confirm("Xóa biểu mẫu này và toàn bộ phản hồi bên trong?")) return;
          await API.deleteForm(b.dataset.fid);
          toast("Đã xóa biểu mẫu", "ok");
          await refreshFormsView();
        });
      });
      tbody.querySelectorAll(".fm-import").forEach((b) => {
        b.addEventListener("click", () => {
          state.importTargetFormId = b.dataset.fid;
          $("form-import-file").value = "";
          $("form-import-file").click();
        });
      });
      tbody.querySelectorAll(".fm-analyze").forEach((b) => {
        b.addEventListener("click", async () => {
          try {
            const job = await API.analyzeForm(b.dataset.fid);
            notifyJobStarted(job);
            switchView("upload");
            startQueueMonitor(job.id);
          } catch (e) {
            showErr("forms-err", e.message);
          }
        });
      });
    } catch (e) {
      showErr("forms-err", e.message);
    } finally {
      setLoading(false);
    }
  }

  function _healthFillCls(pct) {
    if (pct >= 85) return "health-fill danger";
    if (pct >= 70) return "health-fill warn";
    return "health-fill ok";
  }

  function renderServerHealth(h) {
    if (!h) return;
    const chip = $("srv-status-chip");
    if (chip) {
      chip.className =
        h.muc_do === "nguy_hiem" ? "chip chip-neg" : h.muc_do === "canh_bao" ? "chip chip-acc" : "chip chip-pos";
      chip.textContent = h.nhan_trang_thai || "Hoạt động ổn định";
    }
    if ($("srv-meta")) {
      $("srv-meta").textContent = `Uptime: ${h.uptime_chu} · ${h.he_dieu_hanh} · Python ${h.python} · SQLite DB: ${FMT_DEC1.format(h.db_kb || 0)} KB`;
    }
    const cpu = h.cpu || {};
    $("srv-cpu-pct").textContent = `${FMT_DEC1.format(cpu.phan_tram || 0)}%`;
    $("srv-cpu-bar").style.width = `${Math.min(100, cpu.phan_tram || 0)}%`;
    $("srv-cpu-bar").className = _healthFillCls(cpu.phan_tram || 0);
    const loadTxt = cpu.load_avg ? ` · Load: ${cpu.load_avg.join(" / ")}` : "";
    $("srv-cpu-sub").textContent = `${cpu.so_luong || 1} luồng CPU${loadTxt}`;

    const ram = h.ram || {};
    $("srv-ram-pct").textContent = `${FMT_DEC1.format(ram.phan_tram || 0)}%`;
    $("srv-ram-bar").style.width = `${Math.min(100, ram.phan_tram || 0)}%`;
    $("srv-ram-bar").className = _healthFillCls(ram.phan_tram || 0);
    $("srv-ram-sub").textContent = `${FMT_INT.format(Math.round(ram.da_dung_mb || 0))} / ${FMT_INT.format(Math.round(ram.tong_mb || 0))} MB · App: ${FMT_INT.format(Math.round(ram.tien_trinh_app_mb || 0))} MB`;

    const sw = h.swap || {};
    $("srv-swap-pct").textContent = `${FMT_DEC1.format(sw.phan_tram || 0)}%`;
    $("srv-swap-bar").style.width = `${Math.min(100, sw.phan_tram || 0)}%`;
    $("srv-swap-bar").className = _healthFillCls(sw.phan_tram || 0);
    $("srv-swap-sub").textContent =
      (sw.tong_mb || 0) > 0
        ? `${FMT_INT.format(Math.round(sw.da_dung_mb || 0))} / ${FMT_INT.format(Math.round(sw.tong_mb || 0))} MB`
        : "Không bật Swap";

    const d = h.o_dia || {};
    $("srv-disk-pct").textContent = `${FMT_DEC1.format(d.phan_tram || 0)}%`;
    $("srv-disk-bar").style.width = `${Math.min(100, d.phan_tram || 0)}%`;
    $("srv-disk-bar").className = _healthFillCls(d.phan_tram || 0);
    $("srv-disk-sub").textContent = `${FMT_DEC1.format(d.da_dung_gb || 0)} / ${FMT_DEC1.format(d.tong_gb || 0)} GB (trống ${FMT_DEC1.format(d.con_trong_gb || 0)} GB)`;
  }

  async function refreshServerHealthOnly() {
    try {
      const h = await API.adminHealth();
      renderServerHealth(h);
    } catch (e) {
      showErr("admin-err", e.message);
    }
  }

  async function refreshAdminView() {
    if (!state.auth.la_admin) {
      switchView("dashboard");
      toast("Chỉ tài khoản quản trị mới được truy cập mục này.", "err");
      return;
    }
    showErr("admin-err", "");
    setLoading(true);
    try {
      const data = await API.adminOverview();
      renderServerHealth(data.suc_khoe_may_chu);
      const tk = data.thong_ke_he_thong;
      $("adm-models").textContent = `${data.mo_hinh.cam_xuc} / ${data.mo_hinh.chu_de}`;
      $("adm-oauth-status").textContent = data.oauth_san_sang ? "Google OAuth: Đã cấu hình" : "Google OAuth: Chưa cấu hình";
      $("adm-sessions").textContent = FMT_INT.format(tk.so_phien_luu);
      $("adm-disk").textContent = `${FMT_DEC1.format(tk.dung_luong_mb)} MB trên đĩa`;
      $("adm-corrections").textContent = FMT_INT.format(tk.so_ban_sua_nhan);
      $("adm-queue").textContent = FMT_INT.format(tk.so_dang_xu_ly);

      const c = data.cau_hinh;
      $("cfg-min-n").value = c.min_n;
      $("cfg-alert-neg").value = c.alert_neg_pct;
      $("cfg-alert-delta").value = c.alert_delta_pp;
      $("cfg-max-rows").value = c.max_rows;
      $("cfg-max-mb").value = c.max_file_mb;
      $("cfg-max-analyses").value = c.max_analyses;
      $("cfg-batch-size").value = c.batch_size;
      $("cfg-low-conf").value = c.review_low_conf;
      $("cfg-strong-neg").value = c.review_strong_neg;
      $("cfg-admin-emails").value = (c.admin_emails || []).join(", ");

      const uBody = $("adm-users-tbody");
      if (uBody) {
        const users = data.danh_sach_nguoi_dung || [];
        uBody.innerHTML = users
          .map((u) => {
            const locked = u.email === "hwsmoew@gmail.com";
            return `<tr>
              <td><b>${esc(u.email)}</b><div class="muted" style="font-size:12px">${esc(u.name)}</div></td>
              <td>
                <select class="adm-role-sel" data-email="${esc(u.email)}" ${locked ? "disabled" : ""} style="padding:5px 8px;border:1px solid var(--line);border-radius:6px">
                  <option value="admin" ${u.role === "admin" ? "selected" : ""}>Quản trị (Admin)</option>
                  <option value="giang_vien" ${u.role === "giang_vien" ? "selected" : ""}>Giảng viên</option>
                  <option value="user" ${u.role === "user" ? "selected" : ""}>Người dùng thường</option>
                </select>
              </td>
              <td class="num">${FMT_INT.format(u.so_phien || 0)}</td>
              <td class="num">${FMT_INT.format(u.so_form || 0)}</td>
              <td class="muted">${formatDate(u.last_login_at)}</td>
            </tr>`;
          })
          .join("");
        uBody.querySelectorAll(".adm-role-sel").forEach((sel) => {
          sel.addEventListener("change", async () => {
            try {
              await API.adminSetUserRole({ email: sel.dataset.email, role: sel.value });
              toast(`Đã đổi vai trò của ${sel.dataset.email}`, "ok");
              await refreshAdminView();
            } catch (e) {
              showErr("admin-err", e.message);
            }
          });
        });
      }

      const tbody = $("adm-sessions-tbody");
      const list = data.danh_sach_phien || [];
      if (!list.length) {
        tbody.innerHTML = `<tr><td colspan="6" class="muted" style="text-align:center;padding:18px">Chưa có phiên phân tích nào được lưu.</td></tr>`;
      } else {
        tbody.innerHTML = list
          .map((s) => {
            const busy = s.trang_thai === "dang_xu_ly" || s.trang_thai === "dang_cho";
            const stChip =
              s.trang_thai === "hoan_thanh"
                ? `<span class="chip chip-pos">Hoàn thành</span>`
                : busy
                ? `<span class="chip chip-acc">Đang chạy/chờ</span>`
                : `<span class="chip chip-neg">Lỗi</span>`;
            return `<tr>
              <td><code>${esc(s.id)}</code></td>
              <td>${esc(s.ten_tep)}${s.la_du_lieu_demo ? ' <span class="chip chip-neu">Minh họa</span>' : ""}</td>
              <td>${stChip}</td>
              <td class="num">${FMT_INT.format(s.so_dong_hop_le)}</td>
              <td class="num">${FMT_DEC1.format(s.dung_luong_kb || 0)} KB</td>
              <td><button type="button" class="btn btn-sm btn-danger adm-del-btn" data-aid="${esc(s.id)}" ${busy ? "disabled" : ""}>Xóa</button></td>
            </tr>`;
          })
          .join("");
        tbody.querySelectorAll(".adm-del-btn").forEach((b) => {
          b.addEventListener("click", async () => {
            const aid = b.dataset.aid;
            try {
              await API.adminDeleteAnalysis(aid);
              toast(`Đã xóa phiên ${aid}`, "ok");
              if (state.analysisId === aid) {
                state.analysisId = null;
                state.dashboard = null;
              }
              await loadHistory(false);
              await refreshAdminView();
            } catch (e) {
              showErr("admin-err", e.message);
            }
          });
        });
      }
    } catch (e) {
      showErr("admin-err", e.message);
    } finally {
      setLoading(false);
    }
  }

  /* ================== KHỞI TẠO SỰ KIỆN ================== */
  async function init() {
    document.querySelectorAll(".nav-btn").forEach((btn) => {
      btn.addEventListener("click", () => switchView(btn.dataset.view));
    });
    $("menu-toggle").addEventListener("click", () => {
      $("sidebar").classList.toggle("open");
      $("sidebar-backdrop").classList.toggle("open");
    });
    $("sidebar-backdrop").addEventListener("click", closeSidebar);

    document.querySelectorAll("[data-go-upload]").forEach((b) =>
      b.addEventListener("click", () => switchView("upload"))
    );
    document.querySelectorAll("[data-go-demo]").forEach((b) =>
      b.addEventListener("click", () => startDemoAnalysis(false))
    );
    if ($("btn-gq-open")) {
      $("btn-gq-open").addEventListener("click", () => switchView("upload"));
    }
    if ($("btn-go-review-low")) {
      $("btn-go-review-low").addEventListener("click", () => switchView("review"));
    }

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
      state.filters = {
        khoa: "", hoc_ky: "", giang_vien: "", hoc_phan: "",
        chu_de: "", cam_xuc: "", che_do: "cau", dung_nhan_da_sua: false,
      };
      if ($("chk-use-corrected")) $("chk-use-corrected").checked = false;
      state.rowsPage.offset = 0;
      toast("Đã đặt lại toàn bộ bộ lọc", "info");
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

    // Phân tích một câu + Ctrl+Enter + đếm ký tự
    $("single-examples").innerHTML = EXAMPLES.map(
      (ex) => `<button type="button" class="example-pill">${esc(ex)}</button>`
    ).join("");
    $("single-examples").querySelectorAll(".example-pill").forEach((b) => {
      b.addEventListener("click", () => {
        $("single-input").value = b.textContent;
        $("single-char-count").textContent = `${b.textContent.length} ký tự`;
        runSinglePredict();
      });
    });
    $("single-input").addEventListener("input", (e) => {
      const len = e.target.value.length;
      const el = $("single-char-count");
      el.textContent = `${FMT_INT.format(len)} ký tự`;
      el.style.color = len > 1000 ? "var(--neg)" : "";
    });
    $("single-input").addEventListener("keydown", (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
        e.preventDefault();
        runSinglePredict();
      }
    });
    $("btn-predict-one").addEventListener("click", runSinglePredict);

    // Drag & drop upload zone
    const dz = $("dropzone");
    if (dz) {
      ["dragenter", "dragover"].forEach((ev) => {
        dz.addEventListener(ev, (e) => {
          e.preventDefault();
          dz.classList.add("dragover");
        });
      });
      ["dragleave", "drop"].forEach((ev) => {
        dz.addEventListener(ev, (e) => {
          e.preventDefault();
          dz.classList.remove("dragover");
        });
      });
      dz.addEventListener("drop", (e) => {
        const f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
        if (f) handleFileSelected(f);
      });
    }
    $("file-input").addEventListener("change", (e) => handleFileSelected(e.target.files[0]));
    if ($("btn-inspect-gsheet")) {
      $("btn-inspect-gsheet").addEventListener("click", handleInspectGSheet);
    }
    $("btn-start-analysis").addEventListener("click", startFileAnalysis);
    $("btn-demo-data").addEventListener("click", () => startDemoAnalysis(false));

    document.querySelectorAll("[data-issue-mode]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.issueMode = btn.dataset.issueMode;
        document.querySelectorAll("[data-issue-mode]").forEach((x) => x.classList.toggle("active", x === btn));
        renderIssues();
      });
    });
    if ($("btn-issues-filter")) {
      $("btn-issues-filter").addEventListener("click", () => switchView("dashboard"));
    }
    if ($("btn-run-compare")) {
      $("btn-run-compare").addEventListener("click", runCompare);
    }
    if ($("btn-toggle-alerts")) {
      $("btn-toggle-alerts").addEventListener("click", () => {
        state.showAllAlerts = !state.showAllAlerts;
        if (state.dashboard) renderAlerts(state.dashboard.canh_bao, state.dashboard.nguong);
      });
    }

    $("modal-close").addEventListener("click", () => $("modal-backdrop").classList.add("hidden"));
    $("modal-backdrop").addEventListener("click", (e) => {
      if (e.target === $("modal-backdrop")) $("modal-backdrop").classList.add("hidden");
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        $("modal-backdrop").classList.add("hidden");
        closeSidebar();
        return;
      }
      handleReviewShortcut(e);
    });

    if ($("btn-srv-refresh")) {
      $("btn-srv-refresh").addEventListener("click", async () => {
        await refreshServerHealthOnly();
        toast("Đã cập nhật thông số sức khỏe máy chủ", "info");
      });
    }
    if ($("chk-srv-auto")) {
      $("chk-srv-auto").addEventListener("change", (e) => {
        if (state.healthTimer) {
          clearInterval(state.healthTimer);
          state.healthTimer = null;
        }
        if (e.target.checked) {
          refreshServerHealthOnly();
          state.healthTimer = setInterval(refreshServerHealthOnly, 5000);
        }
      });
    }
    if ($("btn-adm-add-role")) {
      $("btn-adm-add-role").addEventListener("click", async () => {
        showErr("admin-err", "");
        const email = ($("adm-new-email").value || "").trim();
        const role = $("adm-new-role").value;
        if (!email) { showErr("admin-err", "Vui lòng nhập email cần cấp quyền."); return; }
        try {
          await API.adminSetUserRole({ email, role });
          $("adm-new-email").value = "";
          toast(`Đã cấp quyền ${role} cho ${email}`, "ok");
          await refreshAdminView();
        } catch (e) {
          showErr("admin-err", e.message);
        }
      });
    }
    if ($("btn-gf-connect")) {
      $("btn-gf-connect").addEventListener("click", () => {
        const incDrive = $("chk-gf-drive-scope") && $("chk-gf-drive-scope").checked ? "true" : "false";
        window.location.href = `/api/gforms/oauth/connect?include_drive=${incDrive}`;
      });
    }
    if ($("btn-gf-disconnect")) {
      $("btn-gf-disconnect").addEventListener("click", async () => {
        if (!confirm("Ngắt kết nối Google Forms và xóa token truy cập đã lưu?")) return;
        try {
          await API.gformsDisconnect();
          state.gformsSchema = null;
          if ($("gf-mapping-card")) $("gf-mapping-card").classList.add("hidden");
          toast("Đã ngắt kết nối và xóa token Google Forms", "ok");
          await loadAuth();
          await refreshGFormsView();
        } catch (e) {
          showErr("gf-err", e.message);
        }
      });
    }
    if ($("btn-gf-load-drive")) {
      $("btn-gf-load-drive").addEventListener("click", async () => {
        showErr("gf-err", "");
        const box = $("gf-drive-list");
        box.textContent = "Đang tải danh sách Google Forms từ Drive…";
        try {
          const data = await API.gformsDriveForms();
          const list = data.danh_sach || [];
          if (!list.length) {
            box.textContent = "Không tìm thấy Google Form nào trong Google Drive của tài khoản này.";
            return;
          }
          box.innerHTML = `<div style="display:flex;flex-direction:column;gap:6px;max-height:220px;overflow-y:auto">${list
            .map(
              (f) => `<div class="queue-row">
                <div style="min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">
                  <b>${esc(f.title)}</b>
                  <div class="muted" style="font-size:11px">Sửa lần cuối: ${formatDate(f.modified_time)}</div>
                </div>
                <button type="button" class="btn btn-sm btn-soft gf-pick-drive" data-fid="${esc(f.form_id)}">Chọn</button>
              </div>`
            )
            .join("")}</div>`;
          box.querySelectorAll(".gf-pick-drive").forEach((b) => {
            b.addEventListener("click", () => {
              $("gf-url-input").value = `https://docs.google.com/forms/d/${b.dataset.fid}/edit`;
              inspectGFormByUrl(b.dataset.fid);
            });
          });
        } catch (e) {
          box.textContent = "";
          showErr("gf-err", e.message);
        }
      });
    }
    if ($("btn-gf-inspect")) {
      $("btn-gf-inspect").addEventListener("click", () => {
        const val = ($("gf-url-input").value || "").trim();
        if (!val) {
          showErr("gf-err", "Vui lòng dán đường dẫn sửa Google Form (/forms/d/<id>/edit).");
          return;
        }
        inspectGFormByUrl(val);
      });
    }
    if ($("btn-gf-sync")) {
      $("btn-gf-sync").addEventListener("click", async () => {
        if (!state.gformsSchema) return;
        showErr("gf-err", "");
        const mapping = {};
        document.querySelectorAll("#gf-map-tbody tr[data-qid]").forEach((tr) => {
          mapping[tr.dataset.qid] = tr.querySelector(".gf-role-sel").value;
        });
        const hours = Number(($("gf-auto-hours") && $("gf-auto-hours").value) || 0);
        const btn = $("btn-gf-sync");
        btn.disabled = true;
        btn.textContent = "Đang đồng bộ…";
        try {
          const res = await API.gformsSync({
            form_id: state.gformsSchema.form_id,
            mapping,
            auto_sync_hours: hours,
          });
          toast(`Đã đồng bộ ${FMT_INT.format(res.tong_phan_hoi)} lượt trả lời (${FMT_INT.format(res.so_dong_van_ban)} dòng văn bản)!`, "ok");
          notifyJobStarted(res.job);
          switchView("upload");
          startQueueMonitor(res.job.id);
        } catch (e) {
          showErr("gf-err", e.message);
        } finally {
          btn.disabled = false;
          btn.textContent = "Đồng bộ & Phân tích";
        }
      });
    }

    if ($("btn-add-question")) {
      $("btn-add-question").addEventListener("click", () => {
        state.builderQuestions.push({ qtype: "paragraph", label: "", required: false, options: [], is_feedback: true });
        renderQuestionBuilder();
      });
    }
    if ($("btn-form-template")) {
      $("btn-form-template").addEventListener("click", () => {
        if (!$("fm-title").value.trim()) $("fm-title").value = "Khảo sát ý kiến sinh viên cuối học kỳ";
        if (!$("fm-desc").value.trim()) $("fm-desc").value = "Vui lòng chia sẻ cảm nhận khách quan về giảng viên, nội dung học phần và cơ sở vật chất.";
        state.builderQuestions = [
          { qtype: "rating", label: "Mức độ hài lòng chung của bạn về học phần (1–5 sao)", required: true, options: [], is_feedback: false },
          { qtype: "multiple_choice", label: "Phương pháp giảng dạy của giảng viên", required: true, options: ["Rất dễ hiểu", "Dễ hiểu", "Bình thường", "Cần cải thiện"], is_feedback: false },
          { qtype: "paragraph", label: "Điều bạn hài lòng nhất về giảng viên hoặc học phần", required: false, options: [], is_feedback: true },
          { qtype: "paragraph", label: "Góp ý về những điểm cần cải thiện (giảng dạy, đề thi, phòng học…)", required: true, options: [], is_feedback: true },
        ];
        renderQuestionBuilder();
        toast("Đã chèn mẫu 4 câu hỏi khảo sát học phần", "info");
      });
    }
    if ($("btn-create-form")) {
      $("btn-create-form").addEventListener("click", async () => {
        showErr("forms-err", "");
        try {
          await API.createForm({
            title: $("fm-title").value,
            description: $("fm-desc").value,
            giang_vien: $("fm-gv").value,
            hoc_phan: $("fm-hp").value,
            khoa: $("fm-khoa").value,
            hoc_ky: $("fm-hk").value,
            questions: state.builderQuestions,
          });
          $("fm-title").value = "";
          $("fm-desc").value = "";
          state.builderQuestions = [];
          toast("Đã tạo biểu mẫu khảo sát mới!", "ok");
          await refreshFormsView();
        } catch (e) {
          showErr("forms-err", e.message);
        }
      });
    }
    if ($("form-import-file")) {
      $("form-import-file").addEventListener("change", async (e) => {
        const f = e.target.files[0];
        if (!f || !state.importTargetFormId) return;
        showErr("forms-err", "");
        try {
          const r = await API.importFormFile(state.importTargetFormId, f);
          toast(`Đã nhập ${FMT_INT.format(r.so_phan_hoi_da_them)} phản hồi vào biểu mẫu!`, "ok");
          await refreshFormsView();
        } catch (err) {
          showErr("forms-err", err.message);
        }
      });
    }
    if ($("btn-save-admin-cfg")) {
      $("btn-save-admin-cfg").addEventListener("click", async () => {
        showErr("admin-err", "");
        try {
          await API.adminUpdateConfig({
            min_n: Number($("cfg-min-n").value),
            alert_neg_pct: Number($("cfg-alert-neg").value),
            alert_delta_pp: Number($("cfg-alert-delta").value),
            max_rows: Number($("cfg-max-rows").value),
            max_file_mb: Number($("cfg-max-mb").value),
            max_analyses: Number($("cfg-max-analyses").value),
            batch_size: Number($("cfg-batch-size").value),
            review_low_conf: Number($("cfg-low-conf").value),
            review_strong_neg: Number($("cfg-strong-neg").value),
            admin_emails: $("cfg-admin-emails").value,
          });
          toast("Đã lưu cấu hình hệ thống thành công!", "ok");
          await refreshAdminView();
        } catch (e) {
          showErr("admin-err", e.message);
        }
      });
    }
    if ($("btn-adm-clear-all")) {
      $("btn-adm-clear-all").addEventListener("click", async () => {
        if (!confirm("Xóa toàn bộ các phiên phân tích đã hoàn thành trên đĩa?")) return;
        try {
          const r = await API.adminClearAnalyses();
          toast(`Đã dọn ${r.so_phien_da_xoa} phiên phân tích`, "ok");
          state.analysisId = null;
          state.dashboard = null;
          await loadHistory(false);
          await refreshAdminView();
        } catch (e) {
          showErr("admin-err", e.message);
        }
      });
    }
    if ($("btn-adm-clear-corr")) {
      $("btn-adm-clear-corr").addEventListener("click", async () => {
        if (!confirm("Xóa tệp outputs/corrections.csv hiện tại?")) return;
        try {
          await API.adminClearCorrections();
          toast("Đã xóa tệp bản sửa nhãn", "ok");
          await refreshAdminView();
        } catch (e) {
          showErr("admin-err", e.message);
        }
      });
    }

    // Hiển thị lỗi OAuth nếu có từ query string
    const qs = new URLSearchParams(window.location.search);
    const authErr = qs.get("auth_err");
    if (authErr) {
      const msgMap = {
        chua_cau_hinh_oauth: "Chưa cấu hình GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET trong .env trên máy chủ.",
        sai_trang_thai_oauth: "Phiên đăng nhập Google đã hết hạn, vui lòng thử lại.",
        thieu_ma_xac_thuc: "Thiếu mã xác thực từ Google.",
      };
      toast(msgMap[authErr] || `Đăng nhập Google thất bại: ${authErr}`, "err");
      window.history.replaceState({}, "", "/");
    }
    const gfConnected = qs.get("gforms_connected");
    const initView = qs.get("view");
    if (gfConnected === "1") {
      toast("Đã kết nối Google Forms (quyền chỉ đọc) thành công!", "ok");
      window.history.replaceState({}, "", "/");
    }

    await loadAuth();
    try {
      const [h, mi] = await Promise.all([API.health(), API.modelInfo().catch(() => null)]);
      $("model-info").innerHTML = `<span class="dot"></span>Cảm xúc: ${esc(h.mo_hinh.cam_xuc)} · Chủ đề: ${esc(h.mo_hinh.chu_de)}`;
      if (mi && mi.thong_tin) {
        const info = mi.thong_tin;
        if ($("empty-f1-cx")) $("empty-f1-cx").textContent = _fmtMetric(info.cam_xuc && info.cam_xuc.macro_f1);
        if ($("empty-f1-cd")) $("empty-f1-cd").textContent = _fmtMetric(info.chu_de && info.chu_de.macro_f1);
        if ($("empty-avg-ms")) {
          const ms = mi.thoi_gian_du_doan_tb_ms;
          $("empty-avg-ms").textContent = ms != null ? `${FMT_DEC1.format(Number(ms))} ms/câu` : "—";
        }
      }
    } catch {
      $("model-info").textContent = "Không kết nối được máy chủ";
    }
    await loadHistory(true);
    if (initView === "gforms" && state.auth.da_dang_nhap) {
      switchView("gforms");
    }
  }

  document.addEventListener("DOMContentLoaded", init);
})();
