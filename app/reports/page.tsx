import type { Metadata } from "next";
import { ExploreReports } from "@/components/trace/ExploreReports";
export const metadata: Metadata = { title: "Public reports", description: "Browse public TRACE reports with visible citations and limitations." };
export default function ReportsPage() { return <ExploreReports />; }
