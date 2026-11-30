export const BUILD_SHA: string = import.meta.env.VITE_BUILD_SHA ?? "local";

export function shaCurto(sha: string): string {
  return sha.slice(0, 7);
}
