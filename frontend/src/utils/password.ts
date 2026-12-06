export interface PasswordCheck {
  label: string;
  passed: boolean;
}

export function evaluatePasswordStrength(password: string): {
  isValid: boolean;
  checks: PasswordCheck[];
} {
  const checks: PasswordCheck[] = [
    { label: "At least 8 characters", passed: password.length >= 8 },
    { label: "One uppercase letter (A-Z)", passed: /[A-Z]/.test(password) },
    { label: "One lowercase letter (a-z)", passed: /[a-z]/.test(password) },
    { label: "One number (0-9)", passed: /\d/.test(password) },
    {
      label: "One special character (@, #, $, !, ...)",
      passed: /[!@#$%^&*(),.?":{}|<>_\-+=\[\]\\/;~`]/.test(password),
    },
  ];
  return {
    isValid: checks.every((c) => c.passed),
    checks,
  };
}
