class ToastManager {
  #element;
  #timer;

  constructor(element) {
    this.#element = element;
  }

  show(title, message) {
    this.#element.querySelector("strong").textContent = title;
    document.getElementById("toastMessage").textContent = message;
    this.#element.classList.add("show");
    window.clearTimeout(this.#timer);
    this.#timer = window.setTimeout(() => this.#element.classList.remove("show"), 3200);
  }
}

class PageRouter {
  #activePage = "dashboard";

  render(page) {
    const target = document.getElementById(`${page}Page`);
    if (!target) return;

    this.#activePage = page;
    document.querySelectorAll(".page").forEach((section) => section.classList.remove("active"));
    document.querySelectorAll(".nav-item[data-page]").forEach((item) => item.classList.remove("active"));
    target.classList.add("active");

    const navItem = document.querySelector(`.nav-item[data-page="${page}"]`);
    if (navItem) navItem.classList.add("active");

    window.scrollTo({ top: 0, behavior: "smooth" });
    closeMobileMenu();
  }

  get activePage() {
    return this.#activePage;
  }
}

const toast = new ToastManager(document.getElementById("toast"));
const pageRouter = new PageRouter();
let statusByTicket = {};
let selectedRole = "warga";
let pollCounter = 0;
const votedPolls = new Set();
let csrfToken = "";
let currentUser = null;

const statusClass = {
  Menunggu: "waiting",
  Diproses: "processing",
  Selesai: "done",
  Ditolak: "rejected",
};

function closeMobileMenu() {
  document.getElementById("sidebar").classList.remove("open");
  document.getElementById("sidebarOverlay").classList.remove("open");
}

function createTextElement(tagName, text, className) {
  const element = document.createElement(tagName);
  element.textContent = text;
  if (className) element.className = className;
  return element;
}

async function apiRequest(path, options = {}) {
  const headers = new Headers(options.headers || {});
  if (options.body && !(options.body instanceof FormData)) headers.set("Content-Type", "application/json");
  if (csrfToken && options.method && options.method !== "GET") headers.set("X-CSRF-Token", csrfToken);
  const response = await fetch(path, { ...options, headers, credentials: "same-origin" });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "Permintaan gagal.");
  if (result.csrf_token) csrfToken = result.csrf_token;
  return result;
}

function showApiError(error) {
  toast.show("Permintaan gagal", error.message || "Terjadi kesalahan saat menghubungi server.");
}

function renderDemoAccounts(accounts) {
  if (!Array.isArray(accounts) || accounts.length === 0) return;
  const panel = document.getElementById("demoAccounts");
  const residentLine = document.getElementById("demoResidentCredentials");
  const adminLine = document.getElementById("demoAdminCredentials");
  let hasCredentials = false;
  accounts.forEach((account) => {
    if (!account || typeof account.name !== "string" || typeof account.role !== "string"
      || typeof account.username !== "string" || typeof account.password !== "string") return;
    const target = account.role === "admin" ? adminLine : residentLine;
    target.textContent = `Username/email: ${account.username} | Kata sandi: ${account.password}`;
    hasCredentials = true;
  });
  panel.hidden = !hasCredentials;
}

function startSession(user) {
  currentUser = user;
  const isAdmin = user.role === "admin";
  const appShell = document.getElementById("appShell");
  document.getElementById("loginScreen").hidden = true;
  appShell.hidden = false;
  document.getElementById("residentNavigation").hidden = isAdmin;
  document.getElementById("adminNavigation").hidden = !isAdmin;
  document.querySelectorAll(".resident-only").forEach((element) => {
    element.hidden = isAdmin;
  });

  const displayName = user.name;
  document.getElementById("profileName").textContent = displayName;
  document.getElementById("profileFamilyName").textContent = displayName;
  document.getElementById("welcomeName").textContent = displayName;
  document.getElementById("profileRole").textContent = isAdmin ? "Admin RT • Pengurus" : "Warga • Akun keluarga/KK";
  document.getElementById("profileAvatar").textContent = isAdmin ? "RT" : initials(displayName);
  document.getElementById("loginPassword").value = "";
  pageRouter.render(isAdmin ? "adminDashboard" : "dashboard");
  loadServerData().catch(showApiError);
}

async function loadServerData() {
  const [complaintData, announcementData] = await Promise.all([
    apiRequest("/api/complaints"),
    apiRequest("/api/announcements"),
  ]);
  renderComplaints(complaintData.items);
  renderAnnouncements(announcementData.items);
  if (currentUser.role === "admin") await renderUsers((await apiRequest("/api/admin/users")).items);
}

