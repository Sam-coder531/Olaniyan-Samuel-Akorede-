import type { Metadata } from "next";
import { ContactNotice } from "@/components/trace/ContactNotice";

export const metadata: Metadata = { title: "Contact TRACE", description: "Contact channel status and safe ways to share product feedback about TRACE." };
export default function ContactPage() { return <ContactNotice />; }
