import "./style.css";
import type { Metadata } from "next";
export const metadata: Metadata = { title: "Twiggy Genie", description: "A thoughtful food ordering assistant" };
export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) { return <html lang="en"><body>{children}</body></html>; }
