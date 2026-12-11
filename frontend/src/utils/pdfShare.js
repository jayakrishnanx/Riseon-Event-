export function triggerBlobDownload(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

export async function shareOrDownloadPdf(blob, filename, title) {
  const file = new File([blob], filename, { type: "application/pdf" });
  if (
    typeof navigator !== "undefined" &&
    typeof navigator.share === "function" &&
    typeof navigator.canShare === "function" &&
    navigator.canShare({ files: [file] })
  ) {
    try {
      await navigator.share({
        files: [file],
        title: title || filename,
      });
      return "shared";
    } catch (err) {
      if (err?.name === "AbortError") {
        return "cancelled";
      }
      // Fall through to download if share fails
    }
  }
  triggerBlobDownload(blob, filename);
  return "downloaded";
}
