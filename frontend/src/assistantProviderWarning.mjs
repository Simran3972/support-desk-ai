const PROVIDER_UNAVAILABLE_PREFIX = "Our AI assistant is temporarily unavailable.";

export function shouldShowProviderUnavailableWarning(messages, sending) {
  if (sending || messages.length === 0) return false;
  const latest = messages[messages.length - 1];
  return latest.sender_type === "agent" && latest.content.startsWith(PROVIDER_UNAVAILABLE_PREFIX);
}
