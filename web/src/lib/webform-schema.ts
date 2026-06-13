import { z } from "zod";

// Single source of truth for the web form contract on the Next.js side.
// Mirrors the eventual T035 OpenAPI shape; the FastAPI side (T034) will
// re-validate every field server-side — this client schema is for UX
// feedback, NOT a security boundary.

export const CONTACT_METHODS = ["email", "phone"] as const;
export const CATEGORIES = [
  "billing",
  "technical",
  "account",
  "general",
] as const;

export type ContactMethod = (typeof CONTACT_METHODS)[number];
export type Category = (typeof CATEGORIES)[number];

const emailSchema = z.string().trim().toLowerCase().email("Enter a valid email");
const phoneSchema = z
  .string()
  .trim()
  .regex(/^\+?[0-9 ()-]{7,20}$/, "Enter a valid phone number");

export const webFormSchema = z
  .object({
    name: z
      .string()
      .trim()
      .min(2, "Name must be at least 2 characters")
      .max(120, "Name must be 120 characters or fewer"),
    contactMethod: z.enum(CONTACT_METHODS, {
      errorMap: () => ({ message: "Choose a contact method" }),
    }),
    contactValue: z.string().trim().min(1, "Contact details are required"),
    category: z.enum(CATEGORIES).optional(),
    message: z
      .string()
      .trim()
      .min(10, "Message must be at least 10 characters")
      .max(4000, "Message must be 4000 characters or fewer"),
    // reCAPTCHA v3 token; verified server-side by T034. Optional during
    // local dev when NEXT_PUBLIC_RECAPTCHA_SITE_KEY is unset.
    recaptchaToken: z.string().optional(),
  })
  .superRefine((data, ctx) => {
    const valueSchema = data.contactMethod === "email" ? emailSchema : phoneSchema;
    const result = valueSchema.safeParse(data.contactValue);
    if (!result.success) {
      ctx.addIssue({
        code: z.ZodIssueCode.custom,
        path: ["contactValue"],
        message: result.error.issues[0]?.message ?? "Invalid contact details",
      });
    }
  });

export type WebFormInput = z.infer<typeof webFormSchema>;

// Wire shape posted to /api/submit (and forwarded by T032 to /api/webform
// in T034). Snake_case to match the FastAPI Pydantic model that will own
// the canonical contract.
export interface WebFormPayload {
  name: string;
  contact_method: ContactMethod;
  contact_value: string;
  category?: Category;
  message: string;
  recaptcha_token?: string;
}

export function toPayload(input: WebFormInput): WebFormPayload {
  return {
    name: input.name,
    contact_method: input.contactMethod,
    contact_value: input.contactValue,
    category: input.category,
    message: input.message,
    recaptcha_token: input.recaptchaToken,
  };
}
