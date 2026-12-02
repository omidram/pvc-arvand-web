const KEY = "pvc-launch-job";

export type LaunchJobRef = { id: string; title: string };

export function rememberLaunchJob(id: string, title: string) {
  const ref: LaunchJobRef = { id, title };
  localStorage.setItem(KEY, JSON.stringify(ref));
  window.dispatchEvent(new CustomEvent("pvc-launch-job", { detail: ref }));
}

export function readLaunchJob(): LaunchJobRef | null {
  try {
    const raw = localStorage.getItem(KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as LaunchJobRef;
    return parsed?.id ? parsed : null;
  } catch {
    return null;
  }
}

export function forgetLaunchJob() {
  localStorage.removeItem(KEY);
  window.dispatchEvent(new CustomEvent("pvc-launch-job"));
}