function renderComplaints(items) {
  document.querySelector("#complaintsPage .complaint-list").replaceChildren();
  document.getElementById("adminComplaintList").replaceChildren();
  document.getElementById("dashboardComplaintList").replaceChildren();
  document.querySelectorAll("#dashboardPage .complaint-panel [data-ticket-row]").forEach((item) => item.remove());
  statusByTicket = {};
  items.forEach((complaint) => {
    statusByTicket[complaint.ticket] = complaint.status;
    const row = document.createElement("article");
    row.className = "complaint-row";
    row.dataset.ticketRow = complaint.ticket;
    const status = createTextElement("div", complaint.status, `complaint-status ${statusClass[complaint.status]}`);
    status.dataset.ticketStatus = complaint.ticket;
    const summary = document.createElement("div");
    summary.append(
      createTextElement("span", `#${complaint.ticket}`, "ticket-number"),
      createTextElement("h3", complaint.title),
      createTextElement("p", `${complaint.location} • ${complaint.category}`),
      createTextElement("p", complaint.description),
    );
    row.append(status, summary, createTextElement("time", new Date(complaint.created_at).toLocaleDateString("id-ID")));
    document.querySelector("#complaintsPage .complaint-list").append(row);
    if (currentUser.role === "admin") {
      addAdminComplaint(document.getElementById("dashboardComplaintList"), complaint);
      addAdminComplaint(document.getElementById("adminComplaintList"), complaint);
    } else {
      const card = document.createElement("article");
      card.className = "ticket-card";
      card.dataset.ticketRow = complaint.ticket;
      const badge = createTextElement("span", complaint.status, `status-badge ${statusClass[complaint.status]}`);
      badge.dataset.ticketStatus = complaint.ticket;
      card.append(createTextElement("div", `#${complaint.ticket}`, "ticket-number"), badge,
        createTextElement("h3", complaint.title), createTextElement("p", complaint.location));
      document.querySelector("#dashboardPage .complaint-panel").append(card);
    }
  });
  refreshComplaintCounts();
}

function renderAnnouncements(items) {
  const residentList = document.querySelector(".announcement-list");
  const adminList = document.getElementById("adminAnnouncementList");
  const fullList = document.getElementById("announcementPageList");
  residentList.replaceChildren();
  adminList.replaceChildren();
  fullList.replaceChildren();
  items.forEach((announcement) => {
    addAnnouncement(announcement.title, announcement.category, announcement.body,
      announcement.status === "draft", announcement.id);
  });
  residentList.querySelectorAll(".announcement-item").forEach((item) => fullList.append(item.cloneNode(true)));
}

async function renderUsers(users) {
  const list = document.getElementById("residentAccountList");
  list.replaceChildren();
  users.forEach((user) => {
    const item = document.createElement("article");
    item.className = "member-item";
    const status = user.status === "active" ? "Aktif" : "Menunggu";
    item.append(createTextElement("div", initials(user.name), "member-avatar"));
    const details = document.createElement("div");
    details.append(createTextElement("strong", user.name),
      createTextElement("small", `${user.address} • ${user.phone} • @${user.username}`));
    item.append(details, createTextElement("span", status, user.status === "active" ? "tag red-tag" : "tag amber-tag"));
    if (user.status === "pending") {
      const verify = createTextElement("button", "Setujui", "secondary-button small-button");
      verify.type = "button";
      verify.dataset.verifyUser = user.id;
      item.append(verify);
    }
    list.append(item);
  });
  document.getElementById("pendingAccountCount").textContent =
    String(users.filter((user) => user.status === "pending").length);
}

function initials(name) {
  return name.split(/\s+/).filter(Boolean).slice(0, 2).map((part) => part[0].toUpperCase()).join("") || "W";
}

function refreshComplaintCounts() {
  const statuses = Object.values(statusByTicket);
  const waitingCount = statuses.filter((status) => status === "Menunggu").length;
  const activeCount = statuses.filter((status) => status === "Menunggu" || status === "Diproses").length;
  document.getElementById("pendingComplaintCount").textContent = String(waitingCount);
  document.getElementById("activeComplaintCount").textContent = String(activeCount);
  document.getElementById("adminComplaintBadge").textContent = String(activeCount);
  document.getElementById("residentComplaintBadge").textContent = String(activeCount);
}

