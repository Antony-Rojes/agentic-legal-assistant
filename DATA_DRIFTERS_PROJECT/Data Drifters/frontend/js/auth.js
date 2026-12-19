// Account registration, login, and logout. No credentials are persisted in browser storage.
let authRegisterMode = false;

function setAuthMode(registerMode) {
  authRegisterMode = registerMode;
  document.getElementById("displayNameField").hidden = !registerMode;
  document.getElementById("authTitle").textContent = registerMode ? "Create your workspace" : "Sign in to your workspace";
  document.getElementById("authSubmit").textContent = registerMode ? "Create account" : "Sign in";
  document.getElementById("authToggle").textContent = registerMode ? "I already have an account" : "Create an account";
  document.getElementById("authPassword").autocomplete = registerMode ? "new-password" : "current-password";
  setStatus("authStatus", "");
}

function showAuth() {
  document.getElementById("authOverlay").hidden = false;
  document.querySelector(".app").setAttribute("aria-hidden", "true");
  document.getElementById("authEmail").focus();
}

function hideAuth(user) {
  document.getElementById("authOverlay").hidden = true;
  document.querySelector(".app").removeAttribute("aria-hidden");
  document.getElementById("userChip").hidden = false;
  document.getElementById("logoutBtn").hidden = false;
  document.getElementById("caseSwitcher").hidden = false;
  document.getElementById("userChip").textContent = (user && (user.display_name || user.email)) || "Account";
  document.getElementById("authPassword").value = "";
}

async function initializeAuth() {
  try {
    const data = await api("/auth/me");
    if (!data.authenticated) {
      showAuth();
      return false;
    }
    hideAuth(data.user);
    return true;
  } catch (error) {
    showAuth();
    setStatus("authStatus", error.message);
    return false;
  }
}

async function submitAuth(event) {
  event.preventDefault();
  const button = document.getElementById("authSubmit");
  setBusy(button, true);
  setStatus("authStatus", "");
  const body = {
    email: document.getElementById("authEmail").value.trim(),
    password: document.getElementById("authPassword").value,
    display_name: document.getElementById("authDisplayName").value.trim(),
  };
  try {
    const data = await postJSON(authRegisterMode ? "/auth/register" : "/auth/login", body);
    hideAuth(data.user);
    document.dispatchEvent(new CustomEvent("authenticated", { detail: data }));
  } catch (error) {
    setStatus("authStatus", error.message);
  } finally {
    setBusy(button, false);
  }
}

async function logout() {
  try {
    await postJSON("/auth/logout", {});
  } catch (_) {
    // The local session is cleared below even if the network is unavailable.
  }
  window.location.reload();
}

document.getElementById("authForm").addEventListener("submit", submitAuth);
document.getElementById("authToggle").addEventListener("click", () => setAuthMode(!authRegisterMode));
document.getElementById("logoutBtn").addEventListener("click", logout);
document.addEventListener("auth-required", showAuth);
