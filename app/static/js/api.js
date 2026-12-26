/* Giao tiếp API với backend FastAPI */
window.API = (function () {
  async function request(url, options) {
    const res = await fetch(url, options);
    const contentType = res.headers.get("content-type") || "";
    let data = null;
    if (contentType.includes("application/json")) {
      data = await res.json();
    } else {
      data = await res.text();
    }
    if (!res.ok) {
      const msg = (data && data.detail) ? data.detail : `Lỗi máy chủ (${res.status})`;
      throw new Error(msg);
    }
    return data;
  }

  function buildQuery(params) {
    const qs = new URLSearchParams();
    Object.entries(params || {}).forEach(([k, v]) => {
      if (v !== undefined && v !== null && String(v).trim() !== "") {
        qs.set(k, String(v));
      }
    });
    const s = qs.toString();
    return s ? `?${s}` : "";
  }

  return {
    health: () => request("/health"),
    predictOne: (payload) =>
      request("/api/predict", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }),
    listAnalyses: () => request("/api/analyses"),
    inspectFile: (file) => {
      const fd = new FormData();
      fd.append("file", file);
      return request("/api/analyses/inspect", { method: "POST", body: fd });
    },
    createAnalysis: (file, colMap) => {
      const fd = new FormData();
      fd.append("file", file);
      ["y_kien", "giang_vien", "hoc_phan", "khoa", "hoc_ky"].forEach((k) => {
        if (colMap[k]) fd.append(k, colMap[k]);
      });
      return request("/api/analyses", { method: "POST", body: fd });
    },
    startDemo: () => request("/api/analyses/demo", { method: "POST" }),
    inspectGSheet: (url) =>
      request("/api/analyses/gsheet/inspect", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url }),
      }),
    createGSheetAnalysis: (url, colMap) =>
      request("/api/analyses/gsheet", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url, ...colMap }),
      }),
    getStatus: (id) => request(`/api/analyses/${encodeURIComponent(id)}/status`),
    getDashboard: (id, filters) =>
      request(`/api/analyses/${encodeURIComponent(id)}${buildQuery(filters)}`),
    getRows: (id, params) =>
      request(`/api/analyses/${encodeURIComponent(id)}/rows${buildQuery(params)}`),
    getIssues: (id, filters) =>
      request(`/api/analyses/${encodeURIComponent(id)}/issues${buildQuery(filters)}`),
    reportDocxUrl: (id, filters) =>
      `/api/analyses/${encodeURIComponent(id)}/report.docx${buildQuery(filters)}`,
    exportCsvUrl: (id, filters) =>
      `/api/analyses/${encodeURIComponent(id)}/export.csv${buildQuery(filters)}`,
    getReviewQueue: (id, params) =>
      request(`/api/analyses/${encodeURIComponent(id)}/review-queue${buildQuery(params)}`),
    saveCorrection: (payload) =>
      request("/api/review/corrections", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }),
    correctionsCsvUrl: () => "/api/review/corrections.csv",
    authMe: () => request("/api/auth/me"),
    logout: () => request("/api/auth/logout", { method: "POST" }),
    adminOverview: () => request("/api/admin/overview"),
    adminHealth: () => request("/api/admin/health"),
    adminUpdateConfig: (payload) =>
      request("/api/admin/config", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }),
    adminDeleteAnalysis: (id) =>
      request(`/api/admin/analyses/${encodeURIComponent(id)}`, { method: "DELETE" }),
    adminClearAnalyses: () => request("/api/admin/analyses", { method: "DELETE" }),
    adminClearCorrections: () => request("/api/admin/corrections", { method: "DELETE" }),
    adminSetUserRole: (payload) =>
      request("/api/admin/users/role", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }),
    deleteOwnAnalysis: (id) =>
      request(`/api/analyses/${encodeURIComponent(id)}`, { method: "DELETE" }),
    compareAnalyses: (id1, id2) =>
      request(`/api/analyses/compare${buildQuery({ id1, id2 })}`),
    listForms: () => request("/api/forms"),
    createForm: (payload) =>
      request("/api/forms", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }),
    updateForm: (id, payload) =>
      request(`/api/forms/${encodeURIComponent(id)}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }),
    deleteForm: (id) => request(`/api/forms/${encodeURIComponent(id)}`, { method: "DELETE" }),
    formExportCsvUrl: (id) => `/api/forms/${encodeURIComponent(id)}/export.csv`,
    importFormFile: (id, file) => {
      const fd = new FormData();
      fd.append("file", file);
      return request(`/api/forms/${encodeURIComponent(id)}/import`, { method: "POST", body: fd });
    },
    analyzeForm: (id) => request(`/api/forms/${encodeURIComponent(id)}/analyze`, { method: "POST" }),
    modelInfo: () => request("/api/model-info"),
    gformsStatus: () => request("/api/gforms/status"),
    gformsDisconnect: () => request("/api/gforms/disconnect", { method: "POST" }),
    gformsDriveForms: () => request("/api/gforms/drive-forms"),
    gformsInspect: (url_or_id) =>
      request("/api/gforms/inspect", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url_or_id }),
      }),
    gformsSync: (payload) =>
      request("/api/gforms/sync", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }),
    gformsResync: (syncId) =>
      request(`/api/gforms/syncs/${encodeURIComponent(syncId)}/resync`, { method: "POST" }),
    gformsUpdateSchedule: (syncId, auto_sync_hours) =>
      request(`/api/gforms/syncs/${encodeURIComponent(syncId)}/schedule`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ auto_sync_hours }),
      }),
    gformsDeleteSync: (syncId) =>
      request(`/api/gforms/syncs/${encodeURIComponent(syncId)}`, { method: "DELETE" }),
  };
})();
