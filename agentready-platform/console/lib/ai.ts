import { msg } from "./i18n";

export type Provider = { id: string; name: string; keys?: string; model: string; note?: string };

/** The same providers as in the gateway (providers.py). A new one needs one line in both files. */
export const PROVIDERS: Provider[] = [
  { id: "openai", name: "OpenAI (ChatGPT)", keys: "https://platform.openai.com/api-keys", model: "gpt-6-luna" }, // i18n-ignore: name
  { id: "anthropic", name: "Anthropic (Claude)", keys: "https://platform.claude.com", model: "claude-haiku-5-5" }, // i18n-ignore: name
  { id: "gemini", name: "Google Gemini", keys: "https://aistudio.google.com/apikey", model: "gemini-3.8-flash" }, // i18n-ignore: name
  { id: "chatllm", name: "ChatLLM (Abacus.AI)", keys: "https://routellm-apis.abacus.ai", model: "route-llm", // i18n-ignore: name
    note: msg("In ChatLLM, open “RouteLLM API” in the lower left corner and copy the key from there.") },
  { id: "openrouter", name: "OpenRouter", keys: "https://openrouter.ai/keys", model: "openrouter/auto" }, // i18n-ignore: name
  { id: "mistral", name: "Mistral", keys: "https://console.mistral.ai/api-keys", model: "mistral-small-latest" }, // i18n-ignore: name
  { id: "deepseek", name: "DeepSeek", keys: "https://platform.deepseek.com/api_keys", model: "" }, // i18n-ignore: name
  { id: "groq", name: "Groq", keys: "https://console.groq.com/keys", model: "" }, // i18n-ignore: name
  { id: "xai", name: "xAI (Grok)", keys: "https://console.x.ai", model: "" }, // i18n-ignore: name
  { id: "other", name: msg("Another provider"), model: "", note: msg("Any service with the same API as OpenAI. Its documentation calls this “OpenAI-compatible” and gives a base URL.") },
];

export const providerName = (id: string | null) => PROVIDERS.find(item => item.id === id)?.name ?? id ?? "";

/** Some keys show where they come from, so the person does not have to choose. */
export function guessProvider(key: string): string | null {
  const starts: [string, string][] = [["sk-ant-", "anthropic"], ["sk-or-", "openrouter"], ["AIza", "gemini"], ["gsk_", "groq"], ["xai-", "xai"], ["sk-proj-", "openai"]];
  return starts.find(([start]) => key.trim().startsWith(start))?.[1] ?? null;
}
