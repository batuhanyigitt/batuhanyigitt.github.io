import { redirect } from "next/navigation";

/** The address of the messages before they had a page of their own. */
export default function TicketsPage() {
  redirect("/messages");
}
