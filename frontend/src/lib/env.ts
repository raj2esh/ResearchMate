// Only NEXT_PUBLIC_* values may reach the browser. Secrets (Supabase secret/service-role key, LLM keys)
// live in the backend only; this check refuses obviously secret-looking public variable names.
const FORBIDDEN = /(SECRET|SERVICE|PRIVATE|API_KEY|PASSWORD)/i;

export type PublicEnv = {
  supabaseUrl: string;
  supabaseAnonKey: string;
  apiBaseUrl: string;
};

export function readPublicEnv(source: Record<string, string | undefined>): PublicEnv {
  for (const name of Object.keys(source)) {
    if (name.startsWith("NEXT_PUBLIC_") && FORBIDDEN.test(name)) {
      throw new Error(`Secret-looking variable must not be public: ${name}`);
    }
  }
  const missing = ["NEXT_PUBLIC_SUPABASE_URL", "NEXT_PUBLIC_SUPABASE_ANON_KEY", "NEXT_PUBLIC_API_BASE_URL"].filter(
    (n) => !source[n],
  );
  if (missing.length) throw new Error(`Missing public env: ${missing.join(", ")}`);
  return {
    supabaseUrl: source.NEXT_PUBLIC_SUPABASE_URL!,
    supabaseAnonKey: source.NEXT_PUBLIC_SUPABASE_ANON_KEY!,
    apiBaseUrl: source.NEXT_PUBLIC_API_BASE_URL!,
  };
}
