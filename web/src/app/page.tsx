import { redirect } from "next/navigation";

// `/` always redirects to the public support form. Keeps a single canonical
// entry point — the staging Ingress (T018) only needs one route.
export default function RootIndex() {
  redirect("/support");
}
