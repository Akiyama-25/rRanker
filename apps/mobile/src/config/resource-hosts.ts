/**
 * 自建静态资源源站配置。
 * 默认指向统一对象存储域名；构建时可通过 EXPO_PUBLIC_RRANKER_RESOURCE_ORIGIN 覆盖。
 */
declare const process: { env?: Record<string, string | undefined> } | undefined;

export const DEFAULT_RESOURCE_ORIGIN = 'https://r-ranker.anon-akari.top';

function normalizeResourceOrigin(value: string | undefined): string | null {
  if (!value) return null;
  const trimmed = value.trim().replace(/\/+$/u, '');
  return /^https?:\/\/[^/\s]+$/u.test(trimmed) ? trimmed : null;
}

export const RESOURCE_ORIGIN: string =
  normalizeResourceOrigin(
    typeof process !== 'undefined' ? process.env?.EXPO_PUBLIC_RRANKER_RESOURCE_ORIGIN : undefined,
  )
  ?? DEFAULT_RESOURCE_ORIGIN;

export function resourceUrl(path: string, origin = RESOURCE_ORIGIN): string {
  const normalizedPath = path.startsWith('/') ? path : `/${path}`;
  return `${origin}${normalizedPath}`;
}
