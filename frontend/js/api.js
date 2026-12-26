/* Lightweight REST API client for AI Customer Support Copilot */
const API = {
  getToken() {
    return localStorage.getItem("asc_token") || "";
  },
  setSession(token, user) {
    localStorage.setItem("asc_token", token);
    localStorage.setItem("asc_user", JSON.stringify(user));
  },
  getUser() {
    try {
      return JSON.parse(localStorage.getItem("asc_user") || "null");
    } catch {
      return null;
    }
  },
  clearSession() {
    localStorage.removeItem("asc_token");
    localStorage.removeItem("asc_user");
  },
  async request(path, options = {}) {
    const headers = options.headers ? { ...options.headers } : {};
    const token = this.getToken();
    if (token) headers["Authorization"] = `Bearer ${token}`;
    if (!(options.body instanceof FormData) && options.body && !headers["Content-Type"]) {
      headers["Content-Type"] = "application/json";
    }
    const resp = await fetch(path, { ...options, headers });
    let data = null;
    const ct = resp.headers.get("content-type") || "";
    if (ct.includes("application/json")) {
      data = await resp.json();
    } else {
      data = { detail: await resp.text() };
    }
    if (!resp.ok) {
      const msg = (data && (data.detail || data.message || data.error)) || `Request failed (${resp.status})`;
      const err = new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
      err.status = resp.status;
      err.payload = data;
      throw err;
    }
    return data;
  },
  get(path) {
    return this.request(path, { method: "GET" });
  },
  post(path, body) {
    return this.request(path, { method: "POST", body: body ? JSON.stringify(body) : undefined });
  },
  put(path, body) {
    return this.request(path, { method: "PUT", body: JSON.stringify(body) });
  },
  patch(path, body) {
    return this.request(path, { method: "PATCH", body: JSON.stringify(body) });
  },
  del(path) {
    return this.request(path, { method: "DELETE" });
  },
  upload(path, formData) {
    return this.request(path, { method: "POST", body: formData });
  },
};
