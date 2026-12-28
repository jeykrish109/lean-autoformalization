import type { Metadata } from "next";
import "./globals.css";


export const metadata: Metadata = {
  title: "Lean Studio",
  description: "Formalize mathematical statements and inspect Lean diagnostics.",
};


export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