function addAdminComplaint(container, complaint) {
  const row = document.createElement("article");
  row.className = "admin-complaint-row";
  row.dataset.ticketRow = complaint.ticket;

  const summary = document.createElement("div");
  summary.append(
    createTextElement("span", `#${complaint.ticket}`, "ticket-number"),
    createTextElement("h3", complaint.title),
    createTextElement("p", `${complaint.owner} • ${complaint.location} • ${complaint.category}`),
  );

  const label = createTextElement("label", "Ubah status", "inline-status");
  const select = document.createElement("select");
  select.dataset.ticketSelect = complaint.ticket;
  ["Menunggu", "Diproses", "Selesai", "Ditolak"].forEach((status) => {
    const option = createTextElement("option", status);
    select.append(option);
  });
  select.value = complaint.status;
  label.append(select);

  const button = createTextElement("button", "Simpan", "secondary-button small-button");
  button.type = "button";
  button.dataset.updateTicket = complaint.ticket;
  const latestNote = complaint.history?.length ? complaint.history[complaint.history.length - 1].note : "";
  row.append(summary, label, button, createTextElement("p", latestNote || complaint.description, "admin-response"));
  container.prepend(row);
}

async function addComplaint(form) {
  const file = form.querySelector('input[type="file"]').files[0];
  if (file && !file.type.startsWith("image/")) {
    toast.show("Format foto tidak didukung", "Pilih file gambar JPG atau PNG.");
    return;
  }
  if (file && file.size > 5 * 1024 * 1024) {
    toast.show("Ukuran foto terlalu besar", "Pilih foto berukuran maksimal 5 MB.");
    return;
  }

  const body = new FormData(form);
  if (file) body.set("photo", file);
  try {
    const result = await apiRequest("/api/complaints", { method: "POST", body });
    await loadServerData();
    form.reset();
    document.getElementById("complaintModal").classList.remove("open");
    toast.show("Laporan terkirim", `Nomor tiket #${result.complaint.ticket} dibuat dengan status Menunggu.`);
  } catch (error) {
    showApiError(error);
  }
}

function addAnnouncement(title, category, body, isDraft, announcementId) {
  const adminItem = document.createElement("article");
  adminItem.className = "admin-item";
  adminItem.append(
    createTextElement("span", isDraft ? "Draf" : "Terbit", isDraft ? "tag amber-tag" : "tag red-tag"),
  );
  const adminCopy = document.createElement("div");
  adminCopy.append(createTextElement("strong", title), createTextElement("small", `${category} • ${isDraft ? "Belum diterbitkan" : "Baru saja"}`));
  adminItem.append(adminCopy);
  if (isDraft) {
    const publishButton = createTextElement("button", "Terbitkan", "secondary-button small-button");
    publishButton.type = "button";
    publishButton.dataset.publishAnnouncement = announcementId;
    adminItem.append(publishButton);
  }
  document.getElementById("adminAnnouncementList").prepend(adminItem);

  if (!isDraft) {
    const item = document.createElement("article");
    item.className = "announcement-item";
    const icon = createTextElement("div", "i", "announcement-icon");
    const copy = document.createElement("div");
    copy.className = "announcement-copy";
    const tags = createTextElement("div", `${category} • Baru saja`, "tags");
    copy.append(tags, createTextElement("h3", title), createTextElement("p", body));
    item.append(icon, copy);
    document.querySelector(".announcement-list").prepend(item);
  }
}

function addEventToList(container, title, date, time, location) {
  const card = document.createElement("article");
  card.className = "admin-item";
  const dateText = date ? new Date(`${date}T00:00:00`).toLocaleDateString("id-ID", { day: "numeric", month: "short", year: "numeric" }) : "";
  card.append(createTextElement("span", dateText, "tag red-tag"));
  const copy = document.createElement("div");
  copy.append(createTextElement("strong", title), createTextElement("small", `${time || ""} • ${location}`));
  card.append(copy);
  container.prepend(card);
}

function publishEmergencyContact(name, phone, description, item) {
  const phoneLink = phone.replace(/[^\d+]/g, "");
  const link = document.createElement("a");
  link.className = "contact-card";
  link.href = `tel:${phoneLink}`;
  link.append(createTextElement("div", "RT", "contact-icon emergency"));
  const details = document.createElement("div");
  details.append(createTextElement("h3", name), createTextElement("p", description));
  link.append(details, createTextElement("button", "Hubungi"));
  document.getElementById("residentContactList").append(link);
  item.querySelector(".tag").textContent = "Terverifikasi";
  item.querySelector(".tag").className = "tag red-tag";
  item.querySelector("button").remove();
}

