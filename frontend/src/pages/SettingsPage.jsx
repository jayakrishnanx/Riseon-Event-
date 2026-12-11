import React, { useCallback, useEffect, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import { ConfirmModal } from "../components/ConfirmModal";
import { useAuth } from "../context/AuthContext";
import { getTodayISO } from "../utils/format";
import { triggerBlobDownload } from "../utils/pdfShare";

function formatTimestamp(isoStr) {
  if (!isoStr) return "Never";
  const dt = new Date(isoStr);
  if (Number.isNaN(dt.getTime())) return isoStr;
  return dt.toLocaleString("en-IN", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function SettingsPage() {
  const { username, signOut, updateSession } = useAuth();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();

  const [currentPassword, setCurrentPassword] = useState("");
  const [newUsername, setNewUsername] = useState(username || "owner");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [savingCreds, setSavingCreds] = useState(false);

  const [downloading, setDownloading] = useState(false);
  const [gdrive, setGdrive] = useState(null);
  const [gdriveLoading, setGdriveLoading] = useState(true);
  const [gdriveBusy, setGdriveBusy] = useState(false);
  const [disconnectOpen, setDisconnectOpen] = useState(false);
  const [folderLinkInput, setFolderLinkInput] = useState("");
  const [showAdminOAuth, setShowAdminOAuth] = useState(false);
  const [clientIdInput, setClientIdInput] = useState("");
  const [clientSecretInput, setClientSecretInput] = useState("");
  const [showFolderPicker, setShowFolderPicker] = useState(false);
  const [folders, setFolders] = useState([]);
  const [newFolderName, setNewFolderName] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  const loadGoogleStatus = useCallback(async () => {
    setGdriveLoading(true);
    try {
      const status = await api.getGoogleBackupStatus();
      setGdrive(status);
      if (status.drive_folder_id) {
        setFolderLinkInput(
          `https://drive.google.com/drive/folders/${status.drive_folder_id}`
        );
      }
    } catch (err) {
      setError(err.message || "Could not load Google Drive status.");
    } finally {
      setGdriveLoading(false);
    }
  }, []);

  useEffect(() => {
    const gParam = searchParams.get("gdrive");
    if (gParam === "connected") {
      setMessage("Google Drive connected! Automatic backups are now active.");
      searchParams.delete("gdrive");
      setSearchParams(searchParams, { replace: true });
    } else if (gParam === "error") {
      setError("Google Drive connection failed or was cancelled.");
      searchParams.delete("gdrive");
      setSearchParams(searchParams, { replace: true });
    }
    void loadGoogleStatus();
  }, [loadGoogleStatus, searchParams, setSearchParams]);

  const isMobilePhone =
    typeof window !== "undefined" &&
    (/Android|webOS|iPhone|iPad|iPod|BlackBerry|IEMobile|Opera Mini/i.test(
      navigator.userAgent
    ) ||
      window.matchMedia("(max-width: 768px)").matches);

  const handleDownloadBackup = async () => {
    setDownloading(true);
    setError("");
    setMessage("");
    try {
      const blob = await api.downloadBackupBlob();
      const ext = blob.type?.includes("json") ? "json" : "db";
      triggerBlobDownload(blob, `riseon_backup_${getTodayISO()}.${ext}`);
      setMessage("Database backup downloaded.");
    } catch (err) {
      setError(err.message || "Could not download backup.");
    } finally {
      setDownloading(false);
    }
  };

  const handleConnectGoogle = async () => {
    setGdriveBusy(true);
    setError("");
    try {
      const res = await api.getGoogleAuthUrl();
      window.location.href = res.auth_url;
    } catch (err) {
      setError(err.message || "Could not start Google Drive sign-in.");
      setGdriveBusy(false);
    }
  };

  const handleBackupNow = async () => {
    setGdriveBusy(true);
    setError("");
    setMessage("");
    try {
      const status = await api.backupToGoogleNow();
      setGdrive(status);
      setMessage(
        `Backed up to Google Drive (${status.last_backup_file || "success"}).`
      );
    } catch (err) {
      setError(err.message || "Google Drive backup failed.");
      await loadGoogleStatus();
    } finally {
      setGdriveBusy(false);
    }
  };

  const handleToggleAuto = async () => {
    if (!gdrive) return;
    setGdriveBusy(true);
    setError("");
    try {
      const updated = await api.updateGoogleBackupSettings({
        auto_backup_enabled: !gdrive.auto_backup_enabled,
      });
      setGdrive(updated);
    } catch (err) {
      setError(err.message || "Could not update auto-backup setting.");
    } finally {
      setGdriveBusy(false);
    }
  };

  const handleIntervalChange = async (hours) => {
    setGdriveBusy(true);
    setError("");
    try {
      const updated = await api.updateGoogleBackupSettings({
        backup_interval_hours: Number(hours),
      });
      setGdrive(updated);
    } catch (err) {
      setError(err.message || "Could not update interval.");
    } finally {
      setGdriveBusy(false);
    }
  };

  const handleDisconnect = async () => {
    setDisconnectOpen(false);
    setGdriveBusy(true);
    setError("");
    try {
      const updated = await api.disconnectGoogleDrive();
      setGdrive(updated);
      setShowFolderPicker(false);
      setMessage("Google Drive disconnected.");
    } catch (err) {
      setError(err.message || "Could not disconnect Google Drive.");
    } finally {
      setGdriveBusy(false);
    }
  };

  const handleSaveFolderLink = async (e) => {
    e.preventDefault();
    setError("");
    setMessage("");
    if (!folderLinkInput.trim()) {
      setError("Paste your Google Drive folder link first.");
      return;
    }
    setGdriveBusy(true);
    try {
      const updated = await api.updateGoogleBackupSettings({
        drive_folder_link: folderLinkInput.trim(),
      });
      setGdrive(updated);
      setMessage("Google Drive folder link saved!");
    } catch (err) {
      setError(err.message || "Invalid Google Drive folder link.");
    } finally {
      setGdriveBusy(false);
    }
  };

  const handleSaveGoogleClientCreds = async (e) => {
    e.preventDefault();
    setError("");
    setMessage("");
    if (!clientIdInput.trim() || !clientSecretInput.trim()) {
      setError("Enter both Google Client ID and Client Secret.");
      return;
    }
    setGdriveBusy(true);
    try {
      const updated = await api.updateGoogleBackupSettings({
        google_client_id: clientIdInput.trim(),
        google_client_secret: clientSecretInput.trim(),
      });
      setGdrive(updated);
      setClientIdInput("");
      setClientSecretInput("");
      setShowAdminOAuth(false);
      setMessage("Server OAuth configured. Now click Connect Google Drive Account.");
    } catch (err) {
      setError(err.message || "Could not save Google OAuth settings.");
    } finally {
      setGdriveBusy(false);
    }
  };

  const handleOpenFolderPicker = async () => {
    if (showFolderPicker) {
      setShowFolderPicker(false);
      return;
    }
    setGdriveBusy(true);
    setError("");
    try {
      const list = await api.listGoogleDriveFolders();
      setFolders(list);
      setShowFolderPicker(true);
    } catch (err) {
      setError(err.message || "Could not load Google Drive folders.");
    } finally {
      setGdriveBusy(false);
    }
  };

  const handleSelectFolder = async (folder) => {
    setGdriveBusy(true);
    setError("");
    try {
      const updated = await api.updateGoogleBackupSettings({
        drive_folder_id: folder.id,
        drive_folder_name: folder.name,
      });
      setGdrive(updated);
      setShowFolderPicker(false);
      setMessage(`Backup folder set to "${folder.name}".`);
    } catch (err) {
      setError(err.message || "Could not select folder.");
    } finally {
      setGdriveBusy(false);
    }
  };

  const handleCreateFolder = async () => {
    if (!newFolderName.trim()) {
      setError("Enter a folder name.");
      return;
    }
    setGdriveBusy(true);
    setError("");
    try {
      const created = await api.createGoogleDriveFolder(newFolderName.trim());
      setNewFolderName("");
      setShowFolderPicker(false);
      await loadGoogleStatus();
      setMessage(`Created and selected folder "${created.name}".`);
    } catch (err) {
      setError(err.message || "Could not create Google Drive folder.");
    } finally {
      setGdriveBusy(false);
    }
  };

  const handleSaveCredentials = async (e) => {
    e.preventDefault();
    setError("");
    setMessage("");

    if (!currentPassword) {
      setError("Enter your current password to save credential changes.");
      return;
    }
    const trimmedUser = newUsername.trim();
    if (!trimmedUser) {
      setError("Username cannot be empty.");
      return;
    }
    if (newPassword && newPassword.length < 4) {
      setError("New password must be at least 4 characters.");
      return;
    }
    if (newPassword && newPassword !== confirmPassword) {
      setError("New password and confirmation do not match.");
      return;
    }
    if (trimmedUser === username && !newPassword) {
      setError("Enter a new username or a new password to update.");
      return;
    }

    setSavingCreds(true);
    try {
      const res = await api.updateCredentials({
        current_password: currentPassword,
        new_username: trimmedUser !== username ? trimmedUser : null,
        new_password: newPassword || null,
      });
      updateSession(res.access_token, res.username);
      setCurrentPassword("");
      setNewPassword("");
      setConfirmPassword("");
      setMessage(`Login credentials updated (${res.username}).`);
    } catch (err) {
      setError(err.message || "Could not update login credentials.");
    } finally {
      setSavingCreds(false);
    }
  };

  const initial = (username || "O").slice(0, 1).toUpperCase();

  return (
    <div>
      <header className="top-header">
        <div className="top-header-left">
          <button
            type="button"
            className="icon-circle-btn"
            aria-label="Home"
            onClick={() => navigate("/dashboard")}
          >
            <svg width="18" height="18" viewBox="0 0 18 18" fill="currentColor">
              <circle cx="5" cy="5" r="1.7" />
              <circle cx="13" cy="5" r="1.7" />
              <circle cx="5" cy="13" r="1.7" />
              <circle cx="13" cy="13" r="1.7" />
            </svg>
          </button>
          <h1 className="top-header-title">Settings</h1>
        </div>
        <div className="avatar-btn" aria-hidden="true">
          {initial}
          <span className="avatar-dot" />
        </div>
      </header>

      <main className="page-body">
        {error ? <div className="alert-error">{error}</div> : null}
        {message ? (
          <div
            className="alert-info"
            style={{
              background: "var(--green-bg)",
              color: "var(--green)",
              borderColor: "var(--green)",
              fontWeight: 700,
            }}
          >
            {message}
          </div>
        ) : null}

        <div className="card">
          <div className="booking-top">
            <h2 style={{ margin: 0, fontSize: 18, fontWeight: 800 }}>
              Google Drive Auto-Backup
            </h2>
            {gdrive ? (
              <span
                className={`badge ${
                  gdrive.connected
                    ? "badge-Completed"
                    : gdrive.drive_folder_id
                      ? "badge-Confirmed"
                      : "badge-Cancelled"
                }`}
              >
                {gdrive.connected
                  ? "Connected"
                  : gdrive.drive_folder_id
                    ? "Sign-In Needed"
                    : "Not Connected"}
              </span>
            ) : null}
          </div>

          <p style={{ margin: "6px 0 12px", color: "var(--text-sec)" }}>
            Automatically saves a copy of your database to your Google Drive
            folder (<strong>Riseon Event Backups</strong>) whenever bookings or
            payments change and on a schedule.
          </p>

          {gdriveLoading ? (
            <div style={{ color: "var(--text-muted)" }}>
              Checking Google Drive status...
            </div>
          ) : gdrive ? (
            <div>
              <form onSubmit={handleSaveFolderLink} style={{ marginBottom: 14 }}>
                <div className="field" style={{ marginBottom: 8 }}>
                  <label className="field-label">
                    Google Drive Folder Link
                  </label>
                  <input
                    className="input"
                    value={folderLinkInput}
                    onChange={(e) => setFolderLinkInput(e.target.value)}
                    placeholder="https://drive.google.com/drive/folders/..."
                  />
                  <div className="helper-msg">
                    Open Google Drive → open your backup folder → Copy link and
                    paste here.
                  </div>
                </div>
                <button
                  type="submit"
                  className="btn btn-outline btn-sm"
                  disabled={gdriveBusy}
                >
                  {gdrive.drive_folder_id
                    ? "Update Folder Link"
                    : "Save Folder Link"}
                </button>
                {!gdrive.connected && gdrive.drive_folder_id ? (
                  <div
                    className="helper-msg"
                    style={{ marginTop: 8, color: "var(--indigo-dark)", fontWeight: 600 }}
                  >
                    ✓ Folder link saved.{" "}
                    {gdrive.has_client_creds
                      ? 'Now tap "Connect Google Drive Account" below to sign in and enable uploads.'
                      : "Next, complete the Google OAuth setup below and sign in to enable uploads."}
                  </div>
                ) : null}
              </form>

              {!gdrive.has_client_creds ? (
                <div>
                  <div className="alert-info">
                    <strong>One-Time Server Setup Needed:</strong> To upload to
                    that Drive folder automatically, the server admin needs{" "}
                    <code>GOOGLE_CLIENT_ID</code> and{" "}
                    <code>GOOGLE_CLIENT_SECRET</code> in Vercel environment
                    variables (or <code>backend/.env</code>).
                  </div>
                  <button
                    type="button"
                    className="view-all-btn"
                    onClick={() => setShowAdminOAuth((p) => !p)}
                  >
                    {showAdminOAuth
                      ? "Hide Admin OAuth Setup"
                      : "Admin: Enter Server OAuth Keys"}
                  </button>
                  {showAdminOAuth ? (
                    <form
                      onSubmit={handleSaveGoogleClientCreds}
                      style={{ marginTop: 10 }}
                    >
                      <div className="field">
                        <label className="field-label">Google Client ID</label>
                        <input
                          className="input"
                          value={clientIdInput}
                          onChange={(e) => setClientIdInput(e.target.value)}
                          placeholder="xxxx.apps.googleusercontent.com"
                        />
                      </div>
                      <div className="field">
                        <label className="field-label">
                          Google Client Secret
                        </label>
                        <input
                          className="input"
                          type="password"
                          value={clientSecretInput}
                          onChange={(e) => setClientSecretInput(e.target.value)}
                          placeholder="GOCSPX-..."
                        />
                      </div>
                      <button
                        type="submit"
                        className="btn btn-navy"
                        disabled={gdriveBusy}
                      >
                        {gdriveBusy ? "Saving..." : "Save Server OAuth Keys"}
                      </button>
                    </form>
                  ) : null}
                </div>
              ) : !gdrive.connected ? (
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={gdriveBusy}
                  onClick={() => void handleConnectGoogle()}
                >
                  {gdriveBusy
                    ? "Opening Google..."
                    : "Connect Google Drive Account"}
                </button>
              ) : (
                <div>
                  {gdrive.google_email ? (
                    <div className="detail-row">
                      <div className="detail-label">Connected Google Account</div>
                      <div className="detail-value">{gdrive.google_email}</div>
                    </div>
                  ) : null}

                  <div
                    className="detail-row"
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "center",
                      gap: 10,
                    }}
                  >
                    <div>
                      <div className="detail-label">Drive Backup Folder</div>
                      <div className="detail-value">
                        {gdrive.drive_folder_name ||
                          gdrive.drive_folder_id ||
                          "Riseon Event Backups"}
                      </div>
                    </div>
                    <button
                      type="button"
                      className="btn btn-outline btn-sm"
                      style={{ width: "auto" }}
                      disabled={gdriveBusy}
                      onClick={() => void handleOpenFolderPicker()}
                    >
                      {showFolderPicker ? "Close" : "Browse"}
                    </button>
                  </div>

                  {showFolderPicker ? (
                    <div className="group-box" style={{ marginTop: 10 }}>
                      <div style={{ fontWeight: 800, marginBottom: 8 }}>
                        Your Drive Folders
                      </div>
                      {folders.length === 0 ? (
                        <div
                          style={{
                            fontSize: 14,
                            color: "var(--text-sec)",
                            marginBottom: 10,
                          }}
                        >
                          No folders found. Create one below or paste a folder
                          link above:
                        </div>
                      ) : (
                        <div style={{ display: "grid", gap: 6, marginBottom: 12 }}>
                          {folders.map((f) => (
                            <button
                              key={f.id}
                              type="button"
                              className={`btn btn-sm ${
                                gdrive.drive_folder_id === f.id
                                  ? "btn-primary"
                                  : "btn-outline"
                              }`}
                              onClick={() => void handleSelectFolder(f)}
                            >
                              📁 {f.name}
                            </button>
                          ))}
                        </div>
                      )}

                      <div className="mini-row" style={{ marginBottom: 0 }}>
                        <input
                          className="input"
                          value={newFolderName}
                          onChange={(e) => setNewFolderName(e.target.value)}
                          placeholder="New folder name..."
                        />
                        <button
                          type="button"
                          className="btn btn-navy btn-sm"
                          style={{ width: "auto" }}
                          disabled={gdriveBusy}
                          onClick={() => void handleCreateFolder()}
                        >
                          Create
                        </button>
                      </div>
                    </div>
                  ) : null}

                  <div className="detail-row">
                    <div className="detail-label">Last Backup</div>
                    <div className="detail-value">
                      {formatTimestamp(gdrive.last_backup_at)}
                    </div>
                    {gdrive.last_backup_file ? (
                      <div style={{ fontSize: 13, color: "var(--green)" }}>
                        ✓ {gdrive.last_backup_file}
                      </div>
                    ) : null}
                    {gdrive.last_backup_status === "error" &&
                    gdrive.last_backup_error ? (
                      <div style={{ fontSize: 13, color: "var(--red)" }}>
                        ⚠ {gdrive.last_backup_error}
                      </div>
                    ) : null}
                  </div>

                  <div
                    className="detail-row"
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "center",
                      gap: 10,
                    }}
                  >
                    <div>
                      <div className="detail-label">Automatic Backup</div>
                      <div className="detail-value">
                        {gdrive.auto_backup_enabled ? "Enabled" : "Paused"}
                      </div>
                    </div>
                    <button
                      type="button"
                      className={`btn btn-sm ${
                        gdrive.auto_backup_enabled ? "btn-green" : "btn-outline"
                      }`}
                      style={{ width: "auto" }}
                      disabled={gdriveBusy}
                      onClick={() => void handleToggleAuto()}
                    >
                      {gdrive.auto_backup_enabled ? "Enabled" : "Turn On"}
                    </button>
                  </div>

                  <div className="field" style={{ marginTop: 10 }}>
                    <label className="field-label">Backup Schedule</label>
                    <div className="chips" style={{ marginBottom: 0 }}>
                      {[6, 12, 24].map((hrs) => (
                        <button
                          key={hrs}
                          type="button"
                          className={`chip ${
                            gdrive.backup_interval_hours === hrs ? "active" : ""
                          }`}
                          disabled={gdriveBusy}
                          onClick={() => void handleIntervalChange(hrs)}
                        >
                          Every {hrs}h
                        </button>
                      ))}
                    </div>
                  </div>

                  <div style={{ display: "grid", gap: 10, marginTop: 12 }}>
                    <button
                      type="button"
                      className="btn btn-primary"
                      disabled={gdriveBusy}
                      onClick={() => void handleBackupNow()}
                    >
                      {gdriveBusy
                        ? "Uploading to Drive..."
                        : "Back Up to Google Drive Now"}
                    </button>
                    <button
                      type="button"
                      className="btn btn-outline btn-sm"
                      disabled={gdriveBusy}
                      onClick={() => void handleConnectGoogle()}
                    >
                      Switch Google Account
                    </button>
                    <button
                      type="button"
                      className="btn btn-danger-outline btn-sm"
                      disabled={gdriveBusy}
                      onClick={() => setDisconnectOpen(true)}
                    >
                      Disconnect Google Drive
                    </button>
                  </div>
                </div>
              )}
            </div>
          ) : null}
        </div>

        {!isMobilePhone ? (
          <div className="card desktop-only-card">
            <h2 style={{ margin: "0 0 8px", fontSize: 18, fontWeight: 800 }}>
              Manual Database Download
            </h2>
            <p style={{ margin: "0 0 12px", color: "var(--text-sec)" }}>
              Download a snapshot copy of your database directly to this
              computer.
            </p>
            <button
              type="button"
              className="btn btn-outline"
              disabled={downloading}
              onClick={() => void handleDownloadBackup()}
            >
              {downloading ? "Preparing Backup..." : "Download Database Backup"}
            </button>
          </div>
        ) : null}

        <div className="card">
          <h2 style={{ margin: "0 0 8px", fontSize: 18, fontWeight: 800 }}>
            Install as App on Phone
          </h2>
          <p style={{ margin: "0 0 8px", color: "var(--text-sec)" }}>
            <strong>iPhone (Safari):</strong> Tap the <strong>Share</strong>{" "}
            button at the bottom, then tap{" "}
            <strong>Add to Home Screen</strong>.
          </p>
          <p style={{ margin: 0, color: "var(--text-sec)" }}>
            <strong>Android (Chrome):</strong> Tap the menu (⋮) and choose{" "}
            <strong>Install app</strong> or <strong>Add to Home screen</strong>.
          </p>
        </div>

        <div className="card">
          <h2 style={{ margin: "0 0 8px", fontSize: 18, fontWeight: 800 }}>
            Change Login Username &amp; Password
          </h2>
          <p style={{ margin: "0 0 12px", color: "var(--text-sec)" }}>
            Signed in as <strong>{username || "owner"}</strong>
          </p>

          <form onSubmit={handleSaveCredentials}>
            <div className="field">
              <label className="field-label">
                Current Password <span className="field-req">*</span>
              </label>
              <input
                className="input"
                type="password"
                value={currentPassword}
                onChange={(e) => setCurrentPassword(e.target.value)}
                placeholder="Enter current password"
              />
            </div>

            <div className="field">
              <label className="field-label">Username</label>
              <input
                className="input"
                type="text"
                autoCapitalize="none"
                value={newUsername}
                onChange={(e) => setNewUsername(e.target.value)}
                placeholder="owner"
              />
            </div>

            <div className="field">
              <label className="field-label">
                New Password (leave blank to keep current)
              </label>
              <input
                className="input"
                type="password"
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                placeholder="At least 4 characters"
              />
            </div>

            {newPassword ? (
              <div className="field">
                <label className="field-label">Confirm New Password</label>
                <input
                  className="input"
                  type="password"
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  placeholder="Re-enter new password"
                />
              </div>
            ) : null}

            <button
              type="submit"
              className="btn btn-navy"
              style={{ marginBottom: 10 }}
              disabled={savingCreds}
            >
              {savingCreds ? "Updating..." : "Update Login Credentials"}
            </button>
          </form>

          <button
            type="button"
            className="btn btn-danger-outline"
            onClick={signOut}
          >
            Sign Out
          </button>
        </div>
      </main>

      <ConfirmModal
        open={disconnectOpen}
        title="Disconnect Google Drive?"
        message="Automatic backups to Google Drive will stop until you reconnect."
        confirmLabel="Disconnect"
        onCancel={() => setDisconnectOpen(false)}
        onConfirm={() => void handleDisconnect()}
      />
    </div>
  );
}
