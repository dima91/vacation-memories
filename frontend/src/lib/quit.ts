// The launcher puts the address of its quit page in `?quit=` (D15): nothing else may be opened from there.
const QUIT_PAGE = /^http:\/\/127\.0\.0\.1:\d+\/#quit=[\w-]+$/;

export function quitUrl(search: string): string | null {
  const url = new URLSearchParams(search).get("quit");
  return url && QUIT_PAGE.test(url) ? url : null;
}