function castPollVote(pollId, inputName, button) {
  const selected = document.querySelector(`#pollingPage input[name="${inputName}"]:checked`);
  if (!selected) {
    toast.show("Pilih jawaban", "Silakan pilih satu opsi sebelum mengirim.");
    return;
  }
  if (votedPolls.has(pollId)) {
    toast.show("Suara sudah tercatat", "Demo membatasi satu suara untuk akun KK ini.");
    return;
  }
  votedPolls.add(pollId);
  button.disabled = true;
  toast.show("Suara diterima", "Terima kasih. Satu akun KK hanya dapat memilih satu kali.");
}

document.querySelectorAll("[data-login-role]").forEach((button) => {
  button.addEventListener("click", () => {
    selectedRole = button.dataset.loginRole;
    document.querySelectorAll("[data-login-role]").forEach((option) => option.classList.toggle("active", option === button));
  });
});

document.getElementById("loginForm").addEventListener("submit", (event) => {
  event.preventDefault();
  apiRequest("/api/auth/login", {
    method: "POST",
    body: JSON.stringify({
      identity: document.getElementById("loginIdentity").value,
      password: document.getElementById("loginPassword").value,
      role: selectedRole === "admin" ? "admin" : "resident",
    }),
  }).then((result) => startSession(result.user)).catch(showApiError);
});

document.querySelectorAll("[data-page]").forEach((element) => {
  element.addEventListener("click", () => pageRouter.render(element.dataset.page));
});

document.getElementById("menuButton").addEventListener("click", () => {
  document.getElementById("sidebar").classList.add("open");
  document.getElementById("sidebarOverlay").classList.add("open");
});
document.getElementById("sidebarOverlay").addEventListener("click", closeMobileMenu);

document.getElementById("newComplaintBtn").addEventListener("click", () => document.getElementById("complaintModal").classList.add("open"));
document.getElementById("openComplaintModal").addEventListener("click", () => document.getElementById("complaintModal").classList.add("open"));
document.getElementById("closeComplaintModal").addEventListener("click", () => document.getElementById("complaintModal").classList.remove("open"));
document.getElementById("cancelComplaint").addEventListener("click", () => document.getElementById("complaintModal").classList.remove("open"));
document.getElementById("complaintModal").addEventListener("click", (event) => {
  if (event.target === event.currentTarget) event.currentTarget.classList.remove("open");
});
document.getElementById("complaintForm").addEventListener("submit", (event) => {
  event.preventDefault();
  addComplaint(event.currentTarget);
});

document.addEventListener("click", (event) => {
  const updateButton = event.target.closest("[data-update-ticket]");
  if (updateButton) {
    const ticket = updateButton.dataset.updateTicket;
    const status = updateButton.closest(".admin-complaint-row").querySelector("[data-ticket-select]").value;
    let note = "";
    if (status === "Selesai" || status === "Ditolak") {
      note = window.prompt(status === "Selesai" ? "Masukkan keterangan penyelesaian:" : "Masukkan alasan penolakan:");
      if (!note || !note.trim()) {
        toast.show("Catatan diperlukan", "Tambahkan catatan sebelum menyimpan status ini.");
        return;
      }
      note = note.trim();
    }
    apiRequest(`/api/complaints/${encodeURIComponent(ticket)}`, {
      method: "PATCH",
      body: JSON.stringify({ status, note }),
    }).then(() => loadServerData()).then(() => {
      toast.show("Status diperbarui", `Laporan #${ticket} sekarang ${status.toLowerCase()}.`);
    }).catch(showApiError);
  }
});

