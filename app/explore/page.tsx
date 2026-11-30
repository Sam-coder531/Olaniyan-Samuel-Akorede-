import type { Metadata } from "next";
import { ExploreReports } from "@/components/trace/ExploreReports";
export const metadata: Metadata = { title: "Explore investigations", description: "Explore public TRACE investigation reports." };
export default function ExplorePage() { return <ExploreReports />; }
