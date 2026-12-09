export const MIN_PASSWORD_LENGTH = 10;

export interface PasswordCheck {
  minLength: boolean;
  hasLetter: boolean;
  hasDigit: boolean;
}

/** Requisitos orientativos (el servidor decide: PASSWORD_TOO_WEAK). Mínimo 10 caracteres. */
export function checkPassword(pw: string): PasswordCheck {
  return { minLength: pw.length >= MIN_PASSWORD_LENGTH, hasLetter: /[A-Za-zÁ-ÿ]/.test(pw), hasDigit: /\d/.test(pw) };
}

export function isPasswordAcceptable(pw: string): boolean {
  return pw.length >= MIN_PASSWORD_LENGTH;
}