document.getElementById("announcementForm").addEventListener("submit", (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  apiRequest("/api/announcements", {
    method: "POST",
    body: JSON.stringify({
      title: form.elements.title.value.trim(),
      category: form.elements.category.value,
      body: form.elements.body.value.trim(),
      status: "published",
    }),
  }).then(() => loadServerData()).then(() => {
    form.reset();
    toast.show("Pengumuman diterbitkan", "Pengumuman telah diterbitkan untuk warga.");
  }).catch(showApiError);
});
document.querySelector("[data-draft-announcement]").addEventListener("click", () => {
  const form = document.getElementById("announcementForm");
  if (!form.elements.title.value.trim() || !form.elements.category.value || !form.elements.body.value.trim()) {
    toast.show("Draf belum lengkap", "Isi judul, kategori, dan isi pengumuman terlebih dahulu.");
    return;
  }
  apiRequest("/api/announcements", {
    method: "POST",
    body: JSON.stringify({
      title: form.elements.title.value.trim(),
      category: form.elements.category.value,
      body: form.elements.body.value.trim(),
      status: "draft",
    }),
  }).then(() => loadServerData()).then(() => {
    form.reset();
    toast.show("Draf disimpan", "Draf hanya dapat dilihat pengurus.");
  }).catch(showApiError);
});

document.getElementById("eventForm").addEventListener("submit", (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const values = {
    title: form.elements.title.value.trim(),
    date: form.elements.date.value,
    time: form.elements.time.value,
    location: form.elements.location.value.trim(),
  };
  addEventToList(document.getElementById("adminEventList"), values.title, values.date, values.time, values.location);

  const eventCard = document.createElement("article");
  eventCard.className = "event-card";
  const dateBox = document.createElement("div");
  dateBox.className = "date-box";
  const eventDate = new Date(`${values.date}T00:00:00`);
  dateBox.append(
    createTextElement("strong", String(eventDate.getDate()).padStart(2, "0")),
    createTextElement("span", eventDate.toLocaleDateString("id-ID", { month: "short" })),
  );
  const eventDetails = document.createElement("div");
  eventDetails.append(
    createTextElement("span", "Kegiatan", "tag red-tag"),
    createTextElement("h3", values.title),
    createTextElement("p", `${values.time} WIB • ${values.location}`),
  );
  eventCard.append(dateBox, eventDetails);
  document.getElementById("agendaGrid").prepend(eventCard);
  form.reset();
  toast.show("Kegiatan ditambahkan", "Agenda demo telah ditampilkan kepada warga.");
});

document.getElementById("pollForm").addEventListener("submit", (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const question = form.elements.question.value.trim();
  const options = form.elements.options.value.split("\n").map((option) => option.trim()).filter(Boolean);
  if (options.length < 2) {
    toast.show("Pilihan belum cukup", "Polling perlu memiliki setidaknya dua pilihan.");
    return;
  }
  const item = document.createElement("article");
  item.className = "admin-item";
  item.append(createTextElement("span", "Aktif", "tag red-tag"));
  const copy = document.createElement("div");
  copy.append(createTextElement("strong", question), createTextElement("small", `${options.length} pilihan • ${form.elements.end.value}`));
  item.append(copy);
  document.querySelector("#adminParticipationPage .admin-layout > section").prepend(item);

  pollCounter += 1;
  const pollId = `demo-${pollCounter}`;
  const inputName = `poll-${pollCounter}`;
  const residentPoll = document.createElement("article");
  residentPoll.className = "poll-card";
  residentPoll.dataset.pollId = pollId;
  residentPoll.append(
    createTextElement("div", `Aktif • Berakhir ${form.elements.end.value}`, "poll-meta"),
    createTextElement("h2", question),
  );
  options.forEach((optionText) => {
    const option = document.createElement("label");
    option.className = "poll-option";
    const input = document.createElement("input");
    input.type = "radio";
    input.name = inputName;
    input.value = optionText;
    option.append(input, createTextElement("span", optionText));
    residentPoll.append(option);
  });
  const voteButton = createTextElement("button", "Kirim suara", "primary-button");
  voteButton.type = "button";
  voteButton.dataset.votePoll = pollId;
  residentPoll.append(voteButton);
  document.getElementById("pollingPage").prepend(residentPoll);
  form.reset();
  toast.show("Polling dibuat", "Polling demo tersedia untuk dikelola pengurus.");
});

document.getElementById("suggestionForm").addEventListener("submit", (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const item = document.createElement("article");
  item.className = "admin-item";
  item.append(createTextElement("span", "Baru", "tag blue-tag"));
  const copy = document.createElement("div");
  copy.append(createTextElement("strong", form.elements.title.value.trim()), createTextElement("small", "Dikirim warga • Menunggu tinjauan"));
  item.append(copy);
  document.getElementById("adminSuggestionList").prepend(item);
  form.reset();
  toast.show("Aspirasi terkirim", "Masukan demo diteruskan ke daftar pengurus.");
});

