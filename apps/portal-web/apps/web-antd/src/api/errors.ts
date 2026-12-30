interface ApiFailure {
  message?: string;
  response?: {
    data?: unknown;
  };
}

export function apiErrorMessage(error: unknown, fallback: string) {
  const data = (error as ApiFailure | undefined)?.response?.data;
  if (data && typeof data === 'object' && 'message' in data) {
    const serverMessage = String((data as { message?: unknown }).message || '').trim();
    if (serverMessage) return serverMessage;
  }
  if (error instanceof Error && error.message) return error.message;
  return fallback;
}
