import { ApiError } from "../api/client";

/** Show the API's own message when there is one; browser network errors are too technical to show. */
export function errorMessage(error: unknown): string {
  return error instanceof ApiError
    ? error.message
    : "Could not reach the server. Check your connection and try again.";
}