document.getElementById("voteBtn").addEventListener("click", () => {
  castPollVote("sample", "poll", document.getElementById("voteBtn"));
});

document.addEventListener("click", (event) => {
  const voteButton = event.target.closest("[data-vote-poll]");
  if (voteButton) {
    const pollId = voteButton.dataset.votePoll;
    castPollVote(pollId, `poll-${pollId.slice(5)}`, voteButton);
  }
});

document.getElementById("memberForm").addEventListener("submit", (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const name = form.elements.name.value.trim();
  const address = form.elements.address.value.trim();
  const username = form.elements.username.value.trim();
  const phone = form.elements.phone.value.trim();
  const password = form.elements.password.value;

  if (!name || !address || !username || !phone || password.length < 12) {
    toast.show("Data belum lengkap", "Lengkapi semua kolom dan gunakan kata sandi minimal 12 karakter.");
    return;
  }
  apiRequest("/api/admin/users", {
    method: "POST",
    body: JSON.stringify({ name, address, username, phone, password }),
  }).then(() => renderUsersFromServer()).then(() => {
    form.reset();
    toast.show("Akun dibuat", `${name} menunggu verifikasi sebelum dapat masuk.`);
  }).catch(showApiError);
});

async function renderUsersFromServer() {
  await renderUsers((await apiRequest("/api/admin/users")).items);
}

document.addEventListener("click", (event) => {
  const verifyButton = event.target.closest("[data-verify-user]");
  if (verifyButton) {
    apiRequest(`/api/admin/users/${verifyButton.dataset.verifyUser}/verify`, {
      method: "PATCH",
      body: JSON.stringify({}),
    }).then(() => renderUsersFromServer()).then(() => {
      toast.show("Akun disetujui", "Warga kini dapat masuk menggunakan akun yang dibuat.");
    }).catch(showApiError);
    return;
  }
  const publishButton = event.target.closest("[data-publish-announcement]");
  if (publishButton) {
    apiRequest(`/api/announcements/${publishButton.dataset.publishAnnouncement}`, {
      method: "PATCH",
      body: JSON.stringify({ status: "published" }),
    }).then(() => loadServerData()).then(() => {
      toast.show("Pengumuman diterbitkan", "Pengumuman kini terlihat oleh warga.");
    }).catch(showApiError);
  }
});

document.getElementById("contactForm").addEventListener("submit", (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const contact = {
    name: form.elements.name.value.trim(),
    phone: form.elements.phone.value.trim(),
    description: form.elements.description.value.trim(),
  };
  const item = document.createElement("article");
  item.className = "admin-item";
  item.append(createTextElement("span", "Perlu verifikasi", "tag amber-tag"));
  const details = document.createElement("div");
  details.append(
    createTextElement("strong", contact.name),
    createTextElement("small", `${contact.phone} • ${contact.description}`),
  );
  const verifyButton = createTextElement("button", "Verifikasi", "secondary-button small-button");
  verifyButton.type = "button";
  verifyButton.addEventListener("click", () => publishEmergencyContact(contact.name, contact.phone, contact.description, item));
  item.append(details, verifyButton);
  document.getElementById("adminContactQueue").prepend(item);
  form.reset();
  toast.show("Kontak menunggu verifikasi", "Kontak belum ditampilkan kepada warga.");
});

document.getElementById("logoutBtn").addEventListener("click", () => {
  apiRequest("/api/auth/logout", { method: "POST", body: JSON.stringify({}) }).then(() => {
    closeMobileMenu();
    currentUser = null;
    csrfToken = "";
    document.getElementById("appShell").hidden = true;
    document.getElementById("loginScreen").hidden = false;
    document.getElementById("loginForm").reset();
    toast.show("Anda telah keluar", "Silakan masuk kembali untuk melanjutkan.");
  }).catch(showApiError);
});

document.getElementById("changePasswordButton").addEventListener("click", () => {
  toast.show("Belum tersedia", "Perubahan kata sandi memerlukan autentikasi dan backend.");
});

document.querySelectorAll(".contact-card").forEach((card) => {
  const button = card.querySelector("button");
  if (button) button.addEventListener("click", (event) => event.stopPropagation());
});

apiRequest("/api/auth/session").then((result) => {
  if (result.user) startSession(result.user);
}).catch(() => {
  document.getElementById("loginScreen").hidden = false;
});

apiRequest("/api/demo-accounts").then((result) => renderDemoAccounts(result.accounts)).catch(showApiError);
